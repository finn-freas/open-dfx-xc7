#!/usr/bin/env bash
cd ~/open-dfx-xc7
REF=${1:-build/xdc5/bin/nextpnr-final}; NEW=${2:-build/xdc5/bin/nextpnr-neg2}
O=build/xdc5/noop43
REL="--placer static --placer-static-anchor-init 20 --placer-static-ip-wait 0.5 --placer-static-target-util 1.0 -o sa-refine=t0=0.01:quant=0.002:exp=8:rmin=3:pcent=0.6:site=750:tile=850:alpha=313:beta=1.235 -o lut-a6-perm -o lut6-first -o static-delay=816,40,40,18,18 -o hardblock-timing"
declare -A JSON XDC
JSON[blinky]=build/openxc7/blinky/xc7a35tcsg324-1_s1/blinky.json; XDC[blinky]=designs/blinky/arty_a7_35t.xdc
JSON[rv_soc]=build/openxc7/rv_soc/xc7a35tcsg324-1_s1/rv_soc.json; XDC[rv_soc]=designs/rv_soc/arty_a7_35t.xdc
JSON[rv_mul]=$(ls -t build/qor/synth/rv_mul/*/qor_rv_mul.json | head -1); XDC[rv_mul]=build/qor/src/rv_mul_p5/constraints.xdc
JSON[hft_tick]=$(ls -t build/qor/synth/hft_tick/*/hft_tick.json | head -1); XDC[hft_tick]=build/qor/src/hft_tick_p4/constraints.xdc
one() {
  local d=$1 out=$O/$1/$2; mkdir -p $out
  [ -f $out/done ] && return 0
  OFX_NEXTPNR_BIN=$PWD/$3 bash ofx/npwait.sh --chipdb $PWD/build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin \
    --device xc7a35tcsg324-1 --json ${JSON[$d]} -o xdc=$PWD/${XDC[$d]} --seed 1 --freq 100 --timing-allow-fail \
    -o fasm=$out/$d.fasm --report $out/report.json $REL > $out/nextpnr.log 2>&1
  echo $? > $out/done
}
for d in blinky rv_soc rv_mul hft_tick; do
  one $d ref $REF & one $d new $NEW & wait
  a=$O/$d/ref/$d.fasm; b=$O/$d/new/$d.fasm
  n=$(diff <(tail -n +2 $a) <(tail -n +2 $b) | grep -c '^[<>]')
  t=$(diff <(grep -E 'Max frequency for|Max delay|Min delay|Hold' $O/$d/ref/nextpnr.log) <(grep -E 'Max frequency for|Max delay|Min delay|Hold' $O/$d/new/nextpnr.log) | grep -c '^[<>]')
  echo "NOOP43 $d: netlist ${JSON[$d]}; FASM lines $(wc -l < $a), differing after line 1: $n; timing report lines differing $t; rc $(cat $O/$d/ref/done)/$(cat $O/$d/new/done); $(grep -E 'Max frequency for clock' $O/$d/new/nextpnr.log | tail -1 | cut -c1-110)"
done
