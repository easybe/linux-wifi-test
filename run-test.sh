#!/bin/sh
# Starts the AP VM, joins its AP with a client and runs iperf3 in both
# directions. The results are in out/iperf3-*.txt. The station statistics
# of the AP during the transfers are in out/rate-*.txt, those of a client
# VM in out/rate-client-*.txt. They include the signal and the TX power.
#
# CLIENT selects the client:
#
# - mac (default), the Mac's wifi interface WIFI_IF
# - vm, a client VM, see run-vm.sh
#
# DUT selects the role of the driver under test, ap (default) or client.
# DUT=client needs CLIENT=vm, see run-vm.sh.
#
# With SNIFFER=1, a sniffer VM captures the frames of the test to
# out/sniffer/capture.pcap. The signal of the AP and the client at the
# sniffer is in out/signal-*.txt, see sniff-signal.sh.

set -eu

cd "$(dirname "$0")"

CLIENT=${CLIENT:-mac}
DUT=${DUT:-ap}
SNIFFER=${SNIFFER:-0}
WIFI_IF=${WIFI_IF:-en0}
SSID=rtl8xxxu-test
SERVER=192.168.50.1
DURATION=${DURATION:-30}

case $CLIENT in
mac)
    sent="Mac to VM"
    received="VM to Mac"
    ;;
vm)
    sent="Client to AP"
    received="AP to client"
    ;;
*)
    echo "Unknown client $CLIENT. Use mac or vm." >&2
    exit 1
    ;;
esac

if [ "$DUT" = client ] && [ "$CLIENT" != vm ]; then
    echo "DUT=client needs CLIENT=vm." >&2
    exit 1
fi

# Sends text to the console of a VM.
console_send() {
    python3 -c 'import socket, sys
s = socket.socket(socket.AF_UNIX)
s.connect(sys.argv[1])
s.sendall(sys.stdin.buffer.read())' "out/$1/console.sock"
}

# Runs /stop in each VM, so the drivers can reset the adapters, and waits
# up to 10 s for QEMU to exit. Then kills QEMU if it still runs.
stop_vms() {
    for role in client sniffer ap; do
        if [ -f "out/$role/qemu.pid" ]; then
            echo /stop | console_send "$role" 2>/dev/null || true
        fi
    done
    for role in client sniffer ap; do
        pidfile=out/$role/qemu.pid
        [ -f "$pidfile" ] || continue
        pid=$(cat "$pidfile")
        i=0
        while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 10 ]; do
            i=$((i + 1))
            sleep 1
        done
        kill "$pid" 2>/dev/null || true
        rm -f "$pidfile"
    done
}

trap stop_vms EXIT
trap 'exit 1' INT TERM

# Starts the VM of a role and waits until its init is done.
start_vm() {
    echo "Starting $1 VM"
    ROLE=$1 ./run-vm.sh --background
    log=out/$1/console.log
    i=0
    until grep -q "WIFITEST READY" "$log" 2>/dev/null; do
        if grep -q "WIFITEST FAILED" "$log" 2>/dev/null; then
            grep "WIFITEST FAILED" "$log"
            exit 1
        fi
        i=$((i + 1))
        # The emulated ppc64 VM needs much longer to boot than the arm64 VM.
        if [ "$i" -gt 300 ]; then
            echo "$1 VM not ready after 300 s. See $log."
            exit 1
        fi
        sleep 1
    done
    echo "$1 VM ready"
}

# Runs a shell command on the console of the client VM and prints its
# output. The markers are built from a variable, so the echoed command
# line does not match them.
seq=0
client_run() {
    seq=$((seq + 1))
    log=out/client/console.log
    printf 'm=WIFITEST; echo "$m BEGIN %s"; %s; echo "$m END %s"\n' \
        "$seq" "$*" "$seq" | console_send client
    i=0
    until tr -d '\r' < "$log" | grep -qx "WIFITEST END $seq"; do
        i=$((i + 1))
        if [ "$i" -gt $((DURATION + 60)) ]; then
            echo "No result from the client VM. See $log."
            exit 1
        fi
        sleep 1
    done
    tr -d '\r' < "$log" \
        | sed -n "/^WIFITEST BEGIN $seq\$/,/^WIFITEST END $seq\$/p" \
        | sed '1d;$d'
}

# The sniffer starts before the client, so the capture includes the join.
start_vm ap
if [ "$SNIFFER" = 1 ]; then
    start_vm sniffer
fi

case $CLIENT in
mac)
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
    ;;
vm)
    start_vm client
    ;;
esac

# Runs iperf3 and then prints the station statistics of the AP during the
# transfer. The results go to out/iperf3-NAME.txt and out/rate-NAME.txt.
run_iperf3() {
    name=$1
    shift
    start=$(wc -l < out/ap/stations.log)
    if [ "$CLIENT" = vm ]; then
        client_start=$(wc -l < out/client/stations.log)
    fi
    start_time=$(date +%s)
    case $CLIENT in
    mac)
        iperf3 -c "$SERVER" -t "$DURATION" "$@" | tee "out/iperf3-$name.txt"
        ;;
    vm)
        # client_run counts its calls, so it must not run in a subshell.
        client_run iperf3 -c "$SERVER" -t "$DURATION" "$@" \
            > "out/iperf3-$name.txt"
        cat "out/iperf3-$name.txt"
        ;;
    esac
    end_time=$(date +%s)
    echo "Station statistics of the AP:"
    ./monitor-rate.sh --since "$start" | tee "out/rate-$name.txt"
    if [ "$CLIENT" = vm ]; then
        echo "Station statistics of the client:"
        ROLE=client ./monitor-rate.sh --since "$client_start" \
            | tee "out/rate-client-$name.txt"
    fi
    if [ "$SNIFFER" = 1 ]; then
        echo "Signal at the sniffer:"
        ./sniff-signal.sh --between "$start_time" "$end_time" $names \
            | tee "out/signal-$name.txt"
    fi
}

# Prints the MAC address of wlan0 that init printed on the console of a VM.
vm_mac() {
    tr -d '\r' < "out/$1/console.log" | awk '$1 == "addr" { print $2; exit }'
}

# Names the AP and the client in the output of sniff-signal.sh.
names="ap=$(vm_mac ap)"
case $CLIENT in
mac)
    names="$names mac=$(ifconfig "$WIFI_IF" | awk '$1 == "ether" { print $2 }')"
    ;;
vm)
    names="$names client=$(vm_mac client)"
    ;;
esac

echo "iperf3 $sent"
run_iperf3 upload
echo "iperf3 $received"
run_iperf3 download -R

echo
echo "Summary:"
printf '%s: ' "$sent"
grep receiver out/iperf3-upload.txt
printf '%s: ' "$received"
grep receiver out/iperf3-download.txt
