"""Offline verification. Python 3.10+, standard library only."""

import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parent
if not __debug__:
    raise SystemExit("Enable Python assertions")


def check_hashes(path):
    for line in path.read_text().splitlines():
        digest, rel = line.split("  ", 1)
        assert hashlib.sha256((root / rel).read_bytes()).hexdigest() == digest, rel


check_hashes(here / "artifacts.sha256")
check_hashes(here / "build01-inputs.sha256")
print("PASS release hashes", flush=True)
subprocess.run([sys.executable, "-B", "-m", "verification.test_images"], check=True)
subprocess.run([sys.executable, "-B", "-m", "verification.test_assembler"], check=True)
subprocess.run([sys.executable, "-B", "-m", "verification.check_frames"], check=True)
for mode in ["rtl", "fpga", "gates"]:
    suites = {
        "test": 6,
        "test_path": 2,
        "test_uart": 1,
        "test_nine": 2,
        "test_timing": 2,
        "test_speed": 1,
        "test_flash": 1,
        "test_joybus": 1,
        "test_can": 1,
        "test_jtag": 1,
        "test_ps2": 1,
        "test_swd": 1,
        "test_boot": 6,
        "test_limit": 1,
        "test_sources": 1,
    }
    if mode == "gates":
        del suites["test_uart"]
        for baud in [1200, 2400, 6000000]:
            suites["test_uart_" + str(baud)] = 1
    report = (here / (mode + ".log")).read_text()
    sections = dict(re.findall(r"^\[(\w+)\]\n(.*?)(?=^\[|\Z)", report, re.M | re.S))
    assert sections.keys() == suites.keys(), mode
    rates = []
    for name, expected in suites.items():
        log = sections[name]
        assert f"TESTS={expected} PASS={expected} FAIL=0 SKIP=0" in log, (name, mode)
        if name.startswith("test_uart"):
            rates.extend(map(int, re.findall(r"PASS 8N1 relay (\d+) baud", log)))
        if name == "test_boot":
            assert log.count("Reject ") == 15
        if name == "test_sources":
            assert log.count("1200 cycles plus status") == 8
    assert sorted(rates) == [
        1200,
        2400,
        4800,
        9600,
        19200,
        38400,
        57600,
        115200,
        230400,
        460800,
        921600,
        1000000,
        1500000,
        2000000,
        3000000,
        4000000,
        6000000,
    ], rates
    print(
        "PASS",
        mode,
        sum(suites.values()),
        "test executions including all 17 UART rates",
        flush=True,
    )
t = ET.parse(here / "precheck/results.xml")
assert len(t.findall(".//testcase")) == 10
assert all(not t.findall(".//" + tag) for tag in ["failure", "error", "skipped"])
m = json.loads((here / "physical-metrics.json").read_text())
for field in [
    "timing__setup_vio__count",
    "timing__hold_vio__count",
    "design__lvs_error__count",
    "route__antenna_violation__count",
    "route__drc_errors",
]:
    assert m[field] == 0, field
for field in ["timing__setup__ws", "timing__hold__ws"]:
    assert m[field] > 0
corners = list((here / "timing").glob("nom_*.rpt"))
assert len(corners) == 3
for corner in corners:
    txt = corner.read_text()
    assert "VIOLATED" not in txt and txt.count("violation count 0") == 3
assert "Final result: Circuits match uniquely." in (here / "lvs.rpt").read_text()
assert (here / "power.rpt").read_text().count("are connected.") == 2
assert "no metal opens or shorts" in (here / "wires.txt").read_text()
assert (here / "rail-coverage.txt").read_text().count("56 SRAM supply pin shapes") == 2
f2 = root / "fpga"
for file in ["wrapper.log", "gate-records.txt"]:
    transcript = (here / file).read_text()
    for row in (f2 / "vectors/index.txt").read_text().splitlines():
        name, clocks, inputs, events = row.split()
        assert (
            f"PASS fpga/vectors/{name} clocks={clocks} vectors={inputs} events={events}"
            in transcript
        ), (file, name)
print("PASS physical checks and 18 replays on each netlist model", flush=True)
check_hashes(here / "runtime01-inputs.sha256")
assert "All user specified timing constraints are met." in (here / "f2-timing.rpt").read_text()
assert "loaded" in (f2 / "results/slot.txt").read_text()
assert "SUCCESS: Design has no negative slack path" in (here / "f2-build.txt").read_text()
subprocess.run(
    [sys.executable, "-B", "-m", "fpga.verify", str(f2 / "vectors"), str(f2 / "results")],
    check=True,
)
