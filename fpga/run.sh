#!/bin/bash
# Local simulation only. Does not start cloud resources.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p run
iverilog -g2012 -DDUET_FPGA -s tb -o run/bridge.vvp src/*.v fpga/*.sv
if [ "$#" == 0 ]; then set -- $(awk '{print $1}' fpga/vectors/index.txt); fi
for name in "$@";do
    test -s "fpga/vectors/$name.stim" && test -s "fpga/vectors/$name.expect" || exit 1
    vvp run/bridge.vvp +SRC="fpga/vectors/$name"
done
