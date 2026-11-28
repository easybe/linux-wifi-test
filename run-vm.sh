#!/bin/sh
# Boots out/Image in QEMU and passes the wifi adapter through to the VM.
# The initrd is out/initramfs.cpio.gz with out/rtl8xxxu.cpio.gz appended.
# The kernel unpacks both archives.
#
# Without options, the console is on the terminal and also logged to
# out/console.log. Press Ctrl-A X to quit.
#
# With --background, QEMU runs in the background and writes the console
# only to out/console.log. Its PID is in out/qemu.pid.

set -eu

cd "$(dirname "$0")"

USB_VENDOR=${USB_VENDOR:-0x7392}
USB_PRODUCT=${USB_PRODUCT:-0x7822}

rm -f out/console.log out/qemu.log out/qemu.pid
cat out/initramfs.cpio.gz out/rtl8xxxu.cpio.gz > out/initrd.cpio.gz

qemu() {
    qemu-system-aarch64 \
        -M virt -accel hvf -cpu host -smp 2 -m 1G \
        -kernel out/Image \
        -initrd out/initrd.cpio.gz \
        -append "console=ttyAMA0 rdinit=/init" \
        -nic none \
        -device qemu-xhci,id=xhci \
        -device usb-host,bus=xhci.0,vendorid="$USB_VENDOR",productid="$USB_PRODUCT" \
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
