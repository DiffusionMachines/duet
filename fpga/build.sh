#!/bin/bash
# Run as an unprivileged user on AWS FPGA Developer AMI, Rocky Linux, Vivado 2025.2.
cd "$(dirname "$0")"
here=$PWD
date -u
df -h / 
if ! command -v vivado >/dev/null; then
   for envfile in /opt/Xilinx/2025.2/Vivado/settings64.sh /opt/Xilinx/Vivado/2025.2/settings64.sh /opt/AMD/2025.2/Vivado/settings64.sh $(find /opt /tools /data /home/rocky -name settings64.sh -path '*Vivado*' 2>/dev/null | head -5);do
     if [ -f "$envfile" ]; then source "$envfile";break;fi
   done
fi
command -v vivado || { ls -l /opt; find / -name vivado -type f 2>/dev/null |head; exit 2; }
vivado -version | head -4
git lfs version || exit 3
rev=c0671419010779e0ebcc136987ba2c8fd167b063
mkdir -p kit; cd kit
git init -q
git remote add origin https://github.com/aws/aws-fpga.git
git fetch -q --depth 1 origin "$rev" && git checkout -q FETCH_HEAD || exit 4
export GIT_TERMINAL_PROMPT=0
export CL_DIR=$PWD/hdk/cl/examples/cl_demo/cl_axil_reg_access
source hdk_setup.sh || exit 5
cd "$here"
for exe in python3.12 python3.11 python3.9 python3.8 python3; do
 if command -v "$exe" >/dev/null && "$exe" -c 'import sys;assert sys.version_info>=(3,7)' 2>/dev/null;then break;fi
done
"$exe" --version
"$exe" integrate.py "$CL_DIR" || exit 6
cd "$CL_DIR/build/scripts"
"$exe" -u aws_build_dcp_from_cl.py --cl cl_axil_reg_access
rc=$?
for rpt in "$CL_DIR"/build/reports/*post_route_timing.rpt; do
  if [ -f "$rpt" ]; then
    grep -E '^(Slack|  Source:|  Destination:|  Path Group:|  Requirement:)' "$rpt" | head -60
  fi
done
test "$rc" -eq 0 || exit 7
cd "$CL_DIR/build/checkpoints"
ls -l
cp *.Developer_CL.tar "$here/out.tar" || exit 8
sha256sum "$here/out.tar"
