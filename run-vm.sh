#!/bin/sh
# Boots out/Image with out/initramfs.cpio.gz in QEMU and passes the wifi
# adapter through to the VM.
#
# Without options, the console is on the terminal and also logged to
# out/console.log. Press Ctrl-A X to quit.
#
# With --background, QEMU runs as a daemon and writes the console only to
# out/console.log. Its PID is in out/qemu.pid.

set -eu

cd "$(dirname "$0")"

USB_VENDOR=${USB_VENDOR:-0x7392}
USB_PRODUCT=${USB_PRODUCT:-0x7822}

rm -f out/console.log out/qemu.pid

if [ "${1:-}" = --background ]; then
    console="-chardev file,id=con,path=out/console.log
             -serial chardev:con -monitor none -display none
             -daemonize -pidfile out/qemu.pid"
else
    console="-chardev stdio,id=con,mux=on,signal=off,logfile=out/console.log
             -serial chardev:con -mon chardev=con -display none"
fi

# shellcheck disable=SC2086
exec qemu-system-aarch64 \
    -M virt -accel hvf -cpu host -smp 2 -m 1G \
    -kernel out/Image \
    -initrd out/initramfs.cpio.gz \
    -append "console=ttyAMA0 rdinit=/init" \
    -nic none \
    -device qemu-xhci,id=xhci \
    -device usb-host,bus=xhci.0,vendorid="$USB_VENDOR",productid="$USB_PRODUCT" \
    $console
