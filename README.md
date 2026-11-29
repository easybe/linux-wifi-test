# rtl8xxxu test setup

Tests the rtl8xxxu wifi driver with a USB wifi adapter. The rtlwifi
driver rtl8192cu can be tested for comparison.
The kernel runs in QEMU on an Apple Silicon Mac, as an arm64 VM or as an
emulated big-endian ppc64 VM. The VM runs an AP with hostapd, a DHCP server with dnsmasq and an iperf3 server. The Mac joins the
AP with its own wifi interface and runs iperf3 in both directions.

`run-vm.sh` picks the connected USB adapter that the driver under test
supports, based on the driver's device table. Set `USB_VENDOR` and
`USB_PRODUCT` to pick an adapter by hand. Untested devices are enabled with
`CONFIG_RTL8XXXU_UNTESTED`. Both drivers are built as modules. The VM loads
only the modules of the driver under test.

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

The kernel config is the defconfig of the architecture plus
`kernel.config`. The kernel, the initramfs and the driver archives are in
`out/ARCH/`. The driver modules are in a separate archive. After a driver change, rebuild only the
modules:

    ./build-driver.sh

Run the test:

    ./run-test.sh

The results are in `out/iperf3-upload.txt` and `out/iperf3-download.txt`.
The test also prints the station statistics of each transfer and writes them
to `out/rate-upload.txt` and `out/rate-download.txt`.
The VM console is in `out/console.log`.

`DRIVER` selects the driver under test, `rtl8xxxu` (default) or
`rtl8192cu`. Set it for both the build and the test:

    DRIVER=rtl8192cu ./build-driver.sh
    DRIVER=rtl8192cu ./run-test.sh

To test the driver of another commit, build it and pass the commit with
`COMMIT`:

    ./build-driver.sh 7cd8495c0f16
    COMMIT=7cd8495c0f16 ./run-test.sh

`ARCH` selects the architecture of the VM, `arm64` (default) or `ppc64`.
Set it for the build and the test:

    ARCH=ppc64 ./build-kernel.sh
    ARCH=ppc64 ./build-rootfs.sh
    ARCH=ppc64 ./run-test.sh

The ppc64 VM tests the driver on a big-endian CPU. QEMU emulates it, so it
is much slower than the arm64 VM. Its rootfs is Debian from the ports
archive, as Alpine Linux has no big-endian PowerPC port.

Set `HT=0` to run the AP without 802.11n. Clients then connect as 802.11g
stations. Set `TXOP` to the TXOP limit of the AP's best effort queue in
milliseconds, e.g. `TXOP=3.0`. The default is 0, so the adapter sends one
frame or A-MPDU per channel access. These variables also work with
`run-vm.sh`.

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
