#!/bin/sh
# Boots the kernel in QEMU and passes the wifi adapter through to the VM.
# ARCH selects the architecture, see arch.sh. The kernel and the initramfs
# are in out/ARCH/. The initrd is the initramfs with the driver archive
# appended. The kernel unpacks both archives. DRIVER and COMMIT select the
# driver archive, see driver.sh.
#
# With HT=0, the AP runs without 802.11n, so clients connect as 802.11g
# stations. TXOP sets the TXOP limit of the AP's best effort queue in
# milliseconds, e.g. TXOP=3.0.
#
# Without options, the console is on the terminal and also logged to
# out/console.log. Press Ctrl-A X to quit.
#
# With --background, QEMU runs in the background and writes the console
# only to out/console.log. Its PID is in out/qemu.pid.
#
# The VM writes the station statistics to out/stations.log. Use
# monitor-rate.sh to follow them.

set -eu

cd "$(dirname "$0")"

LINUX_SRC=${LINUX_SRC:-/Volumes/src/linux}
. ./driver.sh

# Set USB_VENDOR and USB_PRODUCT to skip the detection.
if [ -z "${USB_VENDOR:-}" ] || [ -z "${USB_PRODUCT:-}" ]; then
    ids=$(./detect-adapter.py "$LINUX_SRC/$DRIVER_IDS")
    USB_VENDOR=${ids% *}
    USB_PRODUCT=${ids#* }
fi

HT=${HT:-1}
TXOP=${TXOP:-}

rm -f out/console.log out/qemu.log out/qemu.pid out/stations.log
cat "$OUT/initramfs.cpio.gz" "$DRIVER_ARCHIVE" > "$OUT/initrd.cpio.gz"

qemu() {
    "$QEMU_SYSTEM" \
        $QEMU_MACHINE -smp 2 -m 1G \
        -kernel "$KERNEL_IMAGE" \
        -initrd "$OUT/initrd.cpio.gz" \
        -append "console=$CONSOLE rdinit=/init wifitest.stations=$STATIONS_CONSOLE wifitest.ht=$HT${TXOP:+ wifitest.txop=$TXOP}" \
        -nic none \
        -device qemu-xhci,id=xhci \
        -device usb-host,bus=xhci.0,vendorid="$USB_VENDOR",productid="$USB_PRODUCT" \
        -device "$VIRTIO_SERIAL" \
        -chardev file,id=stations,path=out/stations.log \
        -device virtconsole,chardev=stations \
        -display none "$@"
}

# QEMU's -daemonize crashes on macOS, so the script puts QEMU in the
# background itself. QEMU messages go to out/qemu.log.
if [ "${1:-}" = --background ]; then
    qemu -chardev file,id=con,path=out/console.log -serial chardev:con \
        -monitor none -pidfile out/qemu.pid \
        </dev/null >out/qemu.log 2>&1 &
else
    qemu -chardev stdio,id=con,mux=on,signal=off,logfile=out/console.log \
        -serial chardev:con -mon chardev=con
fi
