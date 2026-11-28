# rtl8xxxu test setup

Tests the rtl8xxxu wifi driver with a USB wifi adapter.
The kernel runs in QEMU on an Apple Silicon Mac. The VM runs an AP with
hostapd, a DHCP server with dnsmasq and an iperf3 server. The Mac joins the
AP with its own wifi interface and runs iperf3 in both directions.

`run-vm.sh` picks the connected USB adapter that rtl8xxxu supports, based on
the driver's device table. Set `USB_VENDOR` and `USB_PRODUCT` to pick an
adapter by hand. Untested devices are enabled with `CONFIG_RTL8XXXU_UNTESTED`.
The rtlwifi driver for RTL8192CU is disabled, so it cannot claim the adapter.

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

The kernel config is the arm64 defconfig plus `kernel.config`. The driver
is a module in a separate archive. After a driver change, rebuild only the
module:

    ./build-driver.sh

Run the test:

    ./run-test.sh

The results are in `out/iperf3-upload.txt` and `out/iperf3-download.txt`.
The test also prints the station statistics of each transfer and writes them
to `out/rate-upload.txt` and `out/rate-download.txt`.
The VM console is in `out/console.log`.

To test the driver of another commit, build it and pass its archive with
`DRIVER`:

    ./build-driver.sh 7cd8495c0f16
    DRIVER=out/rtl8xxxu-7cd8495c0f16.cpio.gz ./run-test.sh

Set `HT=0` to run the AP without 802.11n. Clients then connect as 802.11g
stations. Both variables also work with `run-vm.sh`.

Boot the VM with the console on the terminal:

    ./run-vm.sh

Press Ctrl-A X to quit QEMU.

Follow the station statistics of the running VM, e.g. the tx and rx bitrate
during a transfer:

    ./monitor-rate.sh

## Test network

- SSID: `rtl8xxxu-test`
- Channel 6, 802.11n, no security
- VM address: 192.168.50.1
- DHCP range: 192.168.50.100 to 192.168.50.150
