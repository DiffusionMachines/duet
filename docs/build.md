# Reproducing Duet

## Local tests

Run commands from the repository root. `make check` uses Python 3.10+ and the standard library. It checks the archived results and runs the assembler, image and CAN tests. It does not launch simulation or AWS jobs.

Fresh simulations require GNU Make, Icarus Verilog and cocotb. The recorded runs used Icarus 14 and cocotb 2.1.0.dev0+41564633 from OSS CAD Suite. With a separate Icarus installation, the Python dependencies are in [test/requirements.txt](../test/requirements.txt). The FPGA memory model works without a PDK.

```sh
make MODE=fpga test_nine     # UART relay and full-duplex SPI
make -j4 fpga                # all suites with inferred memories
make replay                  # FPGA wrapper and recorded inputs, in Icarus
```

For the IHP SRAM and gate models, `PDK_ROOT` must contain the `ihp-sg13cmos5l` directory from the [recorded PDK revision](../gds/pdk.json).

```sh
export PDK=ihp-sg13cmos5l
make -j4 rtl
make -j4 gates
bash verification/gate_replay.sh
```

A single suite uses the module name, for example `make MODE=rtl test_boot`. A single run with `TRACE=1` also records a waveform. Logs go to `run/<model>/<suite>/`. [FPGA traces](../fpga) contain the inputs, expected responses and measured captures. Run `python3 -B -m fpga.verify fpga/vectors fpga/results` to check the captures independently. The build and runtime scripts there target an isolated FPGA development machine. Local checks use only the saved data.

## Layout

The [GDS, LEF and gate netlist](../gds) come from one LibreLane 3.1.0 run. The [GitHub workflow](../.github/workflows/gds.yaml) packages them with the Tiny Tapeout custom GDS action and runs the shuttle precheck. It does not rebuild the layout from RTL.

The following checks use the KLayout Python module and the same PDK. The first rebuilds the project-local SRAM abstract from the library GDS and LEF. The second checks rail connectivity and compares extracted metal against the saved routed DEF.

```sh
python3 verification/check_sram.py "$PDK_ROOT/$PDK"
python3 verification/inspect_gds.py
python3 verification/compare_wires.py "$PDK_ROOT/$PDK"
python3 verification/count_devices.py "$PDK_ROOT/$PDK"
```

To harden from source, use a fresh Git checkout with Docker, LibreLane and the Tiny Tapeout dependencies installed. The original run used [tt-support-tools](https://github.com/TinyTapeout/tt-support-tools/tree/18d837117bb87eb958fb0bd8702b498aed1652f7) at the revision below. The power stripe plugin loads from the repository root.

```sh
git clone https://github.com/TinyTapeout/tt-support-tools.git tt
git -C tt checkout 18d837117bb87eb958fb0bd8702b498aed1652f7
python3 verification/check_sram.py "$PDK_ROOT/$PDK"
python3 tt/tt_tool.py --pdk "$PDK" --create-user-config
python3 tt/tt_tool.py --pdk "$PDK" --harden
python3 tt/tt_tool.py --pdk "$PDK" --create-tt-submission
mkdir -p tt/precheck/reports
python3 tt/precheck/precheck.py --gds "$PWD/tt_submission/tt_um_duet_proto.gds" --tech "$PDK"
```

New outputs go to `tt_submission/`. The gate tests and metal comparison read the committed files in `gds/`. For a new layout, use a separate checkout with its matching gate netlist, layout and compressed DEF from `runs/wokwi/final/def/`. The saved hashes identify the original build.
