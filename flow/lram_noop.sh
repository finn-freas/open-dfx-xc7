#!/usr/bin/env bash
cd ~/open-dfx-xc7
NEWBIN=$1; NEWDB=$2; MODE=${3:-run}; shift 3 2>/dev/null
DESIGNS=${*:-blinky}
O=build/lram/noop
BASEBIN=build/lram/bin/nextpnr-base; BASEDB=build/chipdb-rcal-a6pd-cdi
REL="--placer static --placer-static-anchor-init 20 --placer-static-ip-wait 0.5 --placer-static-target-util 1.0 -o sa-refine=t0=0.01:quant=0.002:exp=8:rmin=3:pcent=0.6:site=750:tile=850:alpha=313:beta=1.235 -o lut-a6-perm -o lut6-first -o static-delay=816,40,40,18,18 -o hardblock-timing"
one() {
  local d=$1 cfg=$2 tag=$3 bin=$4 db=$5 out=$O/$1/$2/$3; mkdir -p $out
  [ -f $out/done ] && return 0
  local extra=""; [ $cfg = rel ] && extra="$REL"
  OFX_NEXTPNR_BIN=$PWD/$bin bash ofx/npwait.sh --chipdb $PWD/$db/chipdb-xc7a50t.bin \
    --device xc7a35tcsg324-1 --json build/openxc7/$d/xc7a35tcsg324-1_s1/$d.json -o xdc=$PWD/designs/$d/arty_a7_35t.xdc \
    --seed 1 --freq 100 --timing-allow-fail -o fasm=$out/$d.fasm --report $out/report.json $extra > $out/nextpnr.log 2>&1
  echo $? > $out/done
  echo "== $d $cfg $tag rc=$(cat $out/done)"
}
if [ "$MODE" = run ]; then
  for d in $DESIGNS; do for cfg in plain rel; do
    one $d $cfg base $BASEBIN $BASEDB &
    one $d $cfg new $NEWBIN $NEWDB &
    wait
  done; done
fi
for d in $DESIGNS; do for cfg in plain rel; do
  a=$O/$d/$cfg/base/$d.fasm; b=$O/$d/$cfg/new/$d.fasm
  if [ -s $a ] && [ -s $b ]; then
    n=$(diff <(grep -v '^#' $a) <(grep -v '^#' $b) | grep -c '^[<>]')
    t=$(diff <(grep -E 'Max frequency for|Max delay|Min delay' $O/$d/$cfg/base/nextpnr.log) <(grep -E 'Max frequency for|Max delay|Min delay' $O/$d/$cfg/new/nextpnr.log) | grep -c '^[<>]')
    echo "NOOP $d $cfg: FASM lines $(grep -vc '^#' $a), differing $n; timing report lines differing $t; rc $(cat $O/$d/$cfg/base/done)/$(cat $O/$d/$cfg/new/done)"
  else echo "NOOP $d $cfg: MISSING"; fi
done; done
