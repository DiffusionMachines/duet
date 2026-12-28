# Layout

The [routed files](../gds) target IHP SG13CMOS5L. The [GitHub workflow](../.github/workflows/gds.yaml) checks the file hashes, packages the layout with Tiny Tapeout’s custom GDS action and runs precheck.

## Rebuild

Use a clean checkout with LibreLane 3.1.0, Docker, KLayout’s Python module and the [recorded PDK](../gds/pdk.json). Set `PDK_ROOT` to the directory containing `ihp-sg13cmos5l`. Run from the repository root. The hardening target temporarily links the [power routing plugin](../layout/librelane_plugin_sram_pdn.py) into the working directory so LibreLane can discover it inside Docker.

```sh
export PDK=ihp-sg13cmos5l
git clone https://github.com/TinyTapeout/tt-support-tools.git tt
git -C tt checkout 18d837117bb87eb958fb0bd8702b498aed1652f7
python3 verification/layout/check_sram.py "$PDK_ROOT/$PDK"
python3 tt/tt_tool.py --pdk "$PDK" --create-user-config
make harden
python3 tt/tt_tool.py --pdk "$PDK" --create-tt-submission
mkdir -p tt/precheck/reports
python3 tt/precheck/precheck.py --gds "$PWD/tt_submission/tt_um_duet_proto.gds" --tech "$PDK"
```

The build writes to `tt_submission/`. [Layout checks](../verification/layout) read the committed GDS from `gds/`. Run `python3 verification/layout/inspect_gds.py` to check SRAM power. The wire comparison and transistor count scripts take the PDK directory and a matching uncompressed routed DEF as arguments.

## License and attribution

Duet is distributed under the [Apache License, Version 2.0](../LICENSE).

Tiny Tapeout provided the IHP Verilog template and [SRAM integration example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example). The [power stripe code](../layout/odb_stripes.py) and LibreLane plugin derive from that example and [Ken Pettit’s PRISM design](https://github.com/kdp1965/ihp-um-janestreet-prism).

The layout includes [IHP Open PDK](https://github.com/IHP-GmbH/IHP-Open-PDK) cells. The [SRAM check](../verification/layout/check_sram.py) opens verified gaps in the Metal4 obstructions of a local LEF copy, retaining the IHP PDK Authors’ notice. The memory GDS is unchanged.
