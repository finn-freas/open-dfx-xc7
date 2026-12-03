#!/usr/bin/env bash
set -uo pipefail
OLD= NEW= WORK= RUN=0
while [ $# -gt 0 ]; do
  case $1 in --old) OLD=$2; shift 2;; --new) NEW=$2; shift 2;; --work) WORK=$2; shift 2;; --run) RUN=1; shift;;
    *) echo "unknown $1"; exit 2;; esac
done
[ -n "$OLD" ] && [ -n "$NEW" ] && [ -n "$WORK" ] || { echo "usage: $0 --old REPO --new REPO --work DIR [--run]"; exit 2; }
[ $RUN = 1 ] || { echo "[dry] synth_depth gate cases i-iv in $WORK (old $OLD, new $NEW)"; exit 0; }
mkdir -p "$WORK"
PASS=0 FAIL=0
result() { if [ "$1" = 0 ]; then echo "PASS $2"; PASS=$((PASS + 1)); else echo "FAIL $2"; FAIL=$((FAIL + 1)); fi; }
mkproj() {
  local p=$1 s=$2 top=$3 per=$4; shift 4
  rm -rf "$p"; mkdir -p "$p/src"
  cp "$s"/*.v "$p/src/"; ls "$s"/*.hex >/dev/null 2>&1 && cp "$s"/*.hex "$p/src/"
  sed "s/-period [0-9.]*/-period $per/" "$(ls "$s"/*.xdc | head -1)" > "$p/top.xdc"
  { echo "[project]"; echo "name = \"$(basename "$p")\""; echo "top = \"$top\""; echo 'board = "arty-a7-35t"'
    echo "sources = [$(cd "$p" && ls src/*.v | sed 's/.*/"&"/' | paste -sd,)]"; echo 'constraints = ["top.xdc"]'
    echo "seed = 1"; echo "seeds = 1"; echo; echo "[clocks]"; echo "clk = $per"
    if [ $# -gt 0 ]; then echo; echo "[build]"; printf '%s\n' "$@"; fi; } > "$p/ofx.toml"
}
R=$WORK/repo
inrepo() {
  rm -rf "$R"; mkdir -p "$R"
  (cd "$1" && cp -a bin ofx flow designs boards VERSION install toolchain "$R/") || return 1
  [ -d "$1/build" ] && cp -a "$1/build" "$R/"
  find "$R" -name __pycache__ -prune -exec rm -rf {} +
}
build() { (cd "$R" && python3 bin/ofx -p "$1" build --run) > "$2" 2>&1; }
sha() { sha256sum "$1" 2>/dev/null | cut -c1-64; }
mapping() { cut -d" " -f2 "$1/build/impl/synth_auto.txt" 2>/dev/null || echo none; }
yruns() { grep -c "^\[run\] yosys" "$1"; }
D=$NEW/designs

inrepo "$NEW" || exit 1
P=$WORK/rv_soc S=$WORK/rv_soc_stock
mkproj "$P" "$D/gap/qor_rv_soc" qor_rv_soc 5
mkproj "$S" "$D/gap/qor_rv_soc" qor_rv_soc 5 "synth_depth = false"
build "$P" "$WORK/i.log"; build "$S" "$WORK/i_stock.log"
J=$P/build/impl/qor_rv_soc.json; s1=$(sha "$J")
result $([ "$(mapping "$P")" = timing ] && [ -f "$P/build/impl/qor_rv_soc.fasm" ]; echo $?) \
  "(i) qor_rv_soc default build keeps the timing mapping: $(grep -h 'ofx: synth_depth: auto, depth model' "$WORK/i.log" | cut -c1-160)"
python3 "$NEW/flow/ctl2d_equiv.py" "$S/build/impl/qor_rv_soc.json" "$J" "$WORK/i_prove" > "$WORK/i_prove.log" 2>&1
result $? "(i) the kept netlist is proven from power-up against the stock one: $(tail -1 "$WORK/i_prove.log")"
python3 "$NEW/flow/ctl2d_equiv.py" "$S/build/impl/qor_rv_soc.json" "$J" "$WORK/i_mut" --mutant init > "$WORK/i_mut.log" 2>&1
result $? "(i) INIT mutant of that pair does not prove: $(tail -1 "$WORK/i_mut.log")"
build "$P" "$WORK/ii.log"
result $([ "$(yruns "$WORK/ii.log")" = 0 ] && [ "$(sha "$J")" = "$s1" ] && [ "$(mapping "$P")" = timing ]; echo $?) \
  "(ii) unchanged rebuild: $(yruns "$WORK/ii.log") yosys runs, same netlist, mapping $(mapping "$P")"
rm -f "$P/build/impl/synth_auto.txt"; build "$P" "$WORK/iii_rec.log"
a=$(sha "$J") ma=$(mapping "$P")
rm -f "$P/build/impl/qor_rv_soc.fasm"; build "$P" "$WORK/iii_fasm.log"
b=$(sha "$J") mb=$(mapping "$P")
result $([ "$a" = "$s1" ] && [ "$b" = "$s1" ] && [ "$ma" = timing ] && [ "$mb" = timing ] && \
  [ -f "$P/build/impl/qor_rv_soc.fasm" ]; echo $?) \
  "(iii) record removed: same netlist ($ma, $(yruns "$WORK/iii_rec.log") yosys runs); FASM removed: same netlist ($mb, $(yruns "$WORK/iii_fasm.log") yosys runs)"
B=$WORK/bram
mkproj "$B" "$D/qor/qor_bram" qor_bram 5
inrepo "$OLD" && build "$B" "$WORK/iv_old.log"
o=$(sha "$B/build/impl/qor_bram.json")
inrepo "$NEW" && build "$B" "$WORK/iv_new.log"
n=$(sha "$B/build/impl/qor_bram.json")
c=$(grep -c "inputs changed since the last build" "$WORK/iv_new.log")
m=$(mapping "$B")
inrepo "$NEW" && build "$B" "$WORK/iv_new2.log"
n2=$(sha "$B/build/impl/qor_bram.json")
c2=$(grep -c "inputs changed since the last build" "$WORK/iv_new2.log")
result $([ -n "$o" ] && [ "$o" = "$n" ] && [ "$m" = depth ] && [ "$c2" = 0 ] && [ "$(yruns "$WORK/iv_new2.log")" = 0 ] && \
  [ "$n2" = "$n" ] && [ "$(mapping "$B")" = depth ] && [ -f "$B/build/impl/qor_bram.fasm" ]; echo $?) \
  "(iv) qor_bram OLD -> NEW in place: netlist sha256 ${o:0:12} -> ${n:0:12}, mapping $m, first NEW build key changes $c (not judged); NEW again: key changes $c2, yosys runs $(yruns "$WORK/iv_new2.log"), netlist ${n2:0:12}, mapping $(mapping "$B")"

echo "== synth_depth gate: $PASS pass, $FAIL fail"
[ $FAIL = 0 ]
