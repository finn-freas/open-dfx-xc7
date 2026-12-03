#!/usr/bin/env bash
cd ~/open-dfx-xc7
TAG=$1; BIN=$2; d=$3; shift 3
S=build/xdc5/synth/$d; O=build/xdc5/run/$TAG/$d; mkdir -p $S $O
[ -f $O/done ] && [ -z "$FORCE" ] && { echo "== $TAG $d (done) rc=$(cat $O/done)"; exit 0; }
if [ ! -s $S/$d.json ] || [ designs/xdc/$d/$d.v -nt $S/$d.json ]; then
  toolchain/oss-cad-suite/bin/yosys -q -p "read_verilog designs/xdc/$d/$d.v; synth_xilinx -flatten -abc9 -arch xc7 -top $d; write_json $S/$d.json.tmp" > $S/yosys.log 2>&1 && mv $S/$d.json.tmp $S/$d.json || { echo "== $d yosys FAILED"; exit 1; }
fi
rm -f $O/$d.fasm
OFX_NEXTPNR_BIN=$PWD/$BIN bash ofx/npwait.sh --chipdb $PWD/build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin \
  --device xc7a35tcsg324-1 --json $S/$d.json -o xdc=$PWD/designs/xdc/$d/$d.xdc --seed 1 --freq 100 --timing-allow-fail \
  -o fasm=$O/$d.fasm --report $O/report.json "$@" > $O/nextpnr.log 2>&1
rc=$?
echo $rc > $O/done
echo "== $TAG $d rc=$rc"
