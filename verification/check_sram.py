"""Derive a project-local SRAM abstract only after checking physical clearance.

The IHP abstract blocks M4 across the gap between VDD! and VDDARRAY!
even where those rails are strapped together per the Tiny Tapeout example.
Keep both pins and the original GDS. Open only the empty column gaps.
"""

import hashlib
import sys
from pathlib import Path

import klayout.db as db

sram = Path(sys.argv[1]) / "libs.ref/sg13cmos5l_sram"
name = "RM_IHPSG13_1P_256x16_c2_bm_bist"
gds = sram / "gds" / (name + ".gds")
lef = sram / "lef" / (name + ".lef")
target = Path(__file__).resolve().parents[1] / "src" / "sram_power.lef"
layout = db.Layout()
layout.read(str(gds))
if layout.dbu != 0.001 or layout.top_cell().name != name:
    raise ValueError("Unexpected SRAM geometry or database units")


def layer(n):
    idx = layout.find_layer(n, 0)
    if idx is None:
        raise ValueError(f"Missing layer {n}")
    return db.Region(layout.top_cell().begin_shapes_rec(idx))


via, metal = layer(49), layer(50)
header, obs = lef.read_text().split("    LAYER Metal4 SPACING 0.21 ;\n")
lines = obs.splitlines(True)
gaps = [i for i, s in enumerate(lines) if " 39.085 " in s and " 45.205 " in s]
if len(gaps) != 16:
    raise ValueError("Unexpected power pin layout")
for i in gaps:
    # The two adjacent full-height OBS rectangles still block each side.
    a, b, c = [
        tuple(round(float(x) * 1000) for x in lines[j].split()[1:5]) for j in range(i, i + 3)
    ]
    x, y = b[2], c[0]
    if b != (a[0], 0, x, 118780) or c != (y, 0, a[2], 118780) or y - x != 3330:
        raise ValueError("Unexpected side walls")
    clear = db.Region(db.Box(x, 38825, y, 45465))
    if not (clear & metal).is_empty() or not (clear & via).is_empty():
        raise ValueError(f"Occupied M4 or Via3 at {x} nm")
    for bottom, top in ((0, 38825), (45465, 118780)):
        pin = db.Region(db.Box(x + 260, bottom, y - 260, top))
        if not (pin - metal).is_empty():
            raise ValueError("Missing VDD rail")
    print("Verified empty M4/Via3 window (nm)", x, 38825, y, 45465)
    lines[i] = ""
target.write_text(header + "    LAYER Metal4 SPACING 0.21 ;\n" + "".join(lines))
for f in (gds, lef, target):
    print(hashlib.sha256(f.read_bytes()).hexdigest(), f.name)
