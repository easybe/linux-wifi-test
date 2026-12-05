#!/usr/bin/env python3
"""Find the USB wifi adapter for the VM.

Prints the vendor ID, product ID, bus and port of a connected USB device
that the driver supports, e.g. "0x7392 0x7811 0 1.2". The bus and port are
in the format of QEMU's usb-host device. On macOS, the devices come from
system_profiler. On Linux, they come from sysfs. The ID table is read from the
driver source, so untested devices are included. The device tables of
rtl8xxxu, rtl8192cu and ath9k_htc are understood.

A device is named BUS-PORT, e.g. 1-1.3. On Linux, this is its name in
/sys/bus/usb/devices. On macOS, the bus is the libusb bus, which starts
at 0. --device only considers the named device, --exclude ignores it.
--exclude may be given more than once.

Without --device, exactly one device must match. With --first or
--last, it picks the first or last matching device, ordered by bus and
port. This selects one of two identical adapters. --purpose adds what the
adapter is used for to the message about the chosen adapter. --list
prints all USB devices with their names. --udev prints a udev rule for
each device in the device tables, see udev-rules.sh.

Usage:

    detect-adapter.py [--first | --last] [--device NAME] [--exclude NAME]
        [--purpose TEXT] DEVICE_TABLE_SOURCE
    detect-adapter.py --list
    detect-adapter.py --udev DEVICE_TABLE_SOURCE...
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
    return f"USB bus {bus}, port {port} ({bus}-{port})"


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
    parser.add_argument("--device")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--purpose")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--udev", action="store_true")
    parser.add_argument("source", nargs="*")
    args = parser.parse_args()

    if args.udev:
        ids = set().union(*(driver_ids(s) for s in args.source))
        for vendor, product in sorted(ids):
            print(f'SUBSYSTEM=="usb", ATTR{{idVendor}}=="{vendor:04x}", '
                  f'ATTR{{idProduct}}=="{product:04x}", MODE="0660", '
                  f'GROUP="plugdev"')
        return

    devices = sorted(usb_devices(), key=lambda d: (d[0], port_key(d[1])))
    if args.list:
        for bus, port, vendor, product, name in devices:
            print(f"{bus}-{port}\t{vendor:04x}:{product:04x}\t{name}")
        return
    if len(args.source) != 1:
        parser.error("give one device table source")
    source = args.source[0]

    ids = driver_ids(source)
    found = [d for d in devices if d[2:4] in ids
             and f"{d[0]}-{d[1]}" not in args.exclude]
    if args.device:
        found = [d for d in found if f"{d[0]}-{d[1]}" == args.device]
    if not found:
        where = f" {args.device}" if args.device else ""
        sys.exit(f"No USB wifi adapter{where} found that is in the device "
                 f"table in {source}.")
    if len(found) > 1 and args.pick is None:
        names = "\n".join(f"  {n} on {where_text(b, p)}"
                           for b, p, _, _, n in found)
        sys.exit("More than one supported adapter found. Pick one in "
                 f"local.conf:\n{names}")
    bus, port, vendor, product, name = found[-1 if args.pick == "last"
                                             else 0]
    purpose = f" for {args.purpose}" if args.purpose else ""
    print(f"Using {name} on {where_text(bus, port)}{purpose}",
          file=sys.stderr)
    print(f"0x{vendor:04x} 0x{product:04x} {bus} {port}")


if __name__ == "__main__":
    main()
