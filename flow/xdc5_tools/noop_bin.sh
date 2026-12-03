#!/usr/bin/env bash
cd ~/open-dfx-xc7
TAG=$1; BIN=$2; REF=${3:-base}
O=build/xdc5/noop
REL="--placer static --placer-static-anchor-init 20 --placer-static-ip-wait 0.5 --placer-static-target-util 1.0 -o sa-refine=t0=0.01:quant=0.002:exp=8:rmin=3:pcent=0.6:site=750:tile=850:alpha=313:beta=1.235 -o lut-a6-perm -o lut6-first -o static-delay=816,40,40,18,18 -o hardblock-timing"
for d in blinky rv_soc; do for cfg in plain rel; do
  out=$O/$d/$cfg/$TAG; mkdir -p $out
  if [ ! -f $out/done ]; then
    extra=""; [ $cfg = rel ] && extra="$REL"
    OFX_NEXTPNR_BIN=$PWD/$BIN bash ofx/npwait.sh --chipdb $PWD/build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin \
      --device xc7a35tcsg324-1 --json build/openxc7/$d/xc7a35tcsg324-1_s1/$d.json -o xdc=$PWD/designs/$d/arty_a7_35t.xdc \
      --seed 1 --freq 100 --timing-allow-fail -o fasm=$out/$d.fasm --report $out/report.json $extra > $out/nextpnr.log 2>&1
    echo $? > $out/done
  fi
  a=$O/$d/$cfg/$REF/$d.fasm; b=$out/$d.fasm
  n=$(diff <(tail -n +2 $a) <(tail -n +2 $b) | grep -c '^[<>]')
  t=$(diff <(grep -E 'Max frequency for|Max delay|Min delay' $O/$d/$cfg/$REF/nextpnr.log) <(grep -E 'Max frequency for|Max delay|Min delay' $out/nextpnr.log) | grep -c '^[<>]')
  echo "NOOP $TAG vs $REF $d $cfg: FASM lines $(wc -l < $a), differing after line 1: $n; timing report lines differing $t; rc $(cat $out/done)"
done; done
