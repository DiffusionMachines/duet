#!/bin/bash
# Run on a fresh F2.6xlarge with a private Duet AGFI in slot zero.
cd "$(dirname "$0")"
here=$PWD
agfi=$1
[[ "$agfi" =~ ^agfi-[0-9a-f]+$ ]] || exit 12
date -u
uname -rm
mkdir -p kit result
cd kit
git init -q
git remote add origin https://github.com/aws/aws-fpga.git
git fetch -q --depth 1 origin c0671419010779e0ebcc136987ba2c8fd167b063 && git checkout -q FETCH_HEAD || exit 13
source shared/bin/set_common_functions.sh || exit 15
source shared/bin/set_common_env_vars.sh || exit 16
bash "$SDK_DIR/sdk_install.sh" || exit 17
cd "$here"
gcc -DCONFIG_LOGLEVEL=4 -O2 -std=gnu11 -Wall -I"$SDK_DIR/userspace/include" run.c -L"$SDK_DIR/userspace/lib/so" -lfpga_mgmt -o run || exit 18
sudo fpga-describe-local-image -S 0 -H
sudo fpga-load-local-image -S 0 -I "$agfi" || exit 19
sudo fpga-describe-local-image -S 0 -H | tee result/slot.txt
grep -q "$agfi" result/slot.txt || exit 20
set -o pipefail
sudo env LD_LIBRARY_PATH="$SDK_DIR/userspace/lib/so" ./run 2>&1 |tee result/test.log
rc=$?
sudo fpga-describe-local-image -S 0 -H -M > result/metrics.txt 2>&1 || true
tar cf out.tar result
echo "Duet test exit=$rc"
# Upload captures even if golden comparison failed. The caller checks the PASS marker independently.
test -s out.tar
