#!/bin/sh
# Prints the signal of the frames in the sniffer's capture, one line per
# transmitter and second, and a total per transmitter at the end. The
# signal is the power the sniffer received, as reported in the radiotap
# header for antenna 0. ath9k_htc sometimes reports a positive combined
# signal for A-MPDU subframes, so the combined value is not used. The
# average is taken over the dBm values.
#
# The transmitter is the TA of control frames and the SA of management
# frames and of data frames to the AP. For data frames from the AP, it is
# the BSSID. The SA of such a frame differs when the AP relays a broadcast
# from a client. tcpdump prints the DA first for these frames. ACKs and CTS
# frames have no transmitter address and are left out. Times are in UTC,
# like in the station statistics.
#
# --between limits the output to frames between two Unix times. Each
# NAME=MAC argument names a transmitter and limits the output to the named
# transmitters:
#
#     sniff-signal.sh [--between START END] [NAME=MAC ...]

set -eu

cd "$(dirname "$0")"

CAPTURE=${CAPTURE:-out/sniffer/capture.pcap}

start=0
end=0
if [ "${1:-}" = --between ]; then
    start=$2
    end=$3
    shift 3
fi

tcpdump -r "$CAPTURE" -nn -e -tt 2>/dev/null | awk -v start="$start" \
    -v end="$end" -v names="$*" '
    BEGIN {
        n = split(names, list, " ")
        for (i = 1; i <= n; i++) {
            split(list[i], kv, "=")
            name[tolower(kv[2])] = kv[1]
        }
        printf "%-8s  %-17s  %-7s  %6s  %8s  %8s  %8s\n", "time",
            "transmitter", "name", "frames", "avg", "min", "max"
    }
    function report(t, key, label) {
        printf "%-8s  %-17s  %-7s  %6d  %4.0f dBm  %4d dBm  %4d dBm\n", t,
            key, label, cnt[key], sum[key] / cnt[key], lo[key], hi[key]
    }
    function flush(   key) {
        for (key in cnt) {
            report(clock, key, (key in name) ? name[key] : "-")
            delete cnt[key]
            delete sum[key]
        }
    }
    {
        t = int($1)
        if (start && t < start || end && t > end)
            next
        sig = ""
        ta = ""
        bssid = ""
        from_ap = 0
        for (i = 2; i <= NF; i++) {
            if ($i ~ /^-?[0-9]+dBm$/ && $(i + 1) == "signal" &&
                $(i + 2) == "antenna")
                sig = $i + 0
            else if ($i ~ /^DA:/ && bssid == "")
                from_ap = 1
            else if ($i ~ /^BSSID:/)
                bssid = substr($i, 7)
            else if (ta == "" && $i ~ /^(TA|SA):/)
                ta = substr($i, 4)
        }
        if (from_ap && bssid != "")
            ta = bssid
        if (sig == "" || ta == "")
            next
        if (n && !(ta in name))
            next
        if (t != sec) {
            flush()
            sec = t
            s = t % 86400
            clock = sprintf("%02d:%02d:%02d", s / 3600, s % 3600 / 60, s % 60)
        }
        cnt[ta]++
        sum[ta] += sig
        if (cnt[ta] == 1 || sig < lo[ta])
            lo[ta] = sig
        if (cnt[ta] == 1 || sig > hi[ta])
            hi[ta] = sig
        tcnt[ta]++
        tsum[ta] += sig
        if (tcnt[ta] == 1 || sig < tlo[ta])
            tlo[ta] = sig
        if (tcnt[ta] == 1 || sig > thi[ta])
            thi[ta] = sig
    }
    END {
        flush()
        for (key in tcnt) {
            cnt[key] = tcnt[key]
            sum[key] = tsum[key]
            lo[key] = tlo[key]
            hi[key] = thi[key]
            report("total", key, (key in name) ? name[key] : "-")
        }
    }
'
