#!/usr/bin/env python3
"""Set the USB configuration of a wifi adapter before QEMU takes it.

macOS leaves a USB device unconfigured if no macOS driver matches it, e.g.
an AR9271. QEMU's usb-host device does not set the configuration of a
device with only one configuration. It then claims no interface, and all
bulk transfers stall. This script sets configuration 1 on each matching
device that has none. It uses Homebrew's libusb, which QEMU uses as well.

Usage:

    configure-adapter.py VENDOR PRODUCT [PORT]
"""

import ctypes
import ctypes.util
import sys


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


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(f"usage: {sys.argv[0]} VENDOR PRODUCT [PORT]")
    vendor = int(sys.argv[1], 16)
    product = int(sys.argv[2], 16)
    port = sys.argv[3] if len(sys.argv) == 4 else None

    lib = load_libusb()
    ctx = ctypes.c_void_p()
    if lib.libusb_init(ctypes.byref(ctx)) != 0:
        sys.exit("Cannot initialize libusb")
    devs = ctypes.POINTER(ctypes.c_void_p)()
    n = lib.libusb_get_device_list(ctx, ctypes.byref(devs))
    try:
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
            configure(lib, dev, f"0x{vendor:04x}:0x{product:04x} on port {path}")
    finally:
        lib.libusb_free_device_list(devs, 1)
        lib.libusb_exit(ctx)


if __name__ == "__main__":
    main()
