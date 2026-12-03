#!/usr/bin/env bash
cd ~/open-dfx-xc7
for d in x_fwdclk x_ddr_in; do
  O=build/lowlat/xdcrep/$d; mkdir -p $O
  toolchain/oss-cad-suite/bin/yosys -q -p "read_verilog designs/xdc/$d/$d.v; synth_xilinx -flatten -abc9 -arch xc7 -top $d; write_json $O/$d.json" > $O/yosys.log 2>&1
  OFX_NEXTPNR_BIN=$PWD/build/nextpnr-build/gtt/nextpnr-himbaechel bash ofx/npwait.sh --chipdb $PWD/build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin \
    --device xc7a35tcsg324-1 --json $O/$d.json -o xdc=$PWD/designs/xdc/$d/$d.xdc --seed 1 --freq 100 --timing-allow-fail \
    -o fasm=$O/$d.fasm --report $O/report.json "$@" > $O/nextpnr.log 2>&1
  echo "== $d rc=$?"
  grep -E "set_input_delay|set_output_delay|ck_fwd|generated|not timed|NOT|rxd|d_out" $O/nextpnr.log | sort -u | cut -c1-330 | head -12
done
