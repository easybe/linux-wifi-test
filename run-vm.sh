#!/bin/sh
# Boots out/Image in QEMU and passes the wifi adapter through to the VM.
# The initrd is out/initramfs.cpio.gz with the driver archive appended.
# The kernel unpacks both archives. The driver archive is
# out/rtl8xxxu.cpio.gz, or the one given with DRIVER.
#
# With HT=0, the AP runs without 802.11n, so clients connect as 802.11g
# stations.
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

# Set USB_VENDOR and USB_PRODUCT to skip the detection.
if [ -z "${USB_VENDOR:-}" ] || [ -z "${USB_PRODUCT:-}" ]; then
    ids=$(./detect-adapter.py \
        "$LINUX_SRC/drivers/net/wireless/realtek/rtl8xxxu/core.c")
    USB_VENDOR=${ids% *}
    USB_PRODUCT=${ids#* }
fi

DRIVER=${DRIVER:-out/rtl8xxxu.cpio.gz}
HT=${HT:-1}

rm -f out/console.log out/qemu.log out/qemu.pid out/stations.log
cat out/initramfs.cpio.gz "$DRIVER" > out/initrd.cpio.gz

qemu() {
    qemu-system-aarch64 \
        -M virt -accel hvf -cpu host -smp 2 -m 1G \
        -kernel out/Image \
        -initrd out/initrd.cpio.gz \
        -append "console=ttyAMA0 rdinit=/init wifitest.ht=$HT" \
        -nic none \
        -device qemu-xhci,id=xhci \
        -device usb-host,bus=xhci.0,vendorid="$USB_VENDOR",productid="$USB_PRODUCT" \
        -device virtio-serial-device \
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
