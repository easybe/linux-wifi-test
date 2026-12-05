"""AP mode tests of the driver under test.

The driver under test runs the AP VM. The client VM uses the driver of
the peer.
"""

import re

import pytest
from conftest import CLIENT, check_adapter, check_signal, check_throughput

pytestmark = pytest.mark.parametrize("testbed", ["ap"], indirect=True)


def test_adapter(testbed):
    """Print the adapter of the driver under test."""
    check_adapter(testbed)


@pytest.mark.parametrize("name", ["upload", "download"])
def test_throughput(transfers, name):
    """Transfer data with iperf3 in one direction."""
    check_throughput(transfers[name])


@pytest.mark.parametrize("name", ["upload", "download"])
def test_signal_is_never_zero(transfers, name):
    """Check the signal of the peer reported by the driver under test."""
    check_signal(transfers[name], "ap")


def test_channel_13(testbed):
    """Run the AP on channel 13 and join it.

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
