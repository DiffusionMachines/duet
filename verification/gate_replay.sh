#!/bin/bash
# Recreate replay records with unambiguous input timing on both sides of reset.
set -euo pipefail
cd "$(dirname "$0")/.."
libs="${PDK_ROOT:?Set PDK_ROOT}/ihp-sg13cmos5l/libs.ref"
std="$libs/sg13cmos5l_stdcell/verilog"
sram="$libs/sg13cmos5l_sram/verilog"
mkdir -p run
iverilog -g2012 -DSIM -DFUNCTIONAL -DGL_TEST -s tb -o run/gate_replay.vvp \
 "$std/sg13cmos5l_udp.v" "$std/sg13cmos5l_stdcell.v" \
 "$sram/RM_IHPSG13_1P_core_behavioral_bm_bist.v" "$sram/RM_IHPSG13_1P_256x16_c2_bm_bist.v" \
 gds/tt_um_duet_proto.v fpga/*.sv
if [ "$#" -eq 0 ]; then set -- $(awk '{print $1}' fpga/vectors/index.txt); fi
printf '%s\n' "$@" | xargs -n 1 -P "${JOBS:-4}" -I % vvp run/gate_replay.vvp +SRC=fpga/vectors/%
