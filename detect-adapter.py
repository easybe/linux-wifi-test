#!/usr/bin/env python3
"""Find the USB wifi adapter for the VM.

Prints the vendor and product ID of the one connected USB device that the
driver supports, e.g. "0x7392 0x7811". The ID table is read from the driver
source, so untested devices are included. Both the rtl8xxxu and the
rtl8192cu device tables are understood. Exits with an error if
no device or more than one device matches.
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
            r"(?:USB_DEVICE_AND_INTERFACE_INFO|RTL_USB_DEVICE)"
            r"\(\s*(\w+)\s*,\s*(0x[0-9a-fA-F]+)",
            source):
        vendor = defines.get(vendor, vendor)
        ids.add((int(vendor, 16), int(product, 16)))
    return ids


def usb_devices():
    """Yield (vendor, product, name) for each connected USB device."""
    output = subprocess.run(["system_profiler", "-json", "SPUSBHostDataType"],
                            capture_output=True, check=True, text=True).stdout

    def walk(items):
        for item in items:
            if "USBDeviceKeyVendorID" in item:
                yield (int(item["USBDeviceKeyVendorID"], 16),
                       int(item["USBDeviceKeyProductID"], 16),
                       item.get("_name", ""))
            yield from walk(item.get("_items", []))

    yield from walk(json.loads(output)["SPUSBHostDataType"])


def main():
    if len(sys.argv) != 2:
        sys.exit(f"usage: {sys.argv[0]} DEVICE_TABLE_SOURCE")
    ids = driver_ids(sys.argv[1])
    found = [d for d in usb_devices() if d[:2] in ids]
    if not found:
        sys.exit(f"No supported USB wifi adapter found in {sys.argv[1]}.")
    if len(found) > 1:
        names = "\n".join(f"  0x{v:04x}:0x{p:04x} {n}" for v, p, n in found)
        sys.exit("More than one supported adapter found. Set USB_VENDOR and "
                 f"USB_PRODUCT to pick one:\n{names}")
    vendor, product, name = found[0]
    print(f"Using adapter 0x{vendor:04x}:0x{product:04x} {name}",
          file=sys.stderr)
    print(f"0x{vendor:04x} 0x{product:04x}")


if __name__ == "__main__":
    main()
