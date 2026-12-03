#!/usr/bin/env bash
set -u
R=~/open-dfx-xc7
D=$R/docs/drafts/yosys-xilinx-dsp-clk-polarity
O=${1:-$R/build/lram/dsp/test}
Y=${YOSYS:-$R/toolchain/oss-cad-suite/bin/yosys}
BIN=$R/toolchain/oss-cad-suite/bin
UP=$R/upstream/YosysHQ_yosys
SHARE=$($Y-config --datdir 2>/dev/null || echo $R/toolchain/oss-cad-suite/share/yosys)
VARIANTS=${VARIANTS:-stock plugstock clkpol both}
mkdir -p $O
python3 $D/mk_sim_lib.py $SHARE/xilinx/cells_sim.v $O/cells_sim_inv.v > /dev/null || exit 1

plugin() {
  local tag=$1; shift
  [ -f $O/plugin_$tag/xilinx_dsp_$tag.so ] && return 0
  local src=$O/src_$tag
  rm -rf $src; mkdir -p $src/passes $src/techlibs
  cp -r $UP/passes/pmgen $src/passes/; cp -r $UP/techlibs/xilinx $src/techlibs/
  for p in "$@"; do (cd $src && patch -s -p1 < $p) || { echo "patch $p does not apply"; return 1; }; done
  bash $D/build_plugin.sh $src $tag $O/plugin_$tag > $O/plugin_$tag.log 2>&1 || { echo "plugin $tag build failed ($O/plugin_$tag.log)"; return 1; }
}
for v in $VARIANTS; do
  case $v in
    plugstock) plugin plugstock || exit 1 ;;
    clkpol) plugin clkpol $R/docs/drafts/yosys-xilinx-dsp-clk-polarity.patch || exit 1 ;;
    both) plugin both $R/docs/drafts/yosys-xilinx-dsp-clk-polarity.patch $R/docs/drafts/yosys-xilinx-dsp-preadd-reg.patch || exit 1 ;;
  esac
done

synth() {
  local v=$1 top=$2 src=$3 net=$4; shift 4
  local pre="read_verilog $src; ${*:+chparam $* $top;}"
  local post="opt_clean; write_verilog -noattr $net; stat"
  if [ $v = stock ]; then
    $Y -q -l $net.log -p "$pre synth_xilinx -flatten -abc9 -arch xc7 -top $top; $post" > /dev/null 2>&1
  else
    $Y -q -m $O/plugin_$v/xilinx_dsp_$v.so -l $net.log -p "$pre
      synth_xilinx -flatten -abc9 -arch xc7 -top $top -run :map_dsp
      memory_dff; alumacc -macc-only; maccmap -unmap; opt_clean
      techmap -map +/mul2dsp.v -map +/xilinx/xc7_dsp_map.v -D DSP_A_MAXWIDTH=25 -D DSP_B_MAXWIDTH=18 -D DSP_A_MAXWIDTH_PARTIAL=18 -D DSP_A_MINWIDTH=2 -D DSP_B_MINWIDTH=2 -D DSP_Y_MINWIDTH=9 -D DSP_SIGNEDONLY=1 -D DSP_NAME=\$__MUL25X18
      select a:mul2dsp; setattr -unset mul2dsp; opt_expr -fine; wreduce; select -clear
      xilinx_dsp_$v -family xc7
      chtype -set \$mul t:\$__soft_mul
      synth_xilinx -flatten -abc9 -arch xc7 -top $top -run coarse:
      $post" > /dev/null 2>&1
  fi
}

dspregs() {
  python3 - "$1" <<'EOF'
import re, sys
t = open(sys.argv[1]).read()
out = []
for m in re.finditer(r"DSP48E1 #\((.*?)\)\s*(\S+)\s*\(", t, re.S):
    ps = dict(re.findall(r"\.(\w+)\(([^)]*)\)", m.group(1)))
    regs = [f"{k}={ps[k].split(chr(39))[-1].lstrip('sbdh')}" for k in ("AREG", "ADREG", "BREG", "CREG", "MREG", "PREG") if k in ps]
    inv = ps.get("IS_CLK_INVERTED", "0").split(chr(39))[-1].lstrip("sbdh")
    out.append(f"{m.group(2).split('.')[-1]}[inv={inv} " + " ".join(regs) + "]")
print(" ".join(sorted(out)))
EOF
}

trace() { grep "^[0-9]" "$1" | tail -n +5; }
same() { cmp -s <(trace "$1") <(trace "$2") && [ "$(trace "$1" | wc -l)" = 396 ] && ! trace "$1" | grep -q x; }

configured_init() {
  python3 - "$1" "$2" <<'EOF2'
import re, sys
t = open(sys.argv[1]).read()
def fix(m):
    one = m.group(1) in ("FDSE", "FDPE", "FDSE_1", "FDPE_1")
    return m.group(0).replace(".INIT(1'hx)", ".INIT(1'h%d)" % one)
open(sys.argv[2], "w").write(re.sub(r"\b(FD[RSCP]E(?:_1)?) #\((.*?)\)", fix, t, flags=re.S))
EOF2
}

fail=0
check() {
  local case=$1 v=$2 r=$3 exp=$4
  [ $v = both ] && [ $r = DIFFER ] && fail=1
  [ $v = clkpol ] && [ $r != $exp ] && fail=1
  return 0
}
run_case() {
  local tag=$1 label=$2 top=$3 src=$4 tb=$5 exp=$6; shift 6
  local defs=() cp=()
  while [ $# -gt 0 ] && [ "$1" != -- ]; do defs+=("$1"); shift; done
  [ $# -gt 0 ] && shift && cp=("$@")
  $BIN/iverilog -g2012 -o $O/rtl_$tag.vvp "${defs[@]}" $tb $src $O/cells_sim_inv.v 2> $O/rtl_$tag.err || { echo "iverilog rtl $tag failed"; exit 1; }
  $BIN/vvp -n $O/rtl_$tag.vvp > $O/rtl_$tag.txt
  for v in $VARIANTS; do
    local net=$O/net_${v}_$tag.v
    synth $v $top $src $net "${cp[@]}" || { echo "synth $v $tag failed (log $net.log)"; fail=1; continue; }
    configured_init $net $net.cfg.v
    $BIN/iverilog -g2012 -DNETLIST -o $O/net_${v}_$tag.vvp $tb $net.cfg.v $O/cells_sim_inv.v 2> $O/net_${v}_$tag.err || { echo "iverilog $v $tag failed"; fail=1; continue; }
    $BIN/vvp -n $O/net_${v}_$tag.vvp > $O/net_${v}_$tag.txt
    if same $O/rtl_$tag.txt $O/net_${v}_$tag.txt; then r=EQUAL; else r=DIFFER; fi
    printf "%-28s %-9s %-6s %s\n" "$label" $v $r "$(dspregs $net)"
    check $tag $v $r $exp
  done
}

printf "%-28s %-9s %-6s %s\n" case variant sim "DSP48E1 registers in the netlist (inv = IS_CLK_INVERTED)"
for c in "0 1" "1 0" "1 1" "0 0"; do
  set -- $c
  run_case n$1i$2 "reg $([ $1 = 1 ] && echo falling || echo rising), IS_CLK_INV=$2" dsp_clkpol $D/dsp_clkpol.v \
    $D/tb_dsp_clkpol.v EQUAL -DREG_NEG=$1 -DDSP_INV=$2 -- -set REG_NEG $1 -set DSP_INV $2
done
sed 's/(\* keep \*) //' $R/designs/xdc/x_neg_dsp/x_neg_dsp.v > $O/x_neg_dsp_nokeep.v
sed "s/IS_CLK_INVERTED(1'b1)/IS_CLK_INVERTED(1'b0)/" $O/x_neg_dsp_nokeep.v > $O/x_pos_dsp_nokeep.v
grep -q "IS_CLK_INVERTED(1'b0)" $O/x_pos_dsp_nokeep.v || { echo "x_pos_dsp not made"; exit 1; }
run_case xneg "x_neg_dsp (no keep)" x_neg_dsp $O/x_neg_dsp_nokeep.v $D/tb_x_neg_dsp.v EQUAL
run_case xpos "x_neg_dsp, IS_CLK_INV=0" x_neg_dsp $O/x_pos_dsp_nokeep.v $D/tb_x_neg_dsp.v DIFFER
[ $fail = 0 ] && echo "RESULT PASS (clkpol: every clock-edge case equals its RTL; both: every case)" || echo "RESULT FAIL"
exit $fail
