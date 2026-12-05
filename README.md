# rtl8xxxu test setup

Tests the rtl8xxxu wifi driver with a USB wifi adapter in QEMU VMs. The
VMs run on a Mac or a Linux host. An AP VM and a client VM
run iperf3 in both directions. A sniffer VM captures the frames. The
driver under test runs either the AP or the client. Its peer and the
sniffer use ath9k_htc with an AR9271 adapter each.

## Requirements

- Linux source in `~/src/linux`. Set `LINUX_SRC` for another path.
- Docker, QEMU and `uv`. On Linux also `tcpdump`.
- On Linux, read and write access to the USB adapters, and the drivers of
  the adapters blacklisted on the host. `./udev-rules.sh` prints udev
  rules that give the group `plugdev` access to all adapters of the
  drivers. Its header shows how to install them.

## Setup

`local.conf` names the USB adapter of each VM. Copy `local.conf.example`
and change the names. To list the USB devices, run:

    ./detect-adapter.py --list

## Usage

Build:

    ./init.sh

This builds the kernel, the initramfs and the drivers of all VMs. After a
kernel change, run `./build-kernel.sh`. After a driver change, run
`./build-driver.sh`.

Test:

    uv run pytest

The test report is written to `results/`. The logs and the capture are in
`out/`. See `uv run pytest --help` for the options.

The environment variables select the setup. Set them for the build and
the test.

- `DRIVER`: driver under test, `rtl8xxxu` (default) or `rtl8192cu`
- `ARCH`: VM architecture, `arm64`, `amd64` or `ppc64`. The default is
  the architecture of the host. `local.conf` may also set it.
- `COMMIT`: driver commit, passed to `./build-driver.sh` as an argument
- `CHANNEL`: channel of the AP, 11 by default. Use a channel that other
  networks nearby do not use. `local.conf` may also set it.

Boot a single VM with the console on the terminal:

    ROLE=client ./run-vm.sh

`ROLE` is `ap` (default), `client` or `sniffer`. Press Ctrl-A X to quit.
