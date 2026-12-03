#!/usr/bin/env bash
cd ~/open-dfx-xc7
TAG=$1; BIN=$2; CDB=$3; DD=$4; shift 4
d=$(basename $DD)
S=build/lram/synth/$d; O=build/lram/run/$TAG/$d; mkdir -p $S $O
[ -f $O/done ] && [ -z "$FORCE" ] && { echo "== $TAG $d (done) rc=$(cat $O/done)"; exit 0; }
if [ ! -s $S/$d.json ] || [ $DD/$d.v -nt $S/$d.json ]; then
  toolchain/oss-cad-suite/bin/yosys -q -p "read_verilog $DD/$d.v; synth_xilinx -flatten -abc9 -arch xc7 -top $d; write_json $S/$d.json.tmp" > $S/yosys.log 2>&1 && mv $S/$d.json.tmp $S/$d.json || { echo "== $d yosys FAILED"; exit 1; }
fi
rm -f $O/$d.fasm
OFX_NEXTPNR_BIN=$PWD/$BIN bash ofx/npwait.sh --chipdb $PWD/$CDB/chipdb-xc7a50t.bin \
  --device xc7a35tcsg324-1 --json $S/$d.json -o xdc=$PWD/$DD/$d.xdc --seed 1 --freq 100 --timing-allow-fail \
  -o fasm=$O/$d.fasm --report $O/report.json --detailed-timing-report "$@" > $O/nextpnr.log 2>&1
rc=$?
echo $rc > $O/done
echo "== $TAG $d rc=$rc"
