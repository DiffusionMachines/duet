#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mode=$1
suite=$2
case "$mode" in
    rtl|gates) : "${PDK_ROOT:?Set PDK_ROOT to the directory containing ihp-sg13cmos5l}" ;;
    fpga) ;;
    *) echo "Expected rtl, gates or fpga" >&2; exit 2 ;;
esac
export PYTHONDONTWRITEBYTECODE=1
out="../run/$mode/$suite"
mkdir -p "$out"
echo "$mode $suite"
if ! make -B MODE="$mode" SUITE="$suite" > "$out/run.log" 2>&1; then
    tail -25 "$out/run.log"
    exit 1
fi
grep 'TESTS=.*FAIL=0 SKIP=0' "$out/run.log"
if [[ ${TRACE:-0} == 1 ]]; then cp tb.fst "$out/tb.fst"; fi
