#!/usr/bin/env python3
"""Set the USB configuration of a wifi adapter before QEMU takes it.

Only needed on macOS. Linux configures each USB device itself, and
ath9k_htc in the VM reboots the firmware of the AR9271 on its own.

macOS leaves a USB device unconfigured if no macOS driver matches it, e.g.
an AR9271. QEMU's usb-host device does not set the configuration of a
device with only one configuration. It then claims no interface, and all
bulk transfers stall. This script sets configuration 1 on each matching
device that has none. It uses Homebrew's libusb, which QEMU uses as well.

With --reboot, it instead reboots the firmware of an AR9271 while no VM
uses it, the way ath9k_htc does when it unloads. Without it, the firmware
keeps running, and ath9k_htc in the next VM cannot start the adapter. The
adapter keeps its USB address. Only send it to an adapter with running
firmware. Otherwise, the next firmware download fails until the adapter
is plugged in again.

Usage:

    configure-adapter.py [--reboot] VENDOR PRODUCT [PORT]
"""

import argparse
import ctypes
import ctypes.util
import sys

# The endpoint of ath9k_htc's register writes, USB_REG_OUT_PIPE, and its
# reboot command.
AR9271_REG_OUT = 0x04
AR9271_REBOOT = b"\xff\xff\xff\xff"


class DeviceDescriptor(ctypes.Structure):
    _fields_ = [
        ("bLength", ctypes.c_uint8),
        ("bDescriptorType", ctypes.c_uint8),
        ("bcdUSB", ctypes.c_uint16),
        ("bDeviceClass", ctypes.c_uint8),
        ("bDeviceSubClass", ctypes.c_uint8),
        ("bDeviceProtocol", ctypes.c_uint8),
        ("bMaxPacketSize0", ctypes.c_uint8),
        ("idVendor", ctypes.c_uint16),
        ("idProduct", ctypes.c_uint16),
        ("bcdDevice", ctypes.c_uint16),
        ("iManufacturer", ctypes.c_uint8),
        ("iProduct", ctypes.c_uint8),
        ("iSerialNumber", ctypes.c_uint8),
        ("bNumConfigurations", ctypes.c_uint8),
    ]


def load_libusb():
    """Return the libusb library."""
    path = (ctypes.util.find_library("usb-1.0")
            or "/opt/homebrew/lib/libusb-1.0.dylib")
    lib = ctypes.CDLL(path)
    lib.libusb_get_device_list.restype = ctypes.c_ssize_t
    lib.libusb_get_device_list.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))]
    lib.libusb_get_port_numbers.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    lib.libusb_get_device_descriptor.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p]
    lib.libusb_open.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.libusb_get_configuration.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.libusb_set_configuration.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.libusb_close.argtypes = [ctypes.c_void_p]
    lib.libusb_claim_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.libusb_release_interface.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.libusb_interrupt_transfer.argtypes = [
        ctypes.c_void_p, ctypes.c_uint8, ctypes.c_char_p, ctypes.c_int,
        ctypes.POINTER(ctypes.c_int), ctypes.c_uint]
    lib.libusb_free_device_list.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.libusb_exit.argtypes = [ctypes.c_void_p]
    return lib


def port_path(lib, dev):
    """Return the port path of a device, e.g. "1.3.1"."""
    ports = (ctypes.c_uint8 * 7)()
    n = lib.libusb_get_port_numbers(dev, ports, len(ports))
    return ".".join(str(p) for p in ports[:max(n, 0)])


def configure(lib, dev, name):
    """Set configuration 1 on the device if it has none."""
    handle = ctypes.c_void_p()
    rc = lib.libusb_open(dev, ctypes.byref(handle))
    if rc != 0:
        sys.exit(f"Cannot open {name}: libusb error {rc}")
    try:
        config = ctypes.c_int()
        rc = lib.libusb_get_configuration(handle, ctypes.byref(config))
        if rc != 0:
            sys.exit(f"Cannot read the configuration of {name}: "
                     f"libusb error {rc}")
        if config.value == 0:
            rc = lib.libusb_set_configuration(handle, 1)
            if rc != 0:
                sys.exit(f"Cannot configure {name}: libusb error {rc}")
            print(f"Set configuration 1 on {name}", file=sys.stderr)
    finally:
        lib.libusb_close(handle)


def reboot(lib, dev, name):
    """Send the reboot command of ath9k_htc to the device."""
    handle = ctypes.c_void_p()
    rc = lib.libusb_open(dev, ctypes.byref(handle))
    if rc != 0:
        sys.exit(f"Cannot open {name}: libusb error {rc}")
    try:
        rc = lib.libusb_claim_interface(handle, 0)
        if rc != 0:
            sys.exit(f"Cannot claim {name}: libusb error {rc}")
        sent = ctypes.c_int()
        rc = lib.libusb_interrupt_transfer(
            handle, AR9271_REG_OUT, AR9271_REBOOT, len(AR9271_REBOOT),
            ctypes.byref(sent), 1000)
        lib.libusb_release_interface(handle, 0)
        if rc != 0:
            sys.exit(f"Cannot reboot {name}: libusb error {rc}")
        print(f"Rebooted the firmware of {name}", file=sys.stderr)
    finally:
        lib.libusb_close(handle)


def devices(lib, ctx, vendor, product, port):
    """Return (device, port path) of the matching devices.

    The list of devices is not freed, so the devices stay valid.
    """
    devs = ctypes.POINTER(ctypes.c_void_p)()
    n = lib.libusb_get_device_list(ctx, ctypes.byref(devs))
    found = []
    for i in range(n):
        dev = devs[i]
        desc = DeviceDescriptor()
        if lib.libusb_get_device_descriptor(dev, ctypes.byref(desc)) != 0:
            continue
        if (desc.idVendor, desc.idProduct) != (vendor, product):
            continue
        path = port_path(lib, dev)
        if port is not None and path != port:
            continue
        found.append((dev, path))
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reboot", action="store_true")
    parser.add_argument("vendor", type=lambda v: int(v, 16))
    parser.add_argument("product", type=lambda v: int(v, 16))
    parser.add_argument("port", nargs="?")
    args = parser.parse_args()

    lib = load_libusb()
    ctx = ctypes.c_void_p()
    if lib.libusb_init(ctypes.byref(ctx)) != 0:
        sys.exit("Cannot initialize libusb")
    try:
        found = devices(lib, ctx, args.vendor, args.product, args.port)
        for dev, path in found:
            name = f"the adapter on USB port {path}"
            if args.reboot:
                reboot(lib, dev, name)
            else:
                configure(lib, dev, name)
    finally:
        lib.libusb_exit(ctx)


if __name__ == "__main__":
    main()
