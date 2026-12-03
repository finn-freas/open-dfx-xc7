#!/usr/bin/env bash
cd "$(dirname "$0")/.." || exit 2
ROOT=$PWD
BIN=build/nextpnr-build/negedge/nextpnr-himbaechel
KEEP=""
CHIPDB=${XDC5_CHIPDB:-build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin}
while [ $# -gt 0 ]; do
  case $1 in
    --bin) BIN=$2; shift 2;;
    --keep) KEEP=1; shift;;
    *) echo "unknown argument $1"; exit 2;;
  esac
done
OUT=build/xdc5/negcheck
PASS=0; FAIL=0
build() {
  local d=$1; shift
  local s=build/xdc5/synth/$d o=$OUT/$d
  mkdir -p $s $o
  LOG=$o/nextpnr.log; REP=$o/report.json
  [ -n "$KEEP" ] && [ -f $o/done ] && return 0
  rm -f $o/done
  if [ ! -s $s/$d.json ] || [ designs/xdc/$d/$d.v -nt $s/$d.json ]; then
    toolchain/oss-cad-suite/bin/yosys -q -p "read_verilog designs/xdc/$d/$d.v; synth_xilinx -flatten -abc9 -arch xc7 -top $d; write_json $s/$d.json.tmp" \
      > $s/yosys.log 2>&1 && mv $s/$d.json.tmp $s/$d.json || { echo "FAIL  $d: yosys (see $s/yosys.log)"; FAIL=$((FAIL+1)); return 1; }
  fi
  OFX_NEXTPNR_BIN=$ROOT/$BIN bash ofx/npwait.sh --chipdb $ROOT/$CHIPDB --device xc7a35tcsg324-1 --json $s/$d.json \
    -o xdc=$ROOT/designs/xdc/$d/$d.xdc --seed 1 --freq 100 --timing-allow-fail -o fasm=$o/$d.fasm \
    --report $REP --detailed-timing-report "$@" > $LOG 2>&1
  local rc=$?
  echo $rc > $o/done
  [ $rc = 0 ] || { echo "FAIL  $d: nextpnr rc=$rc (see $LOG)"; FAIL=$((FAIL+1)); return 1; }
}
pairs() { python3 flow/xdc5_tools/edge_pairs.py "$REP"; }
final() { awk '/^Info: Routing complete\./ {buf=""} {buf=buf $0 "\n"} END {printf "%s", buf}' "$LOG"; }
ok() { PASS=$((PASS+1)); echo "ok    $1"; }
no() { FAIL=$((FAIL+1)); echo "FAIL  $1"; echo "        $2"; }
has_pair() { if pairs | grep -q "^pair $2 -> $3:"; then ok "$1"; else no "$1" "no pair $2 -> $3 in $REP"; fi; }
no_pair() { if pairs | grep -q "^pair $2 -> $3:"; then no "$1" "unexpected pair $2 -> $3 in $REP"; else ok "$1"; fi; }
has_final() { if final | grep -Eq -- "$2"; then ok "$1"; else no "$1" "expected /$2/ in the final analysis of $LOG"; fi; }
hasnt() { if grep -Eq -- "$2" "$LOG"; then no "$1" "unexpected /$2/ in $LOG"; else ok "$1"; fi; }

for d in x_neg_pairs x_neg_bufg x_neg_inv; do
  build $d && {
    has_pair "$d: rising -> falling (half period)" posedge negedge
    has_pair "$d: falling -> falling (whole period)" negedge negedge
    has_pair "$d: falling -> rising (half period)" negedge posedge
    has_pair "$d: rising -> rising" posedge posedge
    has_final "$d: the half-period path sets the clock's Fmax" "Critical path report for clock .* \((posedge -> negedge|negedge -> posedge)\)"
  }
done
[ -f $OUT/x_neg_inv/done ] && { LOG=$OUT/x_neg_inv/nextpnr.log
  hasnt "x_neg_inv: the inverter is folded into the registers, its output is not a second clock" "Max frequency for clock +'nclk'|Clock net 'nclk' has no timing constraint"; }
build x_neg_none && {
  no_pair "x_neg_none (control): no falling-edge domain" posedge negedge
  no_pair "x_neg_none (control): no falling-edge domain" negedge posedge
}
build x_neg_bram -o hardblock-timing && {
  has_pair "x_neg_bram: address -> block RAM with an inverted clock is rising -> falling" posedge negedge
  has_final "x_neg_bram: the block RAM launches on the falling edge" "Critical path report for clock .* \(negedge -> posedge\)"
}
build x_neg_dsp -o hardblock-timing && {
  has_pair "x_neg_dsp: register -> DSP48E1 with an inverted clock is rising -> falling" posedge negedge
  has_final "x_neg_dsp: a half-period path sets the clock's Fmax" "Critical path report for clock .* \((posedge -> negedge|negedge -> posedge)\)"
}
echo
echo "negedge_check: $PASS passed, $FAIL failed"
[ $FAIL = 0 ]
