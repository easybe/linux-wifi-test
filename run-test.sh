#!/bin/sh
# Starts the test VM, joins its AP with the Mac's wifi interface and runs
# iperf3 in both directions. The results are in out/iperf3-*.txt. The
# station statistics of the transfers are in out/rate-*.txt.

set -eu

cd "$(dirname "$0")"

WIFI_IF=${WIFI_IF:-en0}
SSID=rtl8xxxu-test
SERVER=192.168.50.1
DURATION=${DURATION:-30}

stop_vm() {
    if [ -f out/qemu.pid ]; then
        kill "$(cat out/qemu.pid)" 2>/dev/null || true
        rm -f out/qemu.pid
    fi
}

trap stop_vm EXIT
trap 'exit 1' INT TERM

echo "Starting VM"
./run-vm.sh --background

i=0
until grep -q "WIFITEST READY" out/console.log 2>/dev/null; do
    if grep -q "WIFITEST FAILED" out/console.log 2>/dev/null; then
        grep "WIFITEST FAILED" out/console.log
        exit 1
    fi
    i=$((i + 1))
    # The emulated ppc64 VM needs much longer to boot than the arm64 VM.
    if [ "$i" -gt 300 ]; then
        echo "VM not ready after 300 s. See out/console.log."
        exit 1
    fi
    sleep 1
done
echo "VM ready"

# The join fails while the Mac has not yet seen the AP in a scan.
# networksetup exits with 0 even then, so the loop checks the address.
echo "Joining $SSID"
i=0
until ipconfig getifaddr "$WIFI_IF" | grep -q '^192\.168\.50\.'; do
    i=$((i + 1))
    if [ "$i" -gt 20 ]; then
        echo "No address from $SSID on $WIFI_IF"
        exit 1
    fi
    networksetup -setairportnetwork "$WIFI_IF" "$SSID" || true
    sleep 3
done
echo "$WIFI_IF address: $(ipconfig getifaddr "$WIFI_IF")"

# Runs iperf3 and then prints the station statistics of the transfer.
# The results go to out/iperf3-NAME.txt and out/rate-NAME.txt.
run_iperf3() {
    name=$1
    shift
    start=$(wc -l < out/stations.log)
    iperf3 -c "$SERVER" -t "$DURATION" "$@" | tee "out/iperf3-$name.txt"
    echo "Station statistics:"
    ./monitor-rate.sh --since "$start" | tee "out/rate-$name.txt"
}

echo "iperf3 Mac to VM"
run_iperf3 upload
echo "iperf3 VM to Mac"
run_iperf3 download -R

echo
echo "Summary:"
printf 'Mac to VM: '
grep receiver out/iperf3-upload.txt
printf 'VM to Mac: '
grep receiver out/iperf3-download.txt
