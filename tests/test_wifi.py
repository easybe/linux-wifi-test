"""Throughput and station statistics of the driver under test.

The test bed in conftest.py runs iperf3 once in each direction. These
tests check the results.
"""

import re

import pytest
from conftest import CLIENT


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
    samples = [s for s in transfers[name].samples(role)
               if s.signal is not None]
    assert samples, f"no station statistics from the {role} VM"
    zero = [f"{s.time} {s.station}" for s in samples if s.signal == 0]
    assert not zero, (f"{len(zero)} of {len(samples)} samples report 0 dBm: "
                      f"{', '.join(zero)}")


@pytest.mark.parametrize("testbed", ["ap"], indirect=True)
def test_ap_channel_13(testbed):
    """Run the AP of the driver under test on channel 13 and join it.

    Channel 13 is allowed in the country of the AP, but not in the world
    regulatory domain.
    """
    default = testbed.run_check(
        "ap", "cat /tmp/hostapd.conf.default").replace("\r", "")
    hostapd = re.sub(r"^channel=\d+$", "channel=13", default,
                     flags=re.MULTILINE)
    testbed.configure(hostapd, channel=13)
    info = testbed.run_check("ap", "iw dev wlan0 info")
    assert "channel 13 (2472 MHz)" in info, info
    testbed.run_check("ap", f"ping -c 5 -i 0.2 {CLIENT}")
