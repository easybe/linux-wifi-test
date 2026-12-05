"""Throughput and station statistics of the driver under test.

The test bed in conftest.py runs iperf3 once in each direction. These
tests check the results.
"""

import re

import pytest
from conftest import OUT


def station_signals(lines):
    """Return (time, station, signal) for each sample in stations.log lines."""
    samples = []
    time = station = None
    for line in lines:
        if line.startswith("time:"):
            time = line.split()[1]
        elif line.startswith("Station "):
            station = line.split()[1]
        elif m := re.match(r"\tsignal:\s+(-?\d+)", line):
            samples.append((time, station, int(m.group(1))))
    return samples


@pytest.mark.parametrize("name", ["upload", "download"])
def test_throughput(transfers, name):
    mbits = transfers[name].receiver_mbits()
    assert mbits is not None, f"no iperf3 result, see out/iperf3-{name}.txt"
    assert mbits > 0


@pytest.mark.parametrize("name", ["upload", "download"])
def test_signal_is_never_zero(testbed, transfers, name):
    """The driver under test reports a signal for each station.

    rtl8xxxu can report a signal of 0 dBm for received frames. mac80211
    keeps the signal of the last frame of a station, so iw then shows
    0 dBm in the station statistics.
    """
    role = testbed.dut
    start, end = transfers[name].stations[role]
    lines = (OUT / role / "stations.log").read_text().splitlines()[start:end]
    samples = station_signals(lines)
    assert samples, f"no station statistics from the {role} VM"
    zero = [f"{t} {sta}" for t, sta, sig in samples if sig == 0]
    assert not zero, (f"{len(zero)} of {len(samples)} samples report 0 dBm: "
                      f"{', '.join(zero)}")
