#!/usr/bin/env bash
cd "$(dirname "$0")/.." || exit 2
ROOT=$PWD
BIN=build/nextpnr-build/xdc5/nextpnr-himbaechel
IOBIN=""; BASE=""; KEEP=""
CHIPDB=${XDC5_CHIPDB:-build/chipdb-rcal-a6pd/chipdb-xc7a50t.bin}
while [ $# -gt 0 ]; do
  case $1 in
    --bin) BIN=$2; shift 2;;
    --io-bin) IOBIN=$2; shift 2;;
    --base) BASE=$2; shift 2;;
    --keep) KEEP=1; shift;;
    *) echo "unknown argument $1"; exit 2;;
  esac
done
OUT=build/xdc5/check
PASS=0; FAIL=0

build() {
  local d=$1 tag=$2 bin=$3; shift 3
  local s=build/xdc5/synth/$d o=$OUT/$tag/$d
  mkdir -p $s $o
  LOG=$o/nextpnr.log
  [ -n "$KEEP" ] && [ -f $o/done ] && return 0
  rm -f $o/done
  if [ ! -s $s/$d.json ] || [ designs/xdc/$d/$d.v -nt $s/$d.json ]; then
    toolchain/oss-cad-suite/bin/yosys -q -p "read_verilog designs/xdc/$d/$d.v; synth_xilinx -flatten -abc9 -arch xc7 -top $d; write_json $s/$d.json.tmp" \
      > $s/yosys.log 2>&1 && mv $s/$d.json.tmp $s/$d.json || { echo "FAIL  $d: yosys (see $s/yosys.log)"; FAIL=$((FAIL+1)); return 1; }
  fi
  local j0=()
  grep -aq "system-jitter" "$ROOT/$bin" && j0=(-o system-jitter=0)
  OFX_NEXTPNR_BIN=$ROOT/$bin bash ofx/npwait.sh --chipdb $ROOT/$CHIPDB --device xc7a35tcsg324-1 --json $s/$d.json \
    -o xdc=$ROOT/${XDC:-designs/xdc/$d/$d.xdc} --seed 1 --freq 100 --timing-allow-fail -o fasm=$o/$d.fasm "${j0[@]}" "$@" > $LOG 2>&1
  local rc=$?
  echo $rc > $o/done
  [ $rc = 0 ] || { echo "FAIL  $d: nextpnr rc=$rc (see $LOG)"; FAIL=$((FAIL+1)); return 1; }
}
variant() {
  local d=$1 tag=$2 drop=$3; shift 3
  mkdir -p $OUT/$tag/$d
  grep -Ev "$drop" designs/xdc/$d/$d.xdc > $OUT/$tag/$d/variant.xdc
  local l; for l in "$@"; do echo "$l" >> $OUT/$tag/$d/variant.xdc; done
  XDC=$OUT/$tag/$d/variant.xdc build $d $tag $BIN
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
show() { grep -E "create_clock|create_generated|Derived|Max freq|Max delay|Min delay|NOT|matches|unsupported|not timed|set_|XDC:|forwarded|is defined|group_path|Overriding" "$LOG" | awk '!seen[$0]++' | cut -c1-360; }

if [ -n "$BASE" ]; then
  for d in x_clk_pin x_clk_pin_drv x_clk_pin_in x_clk_redef x_clk_redef_one x_fwdclk_comb x_gen_names x_port_exc; do
    build $d base $BASE && { echo "#### $d (before)"; show; }
  done
  exit 0
fi

build x_clk_pin new $BIN && {
  has   "x_clk_pin: a clock on one of a net's load pins is refused with a warning" "Warning: create_clock: .*names 1 of the 8 load pin\(s\) of net 'clk_g'.*NOT created"
  has_final "x_clk_pin: the net keeps its own 10 ns clock" "Max frequency for clock 'clk_g': .* at 100\.00 MHz"
  hasnt "x_clk_pin: the 2 ns clock is not on the net" "at 500\.00 MHz"
}
build x_clk_pin_drv new $BIN && has_final "x_clk_pin_drv: a clock on a driver pin is on its net" "Max frequency for clock 'clk_g': .*PASS at 100\.00 MHz"
build x_clk_pin_in new $BIN && {
  has   "x_clk_pin_in: a clock on the only load pin of a net is on that net" "create_clock: .*is every load of net"
  has_final "x_clk_pin_in: and reaches the registers behind the buffer" "Max frequency for clock 'clk_g': .*PASS at 100\.00 MHz"
}

build x_clk_redef new $BIN && {
  has   "x_clk_redef: the second definition is recognised" "clock 'rxc_buf' is defined on net rxc_g inside the network of clock 'rxc'"
  has_final "x_clk_redef: falling reference edge -> rising register edge has the half period" "set_input_delay negedge .* -> posedge rxc_g \(worst at rxd, reference edge at the clock's port.*at requirement 4\.00 ns"
  has_final "x_clk_redef: rising -> rising has the period (-add_delay keeps both reference edges)" "set_input_delay posedge .* -> posedge rxc_g \(worst at rxd.*at requirement 8\.00 ns"
  hasnt "x_clk_redef: no zero setup requirement" "Max delay for .*requirement 0\.00 ns"
}
build x_clk_redef_one new $BIN && {
  has_final "x_clk_redef_one (control, one definition): half period" "set_input_delay negedge rxc_g -> posedge rxc_g \(worst at rxd, clock delay from its pad.*at requirement 4\.00 ns"
  has_final "x_clk_redef_one: -add_delay keeps the rising reference edge too (period)" "set_input_delay posedge rxc_g -> posedge rxc_g \(worst at rxd, clock delay from its pad.*at requirement 8\.00 ns"
  hasnt "x_clk_redef_one: no delay replaced" "replaces the"
}

build x_fwdclk_comb new $BIN && {
  has   "x_fwdclk_comb: the generated clock on the output port is taken" "clock 'ck_fwd' is the clock forwarded through port 'ck_out'"
  has_final "x_fwdclk_comb: d_out is timed against it" "set_output_delay posedge clk_g -> posedge clk_g \(worst at d_out, against forwarded clock 'ck_fwd', at its port [0-9.]+\.\.[0-9.]+ ns after the clock net's driver\): .* at requirement 8\.00 ns"
  hasnt "x_fwdclk_comb: no untimed port" "none of this design's clocks|NOT created"
}

build x_gen_names new $BIN && {
  has   "x_gen_names: ch[0].u_core/d_r_reg[*] matches 4 + 4 registers" "set_max_delay \(line 12\): 4 -from cell\(s\), 0 -through pin\(s\), 4 -to cell\(s\)"
  has   "x_gen_names: get_pins ch[1].u_core/d_r_reg[0]/C" "set_multicycle_path 2 \(line 13\): 1 -from cell\(s\), 0 -through pin\(s\), 1 -to cell\(s\)"
  has   "x_gen_names: an RTL name without _reg is not taken (Vivado: No cells matched), and the log names the register" "XDC: no cell is named 'ch\[1\]\.u_core/d_r\[1\]'; the register is 'ch\[1\]/u_core/d_r_reg\[1\]'"
  has   "x_gen_names: ... so that false path is not applied" "set_false_path \(line 15\): -from .* matches no cell, so it is NOT applied"
  has   "x_gen_names: the log says which spelling matched" "XDC: no cell is named 'ch\[0\]\.u_core/d_r_reg\[\*\]' as written; 4 cell\(s\) taken as 'ch\[0\]/u_core/d_r_reg\[\*\]'"
  has   "x_gen_names: -through [get_nets] with a Vivado net name" "set_multicycle_path 3 \(line 16\): 0 -from cell\(s\), [1-9][0-9]* -through pin\(s\), 0 -to cell\(s\)"
  has_final "x_gen_names: ... and it survives packing (the net feeds carry inputs)" "Max delay for set_multicycle_path 3 \(line 16\) .* at requirement 30\.00 ns"
  has_final "x_gen_names: the max delay is checked" "Max delay for set_max_delay \(line 12\) .* at requirement 3\.00 ns"
  hasnt "x_gen_names: nothing else unmatched or lost" "\(line 1[236]\).*matches no|matches no pin|gone after packing"
}

build x_port_exc new $BIN && {
  has   "x_port_exc: set_false_path -from [get_ports]" "set_false_path: no path from 1 port\(s\) is timed \(on line 13\)"
  has   "x_port_exc: set_max_delay -from [get_ports]" "set_max_delay \(line 14\): 1 -from cell\(s\), 0 -through pin\(s\), 0 -to cell\(s\) \(1 of them port\(s\)\)"
  has_final "x_port_exc: ... with its requirement" "Max delay for set_max_delay \(line 14\) .* at requirement 4\.00 ns"
  has_final "x_port_exc: set_multicycle_path -from [get_ports] -to [get_cells]" "Max delay for set_multicycle_path 2 \(line 15\) .* at requirement 20\.00 ns"
  has_final "x_port_exc: set_max_delay -to [get_ports], reported at the port" "Max delay for set_max_delay \(line 16\) .*worst at led\[1\]\): .* at requirement 9\.00 ns"
  has   "x_port_exc: set_false_path -to [get_ports]" "set_false_path: no path to 1 port\(s\) is timed \(on line 17\)"
  has   "x_port_exc: group_path says what it does not do" "group_path is NOT applied: it names a report group"
  hasnt "x_port_exc: no port form refused" "only clocks, cells and pins are taken|paths to and from ports are not timed here"
}

build x_hold_ratio new $BIN && {
  has_final "x_hold_ratio: 100 -> 50 MHz hold requirement 0" "Min delay \(hold\) for posedge c100 +-> posedge c50 .*at requirement 0\.0[0-9] ns"
  has_final "x_hold_ratio: 50 -> 100 MHz hold requirement 0" "Min delay \(hold\) for posedge c50 +-> posedge c100 .*at requirement 0\.0[0-9] ns"
  has_final "x_hold_ratio: 100 -> 200 MHz hold requirement 0" "Min delay \(hold\) for posedge c100 +-> posedge c200 .*at requirement 0\.0[0-9] ns"
  has_final "x_hold_ratio: 200 -> 100 MHz hold requirement 0" "Min delay \(hold\) for posedge c200 +-> posedge c100 .*at requirement 0\.0[0-9] ns"
  hasnt "x_hold_ratio: no hold requirement of a launch period on the whole-multiple pairs" "Min delay \(hold\) for posedge (c100 +-> posedge c50 |c200 +-> posedge c100) .*requirement (5|10)\.0[0-9] ns|Hold/min time violation for path 'posedge (c100' -> 'posedge c50|c200' -> 'posedge c100)'"
  has   "x_hold_ratio: 10 / 15 ns says why" "hold relationship of clocks 'c100' -> 'c15' \(periods 10\.000 / 15\.000 ns, neither a whole multiple"
  has_final "x_hold_ratio: 10 / 15 ns keeps the old bound, NOT SIGNED OFF" "Min delay \(hold\) for posedge c100 +-> posedge c15 .*(FAIL|NOT SIGNED OFF) at requirement 5\.0[0-9] ns"
  has   "x_hold_ratio: 6 / 4 ns says why" "hold relationship of clocks 'c6' -> 'c4' \(periods 6\.000 / 4\.000 ns, neither a whole multiple"
  has_final "x_hold_ratio: 6 / 4 ns keeps the old bound, NOT SIGNED OFF" "Min delay \(hold\) for posedge c6 +-> posedge c4 .*NOT SIGNED OFF at requirement 0\.0[0-9] ns"
  has   "x_hold_ratio: -setup 2 without -hold 1 warns" "set_multicycle_path 2 -setup \(on line 11\) has no -hold 1 on the same paths"
}

build x_gen_reg new $BIN && {
  has   "x_gen_reg: div_reg/Q (a BUFG behind it), -source a port" "create_generated_clock: clock 'cdiv' of 20\.000 ns on net .* from clock 'clk' \(on line 12\)"
  has   "x_gen_reg: bus bit cnt_reg[3]/Q, -source a register's C pin" "create_generated_clock: clock 'ccnt' of 160\.000 ns on net .* \(on line 13\)"
  has   "x_gen_reg: hierarchical u0/cnt_reg[3]/Q, -multiply_by 2 -divide_by 32, -source a buffer pin" "create_generated_clock: clock 'cu0' of 160\.000 ns on net .* \(on line 14\)"
  has   "x_gen_reg: sclk_reg/Q of an output reg (an OBUF behind it), -source a net" "create_generated_clock: clock 'csclk' of 20\.000 ns on net .* \(on line 15\)"
  has   "x_gen_reg: get_cells sclk_reg" "set_false_path \(line 16\): 16 -from cell\(s\), 0 -through pin\(s\), 1 -to cell\(s\)"
  has_final "x_gen_reg: the div domain is timed at 20 ns" "Max frequency for clock +'div': .* at 50\.00 MHz"
  has_final "x_gen_reg: the cnt[3] domain at 160 ns" "Max frequency for clock +'cnt\[3\]': .* at 6\.25 MHz"
  has_final "x_gen_reg: the u0.cnt[3] domain at 160 ns" "Max frequency for clock +'u0\.cnt\[3\]': .* at 6\.25 MHz"
  has_final "x_gen_reg: clk_g -> div is timed against the 10 ns edge pair" "Max delay for posedge clk_g +-> posedge div +: .* at requirement 10\.00 ns"
  hasnt "x_gen_reg: get_clocks cdiv -> ccnt (generated clocks by -name) removes the div -> cnt[3] paths" "Max delay for posedge div +-> posedge cnt\[3\]"
  hasnt "x_gen_reg: nothing unmatched, no clock left at the default" "matched nothing|match(es)? no|no [a-z]+ matched|none of this design|has no timing constraint|NOT created"
}
build x_xdc_nomatch new $BIN && {
  has   "x_xdc_nomatch: generated clock target" "create_generated_clock: target \[get_pins dvi_reg/Q\] matched nothing, so the clock is NOT created \(on line 12\)"
  has   "x_xdc_nomatch: generated clock source" "create_generated_clock: the source \[get_ports clck\] matched nothing, so the clock is NOT created \(on line 13\)"
  has   "x_xdc_nomatch: create_clock port" "create_clock: target \[get_ports nosuch_port\] matched nothing.*\(on line 14\)"
  has   "x_xdc_nomatch: set_property port, in the closing summary" "XDC: set_property on 1 port target\(s\) that match no port of this design.*\[get_ports nosuch_port2\] \(line 15\)"
  has   "x_xdc_nomatch: get_cells, one name" "set_false_path \(line 16\): -from \[get_cells nosuch_reg\] matches no cell"
  has   "x_xdc_nomatch: get_cells, one name of two" "XDC: get_cells: no cells matched 'nosuch2_reg'; the command takes the others only \(on line 17\)"
  has   "x_xdc_nomatch: get_pins" "set_max_delay \(line 18\): -from \[get_pins nosuch_reg/C\] matches no cell"
  has   "x_xdc_nomatch: get_nets in -through" "set_multicycle_path 2 \(line 19\): -through \[get_nets nosuch_net\] matches no pin"
  has   "x_xdc_nomatch: get_clocks in set_false_path" "clock 'nosuch_clk' \(on line 20\) is none of this design's clocks"
  has   "x_xdc_nomatch: get_clocks in set_clock_groups" "clock 'nosuch_clk2' \(on line 21\) is none of this design's clocks"
  has   "x_xdc_nomatch: set_property cell" "set_property: \[get_cells nosuch3_reg\] matches no cell.*\(on line 22\)"
  has   "x_xdc_nomatch: set_input_delay port" "set_input_delay: the ports match no port.*\(on line 23\)"
  has   "x_xdc_nomatch: set_property net" "set_property: \[get_nets nosuch_net2\] matches no net.*\(on line 24\)"
  has   "x_xdc_nomatch: get_ports, one name of two" "XDC: get_ports: no ports matched 'nosuch_in2'.*\(on line 25\)"
  hasnt "x_xdc_nomatch: -quiet silences the per-name warning" "nosuch4_reg"
}

variant x_gen_div late "create_generated_clock" \
  "create_generated_clock -name clk_div -source [get_pins div_reg/C] -divide_by 2 [get_pins div_reg/Q]" && {
  has   "x_gen_div, source behind the clock buffer: the generated clock is made after the derived clocks" "create_generated_clock: clock 'clk_div' of 20\.000 ns on net 'div', from clock 'clk'"
  has_final "x_gen_div, source behind the clock buffer: clk_div is timed at 20 ns" "Max frequency for clock +'clk_div': .* at 50\.00 MHz"
}
variant x_fwdclk_comb div2 "create_generated_clock" \
  "create_generated_clock -name ck_fwd -source [get_pins u_bufg/O] -divide_by 2 [get_ports ck_out]" &&
  has   "x_fwdclk_comb with -divide_by 2: a ratio on an output port is refused with a warning" "create_generated_clock on output port .*only a clock forwarded one to one.*NOT created"
variant x_port_exc nodly "ZZZ" "set_max_delay 5.000 -from [get_ports clk]" &&
  has   "x_port_exc, exception from a port without set_input_delay: warned" "port 'clk' has no set_input_delay, so no path from it is timed"

if [ -n "$IOBIN" ]; then
  build x_ddr_in io $IOBIN -o io-timing && {
    has_final "x_ddr_in (IDDR): half-period requirement against the pad clock" "set_input_delay .* -> .*rxc_g \(worst at rxd.*at requirement 4\.00 ns"
    hasnt "x_ddr_in: no zero setup requirement" "Max delay for .*requirement 0\.00 ns"
  }
  build x_fwdclk io $IOBIN -o io-timing && {
    has   "x_fwdclk (ODDR): the forwarded clock is taken" "clock 'ck_fwd' is the clock forwarded through port 'ck_out'"
    has_final "x_fwdclk: d_out is timed against it" "set_output_delay .*\(worst at d_out, against forwarded clock 'ck_fwd'"
    hasnt "x_fwdclk: no untimed port" "none of this design's clocks|NOT created"
  }
fi

echo
echo "xdc5_check: $PASS passed, $FAIL failed"
[ $FAIL = 0 ]
