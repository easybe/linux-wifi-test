# rtl8xxxu test setup

Tests the rtl8xxxu wifi driver with a USB adapter (0x7392:0x7822, RTL8192CU).
The kernel runs in QEMU on an Apple Silicon Mac. The VM runs an AP with
hostapd, a DHCP server with dnsmasq and an iperf3 server. The Mac joins the
AP with its own wifi interface and runs iperf3 in both directions.

The adapter is only supported with `CONFIG_RTL8XXXU_UNTESTED`. The rtlwifi
driver for the same chip is disabled, so it cannot claim the adapter.

## Requirements

- Docker Desktop
- Homebrew packages `qemu` and `iperf3`
- Linux source in `/Volumes/src/linux`. Set `LINUX_SRC` for another path.

## Usage

Start the build container:

    ./setup.sh

It mounts the Linux source read-only. The build output and the ccache are in
the Docker volumes `rtl8xxxu-build` and `rtl8xxxu-ccache`. They survive
container restarts and removal.

Build the kernel and the initramfs:

    ./build-kernel.sh
    ./build-rootfs.sh

The kernel config is the arm64 defconfig plus `kernel.config`.

Run the test:

    ./run-test.sh

The Mac has no normal wifi connection during the test. Afterwards, the script
turns wifi off and on again, so the Mac rejoins its usual network. The results
are in `out/iperf3-upload.txt` and `out/iperf3-download.txt`, the VM console
is in `out/console.log`.

Boot the VM with the console on the terminal:

    sudo ./run-vm.sh

Press Ctrl-A X to quit QEMU.

QEMU needs root to claim the USB device. Set `SUDO=` to run `run-test.sh`
without sudo.

## Test network

- SSID and passphrase: `rtl8xxxu-test`
- Channel 6, 802.11n, WPA2-PSK
- VM address: 192.168.50.1
- DHCP range: 192.168.50.100 to 192.168.50.150
