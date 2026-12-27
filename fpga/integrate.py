"""Integrate the untouched Duet source in a private checkout of AWS's AXI-Lite example."""

import re
import sys
from pathlib import Path

cl = Path(sys.argv[1])
p = cl / "design/cl_axil_reg_access.sv"
header = p.read_text().split("  // FSM states")[0]
tail = p.read_text().split("// Debug Bridge")[-1].split("`ifndef NO_CL_AXIL_DEBUG_ILA")[0]
slc = (
    p.read_text()
    .split("// OCL register slice")[1]
    .split("//-------------------------------------------------")[0]
)
top = (
    header
    + slc
    + """
 wire feedback,raw48,clock48,locked;
 MMCME4_BASE #(.CLKIN1_PERIOD(4.0),.CLKFBOUT_MULT_F(24.0),.DIVCLK_DIVIDE(5),.CLKOUT0_DIVIDE_F(25.0)) duet_mmcm(
 .CLKIN1(clk_main_a0),.RST(~rst_main_n),.PWRDWN(1'b0),.LOCKED(locked),
 .CLKFBOUT(feedback),.CLKFBIN(feedback),.CLKOUT0(raw48));
 BUFG duet_bufg(.I(raw48),.O(clock48));
 duet_bar bridge(.clk(clk_main_a0),.core_clk(clock48),.locked(locked),.reset_n(rst_main_n),
"""
)
ports = [
    "awaddr",
    "awvalid",
    "awready",
    "wdata",
    "wstrb",
    "wvalid",
    "wready",
    "bready",
    "bvalid",
    "bresp",
    "araddr",
    "arvalid",
    "arready",
    "rready",
    "rvalid",
    "rdata",
    "rresp",
]
top += (
    ",\n".join(
        " ."
        + n
        + "("
        + (
            "ocl_sh_"
            if n in ["awready", "wready", "bvalid", "bresp", "arready", "rvalid", "rdata", "rresp"]
            else "sh_ocl_"
        )
        + n
        + "_q)"
        for n in ports
    )
    + ");\n// Debug Bridge"
    + tail
    + "\nendmodule\n"
)
top = re.sub(r"(_q)\s*=\s*[^;]+;", r"\1;", top)
assert top.count("module cl_axil_reg_access") == 1 and top.count("axi_register_slice_light") == 1
top += "\n`define DUET_FPGA 1\n"
for name in [
    "duet_bar.sv",
    "duet_replay.sv",
    "engine.v",
    "service.v",
    "host.v",
    "boot.v",
    "project.v",
]:
    src = Path(__file__).resolve().parent
    if name.endswith(".v") and (src.parent / "src").is_dir():
        src = src.parent / "src"
    top += "\n" + (src / name).read_text() + "\n"
p.write_text(top + "\n`default_nettype wire\n")
s = p.read_text()
s = s.replace(
    '`include "unused_ddr_template.inc"',
    'wire rst_main_n_sync = rst_main_n;\n`include "unused_ddr_template.inc"',
)
p.write_text(s)
# Only the first destination registers in the two synchronizers are crossings.
# Result/count vectors are consumed by the host only when stopped and stable.
with (cl / "build/constraints/small_shell_cl_pnr_user.xdc").open("a") as f:
    f.write(r"""
# Bound to the first-stage registers in the Duet wrapper only.
set_false_path -to [get_cells -hierarchical -regexp {.*bridge/stat1_reg\[[0-9]+\]}]
set_false_path -to [get_cells -hierarchical -regexp {.*bridge/start_sync_reg\[0\]}]
set_false_path -to [get_cells -hierarchical -regexp {.*bridge/rst_sync_reg\[0\]}]
""")
