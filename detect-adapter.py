#!/usr/bin/env python3
"""Find the USB wifi adapter for the VM.

Prints the vendor ID, product ID, bus and port of a connected USB device
that the driver supports, e.g. "0x7392 0x7811 0 1.2". The bus and port are
in the format of QEMU's usb-host device. The ID table is read from the
driver source, so untested devices are included. The device tables of
rtl8xxxu, rtl8192cu and ath9k_htc are understood.

Without options, exactly one device must match. With --first or --last,
it picks the first or last matching device, ordered by USB location.
This selects one of two identical adapters.

Usage:

    detect-adapter.py [--first | --last] DEVICE_TABLE_SOURCE
"""

import json
import re
import subprocess
import sys


def driver_ids(path):
    """Return the set of (vendor, product) IDs in the driver's device table."""
    with open(path) as f:
        source = f.read()
    defines = dict(re.findall(r"#define\s+(USB_VENDOR_ID_\w+)\s+(0x[0-9a-fA-F]+)",
                              source))
    ids = set()
    for vendor, product in re.findall(
            r"(?:USB_DEVICE_AND_INTERFACE_INFO|RTL_USB_DEVICE|USB_DEVICE)"
            r"\(\s*(\w+)\s*,\s*(0x[0-9a-fA-F]+)",
            source):
        vendor = defines.get(vendor, vendor)
        ids.add((int(vendor, 16), int(product, 16)))
    return ids


def bus_and_port(location):
    """Return the bus number and the port path of a macOS USB location ID.

    The top byte is the bus. Each following nibble is a port number, up to
    the first zero nibble. This is how libusb numbers them on macOS.
    """
    ports = []
    for shift in range(20, -1, -4):
        port = (location >> shift) & 0xf
        if port == 0:
            break
        ports.append(str(port))
    return location >> 24, ".".join(ports)


def usb_devices():
    """Yield (location, vendor, product, name) for each connected USB device."""
    output = subprocess.run(["system_profiler", "-json", "SPUSBHostDataType"],
                            capture_output=True, check=True, text=True).stdout

    def walk(items):
        for item in items:
            if "USBDeviceKeyVendorID" in item:
                yield (int(item.get("USBKeyLocationID", "0"), 16),
                       int(item["USBDeviceKeyVendorID"], 16),
                       int(item["USBDeviceKeyProductID"], 16),
                       item.get("_name", ""))
            yield from walk(item.get("_items", []))

    yield from walk(json.loads(output)["SPUSBHostDataType"])


def main():
    args = sys.argv[1:]
    pick = None
    if args and args[0] in ("--first", "--last"):
        pick = args.pop(0)
    if len(args) != 1:
        sys.exit(f"usage: {sys.argv[0]} [--first | --last] DEVICE_TABLE_SOURCE")
    ids = driver_ids(args[0])
    found = sorted(d for d in usb_devices() if d[1:3] in ids)
    if not found:
        sys.exit(f"No supported USB wifi adapter found in {args[0]}.")
    if len(found) > 1 and pick is None:
        names = "\n".join(
            f"  0x{v:04x}:0x{p:04x} {n}, port {bus_and_port(loc)[1]}"
            for loc, v, p, n in found)
        sys.exit("More than one supported adapter found. Set USB_VENDOR, "
                 f"USB_PRODUCT and USB_PORT to pick one:\n{names}")
    location, vendor, product, name = found[-1 if pick == "--last" else 0]
    bus, port = bus_and_port(location)
    print(f"Using adapter 0x{vendor:04x}:0x{product:04x} {name} on bus {bus}, "
          f"port {port}", file=sys.stderr)
    print(f"0x{vendor:04x} 0x{product:04x} {bus} {port}")


if __name__ == "__main__":
    main()
