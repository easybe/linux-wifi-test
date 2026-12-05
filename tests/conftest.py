"""Test bed for the wifi tests.

Starts the AP VM, joins its AP with a client and runs iperf3 in both
directions. The client is a client VM or the Mac's wifi interface. A
sniffer VM can capture the frames. The VMs are started with run-vm.sh,
which also reads its settings from the environment, e.g. DRIVER, COMMIT,
HT, TXOP and ARCH.

The tests run once for each mode of the driver under test. In AP mode, it
runs the AP. In STA mode, it runs the client VM, and the AP uses the
driver of the peer. Each mode starts its own AP and client VM. The
sniffer VM runs for both modes. The results of a mode are in
out/test-MODE/:

- iperf3-NAME.txt, the iperf3 output
- rate-ROLE-NAME.txt, the station statistics of the AP and the client
  VM, see monitor-rate.sh
- signal-NAME.txt, the signal at the sniffer, see sniff-signal.sh
- console-ROLE.log, the console log of the AP and the client VM

MODE is ap or sta. NAME is upload (client to AP) or download (AP to
client).
"""

import argparse
import base64
import datetime
import os
import re
import signal
import socket
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pytest
from report import Result, write_report

ROOT = Path(__file__).resolve().parent.parent
MACOS = sys.platform == "darwin"
OUT = ROOT / "out"
SSID = "rtl8xxxu-test"
SERVER = "192.168.50.1"
CLIENT = "192.168.50.2"
# The channel in rootfs/hostapd.conf.
CHANNEL = 6


def pytest_addoption(parser):
    group = parser.getgroup("wifi")
    group.addoption("--client", choices=["vm", "mac"], default="vm",
                    help="client, a VM (default) or the Mac's wifi interface")
    group.addoption("--sniffer", action=argparse.BooleanOptionalAction,
                    default=True,
                    help="start a sniffer VM, which writes "
                    "out/sniffer/capture.pcap, on by default")
    group.addoption("--duration", type=int, default=10,
                    help="seconds per iperf3 run, 10 by default")
    group.addoption("--wifi-if", default="en0",
                    help="wifi interface of the Mac, en0 by default")


def pytest_configure(config):
    if config.getoption("client") == "mac" and not MACOS:
        raise pytest.UsageError("--client=mac needs a Mac")


@dataclass
class Sample:
    """Statistics of one station in one second of stations.log."""

    time: str
    station: str
    txpower: str
    signal: int | None = None
    tx: str = ""
    rx: str = ""


def station_samples(lines):
    """Return the samples in stations.log lines."""
    samples = []
    t = txpower = None
    for line in lines:
        line = line.rstrip("\r")
        key, _, value = line.strip().partition(":")
        value = value.strip()
        if line.startswith("time:"):
            t = value
        elif line.startswith("txpower:"):
            txpower = value or "-"
        elif line.startswith("Station "):
            samples.append(Sample(t, line.split()[1], txpower))
        elif not samples:
            continue
        elif key == "signal":
            samples[-1].signal = int(value.split()[0])
        elif key == "tx bitrate":
            samples[-1].tx = value
        elif key == "rx bitrate":
            samples[-1].rx = value
    return samples


@dataclass
class Transfer:
    """Results of one iperf3 run."""

    name: str
    iperf3: str
    # Station samples of each VM role during the transfer. They are read
    # right after the transfer, because the VMs of the next mode overwrite
    # stations.log.
    stations: dict
    start: int
    end: int
    # Names of the MAC addresses, e.g. ap and client.
    names: dict
    # Output of sniff-signal.sh, empty without a sniffer.
    sniffed: str = ""

    def samples(self, role):
        """Return the station samples of a role during the transfer."""
        return self.stations[role]

    def receiver_mbits(self):
        return receiver_mbits(self.iperf3)


def receiver_mbits(output):
    """Return the throughput on the receiver side of iperf3 in Mbit/s."""
    m = re.search(r"([\d.]+) ([KMG]?)bits/sec\s+receiver", output)
    if not m:
        return None
    scale = {"K": 1e-3, "": 1e-6, "M": 1, "G": 1e3}[m.group(2)]
    return float(m.group(1)) * scale


def console_send(role, text):
    """Send text to the console of a VM."""
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(OUT / role / "console.sock"))
        s.sendall(text.encode())


def console_log(role):
    path = OUT / role / "console.log"
    if not path.exists():
        return ""
    return path.read_bytes().decode(errors="replace").replace("\r", "")


def launch_vm(role, env):
    """Start the VM of a role in the background."""
    subprocess.run([ROOT / "run-vm.sh", "--background"], cwd=ROOT,
                   env=dict(env, ROLE=role), check=True)


def wait_vm(role):
    """Wait until the init of the VM of a role is done."""
    # The emulated ppc64 VM needs much longer to boot than the arm64 VM.
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        log = console_log(role)
        if "WIFITEST READY" in log:
            return
        if m := re.search(r"WIFITEST FAILED.*", log):
            pytest.fail(f"{role} VM: {m.group(0)}")
        time.sleep(1)
    pytest.fail(f"{role} VM not ready after 300 s. See "
                f"out/{role}/console.log.")


def stop_vms(roles):
    """Stop the VMs.

    The VMs run /stop, which unloads the driver modules, so the drivers
    can reset the adapters. Then QEMU is stopped.

    macOS needs two workarounds. QEMU 10.2 on macOS often crashed when it
    exited, in libusb, called by the exit notifier of usb-host. The
    adapter then sometimes dropped off the bus until it was plugged in
    again. So QEMU is killed with SIGKILL, which skips the exit notifiers.
    Also, ath9k_htc VMs skip /stop. When ath9k_htc unloads, it reboots the
    firmware of the AR9271, which then enumerates again while QEMU still
    holds it. On macOS, this failed. The firmware is rebooted from the
    host instead, after QEMU is gone.
    """
    pids = {}
    for role in roles:
        pidfile = OUT / role / "qemu.pid"
        if pidfile.exists():
            pids[role] = int(pidfile.read_text())
    unloading = []
    for role in pids:
        if not MACOS or vm_driver(role) != "ath9k_htc":
            try:
                console_send(role, "/stop\n")
                unloading.append(role)
            except OSError:
                pass
    deadline = time.monotonic() + 10
    for role in unloading:
        while ("WIFITEST STOPPED" not in console_log(role)
               and time.monotonic() < deadline):
            time.sleep(0.2)
    for role, pid in pids.items():
        kill(pid, signal.SIGKILL if MACOS else signal.SIGTERM)
        while alive(pid):
            time.sleep(0.1)
        (OUT / role / "qemu.pid").unlink(missing_ok=True)
        if MACOS and vm_driver(role) == "ath9k_htc":
            reboot_adapter(role)


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def kill(pid, sig):
    try:
        os.kill(pid, sig)
    except ProcessLookupError:
        pass


def vm_driver(role):
    """Return the driver of the VM of a role, as written by run-vm.sh."""
    path = OUT / role / "driver"
    return path.read_text().strip() if path.exists() else None


def reboot_adapter(role):
    """Reboot the firmware of the AR9271 of a VM after QEMU has exited.

    The reboot runs only if ath9k_htc transferred the firmware. The file
    rebooted marks that it was done. Rebooting here, not when the next VM
    starts, keeps it safe to plug the adapter in again in between.
    run-vm.sh reboots the firmware only after an interrupted run.
    """
    marker = OUT / role / "rebooted"
    if (marker.exists()
            or "ath9k_htc: Transferred FW" not in console_log(role)):
        return
    usb = dict(item.split("=", 1)
               for item in (OUT / role / "usb").read_text().strip().split(","))
    result = subprocess.run(
        [ROOT / "configure-adapter.py", "--reboot", usb["vendorid"],
         usb["productid"], *filter(None, [usb.get("hostport")])],
        check=False)
    if result.returncode == 0:
        marker.touch()


class TestBed:
    """Starts and stops the VMs of a mode and runs commands on them."""

    def __init__(self, config, mode):
        self.mode = mode
        self.results = OUT / f"test-{mode}"
        self.client = config.getoption("client")
        # The role of the VM with the driver under test.
        self.dut = "ap" if mode == "ap" else "client"
        self.sniffer = config.getoption("sniffer")
        self.duration = config.getoption("duration")
        self.wifi_if = config.getoption("wifi_if")
        self.roles = []
        self.seq = 0
        # The active configuration, see configure().
        self.config = (None, None, CHANNEL)
        self.env = dict(os.environ, DUT=self.dut)

    def start_vms(self, sniffer):
        """Start the VMs of the mode and join the AP.

        The AP boots while the sniffer VM of the session boots. The
        sniffer is ready before the client joins, so the capture includes
        the join.
        """
        launch_vm("ap", self.env)
        self.roles.append("ap")
        if sniffer:
            wait_vm("sniffer")
        wait_vm("ap")
        if self.client == "mac":
            self.join_mac()
        else:
            launch_vm("client", self.env)
            self.roles.append("client")
            wait_vm("client")

    def stop_vms(self):
        """Stop the VMs of the mode and keep their console logs.

        The next mode starts the VMs again, which removes the logs in
        out/ROLE/.
        """
        stop_vms(self.roles)
        self.results.mkdir(parents=True, exist_ok=True)
        for role in self.roles:
            log = OUT / role / "console.log"
            if log.exists():
                (self.results / f"console-{role}.log").write_bytes(
                    log.read_bytes())

    def join_mac(self):
        """Join the AP with the Mac's wifi interface.

        The join fails while the Mac has not yet seen the AP in a scan.
        networksetup exits with 0 even then, so the loop checks the address.
        """
        for _ in range(20):
            addr = subprocess.run(["ipconfig", "getifaddr", self.wifi_if],
                                  capture_output=True, text=True,
                                  check=False).stdout.strip()
            if addr.startswith("192.168.50."):
                return
            subprocess.run(["networksetup", "-setairportnetwork",
                            self.wifi_if, SSID], check=False)
            time.sleep(3)
        pytest.fail(f"No address from {SSID} on {self.wifi_if}")

    def run(self, role, command, timeout=60):
        """Run a shell command on the console of a VM.

        Returns the exit status and the output. The console does not echo
        the command, see rootfs/init. The first echo ends the line of the
        prompt. The markers are built from a variable, so the command does
        not match them if it is echoed anyway. Kernel messages on the
        console may show up in the output.
        """
        self.seq += 1
        seq = self.seq
        console_send(role, f'm=WIFITEST; echo; echo "$m BEGIN {seq}"; '
                     f'{command}; echo "$m END {seq} $?"\n')
        deadline = time.monotonic() + timeout
        pattern = re.compile(rf"^WIFITEST BEGIN {seq}\n(.*?)"
                             rf"^WIFITEST END {seq} (\d+)$",
                             re.MULTILINE | re.DOTALL)
        while time.monotonic() < deadline:
            if m := pattern.search(console_log(role)):
                return int(m.group(2)), m.group(1)
            time.sleep(0.2)
        pytest.fail(f"No result from the {role} VM after {timeout} s. See "
                    f"out/{role}/console.log.")

    def run_check(self, role, command, timeout=60):
        """Run a shell command on a VM and fail if it fails."""
        status, output = self.run(role, command, timeout)
        if status != 0:
            pytest.fail(f"{command} on the {role} VM failed with exit "
                        f"status {status}:\n{output}")
        return output

    def write_file(self, role, path, text):
        """Write a file on a VM.

        The content is sent in base64, so it may contain any character.
        """
        data = base64.b64encode(text.encode()).decode()
        self.run_check(role, f"echo {data} | base64 -d > {path}")

    def configure(self, hostapd=None, wpa=None, channel=CHANNEL):
        """Restart the AP with a configuration and join it with the client.

        hostapd and wpa are the content of the configuration files of
        hostapd and wpa_supplicant. Without them, the configuration of init
        is restored. The sniffer follows the channel. Nothing is done if
        the configuration is already active.
        """
        config = (hostapd, wpa, channel)
        if config == self.config:
            return
        self.config = None
        if hostapd is None:
            self.run_check("ap", "cp /tmp/hostapd.conf.default /tmp/hostapd.conf")
        else:
            self.write_file("ap", "/tmp/hostapd.conf", hostapd)
        self.run_check("ap", "/hostapd-start")
        if self.sniffer:
            self.run_check("sniffer", f"iw dev wlan0 set channel {channel} HT20")
        if wpa is None:
            self.run_check("client", "cp /tmp/wpa.conf.default /tmp/wpa.conf")
        else:
            self.write_file("client", "/tmp/wpa.conf", wpa)
        self.run_check("client", "/sta-join", timeout=120)
        self.config = config

    def stations_lines(self, role):
        path = OUT / role / "stations.log"
        return len(path.read_text().splitlines()) if path.exists() else 0

    def vm_mac(self, role):
        """Return the MAC address of wlan0 that init printed on the console."""
        m = re.search(r"^\taddr (\S+)", console_log(role),
                      re.MULTILINE)
        return m.group(1) if m else None

    def sniffer_names(self):
        """Return the NAME=MAC arguments of sniff-signal.sh."""
        names = [f"ap={self.vm_mac('ap')}"]
        if self.client == "vm":
            names.append(f"client={self.vm_mac('client')}")
        else:
            out = subprocess.run(["ifconfig", self.wifi_if],
                                 capture_output=True, text=True,
                                 check=False).stdout
            if m := re.search(r"ether (\S+)", out):
                names.append(f"mac={m.group(1)}")
        return names

    def iperf3(self, name, *args):
        """Run iperf3 and write the results of the transfer."""
        vm_roles = ["ap"] + (["client"] if self.client == "vm" else [])
        first = {role: self.stations_lines(role) for role in vm_roles}
        start = int(time.time())
        command = ["iperf3", "-c", SERVER, "-t", str(self.duration), *args]
        if self.client == "mac":
            output = subprocess.run(command, capture_output=True, text=True,
                                    check=False).stdout
        else:
            _, output = self.run("client", " ".join(command),
                                 self.duration + 60)
        end = int(time.time())
        stations = {}
        for role in vm_roles:
            lines = (OUT / role / "stations.log").read_text().splitlines()
            stations[role] = station_samples(lines[first[role]:])
        (self.results / f"iperf3-{name}.txt").write_text(output)

        for role in vm_roles:
            rate = subprocess.run(
                [ROOT / "monitor-rate.sh", "--since", str(first[role])],
                env=dict(os.environ, ROLE=role), capture_output=True,
                text=True, check=True).stdout
            (self.results / f"rate-{role}-{name}.txt").write_text(rate)
        names = self.sniffer_names()
        sig = ""
        if self.sniffer:
            sig = subprocess.run(
                [ROOT / "sniff-signal.sh", "--between", str(start), str(end),
                 *names],
                capture_output=True, text=True, check=True).stdout
            (self.results / f"signal-{name}.txt").write_text(sig)
        names = dict(reversed(n.split("=", 1)) for n in names)
        return Transfer(name, output, stations, start, end, names, sig)


@pytest.fixture(scope="session")
def sniffer_vm(pytestconfig):
    """Start the sniffer VM, which runs for both modes.

    Returns whether there is a sniffer. The VM is not waited for here, so
    it boots while the AP of the first mode boots.
    """
    if not pytestconfig.getoption("sniffer"):
        yield False
        return
    launch_vm("sniffer", os.environ)
    try:
        yield True
    finally:
        stop_vms(["sniffer"])


@pytest.fixture(scope="session", params=["ap", "sta"])
def testbed(request, pytestconfig, sniffer_vm):
    """Start the VMs of a mode and join the AP. Stop the VMs at the end."""
    bed = TestBed(pytestconfig, request.param)
    if bed.mode == "sta" and bed.client != "vm":
        pytest.skip("STA mode needs a client VM")
    bed.results.mkdir(parents=True, exist_ok=True)
    try:
        bed.start_vms(sniffer_vm)
        yield bed
    finally:
        bed.stop_vms()


@pytest.fixture(scope="session")
def transfers(testbed, pytestconfig):
    """Run iperf3 in both directions once and return the results."""
    testbed.configure()
    results = {
        "upload": testbed.iperf3("upload"),
        "download": testbed.iperf3("download", "-R"),
    }
    pytestconfig.stash.setdefault(TRANSFERS, {})[testbed.mode] = results
    return results


TRANSFERS = pytest.StashKey[dict]()


def check_throughput(transfer):
    """Check that iperf3 transferred data."""
    mbits = transfer.receiver_mbits()
    assert mbits is not None, f"no iperf3 result for {transfer.name}"
    print(f"Throughput: {mbits:.1f} Mbit/s")
    assert mbits > 0


def check_adapter(testbed):
    """Print the adapter of the driver under test and check its driver.

    The name comes from the USB ID database in the VM, see
    rootfs/adapter-info. Adapters often report only the chip vendor in
    their USB strings.
    """
    output = testbed.run_check(testbed.dut, "/adapter-info")
    details = output.replace("\r", "").split("\nWiphy")[0]
    info = dict(line.split(": ", 1) for line in details.splitlines()
                if ": " in line)
    name = info.get("USB name") or (f"{info.get('USB manufacturer', '')} "
                                    f"{info.get('USB product', '')}")
    print(f"Adapter: {name.strip()}, USB ID {info.get('USB idVendor')}:"
          f"{info.get('USB idProduct')}, revision {info.get('USB bcdDevice')}")
    assert info.get("Driver") == os.environ.get("DRIVER", "rtl8xxxu"), output


def check_signal(transfer, role):
    """Check that the driver under test reports a signal for each station.

    rtl8xxxu can report a signal of 0 dBm for received frames. mac80211
    keeps the signal of the last frame of a station, so iw then shows
    0 dBm in the station statistics.
    """
    samples = [s for s in transfer.samples(role) if s.signal is not None]
    assert samples, f"no station statistics from the {role} VM"
    zero = [f"{s.time} {s.station}" for s in samples if s.signal == 0]
    assert not zero, (f"{len(zero)} of {len(samples)} samples report 0 dBm: "
                      f"{', '.join(zero)}")


# The results of the tests and the first docstring line of each test
# function, for the report.
RESULTS = {}
DOCS = {}
START = datetime.datetime.now()


def pytest_collection_modifyitems(items):
    for item in items:
        doc = item.function.__doc__ or ""
        DOCS[item.originalname] = doc.strip().split("\n")[0]


def pytest_runtest_logreport(report):
    RESULTS.setdefault(report.nodeid, Result(report.nodeid)).add(report)


def pytest_terminal_summary(terminalreporter, config):
    lines = statistics(config)
    if lines:
        terminalreporter.section("wifi statistics")
        for line in lines:
            terminalreporter.write_line(line)
    if RESULTS:
        path = write_report(ROOT / "results", config, RESULTS.values(), DOCS,
                            lines, OUT, START)
        terminalreporter.write_line(f"Test report: {path.relative_to(ROOT)}")


def statistics(config):
    """Return the lines of the wifi statistics of the run."""
    modes = config.stash.get(TRANSFERS, None)
    if not modes:
        return []
    client = config.getoption("client")
    labels = {
        "upload": "Mac to VM" if client == "mac" else "Client to AP",
        "download": "VM to Mac" if client == "mac" else "AP to client",
    }
    lines = []
    for mode, results in modes.items():
        lines.append(f"{mode.upper()} mode (out/test-{mode}/)")
        for name, transfer in results.items():
            mbits = transfer.receiver_mbits()
            value = (f"{mbits:.1f} Mbit/s" if mbits is not None
                     else "no result")
            lines.append(f"    {labels[name]}: {value}")
            for role in transfer.stations:
                for line in station_summary(transfer, role):
                    lines.append(f"        {line}")
            for line in sniffer_summary(transfer):
                lines.append(f"        {line}")
    return lines


def label(name):
    """Return the name of a role or station as printed in the summary."""
    return {"ap": "AP", "mac": "Mac"}.get(name, name)


def most_common(values):
    values = [v for v in values if v]
    return Counter(values).most_common(1)[0][0] if values else "-"


def station_summary(transfer, role):
    """Return one line per station that the VM of a role reports.

    Samples with a signal of 0 dBm are left out of the signal range.
    test_signal_is_never_zero reports them.
    """
    by_station = {}
    for s in transfer.samples(role):
        by_station.setdefault(s.station, []).append(s)
    lines = []
    for station, samples in by_station.items():
        name = transfer.names.get(station, station)
        signals = [s.signal for s in samples if s.signal]
        if signals:
            signal = (f"signal {min(signals)}/"
                      f"{sum(signals) / len(signals):.0f}/{max(signals)} dBm "
                      f"min/avg/max")
        else:
            signal = "no signal"
        lines.append(
            f"{label(role)} hears {label(name)}: {signal}, "
            f"tx power {most_common(s.txpower for s in samples)}, "
            f"tx {most_common(s.tx for s in samples)}, "
            f"rx {most_common(s.rx for s in samples)}")
    return lines


def sniffer_summary(transfer):
    """Return the totals of sniff-signal.sh as one line per transmitter."""
    lines = []
    for line in transfer.sniffed.splitlines():
        f = line.split()
        if f and f[0] == "total":
            lines.append(f"sniffer hears {label(f[2])}: {f[3]} frames, signal "
                         f"{f[6]}/{f[4]}/{f[8]} dBm min/avg/max")
    return lines
