"""Count MOS instances from the routed DEF and matching hierarchical IHP CDL files."""

import collections
import functools
import re
import sys
from pathlib import Path

if len(sys.argv) != 3:
    raise SystemExit(f"Usage: {Path(sys.argv[0]).name} PDK_DIR ROUTED_DEF")

p = Path(sys.argv[1]) / "libs.ref"
ram = "RM_IHPSG13_1P_256x16_c2_bm_bist"
cdls = [
    p / "sg13cmos5l_stdcell/cdl/sg13cmos5l_stdcell.cdl",
    p / ("sg13cmos5l_sram/cdl/" + ram + ".cdl"),
]
database = {}
for cdl in cdls:
    for line in re.sub(r"\n\s*\+", " ", cdl.read_text()).splitlines():
        t = line.strip().split()
        if not t or t[0].startswith("*"):
            continue
        if t[0] == ".SUBCKT":
            assert t[1] not in database
            sub = database[t[1]] = collections.Counter()
        elif t[0].startswith("M"):
            assert "m=1" in t
            sub["device"] += 1
        elif t[0].startswith("X"):
            sub[t[-1]] += 1
        else:
            assert t[0] == ".ENDS" or t[0].startswith(("R", "D")), t[:3]


@functools.lru_cache(None)
def mos(cell):
    return 1 if cell == "device" else sum(n * mos(c) for c, n in database[cell].items())


print("one macro", mos(ram))


def report(name, cells):
    for key in list(cells):
        if key == "$scopeinfo":
            del cells[key]
    assert cells[ram] == 2
    missing = [k for k in cells if k not in database]
    if missing:
        raise ValueError(missing)
    logic = sum(n * mos(k) for k, n in cells.items() if k != ram)
    flops = sum(n for k, n in cells.items() if "dfr" in k or "dfx" in k or "_sdf" in k)
    print(name, "logic", logic, "SRAM", mos(ram) * 2, "total", logic + mos(ram) * 2, "ff", flops)


deftext = Path(sys.argv[2]).read_text().split("\nCOMPONENTS ")[1].split("END COMPONENTS")[0]
cells = collections.Counter(re.findall(r"^\s*-\s+\S+\s+(\S+)", deftext, flags=re.M))
print(
    "routed",
    sum(cells.values()),
    "devices in fillers",
    sum(v * mos(k) for k, v in cells.items() if "decap" in k or "fill" in k),
)
report(
    "routed except fillers",
    collections.Counter({k: v for k, v in cells.items() if "decap" not in k and "fill" not in k}),
)
