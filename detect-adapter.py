#!/usr/bin/env python3
"""Find the USB wifi adapter for the VM.

Prints the vendor ID, product ID, bus and port of a connected USB device
that the driver supports, e.g. "0x7392 0x7811 0 1.2". The bus and port are
in the format of QEMU's usb-host device. On macOS, the devices come from
system_profiler. On Linux, they come from sysfs. The ID table is read from the
driver source, so untested devices are included. The device tables of
rtl8xxxu, rtl8192cu and ath9k_htc are understood.

Without options, exactly one device must match. With --first or --last,
it picks the first or last matching device, ordered by USB location.
This selects one of two identical adapters. --port only considers the
device on the given port, --exclude ignores it. --purpose adds what the
adapter is used for to the message about the chosen adapter.

Usage:

    detect-adapter.py [--first | --last] [--port PORT] [--exclude PORT]
        [--purpose TEXT] DEVICE_TABLE_SOURCE
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

# Names of the adapters in the test setup. The USB descriptors only give
# generic names, e.g. "802.11n WLAN Adapter".
ADAPTER_NAMES = {
    (0x7392, 0x7811): "Edimax EW-7811Un (Realtek RTL8188CUS)",
    (0x0cf3, 0x9271): "Atheros AR9271",
}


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


def where_text(bus, port):
    """Return the USB bus and port as text."""
    return f"USB bus {bus}, port {port}"


def port_key(port):
    """Return a key that orders port paths numerically."""
    return [int(p) for p in port.split(".") if p]


def usb_devices():
    """Yield (bus, port, vendor, product, name) for each USB device.

    The name is from ADAPTER_NAMES, or the vendor and product name from the
    USB descriptors.
    """
    if sys.platform == "darwin":
        for location, vendor, product, name in macos_usb_devices():
            yield (*bus_and_port(location), vendor, product,
                   ADAPTER_NAMES.get((vendor, product), name))
    else:
        for bus, port, vendor, product, name in linux_usb_devices():
            yield (bus, port, vendor, product,
                   ADAPTER_NAMES.get((vendor, product), name))


def linux_usb_devices(sysfs=Path("/sys/bus/usb/devices")):
    """Yield (bus, port, vendor, product, name) from sysfs.

    Devices are named BUS-PORT, e.g. 1-1.3. Interfaces and root hubs
    have other names.
    """
    def read(path, name):
        try:
            return (path / name).read_text().strip()
        except OSError:
            return ""

    for path in sysfs.iterdir():
        m = re.fullmatch(r"(\d+)-([\d.]+)", path.name)
        if not m or not read(path, "idVendor"):
            continue
        name = " ".join(filter(None, [read(path, "manufacturer"),
                                      read(path, "product")]))
        yield (int(m.group(1)), m.group(2), int(read(path, "idVendor"), 16),
               int(read(path, "idProduct"), 16), name)


def macos_usb_devices():
    """Yield (location, vendor, product, name) from system_profiler."""
    output = subprocess.run(["system_profiler", "-json", "SPUSBHostDataType"],
                            capture_output=True, check=True, text=True).stdout

    def walk(items):
        for item in items:
            if "USBDeviceKeyVendorID" in item:
                vendor = int(item["USBDeviceKeyVendorID"], 16)
                product = int(item["USBDeviceKeyProductID"], 16)
                name = " ".join(filter(None, [
                    item.get("USBDeviceKeyVendorName"), item.get("_name")]))
                yield (int(item.get("USBKeyLocationID", "0"), 16), vendor,
                       product, name)
            yield from walk(item.get("_items", []))

    yield from walk(json.loads(output)["SPUSBHostDataType"])


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--first", dest="pick", action="store_const",
                       const="first")
    group.add_argument("--last", dest="pick", action="store_const",
                       const="last")
    parser.add_argument("--port")
    parser.add_argument("--exclude")
    parser.add_argument("--purpose")
    parser.add_argument("source")
    args = parser.parse_args()

    ids = driver_ids(args.source)
    found = sorted((d for d in usb_devices() if d[2:4] in ids),
                   key=lambda d: (d[0], port_key(d[1])))
    if args.port:
        found = [d for d in found if d[1] == args.port]
    if args.exclude:
        found = [d for d in found if d[1] != args.exclude]
    if not found:
        where = f" on port {args.port}" if args.port else ""
        sys.exit(f"No supported USB wifi adapter{where} found in "
                 f"{args.source}.")
    if len(found) > 1 and args.pick is None:
        names = "\n".join(f"  {n} on {where_text(b, p)}"
                           for b, p, _, _, n in found)
        sys.exit("More than one supported adapter found. Set USB_VENDOR, "
                 f"USB_PRODUCT and USB_PORT to pick one:\n{names}")
    bus, port, vendor, product, name = found[-1 if args.pick == "last"
                                             else 0]
    purpose = f" for {args.purpose}" if args.purpose else ""
    print(f"Using {name} on {where_text(bus, port)}{purpose}",
          file=sys.stderr)
    print(f"0x{vendor:04x} 0x{product:04x} {bus} {port}")


if __name__ == "__main__":
    main()
