#!/bin/sh
# Boots the kernel in QEMU and passes a wifi adapter through to the VM.
# ARCH selects the architecture, see arch.sh. The kernel and the initramfs
# are in out/ARCH/. The initrd is the initramfs with the driver archive
# appended. The kernel unpacks both archives.
#
# ROLE selects what the VM does:
#
# - ap (default), runs the AP with the address 192.168.50.1 and an iperf3
#   server
# - client, has the address 192.168.50.2. To join the AP, run /sta-join on
#   its console.
# - sniffer, captures the frames on the AP's channel
#
# All roles use the same kernel and initramfs. DUT selects the role of the
# driver under test, ap (default) or client. That VM uses DRIVER and
# COMMIT, see driver.sh. Its peer, the other one of AP and client, uses
# PEER_DRIVER. The sniffer uses SNIFFER_DRIVER. Both are ath9k_htc by
# default.
#
# local.conf names the USB adapter of each VM, see local.conf.example.
# For a VM without an entry, the adapter is detected. The adapters named
# for the other VMs are left to them. If the peer and the sniffer use the
# same driver, the peer takes the first matching adapter and the sniffer
# the last one.
#
# With HT=0, the AP runs without 802.11n, so clients connect as 802.11g
# stations. TXOP sets the TXOP limit of the AP's best effort queue in
# milliseconds, e.g. TXOP=3.0. CHANNEL sets the channel of the AP and the
# sniffer. The default is the channel in rootfs/hostapd.conf. local.conf
# may set it, see local.conf.example.
#
# The logs of each VM are in out/ROLE/. Without options, the console is on
# the terminal and also logged to console.log. Press Ctrl-A X to quit.
#
# With --background, QEMU runs in the background and writes the console
# only to console.log. The console is also on the socket console.sock,
# and QEMU's PID is in qemu.pid. To use the console, run:
#
#     nc -U out/ROLE/console.sock
#
# The AP and the client write their station statistics to stations.log.
# Use monitor-rate.sh to follow them. The sniffer writes the frames to
# capture.pcap. SNAPLEN sets the bytes captured per frame, 256 by default.

set -eu

cd "$(dirname "$0")"

# local.conf holds settings of this machine. It is a shell fragment and
# not tracked by git. Settings in the form VAR=${VAR:-value} can still be
# overridden from the environment.
if [ -f local.conf ]; then
    . ./local.conf
fi

LINUX_SRC=${LINUX_SRC:-$HOME/src/linux}
ROLE=${ROLE:-ap}
DUT=${DUT:-ap}

case $DUT in
ap|client)
    ;;
*)
    echo "Unknown DUT role $DUT. Use ap or client." >&2
    exit 1
    ;;
esac

# The peer and the sniffer always use the driver of the working tree.
pick=
use="driver under test"
adapter=${DUT_ADAPTER:-}
case $ROLE in
ap|client)
    if [ "$ROLE" != "$DUT" ]; then
        DRIVER=${PEER_DRIVER:-ath9k_htc}
        COMMIT=
        pick=--first
        use=peer
        adapter=${PEER_ADAPTER:-}
    fi
    ;;
sniffer)
    DRIVER=${SNIFFER_DRIVER:-ath9k_htc}
    COMMIT=
    use=
    pick=--last
    adapter=${SNIFFER_ADAPTER:-}
    ;;
*)
    echo "Unknown role $ROLE. Use ap, client or sniffer." >&2
    exit 1
    ;;
esac
. ./driver.sh

if [ -n "$adapter" ]; then
    pick="--device $adapter"
else
    for other in "${DUT_ADAPTER:-}" "${PEER_ADAPTER:-}" \
        "${SNIFFER_ADAPTER:-}"; do
        if [ -n "$other" ]; then
            pick="$pick --exclude $other"
        fi
    done
fi

# Set USB_VENDOR and USB_PRODUCT to skip the detection. USB_PORT is
# optional then.
if [ -z "${USB_VENDOR:-}" ] || [ -z "${USB_PRODUCT:-}" ]; then
    case $ROLE in
    ap) vm=AP ;;
    *) vm=$ROLE ;;
    esac
    ids=$(./detect-adapter.py $pick \
        --purpose "the $vm VM ($DRIVER${use:+, $use})" "$LINUX_SRC/$DRIVER_IDS")
    read -r USB_VENDOR USB_PRODUCT USB_BUS USB_PORT <<EOF
$ids
EOF
fi
MACOS=
[ "$(uname -s)" = Darwin ] && MACOS=1
# See configure-adapter.py.
if [ -n "$MACOS" ]; then
    ./configure-adapter.py "$USB_VENDOR" "$USB_PRODUCT" ${USB_PORT:+"$USB_PORT"}
fi
usb=vendorid=$USB_VENDOR,productid=$USB_PRODUCT
# libusb numbers the first bus 0 on macOS. QEMU takes 0 as any bus.
if [ "${USB_BUS:-0}" != 0 ]; then
    usb=$usb,hostbus=$USB_BUS
fi
if [ -n "${USB_PORT:-}" ]; then
    usb=$usb,hostport=$USB_PORT
fi

# Two VMs cannot share an adapter. This happens when one of two identical
# adapters is missing, e.g. after it dropped off the bus.
for other in ap client sniffer; do
    [ "$other" != "$ROLE" ] || continue
    [ -f "out/$other/qemu.pid" ] || continue
    kill -0 "$(cat "out/$other/qemu.pid")" 2>/dev/null || continue
    if [ "$(cat "out/$other/usb" 2>/dev/null)" = "$usb" ]; then
        echo "The $other VM already uses the adapter $usb." >&2
        exit 1
    fi
done

# On macOS, the tests reboot the firmware of an AR9271 when they stop its
# VM. After an interrupted run, the firmware still runs. Reboot it if the
# last VM with this adapter loaded it and the file rebooted is missing.
# See configure-adapter.py and stop_vms() in tests/conftest.py.
if [ -n "$MACOS" ] && [ "$DRIVER" = ath9k_htc ]; then
    for log in $(ls -t out/*/console.log 2>/dev/null); do
        dir=${log%/console.log}
        [ "$(cat "$dir/usb" 2>/dev/null)" = "$usb" ] || continue
        if [ ! -e "$dir/rebooted" ] &&
            grep -q "ath9k_htc: Transferred FW" "$log"; then
            ./configure-adapter.py --reboot "$USB_VENDOR" "$USB_PRODUCT" \
                ${USB_PORT:+"$USB_PORT"}
            touch "$dir/rebooted"
        fi
        break
    done
fi

HT=${HT:-1}
TXOP=${TXOP:-}
CHANNEL=${CHANNEL:-}
SNAPLEN=${SNAPLEN:-}

LOG=out/$ROLE
mkdir -p "$LOG"
rm -f "$LOG"/console.log "$LOG"/qemu.log "$LOG"/qemu.pid \
    "$LOG"/stations.log "$LOG"/capture.pcap "$LOG"/rebooted
echo "$usb" > "$LOG/usb"
echo "$DRIVER" > "$LOG/driver"
cat "$OUT/initramfs.cpio.gz" "$DRIVER_ARCHIVE" > "$LOG/initrd.cpio.gz"

cmdline="console=$CONSOLE rdinit=/init wifitest.role=$ROLE"
cmdline="$cmdline wifitest.stations=$STATIONS_CONSOLE wifitest.ht=$HT"
cmdline="$cmdline${TXOP:+ wifitest.txop=$TXOP}"
cmdline="$cmdline${CHANNEL:+ wifitest.channel=$CHANNEL}"
cmdline="$cmdline${SNAPLEN:+ wifitest.snaplen=$SNAPLEN}"

# The sniffer writes the capture to a raw virtio serial port. A console
# would change the bytes.
capture=
if [ "$ROLE" = sniffer ]; then
    capture="-chardev file,id=capture,path=$LOG/capture.pcap
        -device virtserialport,chardev=capture,name=wifitest.capture"
fi

qemu() {
    "$QEMU_SYSTEM" \
        $QEMU_MACHINE -smp 2 -m 1G \
        -kernel "$KERNEL_IMAGE" \
        -initrd "$LOG/initrd.cpio.gz" \
        -append "$cmdline" \
        -nic none \
        -device qemu-xhci,id=xhci \
        -device usb-host,bus=xhci.0,"$usb" \
        -device "$VIRTIO_SERIAL" \
        -chardev file,id=stations,path="$LOG/stations.log" \
        -device virtconsole,chardev=stations \
        $capture \
        -display none "$@"
}

# QEMU's -daemonize crashes on macOS, so the script puts QEMU in the
# background itself. QEMU messages go to qemu.log.
if [ "${1:-}" = --background ]; then
    qemu -chardev socket,id=con,path="$LOG/console.sock",server=on,wait=off,logfile="$LOG/console.log" \
        -serial chardev:con -monitor none -pidfile "$LOG/qemu.pid" \
        </dev/null >"$LOG/qemu.log" 2>&1 &
else
    qemu -chardev stdio,id=con,mux=on,signal=off,logfile="$LOG/console.log" \
        -serial chardev:con -mon chardev=con
fi
