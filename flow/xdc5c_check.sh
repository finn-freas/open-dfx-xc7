#!/usr/bin/env bash
cd "${XDC5B_ROOT:-$(dirname "$0")/..}" || exit 2
ROOT=$PWD
BIN=""; KEEP=""
BASE=${XDC5C_BASE:-$HOME/open-dfx-xc7/build/holdarc/bin/nextpnr-ch2}
NPARGS=()
CHIPDB=${XDC5_CHIPDB:-build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin}
while [ $# -gt 0 ]; do
  case $1 in
    --bin) BIN=$2; shift 2;;
    --keep) KEEP=1; shift;;
    --base) BASE=$2; shift 2;;
    *) echo "unknown argument $1"; exit 2;;
  esac
done
[ -n "$BIN" ] || { echo "usage: xdc5c_check.sh --bin NEXTPNR [--keep]"; exit 2; }
DES=${XDC5B_DESIGNS:-designs/xdc}
OUT=build/xdc5c/check
PASS=0; FAIL=0

build() {
  local d=$1 tag=$2; shift 2
  local s=build/xdc5c/synth/$d o=$OUT/$tag/$d
  [ "$BIN" = "$BASE" ] && o=$OUT/$tag-base/$d
  mkdir -p $s $o
  LOG=$o/nextpnr.log
  [ -n "$KEEP" ] && [ -f $o/done ] && return 0
  rm -f $o/done
  if [ ! -s $s/$d.json ] || [ $DES/$d/$d.v -nt $s/$d.json ]; then
    toolchain/oss-cad-suite/bin/yosys -q -p "read_verilog $DES/$d/$d.v; synth_xilinx -flatten -abc9 -arch xc7 -top $d; write_json $s/$d.json.tmp" \
      > $s/yosys.log 2>&1 && mv $s/$d.json.tmp $s/$d.json || { echo "FAIL  $d: yosys (see $s/yosys.log)"; FAIL=$((FAIL+1)); return 1; }
  fi
  local j0=()
  grep -aq "system-jitter" "$BIN" && j0=(-o system-jitter=0)
  OFX_MAX_NEXTPNR=2 OFX_NEXTPNR_BIN=$(readlink -f $BIN) bash ofx/npwait.sh --chipdb $(readlink -f $CHIPDB) --device xc7a35tcsg324-1 --json $s/$d.json \
    -o xdc=$(readlink -f ${XDC:-$DES/$d/$d.xdc}) --seed 1 --freq 100 --timing-allow-fail -o fasm=$o/$d.fasm "${j0[@]}" "${NPARGS[@]}" "$@" > $LOG 2>&1
  local rc=$?
  echo $rc > $o/done
  [ $rc = 0 ] || { echo "FAIL  $d: nextpnr rc=$rc (see $LOG)"; FAIL=$((FAIL+1)); return 1; }
}
build_base() {
  local save=$BIN; BIN=$BASE; build "$@"; local rc=$?; BIN=$save; return $rc
}
variant() {
  local d=$1 tag=$2 drop=$3; shift 3
  mkdir -p $OUT/$tag/$d
  grep -Ev "$drop" $DES/$d/$d.xdc > $OUT/$tag/$d/variant.xdc
  local l; for l in "$@"; do echo "$l" >> $OUT/$tag/$d/variant.xdc; done
  XDC=$OUT/$tag/$d/variant.xdc build $d $tag
}
final() { awk '/^Info: Routing complete\./ {buf=""} {buf=buf $0 "\n"} END {printf "%s", buf}' "$LOG"; }
ok()   { PASS=$((PASS+1)); echo "ok    $1"; }
bad()  { FAIL=$((FAIL+1)); echo "FAIL  $1"; [ -n "$2" ] && echo "        $2"; }
has_final() {
  if final | grep -Eq -- "$2"; then ok "$1"; else bad "$1" "expected /$2/ in the final analysis of $LOG"; fi
}
hasnt_log() {
  if grep -Eq -- "$2" "$LOG"; then bad "$1" "unexpected /$2/ in $LOG"; else ok "$1"; fi
}
has_log() {
  if grep -Eq -- "$2" "$LOG"; then ok "$1"; else bad "$1" "expected /$2/ in $LOG"; fi
}
hold_req() { final | grep -E "Min delay \(hold\) for posedge $1 +-> posedge $2" | tail -n 1 | sed -E 's/.*at requirement ([-0-9.]+) ns.*/\1/'; }
hold_shift() {
  local v
  v=$(grep -E "set_multicycle_path moves the hold check of '$1' -> '$2' by" "$LOG" | tail -n 1 | sed -E 's/.* by ([-+0-9.]+) ns.*/\1/')
  echo "${v:-0}"
}
near() { awk -v a="$1" -v b="$2" -v t="$3" 'BEGIN{d=a-b; if (d<0) d=-d; exit !(d <= t)}'; }
case_hold() {
  local d=$1 a=$2 b=$3 want=$4 s r base
  base=$BASE_H12; [ $a = c2 ] && base=$BASE_H21
  s=$(hold_shift $a $b); r=$(hold_req $a $b)
  if near "$s" "$want" 0.001; then ok "$d: shift $s ns ($a -> $b)"; else bad "$d: shift of $a -> $b is $s ns, reference $want" ""; fi
  if [ -n "$r" ] && near "$r" "$(awk -v w="$want" -v b="$base" 'BEGIN{print w + b}')" 0.0051; then
    ok "$d: hold requirement $r ns ($a -> $b)"
  else bad "$d: hold requirement of $a -> $b is '$r' ns, expected the shift $want on the control's $base" ""; fi
}

FROM1="-from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]"
FROM2="-from [get_clocks c2_mmcm] -to [get_clocks c1_mmcm]"
build x_mcp_xnone ctl && {
  BASE_H12=$(hold_req c1 c2); BASE_H21=$(hold_req c2 c1)
  [ -n "$BASE_H12" ] && [ -n "$BASE_H21" ] && ok "control (no multicycle): hold requirements c1 -> c2 $BASE_H12 ns, c2 -> c1 $BASE_H21 ns" || bad "control: no hold lines for the two clock pairs" ""
  BASE_H12=${BASE_H12:-0}; BASE_H21=${BASE_H21:-0}
}
run_case() {
  local sf=$1 hf=$2 w12=$3 w21=$4 tag=h_${1}_${2}
  local lines=("set_multicycle_path 2 -setup -$sf $FROM1" "set_multicycle_path 2 -setup -$sf $FROM2")
  case $hf in
    none) ;;
    bare)  lines+=("set_multicycle_path 1 -hold $FROM1" "set_multicycle_path 1 -hold $FROM2");;
    start) lines+=("set_multicycle_path 1 -hold -start $FROM1" "set_multicycle_path 1 -hold -start $FROM2");;
    end)   lines+=("set_multicycle_path 1 -hold -end $FROM1" "set_multicycle_path 1 -hold -end $FROM2");;
  esac
  variant x_mcp_start $tag "set_multicycle_path" "${lines[@]}" && {
    case_hold "setup -$sf, hold $hf" c1 c2 $w12
    case_hold "setup -$sf, hold $hf" c2 c1 $w21
    hasnt_log "setup -$sf, hold $hf: no hold warning" "has no -hold"
  }
}
run_case start none 10 5
run_case start bare 0 0
run_case start start 0 0
run_case start end 5 -5
run_case end none 5 10
run_case end bare -5 5
run_case end start -5 5
run_case end end 0 0

variant x_mcp_start holdalone "set_multicycle_path" "set_multicycle_path 1 -hold -start $FROM1" "set_multicycle_path 1 -hold -start $FROM2" && {
  case_hold "hold 1 -start alone" c1 c2 -10
  case_hold "hold 1 -start alone" c2 c1 -5
}
variant x_mcp_start holdaloneend "set_multicycle_path" "set_multicycle_path 1 -hold -end $FROM1" "set_multicycle_path 1 -hold -end $FROM2" && {
  case_hold "hold 1 -end alone" c1 c2 -5
  case_hold "hold 1 -end alone" c2 c1 -10
}
variant x_mcp_start holdfirst "set_multicycle_path" "set_multicycle_path 1 -hold -end $FROM1" "set_multicycle_path 1 -hold -end $FROM2" \
  "set_multicycle_path 2 -setup -end $FROM1" "set_multicycle_path 2 -setup -end $FROM2" && {
  case_hold "hold line first, setup -end 2 / hold -end 1" c1 c2 0
  case_hold "hold line first, setup -end 2 / hold -end 1" c2 c1 0
}
variant x_mcp_start1 cellsnone "set_multicycle_path" "set_multicycle_path 2 -setup -from [get_cells {s_reg[*]}] -to [get_cells {dq_reg[*]}]" && {
  has_log "cell selectors, -setup 2 alone: the hold check moves by one period (10 ns)" "set_multicycle_path moves the hold check of '[^']+' -> '[^']+' by \+10\.000 ns"
}
variant x_mcp_start1 cellshold "set_multicycle_path" "set_multicycle_path 2 -setup -from [get_cells {s_reg[*]}] -to [get_cells {dq_reg[*]}]" \
  "set_multicycle_path 1 -hold -from [get_cells {s_reg[*]}] -to [get_cells {dq_reg[*]}]" && {
  hasnt_log "cell selectors, -setup 2 with -hold 1: hold stays where it was" "moves the hold check"
  hasnt_log "... and no warning" "has no -hold"
}
variant x_mcp_start1 legacynone "set_multicycle_path" "set_multicycle_path 2 -setup -to [get_cells {dq_reg[*]}]" && {
  has_log "-to cells only, -setup 2 alone: warning-free" "set_multicycle_path: setup multicycle 2 tagged"
  hasnt_log "... and no hold warning" "has no -hold"
}

variant x_port_min mm "^set_(false_path|multicycle_path|max_delay|min_delay)" \
  "set_min_delay 0.500 -from [get_ports {sw[2]}]" "set_max_delay 3.000 -from [get_ports {sw[2]}]" && {
  has_final "min and max delay from one port: the max delay is applied (setup requirement 3.00 ns)" "Max delay for set_max_delay \(line [0-9]+\) .* at requirement 3\.00 ns"
  has_final "... and the min delay (hold requirement 0.50 ns)" "Min delay \(set_min_delay \(line [0-9]+\)\) .* at requirement 0\.50 ns"
  hasnt_log "... without a not-applied warning" "NOT applied"
}
variant x_port_min mm2 "^set_(false_path|multicycle_path|max_delay|min_delay)" \
  "set_min_delay 0.500 -from [get_ports {sw[0]}]" "set_max_delay 5.000 -from [get_ports {sw[0]}] -to [get_ports {y[0]}]" && {
  has_final "min delay -from sw[0] and max delay sw[0] -> y[0]: setup requirement 5.00 ns" "Max delay for set_max_delay \(line [0-9]+\) .* at requirement 5\.00 ns"
  has_final "... and hold requirement 0.50 ns" "Min delay \(set_min_delay \(line [0-9]+\)\) .* at requirement 0\.50 ns"
  hasnt_log "... without a not-applied warning" "NOT applied"
}
variant x_port_min mmto "^set_(false_path|multicycle_path|max_delay|min_delay)" \
  "set_min_delay 1.000 -to [get_ports {led[1]}]" "set_max_delay 6.000 -to [get_ports {led[1]}]" && {
  has_final "min and max delay to one port: the max delay is applied (requirement 6.00 ns)" "Max delay for set_max_delay \(line [0-9]+\) .* at requirement 6\.00 ns"
  has_final "... and the min delay (requirement 1.00 ns)" "Min delay \(set_min_delay \(line [0-9]+\)\) .*led_1.* at requirement 1\.00 ns"
  hasnt_log "... without a not-applied warning" "NOT applied"
}
variant x_port_min twomax "^set_(false_path|multicycle_path|max_delay|min_delay)" \
  "set_max_delay 5.000 -from [get_ports {sw[0]}] -to [get_ports {y[0]}]" "set_max_delay 4.000 -from [get_ports {sw[0]}] -to [get_ports {y[0]}]" && {
  has_log "two max delays on one port: the second is not applied, as before" "set_max_delay \(line [0-9]+\): 1 of its 1 -from cell\(s\) are taken by set_max_delay \(line [0-9]+\), and a path takes one exception, so it is NOT applied"
}
variant x_port_min twomin "^set_(false_path|multicycle_path|max_delay|min_delay)" \
  "set_min_delay 0.500 -from [get_ports {sw[0]}]" "set_min_delay 0.700 -from [get_ports {sw[0]}]" && {
  has_log "two min delays on one port: the second is not applied" "set_min_delay \(line [0-9]+\): 1 of its 1 -from cell\(s\) are taken by set_min_delay \(line [0-9]+\), and a path takes one exception, so it is NOT applied"
}

NPARGS=(-o hold-model -o hold-fix)
SETUP1="set_multicycle_path 2 -setup -from [get_cells {s_reg[*]}] -to [get_cells {dq_reg[*]}]"
if variant x_mcp_start1 shiftfix "set_multicycle_path" "$SETUP1"; then
  ok "setup-only multicycle with hold-model and hold-fix: the build completes (rc 0)"
  has_log "... the shift is logged" "set_multicycle_path moves the hold check of '[^']+' -> '[^']+' by \+10\.000 ns"
  has_log "... the violations it makes are one warning with the count, the worst slack and the advice" "[0-9]+ hold violation\(s\) exist only because set_multicycle_path 2 \(line [0-9]+\) moves the hold check 10\.000 ns later \(worst slack -?[0-9.]+ ns\).*Add the matching 'set_multicycle_path <N-1> -hold'"
  has_log "... and are listed as violations in the timing report" "Hold/min time violation for path .* \(only because of the multicycle shift"
  hasnt_log "... no detour and no buffer is spent on them" "Hold-fix summary: .* [1-9][0-9]* detour|Hold-fix summary: .* [1-9][0-9]* buffer"
  hasnt_log "... and no hold violation remains after hold-fix" "remain after hold-fix"
  if build_base x_mcp_start1 shiftfix; then
    if diff -q <(grep -v '^#' $OUT/shiftfix/x_mcp_start1/x_mcp_start1.fasm) <(grep -v '^#' $OUT/shiftfix-base/x_mcp_start1/x_mcp_start1.fasm) > /dev/null; then
      ok "... and the FASM is that of the base binary (routing unchanged)"
    else bad "FASM differs from the base binary" ""; fi
  else bad "the base binary does not complete this build (is $BASE the base?)" ""; fi
else bad "setup-only multicycle with hold-model and hold-fix: the build fails" ""; fi
NPARGS=()

variant x_mcp_start1 bracesless "set_multicycle_path" "$SETUP1" \
  "set_multicycle_path 1 -hold -from [get_cells s_reg[*]] -to [get_cells dq_reg[*]]" && {
  has_log "a hold line written without braces pairs with its setup line (by what the selectors name)" "set_multicycle_path 1 -hold \(line [0-9]+\): the same paths as set_multicycle_path 2 \(line [0-9]+\), so they are one exception"
  hasnt_log "... no shift" "moves the hold check"
  hasnt_log "... no not-applied warning" "NOT applied"
  hasnt_log "... no violation from a shift" "exist only because"
}
variant x_mcp_start1 partial "set_multicycle_path" "$SETUP1" \
  "set_multicycle_path 1 -hold -from [get_cells {s_reg[*]}] -to [get_cells {dq_reg[15]}]" && {
  has_log "a hold line on part of the end cells: the setup line is split" "in part \(the hold line takes only its end cells\)"
  has_log "... the rest keeps the shift of one period" "set_multicycle_path moves the hold check of '[^']+' -> '[^']+' by \+10\.000 ns"
  hasnt_log "... no not-applied warning" "NOT applied"
}
variant x_mcp_start1 legacybraces "set_multicycle_path" "set_multicycle_path 2 -setup -to [get_cells {dq_reg[*]}]" \
  "set_multicycle_path 1 -hold -to [get_cells dq_reg[*]]" && {
  hasnt_log "-to-only setup line with a hold line written otherwise: no hold-shift warning" "exist only because"
}

variant x_mcp_start legacysummary "set_multicycle_path" "set_multicycle_path 2 -setup -to [get_cells {bq_reg[*]}]" && {
  r=$(hold_req c1 c2)
  if [ -n "$r" ] && near "$r" "$(awk -v b="$BASE_H12" 'BEGIN{print b + 5}')" 0.0051; then
    ok "-to cells only, -setup 2: the c1 -> c2 hold summary line has requirement $r ns (control $BASE_H12 + 5)"
  else bad "-to cells only, -setup 2: hold summary requirement '$r' ns, expected the control's $BASE_H12 + 5" ""; fi
}

variant x_port_min sidewarn "^set_(false_path|multicycle_path|max_delay|min_delay)" \
  "set_multicycle_path 2 -setup -to [get_ports {led[0]}]" "set_min_delay 0.500 -to [get_ports {led[0]}]" && {
  has_log "setup multicycle and min delay on one endpoint: the warning names the hold side" "set_multicycle_path 2 \(line [0-9]+\): 1 of its 1 -to cell\(s\) are taken by set_min_delay \(line [0-9]+\) on its hold side, so that side is NOT applied to the paths to them; its setup side applies"
  has_final "... and its setup side applies (requirement 20.00 ns)" "Max delay for set_multicycle_path 2 \(line [0-9]+\) .* at requirement 20\.00 ns"
}

echo
echo "xdc5c_check: $PASS passed, $FAIL failed"
[ $FAIL = 0 ]
