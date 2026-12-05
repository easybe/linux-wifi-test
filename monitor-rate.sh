#!/bin/sh
# Follows the station statistics of the running VM and prints one line per
# station and second. The retries and failed counts are per second.
# ROLE selects the VM, ap (default) or client.
#
# With --since, it prints the samples after the given line of
# out/ROLE/stations.log and exits. It drops the last sample, which may be
# incomplete:
#
#     monitor-rate.sh --since LINE

set -eu

cd "$(dirname "$0")"

STATIONS=out/${ROLE:-ap}/stations.log

if [ "${1:-}" = --since ]; then
    tail -n +"$(($2 + 1))" "$STATIONS"
else
    tail -n +1 -F "$STATIONS" 2>/dev/null
fi | awk '
    BEGIN {
        printf "%-8s  %-17s  %8s  %-20s  %-26s  %7s  %6s\n", "time", "station",
            "signal", "tx bitrate", "rx bitrate", "retries", "failed"
        fflush()
    }
    function flush() {
        if (sta == "")
            return
        # The first sample of a station has no previous counts.
        if (sta in last_retries) {
            dr = retries - last_retries[sta]
            df = failed - last_failed[sta]
        } else {
            dr = df = "-"
        }
        printf "%-8s  %-17s  %8s  %-20s  %-26s  %7s  %6s\n",
            t, sta, signal, tx, rx, dr, df
        fflush()
        last_retries[sta] = retries
        last_failed[sta] = failed
        sta = ""
    }
    # Skips the lines before the first complete sample.
    !started && !/^time:/ { next }
    /^time:/ { flush(); t = $2; started = 1 }
    /^Station/ { flush(); sta = $2 }
    /^\tsignal:/ { signal = $2 " dBm" }
    /^\ttx bitrate:/ { sub(/^\ttx bitrate:[ \t]*/, ""); tx = $0 }
    /^\trx bitrate:/ { sub(/^\trx bitrate:[ \t]*/, ""); rx = $0 }
    /^\ttx retries:/ { retries = $3 }
    /^\ttx failed:/ { failed = $3 }
'
