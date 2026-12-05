"""Test report of a run.

conftest.py collects the results of the tests and calls write_report() at
the end of the run. The report lists the setup, the adapters, what the
tests cover and the result of each test. It is written to results/, named
by the date and time of the run, the chip and the USB ID of the adapter
under test, e.g. 2026-12-05-1012-rtl8188cu-2001-3308.md.
"""

import os
import re
from dataclasses import dataclass

# What the adapter of each VM is used for, by mode and role.
USES = {
    ("ap", "ap"): "driver under test",
    ("ap", "client"): "peer",
    ("sta", "ap"): "peer",
    ("sta", "client"): "driver under test",
}

MODE_NAMES = {"ap": "AP mode", "sta": "STA mode"}


@dataclass
class Result:
    """The result of one test, over its setup, call and teardown."""

    nodeid: str
    outcome: str = "passed"
    duration: float = 0.0
    output: str = ""
    message: str = ""

    def add(self, report):
        """Add the report of one phase of the test."""
        self.duration += report.duration
        if report.failed:
            self.outcome = "failed" if report.when == "call" else "error"
            errors = [line[2:].strip()
                      for line in report.longreprtext.splitlines()
                      if line.startswith("E ")]
            self.message = errors[0] if errors else ""
        elif report.skipped and self.outcome == "passed":
            self.outcome = "skipped"
            self.message = report.longrepr[2] if isinstance(
                report.longrepr, tuple) else ""
        if report.when == "call":
            self.output = report.capstdout

    @property
    def mode(self):
        m = re.search(r"test_(ap|sta)\.py::", self.nodeid)
        return m.group(1) if m else "-"

    @property
    def function(self):
        return self.nodeid.split("::")[-1].split("[")[0]

    @property
    def case(self):
        """Return the parameters of the test without the mode."""
        m = re.search(r"\[(.*)\]$", self.nodeid)
        if not m:
            return ""
        return re.sub(rf"-?\b{self.mode}$", "", m.group(1))


def adapter(log):
    """Return the details of the adapter in a console log.

    rootfs/init prints them after the boot. The chip and the firmware come
    from the kernel messages of the driver.
    """
    if not log.exists():
        return None
    text = log.read_text(errors="replace").replace("\r", "")
    m = re.search(r"^Adapter details:\n(.*?)^Wiphy", text,
                  re.MULTILINE | re.DOTALL)
    if not m:
        return None
    details = dict(line.split(": ", 1) for line in m.group(1).splitlines()
                   if ": " in line)
    chip = re.search(r": (RTL\w+ rev .*)", text)
    firmware = re.search(r"(Firmware revision [\d.]+|FW Version: [\d.]+)",
                         text)
    details["chip"] = chip.group(1) if chip else "-"
    details["firmware"] = firmware.group(1) if firmware else "-"
    return details


def duration_text(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes} min {seconds} s" if minutes else f"{seconds} s"


def cell(text):
    """Return text that fits into a cell of a Markdown table."""
    return text.replace("|", "\\|").replace("\n", "<br>")


def details(result):
    """Return the lines a test printed, or the error, for the results."""
    if result.outcome == "passed":
        lines = [line for line in result.output.splitlines()
                 if line.startswith(("Adapter:", "Ping:", "Throughput"))]
        return "<br>".join(cell(line) for line in lines)
    return cell(result.message)


def counts(results):
    counted = {}
    for r in results:
        counted[r.outcome] = counted.get(r.outcome, 0) + 1
    return ", ".join(f"{n} {outcome}" for outcome, n in counted.items())


def report_name(start, dut):
    """Return the file name of the report.

    dut is the details of the adapter under test, or None.
    """
    if not dut:
        return f"{start:%Y-%m-%d-%H%M}.md"
    chip = dut["chip"].split()[0].lower() if dut["chip"] != "-" else ""
    usb_id = f"{dut.get('USB idVendor', '')}-{dut.get('USB idProduct', '')}"
    return "-".join(filter(None, [f"{start:%Y-%m-%d-%H%M}", chip,
                                  usb_id.strip("-")])) + ".md"


def write_report(directory, config, results, docs, statistics, out, start):
    """Write the report of the run to directory and return its path.

    results are the Result objects, docs the first docstring line of each
    test function and statistics the lines of the wifi statistics.
    """
    results = list(results)
    duration = sum(r.duration for r in results)
    lines = [
        "# rtl8xxxu test report",
        "",
        (f"Run on {start:%Y-%m-%d %H:%M}. {len(results)} tests in "
         f"{duration_text(duration)}: {counts(results)}."),
        "",
        "## Setup",
        "",
        "| Setting | Value |",
        "| --- | --- |",
    ]
    kernel = "-"
    # The logs of a mode that did not run are from an earlier run.
    modes = {r.mode for r in results}
    adapters = []
    for mode in ("ap", "sta"):
        if mode not in modes:
            continue
        for role in ("ap", "client"):
            info = adapter(out / f"test-{mode}" / f"console-{role}.log")
            if info:
                vm = "AP VM" if role == "ap" else "client VM"
                adapters.append((f"{MODE_NAMES[mode]}, {vm}",
                                 USES[(mode, role)], info))
    info = (adapter(out / "sniffer" / "console.log")
            if config.getoption("sniffer") else None)
    if info:
        adapters.append(("Sniffer VM", "sniffer", info))
    for _, _, info in adapters:
        kernel = info.get("Kernel", kernel)
    settings = [
        ("Driver under test", os.environ.get("DRIVER", "rtl8xxxu")),
        ("Commit of the driver", os.environ.get("COMMIT") or
         "the kernel's own"),
        ("Kernel", kernel),
        ("Architecture", os.environ.get("ARCH", "arm64")),
        ("Client", "Mac" if config.getoption("client") == "mac"
         else "client VM"),
        ("802.11n", "off" if os.environ.get("HT") == "0" else "on"),
        ("TXOP limit", os.environ.get("TXOP") or "0"),
        ("Seconds per iperf3 run", str(config.getoption("duration"))),
    ]
    lines += [f"| {name} | {value} |" for name, value in settings]

    lines += [
        "",
        "## Adapters",
        "",
        "| VM | Use | Adapter | USB ID | Revision | Chip | Firmware | MAC |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for vm, use, info in adapters:
        # The strings of the device often name the chip vendor only.
        strings = f"{info.get('USB manufacturer', '')} " \
            f"{info.get('USB product', '')}".strip()
        name = info.get("USB name") or strings
        if name != strings and strings:
            name += f", reports itself as {strings}"
        lines.append(
            f"| {vm} | {use} | {cell(name)} ({info.get('Driver', '-')}) | "
            f"{info.get('USB idVendor', '-')}:{info.get('USB idProduct', '-')}"
            f" | {info.get('USB bcdDevice', '-')} | {cell(info['chip'])} | "
            f"{info['firmware']} | {info.get('MAC address', '-')} |")

    lines += [
        "",
        "## Coverage",
        "",
        "| Mode | Test | What it checks | Cases | Result |",
        "| --- | --- | --- | --- | --- |",
    ]
    groups = {}
    for r in results:
        groups.setdefault((r.mode, r.function), []).append(r)
    for (mode, function), group in groups.items():
        cases = ", ".join(r.case for r in group if r.case) or "-"
        lines.append(
            f"| {MODE_NAMES.get(mode, mode)} | `{function}` | "
            f"{cell(docs.get(function, ''))} | {cell(cases)} | "
            f"{counts(group)} |")

    lines += [
        "",
        "## Results",
        "",
        "| Mode | Test | Case | Result | Time | Details |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        lines.append(
            f"| {MODE_NAMES.get(r.mode, r.mode)} | `{r.function}` | "
            f"{cell(r.case)} | {r.outcome} | {r.duration:.1f} s | "
            f"{details(r)} |")

    if statistics:
        lines += ["", "## Statistics", "", "```text", *statistics, "```"]

    lines += [
        "",
        "## Logs",
        "",
        ("The results and console logs of each mode are in "
         "`out/test-MODE/`. The sniffer's capture is in "
         "`out/sniffer/capture.pcap`."),
        "",
    ]
    dut = next((info for _, use, info in adapters
                if use == "driver under test"), None)
    directory.mkdir(exist_ok=True)
    path = directory / report_name(start, dut)
    path.write_text("\n".join(lines))
    return path
