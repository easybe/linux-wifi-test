"""Test bed for the wifi tests.

Starts the AP VM, joins its AP with a client and runs iperf3 in both
directions. The client is the Mac's wifi interface or a client VM. A
sniffer VM can capture the frames. The VMs are started with run-vm.sh,
which also reads its settings from the environment, e.g. DRIVER, COMMIT,
HT, TXOP and ARCH.

The results of each transfer are in out/:

- iperf3-NAME.txt, the iperf3 output
- rate-NAME.txt and rate-client-NAME.txt, the station statistics of the
  AP and the client VM, see monitor-rate.sh
- signal-NAME.txt, the signal at the sniffer, see sniff-signal.sh

NAME is upload (client to AP) or download (AP to client).
"""

import os
import re
import signal
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
SSID = "rtl8xxxu-test"
SERVER = "192.168.50.1"


def pytest_addoption(parser):
    group = parser.getgroup("wifi")
    group.addoption("--client", choices=["mac", "vm"], default="mac",
                    help="client, the Mac's wifi interface (default) or a VM")
    group.addoption("--dut", choices=["ap", "client"], default="ap",
                    help="role of the driver under test, ap (default) or "
                    "client, which needs --client=vm")
    group.addoption("--sniffer", action="store_true",
                    help="start a sniffer VM, which writes "
                    "out/sniffer/capture.pcap")
    group.addoption("--duration", type=int, default=30,
                    help="seconds per iperf3 run, 30 by default")
    group.addoption("--wifi-if", default="en0",
                    help="wifi interface of the Mac, en0 by default")


@dataclass
class Transfer:
    """Results of one iperf3 run."""

    name: str
    iperf3: str
    # Lines of the stations.log of each role during the transfer.
    stations: dict
    start: int
    end: int

    def receiver_mbits(self):
        """Return the throughput on the receiver side in Mbit/s."""
        m = re.search(r"([\d.]+) ([KMG]?)bits/sec\s+receiver", self.iperf3)
        if not m:
            return None
        scale = {"K": 1e-3, "": 1e-6, "M": 1, "G": 1e3}[m.group(2)]
        return float(m.group(1)) * scale


class TestBed:
    """Starts and stops the VMs and runs commands on the client."""

    def __init__(self, config):
        self.client = config.getoption("client")
        self.dut = config.getoption("dut")
        self.sniffer = config.getoption("sniffer")
        self.duration = config.getoption("duration")
        self.wifi_if = config.getoption("wifi_if")
        self.roles = []
        self.seq = 0
        self.env = dict(os.environ, DUT=self.dut)
        if self.dut == "client" and self.client != "vm":
            raise pytest.UsageError("--dut=client needs --client=vm")

    def console_send(self, role, text):
        """Send text to the console of a VM."""
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(OUT / role / "console.sock"))
            s.sendall(text.encode())

    def console_log(self, role):
        path = OUT / role / "console.log"
        if not path.exists():
            return ""
        return path.read_bytes().decode(errors="replace").replace("\r", "")

    def start_vm(self, role):
        """Start the VM of a role and wait until its init is done."""
        subprocess.run([ROOT / "run-vm.sh", "--background"], cwd=ROOT,
                       env=dict(self.env, ROLE=role), check=True)
        self.roles.append(role)
        # The emulated ppc64 VM needs much longer to boot than the arm64 VM.
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            log = self.console_log(role)
            if "WIFITEST READY" in log:
                return
            if m := re.search(r"WIFITEST FAILED.*", log):
                pytest.fail(f"{role} VM: {m.group(0)}")
            time.sleep(1)
        pytest.fail(f"{role} VM not ready after 300 s. See "
                    f"out/{role}/console.log.")

    def stop_vms(self):
        """Run /stop in each VM and wait up to 10 s for QEMU to exit.

        /stop unloads the driver modules, so the drivers can reset the
        adapters. QEMU is killed if it still runs after that.
        """
        pids = {}
        for role in self.roles:
            pidfile = OUT / role / "qemu.pid"
            if not pidfile.exists():
                continue
            pids[role] = int(pidfile.read_text())
            try:
                self.console_send(role, "/stop\n")
            except OSError:
                pass
        for role, pid in pids.items():
            for _ in range(10):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(1)
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            (OUT / role / "qemu.pid").unlink(missing_ok=True)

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

    def client_run(self, command, timeout):
        """Run a shell command on the console of the client VM.

        Returns the output. The markers are built from a variable, so the
        echoed command line does not match them.
        """
        self.seq += 1
        seq = self.seq
        self.console_send("client", f'm=WIFITEST; echo "$m BEGIN {seq}"; '
                          f'{command}; echo "$m END {seq}"\n')
        deadline = time.monotonic() + timeout
        pattern = re.compile(rf"^WIFITEST BEGIN {seq}\n(.*?)"
                             rf"^WIFITEST END {seq}$", re.MULTILINE | re.DOTALL)
        while time.monotonic() < deadline:
            if m := pattern.search(self.console_log("client")):
                return m.group(1)
            time.sleep(1)
        pytest.fail("No result from the client VM. See "
                    "out/client/console.log.")

    def stations_lines(self, role):
        path = OUT / role / "stations.log"
        return len(path.read_text().splitlines()) if path.exists() else 0

    def vm_mac(self, role):
        """Return the MAC address of wlan0 that init printed on the console."""
        m = re.search(r"^\taddr (\S+)", self.console_log(role),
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
        """Run iperf3 and write the results of the transfer to out/."""
        vm_roles = ["ap"] + (["client"] if self.client == "vm" else [])
        stations = {role: [self.stations_lines(role)] for role in vm_roles}
        start = int(time.time())
        command = ["iperf3", "-c", SERVER, "-t", str(self.duration), *args]
        if self.client == "mac":
            output = subprocess.run(command, capture_output=True, text=True,
                                    check=False).stdout
        else:
            output = self.client_run(" ".join(command), self.duration + 60)
        end = int(time.time())
        for role in vm_roles:
            stations[role].append(self.stations_lines(role))
        (OUT / f"iperf3-{name}.txt").write_text(output)

        for role in vm_roles:
            suffix = name if role == "ap" else f"client-{name}"
            rate = subprocess.run(
                [ROOT / "monitor-rate.sh", "--since", str(stations[role][0])],
                env=dict(os.environ, ROLE=role), capture_output=True,
                text=True, check=True).stdout
            (OUT / f"rate-{suffix}.txt").write_text(rate)
        if self.sniffer:
            sig = subprocess.run(
                [ROOT / "sniff-signal.sh", "--between", str(start), str(end),
                 *self.sniffer_names()],
                capture_output=True, text=True, check=True).stdout
            (OUT / f"signal-{name}.txt").write_text(sig)
        return Transfer(name, output, stations, start, end)


@pytest.fixture(scope="session")
def testbed(pytestconfig):
    """Start the VMs and join the AP. Stop the VMs at the end."""
    bed = TestBed(pytestconfig)
    try:
        bed.start_vm("ap")
        # The sniffer starts before the client, so the capture includes the
        # join.
        if bed.sniffer:
            bed.start_vm("sniffer")
        if bed.client == "mac":
            bed.join_mac()
        else:
            bed.start_vm("client")
        yield bed
    finally:
        bed.stop_vms()


@pytest.fixture(scope="session")
def transfers(testbed, pytestconfig):
    """Run iperf3 in both directions once and return the results."""
    results = {
        "upload": testbed.iperf3("upload"),
        "download": testbed.iperf3("download", "-R"),
    }
    pytestconfig.stash[TRANSFERS] = results
    return results


TRANSFERS = pytest.StashKey[dict]()


def pytest_terminal_summary(terminalreporter, config):
    results = config.stash.get(TRANSFERS, None)
    if not results:
        return
    client = config.getoption("client")
    labels = {
        "upload": "Mac to VM" if client == "mac" else "Client to AP",
        "download": "VM to Mac" if client == "mac" else "AP to client",
    }
    terminalreporter.section("throughput")
    for name, transfer in results.items():
        mbits = transfer.receiver_mbits()
        value = f"{mbits:.1f} Mbit/s" if mbits is not None else "no result"
        terminalreporter.write_line(f"{labels[name]}: {value} "
                                    f"(out/iperf3-{name}.txt)")
