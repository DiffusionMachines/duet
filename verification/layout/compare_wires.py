"""Compare final routed DEF connections to metal extracted from the delivered GDS.
Complementary to hierarchical LVS. Checks cell terminals, not transistor internals.
Usage: python compare_wires.py PDK_DIR ROUTED_DEF
"""

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from inspect_gds import db, layout, metals, netlist, ports, top

if len(sys.argv) != 3:
    raise SystemExit(f"Usage: {Path(sys.argv[0]).name} PDK_DIR ROUTED_DEF")

root = Path(__file__).resolve().parents[2]

lef = Path(sys.argv[1]) / "libs.ref/sg13cmos5l_stdcell/lef/sg13cmos5l_stdcell.lef"
sizes = {}
for src in [lef, root / "src/sram_power.lef"]:
    for m in src.read_text().split("\nMACRO ")[1:]:
        w, h = re.search(r"SIZE ([\d.]+) BY ([\d.]+)", m).groups()
        sizes[m.split()[0]] = round(1000 * float(w)), round(1000 * float(h))
gds = Counter((i.cell.name, str(i.trans)) for i in top.each_inst() if i.cell.name in sizes)
data = Path(sys.argv[2]).read_text()
comp = data.split("\nCOMPONENTS ")[1].split("END COMPONENTS")[0]
instances = {}
labels = {}
for line in comp.splitlines()[1:]:
    if not line.strip():
        continue
    name, model = line.split()[1:3]
    x, y = map(int, line.split("( ")[1].split()[:2])
    w, h = sizes[model]
    turn, dx, dy = {
        "N": (db.Trans.R0, 0, 0),
        "FS": (db.Trans.M0, 0, h),
        "FN": (db.Trans.M90, w, 0),
        "S": (db.Trans.R180, w, h),
    }[line.split()[-2]]
    tr = db.Trans(turn, x + dx, y + dy)
    gds[model, str(tr)] -= 1
    instances[name] = model, tr
    if model not in labels:
        pins = defaultdict(list)
        for n, layer in enumerate([8, 10, 30, 50]):
            for t in layout.cell(model).shapes(layout.layer(layer, 25)).each():
                if t.is_text():
                    key = t.text.string.replace("<", "[").replace(">", "]")
                    pins[key].append((n * 2, t.text.trans.disp.to_p()))
        labels[model] = pins
if len(instances) != int(comp.split()[0]) or any(gds.values()):
    raise ValueError(f"Placement mismatch {[(k, v) for k, v in gds.items() if v][:3]}")
print("PASS", len(instances), "cell placements including fillers and SRAMs", flush=True)
physical = {}
logical = {}


def connect(name, ident):
    if physical.setdefault(ident, name) != name:
        raise ValueError(f"Short {name} to {physical[ident]}")
    if logical.setdefault(name, ident) != ident:
        raise ValueError(f"Open {name}, separate clusters {ident} and {logical[name]}")


def check(name, cell, pin):
    if cell == "PIN":
        connect(name, ports[pin])
        return
    model, tr = instances[cell]
    points = labels[model][pin]
    if not points:
        raise ValueError(f"No GDS pin annotation: {cell} {model} {pin}")
    for layer, pt in points:
        net = netlist.probe_net(metals[layer], tr * pt)
        if net is None:
            raise ValueError(f"No conductor at {cell} {pin} {pt}")
        connect(name, net.cluster_id)


for key in ("VPWR", "VGND"):
    connect(key, ports[key])
nets = data.split("\nNETS ")[1].split("END NETS")[0]
count = 0
for block in nets.split("\n    - ")[1:]:
    header = block.split("+")[0]
    name = header.split()[0]
    terms = re.findall(r"\( (\S+) (\S+) \)", header)
    if not terms:
        raise ValueError(name)
    for cell, pin in terms:
        check(name, cell, pin)
        count += 1
if len(logical) != int(nets.split()[0]) + 2:
    raise ValueError(f"Unexpected net count {len(logical) - 2}")
print(
    "PASS",
    len(logical) - 2,
    "signal nets,",
    count,
    "terminals, no metal opens or shorts",
    flush=True,
)
n = 0
for name, (model, tr) in instances.items():
    for pin in ["VDD", "VSS", "VDD!", "VDDARRAY!", "VSS!"]:
        if pin in labels[model]:
            check("VGND" if pin.startswith("VSS") else "VPWR", name, pin)
            n += 1
print("PASS", n, "cell supply terminals")
