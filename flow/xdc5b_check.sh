#!/usr/bin/env bash
cd "${XDC5B_ROOT:-$(dirname "$0")/..}" || exit 2
ROOT=$PWD
BIN=""; KEEP=""
CHIPDB=${XDC5_CHIPDB:-build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin}
while [ $# -gt 0 ]; do
  case $1 in
    --bin) BIN=$2; shift 2;;
    --keep) KEEP=1; shift;;
    *) echo "unknown argument $1"; exit 2;;
  esac
done
[ -n "$BIN" ] || { echo "usage: xdc5b_check.sh --bin NEXTPNR [--keep]"; exit 2; }
DES=${XDC5B_DESIGNS:-designs/xdc}
OUT=build/xdc5b/check
PASS=0; FAIL=0

build() {
  local d=$1 tag=$2; shift 2
  local s=build/xdc5b/synth/$d o=$OUT/$tag/$d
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
  OFX_NEXTPNR_BIN=$(readlink -f $BIN) bash ofx/npwait.sh --chipdb $(readlink -f $CHIPDB) --device xc7a35tcsg324-1 --json $s/$d.json \
    -o xdc=$(readlink -f ${XDC:-$DES/$d/$d.xdc}) --seed 1 --freq 100 --timing-allow-fail -o fasm=$o/$d.fasm "${j0[@]}" "$@" > $LOG 2>&1
  local rc=$?
  echo $rc > $o/done
  [ $rc = 0 ] || { echo "FAIL  $d: nextpnr rc=$rc (see $LOG)"; FAIL=$((FAIL+1)); return 1; }
}
variant() {
  local d=$1 tag=$2 drop=$3; shift 3
  mkdir -p $OUT/$tag/$d
  grep -Ev "$drop" $DES/$d/$d.xdc > $OUT/$tag/$d/variant.xdc
  local l; for l in "$@"; do echo "$l" >> $OUT/$tag/$d/variant.xdc; done
  XDC=$OUT/$tag/$d/variant.xdc build $d $tag
}
final() { awk '/^Info: Routing complete\./ {buf=""} {buf=buf $0 "\n"} END {printf "%s", buf}' "$LOG"; }
has() {
  if grep -Eq -- "$2" "$LOG"; then PASS=$((PASS+1)); echo "ok    $1"; else FAIL=$((FAIL+1)); echo "FAIL  $1"; echo "        expected /$2/ in $LOG"; fi
}
has_final() {
  if final | grep -Eq -- "$2"; then PASS=$((PASS+1)); echo "ok    $1"; else FAIL=$((FAIL+1)); echo "FAIL  $1"; echo "        expected /$2/ in the final analysis of $LOG"; fi
}
hasnt() {
  if grep -Eq -- "$2" "$LOG"; then FAIL=$((FAIL+1)); echo "FAIL  $1"; echo "        unexpected /$2/ in $LOG"; else PASS=$((PASS+1)); echo "ok    $1"; fi
}
hasnt_final() {
  if final | grep -Eq -- "$2"; then FAIL=$((FAIL+1)); echo "FAIL  $1"; echo "        unexpected /$2/ in the final analysis of $LOG"; else PASS=$((PASS+1)); echo "ok    $1"; fi
}
fmax() { final | grep -m1 "Max frequency for clock" | sed 's/.*: \([0-9.]*\) MHz.*/\1/'; }
cmp_ge() {
  if awk -v a="$2" -v b="$3" 'BEGIN{exit !(a > b)}'; then PASS=$((PASS+1)); echo "ok    $1 ($2 > $3 MHz)"; else FAIL=$((FAIL+1)); echo "FAIL  $1 ($2 not above $3 MHz)"; fi
}
cmp_eq() {
  if [ "$2" = "$3" ]; then PASS=$((PASS+1)); echo "ok    $1 ($2 = $3 MHz)"; else FAIL=$((FAIL+1)); echo "FAIL  $1 ($2 differs from $3 MHz)"; fi
}
crit_from() {
  if final | awk '/Critical path report for clock/ {on=1} on && /routing/ {print; exit}' | grep -Eq -- "$2"; then
    PASS=$((PASS+1)); echo "ok    $1"; else FAIL=$((FAIL+1)); echo "FAIL  $1"; fi
}

build x_thru_none new && {
  F_NONE=$(fmax)
  crit_from "x_thru_none (control): the worst path starts at the register s" "Net s\["
}
build x_thru_fp new && {
  F_FP=$(fmax)
  hasnt "x_thru_fp: the lists are not taken as one" "lists are taken as one"
  has   "x_thru_fp: both lists have pins" "set_false_path \(line 11\): 0 -from cell\(s\), [1-9][0-9]* -through pin\(s\), 0 -to cell\(s\)"
  cmp_ge "x_thru_fp: the paths through m then n are cut, the Fmax rises" "$F_FP" "$F_NONE"
  crit_from "x_thru_fp: the worst path left starts at the register p, not s" "Net p\["
}
build x_thru_rev new && {
  cmp_eq "x_thru_rev: n then m (the reverse order) cuts nothing, the Fmax is that of x_thru_none" "$(fmax)" "$F_NONE"
}
build x_thru_three new && {
  cmp_eq "x_thru_three: three lists (s, m, n) cut the same paths as two" "$(fmax)" "$F_FP"
  crit_from "x_thru_three: the worst path left starts at p" "Net p\["
}
build x_thru_q new && {
  cmp_ge "x_thru_q: a -through on the Q pin of s, then n, cuts the paths of s" "$(fmax)" "$F_NONE"
  crit_from "x_thru_q: the worst path left starts at p" "Net p\["
}
build x_thru_mcp new && {
  has_final "x_thru_mcp: multicycle 2 through m then n has requirement 20.00 ns" "Max delay for set_multicycle_path 2 \(line 11\) .* at requirement 20\.00 ns"
  hasnt "x_thru_mcp: no unsupported-form warning" "NOT applied"
}
build x_thru_max new && {
  has_final "x_thru_max: -from s -through m -through n -to dq, max delay 8.00 ns" "Max delay for set_max_delay \(line 11\) .* at requirement 8\.00 ns"
}
build x_thru_min new && {
  has_final "x_thru_min: min delay 9.00 ns through m then n" "Min delay \(set_min_delay \(line 11\)\) .* at requirement 9\.00 ns"
}
EXC='^set_(false_path|multicycle_path|max_delay|min_delay)'
UNSAT="set_false_path -through [get_nets {m[*]}] -through [get_nets {s[*]}]"
dly() { final | grep -E "$1" | tail -n 1 | sed -E 's/.*\): ([-0-9.]+) ns \((PASS|FAIL).*/\1/'; }
variant x_thru_fp alone "$EXC" "set_max_delay 3.000 -through [get_nets {n[*]}]" && {
  D_ALONE=$(dly "Max delay for set_max_delay \(line 11\)")
  has_final "x_thru_fp: set_max_delay -through n alone, requirement 3.00 ns" "Max delay for set_max_delay \(line 11\) .* at requirement 3\.00 ns"
}
variant x_thru_fp behind "$EXC" "$UNSAT" "set_max_delay 3.000 -through [get_nets {n[*]}]" && {
  has_final "a false path that can never complete (m then s) in front: the max delay through n still has requirement 3.00 ns" "Max delay for set_max_delay \(line 12\) .* at requirement 3\.00 ns"
  cmp_eq "... and times the same worst path as without the other command" "$(dly 'Max delay for set_max_delay \(line 12\)')" "$D_ALONE"
}
variant x_thru_fp minalone "$EXC" "set_min_delay 9.000 -through [get_nets {n[*]}]" && {

  has_final "x_thru_fp: set_min_delay -through n alone, requirement 9.00 ns" "Min delay \(set_min_delay \(line 11\)\) .* at requirement 9\.00 ns"
}
variant x_thru_fp minbehind "$EXC" "$UNSAT" "set_min_delay 9.000 -through [get_nets {n[*]}]" && {
  has_final "the same set_min_delay behind the unsatisfiable false path is still applied" "Min delay \(set_min_delay \(line 12\)\) .* at requirement 9\.00 ns"
}
variant x_thru_fp twice "$EXC" "set_false_path -through [get_nets {m[*]}] -through [get_nets {m[*]}]" && {
  crit_from "the same -through net in two successive lists: the paths through it are cut (the worst path left starts at p)" "Net p\["
}
variant x_thru_fp minonly "$EXC" "$UNSAT" "set_min_delay 9.000 -through [get_nets {m[*]}]" && {
  has_final "a min delay on the net m behind the unsatisfiable false path is applied (only the paths of s pass m)" "Min delay \\(set_min_delay \\(line 12\\)\\) .* at requirement 9\\.00 ns"
  cmp_ge "... and its worst path is a path of s (above the 3.93 ns of p), not nothing" "$(dly 'Min delay \(set_min_delay \(line 12\)\)')" 5
}
variant x_thru_fp shared "$EXC" "set_max_delay 3.000 -through [get_nets {m[*]}]" "set_min_delay 1.000 -through [get_nets {m[*]}]" && {
  has_final "two exceptions on the same -through net: the max delay is applied" "Max delay for set_max_delay \(line 11\) .* at requirement 3\.00 ns"
  has_final "two exceptions on the same -through net: the min delay is applied" "Min delay \(set_min_delay \(line 12\)\) .* at requirement 1\.00 ns"
}
variant x_thru_fp both "$EXC" "set_false_path -through [get_nets {m[*]}]" "set_max_delay 3.000 -through [get_nets {n[*]}]" && {
  has_final "a false path through m and a max delay through n: the paths that miss m (p) get the max delay" "Max delay for set_max_delay \(line 12\) .* at requirement 3\.00 ns"
}

build x_thru_cap new && {
  has "x_thru_cap: nine bypassable stages with a command each (512 sets): the limit is reported" "sets of timing exceptions are in use by paths at once: the limit is 256"
  has "x_thru_cap: ... and says what is not applied" "keeps the exceptions it carries and does not take the one it would have added"
  has "x_thru_cap: ... and names the first command not applied" "the first command not applied is set_max_delay \\(line [0-9]+\\)"
}

build x_mcp_xnone new && {
  has_final "x_mcp_xnone (control): c1 (10 ns) -> c2 (5 ns) requirement 5.00 ns" "Max delay for posedge c1 +-> posedge c2: .* at requirement 5\.00 ns"
  has_final "x_mcp_xnone: c2 -> c1 requirement 5.00 ns" "Max delay for posedge c2 +-> posedge c1: .* at requirement 5\.00 ns"
}
build x_mcp_end new && {
  has_final "x_mcp_end: -end 2, c1 -> c2: 5 + 5 = 10.00 ns (capture period)" "Max delay for set_multicycle_path 2 \(line 11\) posedge c1 -> posedge c2 .* at requirement 10\.00 ns"
  has_final "x_mcp_end: -end 2, c2 -> c1: 5 + 10 = 15.00 ns" "Max delay for set_multicycle_path 2 \(line 12\) posedge c2 -> posedge c1 .* at requirement 15\.00 ns"
}
build x_mcp_start new && {
  has_final "x_mcp_start: -start 2, c1 -> c2: 5 + 10 = 15.00 ns (launch period)" "Max delay for set_multicycle_path 2 -start \(line 11\) posedge c1 -> posedge c2 .* at requirement 15\.00 ns"
  has_final "x_mcp_start: -start 2, c2 -> c1: 5 + 5 = 10.00 ns" "Max delay for set_multicycle_path 2 -start \(line 12\) posedge c2 -> posedge c1 .* at requirement 10\.00 ns"
  hasnt "x_mcp_start: -start is not refused" "unsupported argument"
}
build x_mcp_start1 new && {
  has_final "x_mcp_start1: one clock, -start 2 equals -end 2: 10 + 10 = 20.00 ns" "Max delay for set_multicycle_path 2 -start \(line 11\) .* at requirement 20\.00 ns"
}
variant x_mcp_start holdadvice "set_multicycle_path" \
  "set_multicycle_path 2 -setup -start -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]" && {
  hasnt "-start setup without a hold line: the hold check moves by the timer, no hold warning" "has no -hold"
}
variant x_mcp_start holdend "set_multicycle_path" \
  "set_multicycle_path 2 -setup -start -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]" \
  "set_multicycle_path 1 -hold -end -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]" && {
  hasnt "-start setup with -hold -end: computed by the timer, no hold warning" "has no -hold"
}
variant x_mcp_start holdstart "set_multicycle_path" \
  "set_multicycle_path 2 -setup -start -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]" \
  "set_multicycle_path 1 -hold -start -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]" && {
  hasnt "-start setup with -hold -start: no hold warning" "has no -hold"
}
variant x_mcp_start holdbare "set_multicycle_path" \
  "set_multicycle_path 2 -setup -start -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]" \
  "set_multicycle_path 1 -hold -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]" && {
  hasnt "-start setup with a hold line without -end (taken as -start): no hold warning" "has no -hold"
}
variant x_mcp_start endbare "set_multicycle_path" \
  "set_multicycle_path 2 -setup -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]" \
  "set_multicycle_path 1 -hold -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]" && {
  hasnt "-end setup with a bare -hold (a -start hold) between two clocks: computed by the timer, no hold warning" "has no -hold"
}
variant x_mcp_start derived "set_multicycle_path" \
  "set_multicycle_path 2 -setup -from [get_cells {a_reg[*]}] -to [get_cells {bq_reg[*]}]" \
  "set_multicycle_path 1 -hold -from [get_cells {a_reg[*]}] -to [get_cells {bq_reg[*]}]" && {
  hasnt "cell selectors in a design whose clocks come from an MMCM: computed by the timer, no hold warning" "has no -hold"
}
variant x_mcp_start1 sameclk "set_multicycle_path" \
  "set_multicycle_path 2 -setup -from [get_cells {s_reg[*]}] -to [get_cells {dq_reg[*]}]" \
  "set_multicycle_path 1 -hold -from [get_cells {s_reg[*]}] -to [get_cells {dq_reg[*]}]" && {
  hasnt "one clock: a bare -hold restores a bare setup" "has no -hold"
}
variant x_mcp_start both "set_multicycle_path" \
  "set_multicycle_path 2 -setup -start -end -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]" && {
  has   "-start together with -end is refused with a warning" "set_multicycle_path with both -start and -end is NOT applied"
}

build x_port_min new && {
  has   "x_port_min: set_min_delay -from [get_ports]" "set_min_delay \(line 15\): 1 -from cell\(s\), 0 -through pin\(s\), 0 -to cell\(s\) \(1 of them port\(s\)\)"
  has_final "x_port_min: ... with its requirement 0.50 ns" "Min delay \(set_min_delay \(line 15\)\) .* at requirement 0\.50 ns"
  has_final "x_port_min: set_min_delay -to [get_ports], reported at the port's buffer" "Min delay \(set_min_delay \(line 16\)\) .*led_1.* at requirement 1\.00 ns"
  has_final "x_port_min: set_multicycle_path 2 -to [get_ports], reported at the port" "Max delay for set_multicycle_path 2 \(line 17\) .*worst at led\[0\]\): .* at requirement 20\.00 ns"
  has_final "x_port_min: set_max_delay from a port to a register" "Max delay for set_max_delay \(line 19\) .* at requirement 3\.00 ns"
  has   "x_port_min: set_false_path from a port to a port" "set_false_path \(line 18\): 1 -from cell\(s\), 0 -through pin\(s\), 1 -to cell\(s\) \(2 of them port\(s\)\)"
  has_final "x_port_min: set_max_delay from a port to a port" "Max delay for set_max_delay \(line 20\) .* at requirement 5\.00 ns"
}
variant x_port_min conflict "set_max_delay 5.000" \
  "set_min_delay 0.500 -from [get_ports {sw[0]}]" "set_max_delay 5.000 -from [get_ports {sw[0]}] -to [get_ports {y[0]}]" && {
  hasnt "a min delay and a max delay from one port: both applied, no not-applied warning" "NOT applied"
  has_final "... the max delay (setup requirement 5.00 ns)" "Max delay for set_max_delay \(line [0-9]+\) .* at requirement 5\.00 ns"
  has_final "... the min delay (hold requirement 0.50 ns)" "Min delay \(set_min_delay \(line [0-9]+\)\) .* at requirement 0\.50 ns"
}

echo
echo "xdc5b_check: $PASS passed, $FAIL failed"
[ $FAIL = 0 ]
