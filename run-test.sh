#!/bin/sh
# Starts the test VM, joins its AP with the Mac's wifi interface and runs
# iperf3 in both directions. The results are in out/iperf3-*.txt.
#
# The Mac has no normal wifi connection during the test. At the end, the
# script removes the test network and turns wifi off and on again, so the
# Mac rejoins its usual network.

set -eu

cd "$(dirname "$0")"

WIFI_IF=${WIFI_IF:-en0}
SSID=rtl8xxxu-test
PASSPHRASE=rtl8xxxu-test
SERVER=192.168.50.1
DURATION=${DURATION:-30}

stop_vm() {
    if [ -f out/qemu.pid ]; then
        $SUDO kill "$(cat out/qemu.pid)" 2>/dev/null || true
        rm -f out/qemu.pid
    fi
}

restore_wifi() {
    echo "Restoring wifi"
    $SUDO networksetup -removepreferredwirelessnetwork "$WIFI_IF" "$SSID" \
        >/dev/null 2>&1 || true
    networksetup -setairportpower "$WIFI_IF" off
    networksetup -setairportpower "$WIFI_IF" on
}

cleanup() {
    stop_vm
    [ -n "${joined:-}" ] && restore_wifi
    return 0
}

# QEMU needs root on macOS to claim the USB device.
SUDO=${SUDO-sudo}
[ -n "$SUDO" ] && $SUDO -v

trap cleanup EXIT
trap 'exit 1' INT TERM

echo "Starting VM"
$SUDO ./run-vm.sh --background

i=0
until grep -q "WIFITEST READY" out/console.log 2>/dev/null; do
    if grep -q "WIFITEST FAILED" out/console.log 2>/dev/null; then
        grep "WIFITEST FAILED" out/console.log
        exit 1
    fi
    i=$((i + 1))
    if [ "$i" -gt 120 ]; then
        echo "VM not ready after 120 s. See out/console.log."
        exit 1
    fi
    sleep 1
done
echo "VM ready"

# The join fails while the Mac has not yet seen the AP in a scan.
# networksetup exits with 0 even then, so the loop checks the address.
echo "Joining $SSID"
joined=1
i=0
until ipconfig getifaddr "$WIFI_IF" | grep -q '^192\.168\.50\.'; do
    i=$((i + 1))
    if [ "$i" -gt 20 ]; then
        echo "No address from $SSID on $WIFI_IF"
        exit 1
    fi
    networksetup -setairportnetwork "$WIFI_IF" "$SSID" "$PASSPHRASE" || true
    sleep 3
done
echo "$WIFI_IF address: $(ipconfig getifaddr "$WIFI_IF")"

echo "iperf3 Mac to VM"
iperf3 -c "$SERVER" -t "$DURATION" | tee out/iperf3-upload.txt
echo "iperf3 VM to Mac"
iperf3 -c "$SERVER" -t "$DURATION" -R | tee out/iperf3-download.txt

echo
echo "Summary:"
printf 'Mac to VM: '
grep receiver out/iperf3-upload.txt
printf 'VM to Mac: '
grep receiver out/iperf3-download.txt
