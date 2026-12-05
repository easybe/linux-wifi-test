"""STA mode tests of the driver under test.

The driver under test runs the client VM, which joins the AP of the peer.
The STA tests join it in various configurations. They are the same as
the station tests of the smart-garden-gateway-public repository,
labgrid/tests/wifi/.
"""

import re
from dataclasses import dataclass

import pytest
from conftest import (
    CLIENT,
    SERVER,
    check_adapter,
    check_signal,
    check_throughput,
    receiver_mbits,
)

pytestmark = pytest.mark.parametrize("testbed", ["sta"], indirect=True)

PING_COUNT = 20
PING_INTERVAL = 0.2
# The share of lost pings that is still accepted, in percent.
MAX_PING_LOSS = 10
# The limits of the round-trip time, in milliseconds.
MAX_PING_AVG = 5.5
MAX_PING_MDEV = 7.0

# The throughput required in each direction, in Mbit/s.
MIN_THROUGHPUT = 4

# The SSID in rootfs/hostapd.conf.
SSID = "rtl8xxxu-test"
PASSPHRASE = "rtl8xxxu-test"
# The country in rootfs/hostapd.conf. It allows channels 12 and 13.
COUNTRY = "CH"
# The channels and 802.11 modes that the client joins.
CHANNELS = [1, 6, 11, 12, 13]
MODES = ["b", "g", "n"]
# The TX power that iw reports in STA mode. It is the limit of the
# country.
TX_POWER = 20.0

# 25 bytes in UTF-8. Escaped as in the output of iw, the SSID takes 55
# characters, more than the 32 bytes an SSID may have.
UNICODE_SSID = "éléphant français 🐘"

# The ciphers of the AP. "wpa-mixed" uses CCMP for unicast frames and TKIP
# for group frames, which the client only receives.
SECURITY = {
    "wpa2-ccmp": "wpa=2\nrsn_pairwise=CCMP\n",
    "wpa2-tkip": "wpa=2\nrsn_pairwise=TKIP\n",
    "wpa-tkip": "wpa=1\nwpa_pairwise=TKIP\n",
    "wpa-mixed": "wpa=3\nwpa_pairwise=TKIP\nrsn_pairwise=CCMP\n",
}

# The 802.11 modes of the AP.
MODE = {
    "b": "hw_mode=b\n",
    "g": "hw_mode=g\n",
    "n": "hw_mode=g\nieee80211n=1\n",
}


def iw_escaped(ssid):
    """Return the SSID as iw prints it, with non-printable bytes as \\xNN."""
    data = ssid.encode()
    chars = []
    for i, byte in enumerate(data):
        if 0x20 < byte < 0x7F and byte != ord("\\"):
            chars.append(chr(byte))
        elif byte == 0x20 and 0 < i < len(data) - 1:
            chars.append(" ")
        else:
            chars.append(f"\\x{byte:02x}")
    return "".join(chars)


def hostapd_config(ssid, security, channel, mode):
    """Return the configuration of hostapd.

    ssid2 takes the SSID in hex, so it may contain any character. With
    WMM, the client sends QoS frames, whose TID is part of the MIC.
    """
    return (
        "interface=wlan0\n"
        "driver=nl80211\n"
        "ctrl_interface=/run/hostapd\n"
        f"ssid2={ssid.encode().hex()}\n"
        "utf8_ssid=1\n"
        f"country_code={COUNTRY}\n"
        "ieee80211d=1\n"
        f"channel={channel}\n"
        "wmm_enabled=1\n"
        "auth_algs=1\n"
        "wpa_key_mgmt=WPA-PSK\n"
        f"wpa_passphrase={PASSPHRASE}\n"
        + MODE[mode]
        + SECURITY[security]
    )


def wpa_config(ssid):
    """Return the configuration of wpa_supplicant.

    The SSID is written in hex, so it may contain any character.
    """
    return (
        "ctrl_interface=/run/wpa_supplicant\n"
        "network={\n"
        f"    ssid={ssid.encode().hex()}\n"
        f'    psk="{PASSPHRASE}"\n'
        "}\n"
    )


@dataclass
class APConfig:
    testbed: object
    ssid: str
    security: str
    channel: int
    mode: str

    def mic_failures(self):
        """Return the lines in which hostapd reports Michael MIC failures."""
        _, output = self.testbed.run("ap", "cat /tmp/hostapd.log")
        return [line for line in output.splitlines()
                if "Michael MIC failure" in line]


@pytest.fixture
def ap_ssid():
    """Return the SSID of the AP. A test may parametrize it."""
    return SSID


@pytest.fixture
def ap_channel(testbed):
    """Return the channel of the AP. A test may parametrize it."""
    return testbed.channel


@pytest.fixture
def ap_mode():
    """Return the 802.11 mode of the AP, a key of MODE.

    A test may parametrize it.
    """
    return "g"


@pytest.fixture
def sta_ap(request, testbed, ap_ssid, ap_channel, ap_mode):
    """Restart the AP with a configuration and join it with the client.

    The parameter is a key of SECURITY.
    """
    security = request.param
    testbed.configure(
        hostapd_config(ap_ssid, security, ap_channel, ap_mode),
        wpa_config(ap_ssid), ap_channel)
    return APConfig(testbed, ap_ssid, security, ap_channel, ap_mode)


@dataclass
class PingStats:
    loss: float
    avg: float | None
    mdev: float | None


def ping(testbed):
    """Ping the client from the AP and return the statistics.

    The loss is in percent and the round-trip times are in milliseconds.
    Without any reply, there are no round-trip times.
    """
    _, output = testbed.run(
        "ap", f"ping -c {PING_COUNT} -i {PING_INTERVAL} {CLIENT}")
    loss = re.search(r"([\d.]+)% packet loss", output)
    rtt = re.search(
        r"rtt min/avg/max/mdev = [\d.]+/([\d.]+)/[\d.]+/([\d.]+) ms", output)
    return PingStats(
        loss=float(loss.group(1)) if loss else 100.0,
        avg=float(rtt.group(1)) if rtt else None,
        mdev=float(rtt.group(2)) if rtt else None,
    )


def check_ping(stats):
    """Check the packet loss and the round-trip time."""
    print(f"Ping: {stats.loss:g}% loss, average {stats.avg} ms, "
          f"standard deviation {stats.mdev} ms")
    assert stats.loss <= MAX_PING_LOSS
    assert stats.avg <= MAX_PING_AVG
    assert stats.mdev <= MAX_PING_MDEV


def iperf3_mbits(testbed, reverse):
    """Run iperf3 on the client and return the throughput in Mbit/s."""
    command = f"iperf3 -c {SERVER} -t {testbed.duration}"
    if reverse:
        command += " -R"
    _, output = testbed.run("client", command, testbed.duration + 60)
    mbits = receiver_mbits(output)
    assert mbits is not None, f"no iperf3 result:\n{output}"
    return mbits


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
    check_signal(transfers[name], "client")


@pytest.mark.parametrize("sta_ap", list(SECURITY), indirect=True)
def test_sta_security(testbed, sta_ap):
    """Join the AP with each cipher and send traffic both ways.

    With TKIP, hostapd reported Michael MIC failures in frames sent by
    rtl8xxxu. Two of them within 60 s make it lock the client out for 60 s.
    """
    stats = ping(testbed)
    assert not sta_ap.mic_failures(), "\n".join(sta_ap.mic_failures())
    check_ping(stats)

    from_client = iperf3_mbits(testbed, reverse=False)
    to_client = iperf3_mbits(testbed, reverse=True)
    print(f"Throughput with {sta_ap.security}: {from_client:.1f} Mbit/s "
          f"from the client, {to_client:.1f} Mbit/s to the client")
    assert not sta_ap.mic_failures(), "\n".join(sta_ap.mic_failures())
    assert from_client > MIN_THROUGHPUT
    assert to_client > MIN_THROUGHPUT


@pytest.mark.parametrize("sta_ap", ["wpa2-ccmp"], indirect=True)
@pytest.mark.parametrize("ap_ssid", [UNICODE_SSID], ids=["unicode"])
def test_sta_unicode_ssid(testbed, sta_ap):
    """Join an AP with a Unicode SSID."""
    output = testbed.run_check("client", "iw dev wlan0 link")
    ssids = [line.strip().removeprefix("SSID: ")
             for line in output.splitlines() if "SSID: " in line]
    assert ssids == [iw_escaped(UNICODE_SSID)]

    check_ping(ping(testbed))


@pytest.mark.parametrize("sta_ap", ["wpa2-ccmp"], indirect=True)
@pytest.mark.parametrize("ap_channel", CHANNELS, ids=lambda c: f"ch{c}")
@pytest.mark.parametrize("ap_mode", MODES, ids=lambda m: f"802.11{m}")
def test_sta_channel(testbed, sta_ap):
    """Join an AP on the given channel and in the given 802.11 mode.

    Checks the channel and the TX power that iw reports, and the
    round-trip time of pings from the AP.
    """
    info = testbed.run_check("client", "iw dev wlan0 info")
    print(info)
    channel = sta_ap.channel
    frequency = 2407 + 5 * channel
    assert f"channel {channel} ({frequency} MHz)" in info
    assert f"txpower {TX_POWER:.2f} dBm" in info

    check_ping(ping(testbed))
