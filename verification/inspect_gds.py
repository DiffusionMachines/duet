"""Cross-check actual GDS rail coverage at both program memories with KLayout."""

import re
from pathlib import Path

import klayout.db as db

root = Path(__file__).resolve().parents[1]
name = "RM_IHPSG13_1P_256x16_c2_bm_bist"
layout = db.Layout()
layout.read(str(root / "gds" / "tt_um_duet_proto.gds"))
top = layout.top_cell()
sram = layout.cell(name)
if layout.dbu != 0.001 or sram is None or top.name != "tt_um_duet_proto":
    raise ValueError("Unknown GDS")
lef = (root / "src" / "sram_power.lef").read_text()
pins = {}
for pin in ["VDD!", "VDDARRAY!", "VSS!"]:
    section = lef.split("  PIN " + pin + "\n")[1].split("  END " + pin)[0]
    pins[pin] = db.Region()
    for rect in re.findall("RECT (.+?) ;", section):
        pins[pin].insert(db.DBox(*map(float, rect.split())).to_itype(0.001))
m4 = layout.find_layer(50, 0)
m4_top = db.Region(top.shapes(m4)).merged()
m4_inside = db.Region(sram.begin_shapes_rec(m4)).merged()
if not (m4_inside - (pins["VDD!"] + pins["VDDARRAY!"] + pins["VSS!"])).is_empty():
    raise ValueError("Unaccounted SRAM Metal4")
instances = [i for i in top.each_inst() if i.cell_index == sram.cell_index()]
print("Tile", top.dbbox(), "um. Found", len(instances), "SRAMs")
if len(instances) != 2:
    raise ValueError("Expected two direct SRAMs")
for i in instances:
    box = i.bbox()
    rails = (m4_top & db.Region(box)).merged()
    counts = dict.fromkeys(pins, 0)
    for rail in rails.each():
        bounds = rail.bbox()
        if not rail.is_box() or bounds.height() != box.height() or bounds.width() != 2810:
            raise ValueError(f"Unexpected routing over SRAM {bounds}")
        local = db.Region(rail.transformed(i.trans.inverted()))
        contacts = {key for key, p in pins.items() if not (p & local).is_empty()}
        if contacts not in ({"VDD!", "VDDARRAY!"}, {"VDD!"}, {"VSS!"}):
            raise ValueError(f"Unexpected connection {bounds} {contacts}")
        for contact in contacts:
            counts[contact] += 1
    if counts != {"VDD!": 11, "VDDARRAY!": 9, "VSS!": 11}:
        raise ValueError(counts)
    print("PASS", i.trans, counts, "full-height, 2.81 um wide rail contacts")

# Check physical continuity with actual metal and via polygons. Do not join by
# name, use pin annotations only as probe points after extracting connectivity.
netlist = db.LayoutToNetlist("duet", layout.dbu)
metals = []
for n in [8, 19, 10, 29, 30, 49, 50]:
    region = db.Region(top.begin_shapes_rec(layout.layer(n, 0)))
    region.flatten()
    netlist.register(region, "layer" + str(n))
    netlist.connect(region)
    if metals:
        netlist.connect(metals[-1], region)
    metals.append(region)
netlist.extract_netlist()


def probe(point):
    net = netlist.probe_net(metals[-1], point)
    if net is None:
        raise ValueError(f"No net at {point}")
    return net.cluster_id


ports = {
    shape.text.string: probe(shape.text.trans.disp.to_p())
    for shape in top.shapes(layout.layer(50, 25)).each()
    if shape.is_text()
}
if len(ports) != 45 or len(set(ports.values())) != 45:
    raise ValueError(f"Expected 45 distinct external nets {ports}")
print("PASS 45 distinct top-level metal nets, including VPWR and VGND")
for i in instances:
    n = 0
    for key, region in pins.items():
        label = "VGND" if key == "VSS!" else "VPWR"
        for pin in region.each():
            pt = i.trans * pin.bbox().center()
            if probe(pt) != ports[label]:
                raise ValueError(f"Wrong net at {key} {pt}, expected {label}")
            n += 1
    print("PASS", i.trans, n, "SRAM supply pin shapes traced to the matching external rail")
