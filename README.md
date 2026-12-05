# rtl8xxxu test setup

Tests the rtl8xxxu wifi driver with a USB wifi adapter. The rtlwifi
driver rtl8192cu can be tested for comparison.
The kernel runs in QEMU on an Apple Silicon Mac or on a Linux host, as an
arm64 VM or as an emulated big-endian ppc64 VM. The AP VM runs an AP with hostapd, a DHCP
server with dnsmasq and an iperf3 server. The client joins the AP and runs
iperf3 in both directions. The client is a client VM by default, or on a
Mac, the Mac's own wifi interface. A sniffer VM can capture the frames on the AP's
channel.

All VMs run the same kernel and initramfs. The kernel parameter
`wifitest.role` selects the role. Each VM gets its own USB adapter. The
driver under test runs either the AP or the client. Its peer and the
sniffer VM use ath9k_htc with an AR9271 adapter each.

`local.conf` names the USB adapter of each VM: the driver under test,
its peer and the sniffer. Copy `local.conf.example` and change the
names. An adapter is named BUS-PORT, e.g. `1-1.3`. On Linux, this is its
name in `/sys/bus/usb/devices`. On macOS, the bus is the libusb bus, which
starts at 0. To list the USB devices, run:

    ./detect-adapter.py --list

For a VM without an entry, `run-vm.sh` picks a connected adapter that
the driver of the VM supports, based on the driver's device table. If
the peer and the sniffer use the same driver, the peer takes the first
adapter and the sniffer the last one.

Untested devices are enabled with `CONFIG_RTL8XXXU_UNTESTED`. All drivers are built as modules. Each VM loads
only the modules of its own driver.

## Requirements

- Linux source in `/Volumes/src/linux`. Set `LINUX_SRC` for another path.

On a Mac:

- Docker Desktop
- Homebrew packages `qemu`, `iperf3` and `uv`

On Linux:

- Docker
- QEMU with USB passthrough, e.g. the Debian packages `qemu-system-arm`
  and `qemu-system-ppc`, and `iperf3`, `tcpdump` and `uv`
- Read and write access to the USB adapters, e.g. with a udev rule for
  each adapter. For the AR9271:

      SUBSYSTEM=="usb", ATTR{idVendor}=="0cf3", ATTR{idProduct}=="9271", \
          GROUP="plugdev", MODE="0660"

- The drivers of the adapters must not load on the host. Otherwise, the
  host loads the firmware of the AR9271 before the VM does. Blacklist
  them in `/etc/modprobe.d/wifi-test.conf`:

      blacklist ath9k_htc
      blacklist rtl8xxxu
      blacklist rtl8192cu

The arm64 VM runs with KVM on an arm64 host. On other hosts, QEMU
emulates it, which is much slower. The build container then cross
compiles the arm64 kernel. Building the arm64 rootfs needs QEMU user
emulation for Docker, e.g. the Debian package `qemu-user-binfmt`.

macOS needs workarounds that Linux does not. `configure-adapter.py` sets
the USB configuration of the adapters. The tests kill QEMU with SIGKILL
and reboot the firmware of the AR9271 from the host. See `stop_vms()` in
`tests/conftest.py`.

## Usage

Start the build container:

    ./setup.sh

It mounts the Linux source read-only. The build output and the ccache are in
the Docker volumes `rtl8xxxu-build` and `rtl8xxxu-ccache`. They survive
container restarts and removal.

Build the kernel and the initramfs:

    ./build-kernel.sh
    ./build-rootfs.sh

The kernel config is the defconfig of the architecture plus
`kernel.config`. The kernel, the initramfs and the driver archives are in
`out/ARCH/`. The driver modules are in a separate archive. After a driver change, rebuild only the
modules:

    ./build-driver.sh

Build the ath9k_htc modules once for the client and sniffer VMs:

    DRIVER=ath9k_htc ./build-driver.sh

Run the tests:

    uv run pytest

The tests run once in AP mode and once in STA mode. In AP mode, the
driver under test runs the AP. In STA mode, it runs the client and the AP
uses ath9k_htc. Each mode starts the AP and the client VM, joins the AP
and runs iperf3 in both directions. The sniffer VM runs for both modes.
The tests check the throughput and the signal that the driver under test
reports. pytest prints the throughput, the signal, the TX power and the
bitrates at the end.

The tests of AP mode are in `tests/test_ap.py`. They also run the AP on
channel 13 once, and the client joins it. The tests of STA mode are in
`tests/test_sta.py`. To run one mode only, e.g. STA mode:

    uv run pytest tests/test_sta.py

The STA tests in `tests/test_sta.py` also restart the AP with other
settings and join it again. They cover WPA and WPA2 with CCMP and TKIP, a
Unicode SSID, the channels 1, 6, 11, 12 and 13, and 802.11b, g and n.
They check the ping round-trip time from the AP, the throughput, the
channel and the TX power. They are the same as the station tests of the
smart-garden-gateway-public repository. To run only them:

    uv run pytest tests/test_sta.py -k test_sta_

At the end, pytest writes a test report to `results/`. It lists the
setup, the adapters of all VMs, what each test checks, the result of
each test and the statistics. The file is named by the date and time of
the run, the chip and the USB ID of the adapter under test, e.g.
`2026-12-05-1012-rtl8188cu-2001-3308.md`. Commit the reports worth
keeping.

The results of each mode are in `out/test-MODE/`, with MODE `ap` or `sta`:

- `iperf3-upload.txt` and `iperf3-download.txt`, the iperf3 output
- `rate-ROLE-upload.txt` and `rate-ROLE-download.txt`, the station
  statistics of the AP and the client VM. They include the signal received
  from the station and the TX power. The TX power is the limit mac80211
  passes to the driver, not a measured value.
- `signal-upload.txt` and `signal-download.txt`, the signal of the AP and
  the client at the sniffer
- `console-ap.log` and `console-client.log`, the console logs of the AP
  and the client VM

The logs of each VM are in `out/ROLE/`, e.g. the AP's console in
`out/ap/console.log`. After the boot, the console shows the details of
the adapter: the driver, the USB device and the output of `iw phy`. The
kernel messages of the driver are on the console as well. The sniffer writes the frames of both modes to
`out/sniffer/capture.pcap`. Open it with Wireshark. `SNAPLEN` sets the
bytes captured per frame, 256 by default. To show the signal of the whole
capture, run:

    ./sniff-signal.sh

`--no-sniffer` runs the tests without the sniffer VM. `--client=mac` uses
the Mac's wifi interface instead of a client VM. It skips STA mode.
`--duration` sets the seconds per iperf3 run, 10 by default. See
`uv run pytest --help` for all options.

`PEER_DRIVER` and `SNIFFER_DRIVER` select the drivers of the peer and the
sniffer VM, ath9k_htc by default.

`DRIVER` selects the driver under test, `rtl8xxxu` (default) or
`rtl8192cu`. Set it for both the build and the test:

    DRIVER=rtl8192cu ./build-driver.sh
    DRIVER=rtl8192cu uv run pytest

To test the driver of another commit, build it and pass the commit with
`COMMIT`:

    ./build-driver.sh 7cd8495c0f16
    COMMIT=7cd8495c0f16 uv run pytest

`ARCH` selects the architecture of the VM, `arm64` (default) or `ppc64`.
Set it for the build and the test:

    ARCH=ppc64 ./build-kernel.sh
    ARCH=ppc64 ./build-rootfs.sh
    ARCH=ppc64 uv run pytest

The ppc64 VM tests the driver on a big-endian CPU. QEMU emulates it, so it
is much slower than the arm64 VM. Its rootfs is Debian from the ports
archive, as Alpine Linux has no big-endian PowerPC port.

Set `HT=0` to run the AP without 802.11n. Clients then connect as 802.11g
stations. Set `TXOP` to the TXOP limit of the AP's best effort queue in
milliseconds, e.g. `TXOP=3.0`. The default is 0, so the adapter sends one
frame or A-MPDU per channel access. These variables work for the tests
and for `run-vm.sh`.

Boot the AP VM with the console on the terminal:

    ./run-vm.sh

Press Ctrl-A X to quit QEMU. `ROLE` selects the VM, `ap` (default),
`client` or `sniffer`, e.g.:

    ROLE=client ./run-vm.sh

With `--background`, the console is on the socket `out/ROLE/console.sock`.
Connect to it with:

    nc -U out/client/console.sock

Follow the station statistics of the running AP VM, e.g. the tx and rx
bitrate during a transfer:

    ./monitor-rate.sh

Set `ROLE=client` to follow the client VM instead.

## Test network

- SSID: `rtl8xxxu-test`
- Channel 6, 802.11n, no security
- AP VM address: 192.168.50.1
- Client VM address: 192.168.50.2
- DHCP range: 192.168.50.100 to 192.168.50.150
