#!/usr/bin/env bash
set -uo pipefail
OLD= NEW= WORK= RUN=0
while [ $# -gt 0 ]; do
  case $1 in --old) OLD=$2; shift 2;; --new) NEW=$2; shift 2;; --work) WORK=$2; shift 2;; --run) RUN=1; shift;;
    *) echo "unknown $1"; exit 2;; esac
done
[ -n "$OLD" ] && [ -n "$NEW" ] && [ -n "$WORK" ] || { echo "usage: $0 --old REPO --new REPO --work DIR [--run]"; exit 2; }
[ $RUN = 1 ] || { echo "[dry] ctl2d cases a-h in $WORK (old $OLD, new $NEW)"; exit 0; }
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
build() { (cd "$1" && python3 bin/ofx -p "$2" build --run) > "$3" 2>&1; }
sha() { sha256sum "$1" 2>/dev/null | cut -c1-64; }
D=$NEW/designs

R=$WORK/repo
inrepo() {
  rm -rf "$R"; mkdir -p "$R"
  (cd "$1" && cp -a bin ofx flow designs boards VERSION install toolchain "$R/") || return 1
  [ -d "$1/build" ] && cp -a "$1/build" "$R/"
  find "$R" -name __pycache__ -prune -exec rm -rf {} +
}
mkproj "$WORK/a" "$D/blinky" blinky 10 "hold_fix = false"
inrepo "$OLD" && build "$R" "$WORK/a" "$WORK/a_old.log"
inrepo "$NEW" && build "$R" "$WORK/a" "$WORK/a_new.log"
n=$(grep -c "^\[run\] yosys" "$WORK/a_new.log")
c=$(grep -c "inputs changed since the last build" "$WORK/a_new.log")
g=$(python3 -c "import json,sys; j=json.load(open(sys.argv[1])); print(int('ctl2d' in j or 'ctl2d' in j.get('options', {})))" \
    "$WORK/a/build/impl/ofx_defaults.json" 2>/dev/null || echo 1)
defs() { (cd "$1" && python3 -c "import json; from ofx import defaults; print(json.dumps(defaults.CONFIG['defaults'], sort_keys=True))"); }
if [ "$(defs "$OLD")" = "$(defs "$NEW")" ]; then
  result $([ "$n" = 0 ] && [ "$c" = 0 ] && [ "$g" = 0 ] && [ -f "$WORK/a/build/impl/blinky.fasm" ]; echo $?) \
    "(a) key absent: OLD -> NEW rebuild in place: yosys runs $n, key changes $c, ctl2d in the plan $g"
else
  inrepo "$NEW" && build "$R" "$WORK/a" "$WORK/a_new2.log"
  n2=$(grep -c "^\[run\] yosys" "$WORK/a_new2.log")
  c2=$(grep -c "inputs changed since the last build" "$WORK/a_new2.log")
  result $([ "$n2" = 0 ] && [ "$c2" = 0 ] && [ "$g" = 0 ] && [ -f "$WORK/a/build/impl/blinky.fasm" ]; echo $?) \
    "(a) key absent: the defaults of OLD and NEW differ, OLD -> NEW key changes $c, yosys runs $n (not judged); NEW again: yosys runs $n2, key changes $c2, ctl2d in the plan $g"
fi

mkproj "$WORK/b0" "$D/blinky" blinky 10; mkproj "$WORK/b1" "$D/blinky" blinky 10 "ctl2d = true"
build "$NEW" "$WORK/b0" "$WORK/b0.log"; build "$NEW" "$WORK/b1" "$WORK/b1.log"
i0=$WORK/b0/build/impl i1=$WORK/b1/build/impl
p1=$(grep -c "pass1 chosen" "$WORK/b1.log")
result $([ "$p1" -ge 1 ] && [ "$(sha $i0/blinky.json)" = "$(sha $i1/blinky.json)" ] && [ -n "$(sha $i0/blinky.fasm)" ] && \
  [ "$(sha $i0/blinky.fasm)" = "$(sha $i1/blinky.fasm)" ]; echo $?) "(b) blinky ctl2d = true: pass 1 chosen ($p1), JSON and FASM identical to the default build"

mkproj "$WORK/c" "$D/gap/qor_rv_soc" qor_rv_soc 5 'synth_depth = "timing"' "ctl2d = true"
build "$NEW" "$WORK/c" "$WORK/c1.log"
ic=$WORK/c/build/impl
line=$(grep "ofx: ctl2d:" "$WORK/c1.log" | tail -1)
ch=$(echo "$line" | grep -c "pass2 chosen, 1 flip-flops changed")
result $([ "$ch" = 1 ]; echo $?) "(c) qor_rv_soc timing + ctl2d: $line"
python3 "$NEW/flow/ctl2d_equiv.py" "$ic/ctl2d/pass1.json" "$ic/qor_rv_soc.json" "$WORK/c_prove" > "$WORK/c_prove.log" 2>&1
result $? "(c) proven from power-up against pass 1: $(tail -1 "$WORK/c_prove.log")"
python3 "$NEW/flow/ctl2d_equiv.py" "$ic/ctl2d/pass1.json" "$ic/qor_rv_soc.json" "$WORK/c_mut" --mutant init > "$WORK/c_mut.log" 2>&1
result $? "(c) INIT mutant does not prove: $(tail -1 "$WORK/c_mut.log")"
python3 "$NEW/flow/ctl2d_equiv.py" "$ic/ctl2d/pass1.json" "$ic/qor_rv_soc.json" "$WORK/c_neg" --negctl > "$WORK/c_neg.log" 2>&1
result $? "(c) negative control (set / reset term dropped) does not prove: $(tail -1 "$WORK/c_neg.log")"

s1=$(sha $ic/qor_rv_soc.json)
build "$NEW" "$WORK/c" "$WORK/c2.log"
result $([ "$(grep -c '^\[skip\] ctl2d' "$WORK/c2.log")" = 1 ] && [ "$(sha $ic/qor_rv_soc.json)" = "$s1" ]; echo $?) \
  "(d) unchanged rebuild: [skip] ctl2d, same netlist"
rm -f "$ic/ctl2d/ctl2d.json"
build "$NEW" "$WORK/c" "$WORK/c3.log"
result $([ "$(sha $ic/qor_rv_soc.json)" = "$s1" ] && [ -f "$ic/ctl2d/ctl2d.json" ] && [ -f "$ic/qor_rv_soc.fasm" ]; echo $?) \
  "(d) <impl>/ctl2d without its record (interrupted run): the next build recovers, same netlist"

w=$(cd "$NEW" && python3 -c "
from types import SimpleNamespace
from ofx import defaults
print(' | '.join(defaults.dfx_ignored(SimpleNamespace(build_opts={'ctl2d': True}))))")
result $(echo "$w" | grep -q "ctl2d = true is NOT applied to ofx dfx builds"; echo $?) "(e) DFX warning: $w"

python3 "$NEW/install/ctl2d_unit.py" "$NEW" > "$WORK/f_unit.log" 2>&1
result $? "(f) selection unit cases: $(grep -c '^PASS' "$WORK/f_unit.log") of $(grep -c '^\(PASS\|FAIL\)' "$WORK/f_unit.log") hold"

python3 "$NEW/install/ctl2d_equiv_unit.py" "$NEW" > "$WORK/g_unit.log" 2>&1
result $? "(g) ctl2d_equiv SRL unit cases: $(grep -c '^PASS' "$WORK/g_unit.log") of $(grep -c '^\(PASS\|FAIL\)' "$WORK/g_unit.log") hold"

python3 "$NEW/flow/ctl2d_equiv.py" "$ic/ctl2d/pass1.json" "$ic/qor_rv_soc.json" "$WORK/h_c4" --chunks 4 > "$WORK/h_c4.log" 2>&1
hp=$?
python3 "$NEW/flow/ctl2d_equiv.py" "$ic/ctl2d/pass1.json" "$ic/qor_rv_soc.json" "$WORK/h_c4neg" --chunks 4 --negctl > "$WORK/h_c4neg.log" 2>&1
hn=$?
v() { python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['verdict'])" "$1" 2>/dev/null; }
result $([ $hp = 0 ] && [ $hn = 0 ] && [ "$(v "$WORK/h_c4/result.json")" = "$(v "$WORK/c_prove/result.json")" ] && \
  [ "$(v "$WORK/h_c4neg/result.json")" = "$(v "$WORK/c_neg/result.json")" ]; echo $?) \
  "(h) --chunks 4 equals the whole miter: $(v "$WORK/h_c4/result.json") / $(v "$WORK/h_c4neg/result.json")"

echo "== ctl2d: $PASS pass, $FAIL fail"
[ $FAIL = 0 ]
