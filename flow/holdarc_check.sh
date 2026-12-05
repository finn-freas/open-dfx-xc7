#!/usr/bin/env bash
cd "$(dirname "$0")/.." || exit 2
ROOT=$PWD
BIN=""; CMD=""
while [ $# -gt 0 ]; do
  case $1 in
    --bin) BIN=$2; shift 2;;
    --cmd) CMD=$2; shift 2;;
    *) echo "unknown argument $1"; exit 2;;
  esac
done
PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); echo "ok    $1"; }
bad()  { FAIL=$((FAIL+1)); echo "FAIL  $1"; [ -n "$2" ] && echo "        $2"; }
REF=flow/holdarc_ref.tsv
[ -f "$REF" ] || { echo "missing $REF"; exit 2; }

R3=${HOLDARC_R3:-build/xroute/verify/r3/cmp}
SKIP=0
rcls() { case $1 in
  RAMB_ADDR) echo '^Hold_ramb36e1_.*_ADDR';; RAMB_DI_READ_FIRST) echo '^Hold_ramb36e1_.*_DI';; RAMB_WE) echo '^Hold_ramb36e1_.*_WEA';;
  RAMB_EN) echo '^Hold_ramb36e1_.*_ENARDEN';; DSP_A) echo '^Hold_dsp48e1_CLK_A\[';; DSP_B) echo '^Hold_dsp48e1_CLK_B\[';;
  DSP_CEA2) echo '^Hold_dsp48e1_CLK_CEA2';; DSP_CEB2) echo '^Hold_dsp48e1_CLK_CEB2';; DSP_PCIN) echo '^Hold_dsp48e1_CLK_PCIN';;
  *) echo "";; esac; }
shopt -s nullglob
files=("$R3"/*/paths_hold.json)
while IFS=$'\t' read -r cls n mn med mx src cal mode; do
  case $cls in '#'*|class|'') continue;; esac
  rx=$(rcls $cls)
  if [ ${#files[@]} = 0 ] || [ -z "$rx" ]; then SKIP=$((SKIP+1)); echo "SKIP  reference $cls: no stored per-endpoint reference ($R3/*/paths_hold.json)"; continue; fi
  res=$(python3 - "$rx" "$cal" "${files[@]}" <<'PY'
import json, re, sys, statistics
rx, cal = sys.argv[1], float(sys.argv[2])
v = [p["viv_check"] for f in sys.argv[3:] for p in json.load(open(f)) if re.search(rx, p["check_kind"])]
if not v:
    print("SKIP no endpoint of this class in the stored files"); sys.exit()
mx, med = max(v), statistics.median(v)
if cal < mx - 0.0005:
    print("FAIL optimistic by %.3f ns against the largest stored reference value %.3f (n=%d)" % (mx - cal, mx, len(v)))
elif cal - med > 0.0805:
    print("FAIL above the median stored reference value %.3f by %.3f ns (limit 0.080, n=%d)" % (med, cal - med, len(v)))
else:
    print("ok n=%d median %.3f largest %.3f" % (len(v), med, mx))
PY
)
  case $res in
    ok*) ok "reference $cls: cal $cal ns; stored endpoints $res";;
    SKIP*) SKIP=$((SKIP+1)); echo "SKIP  reference $cls: ${res#SKIP }";;
    *) bad "reference $cls: cal $cal ns" "${res#FAIL }";;
  esac
done < "$REF"

if [ -z "$BIN" ] || [ -z "$CMD" ]; then
  SKIP=$((SKIP+1)); echo "SKIP  binary part: needs --bin NEXTPNR and --cmd FILE (a stored nextpnr command line of a design with block RAM and DSP, e.g. the rv_mul bench build's impl/cmd.txt)"
else
  BIN=$(readlink -f "$BIN")
  if [ ! -f "$CMD" ]; then bad "nextpnr command file $CMD exists"; else
    W=build/holdarc/check; rm -rf $W; mkdir -p $W
    line=$(cat "$CMD"); fasm=$(echo "$line" | grep -o -- '-o fasm=[^ ]*' | head -1 | cut -d= -f2)
    run() {
      local tag=$1; shift
      local l=${line//$fasm/$ROOT/$W/$tag.fasm}
      l=$(echo "$l" | sed -E 's# --write [^ ]*# --write '$ROOT/$W/$tag.routed.json'#; s#hold-report=[^ ]*#hold-report='$ROOT/$W/$tag.holdrep',100000#; s# --report [^ ]*# --report '$ROOT/$W/$tag.report.json'#')
      OFX_MAX_NEXTPNR=2 OFX_NEXTPNR_BIN=$BIN bash ofx/npwait.sh $l "$@" > $W/$tag.log 2>&1
    }
    run off; run on -o cell-hold
    [ -s $W/off.fasm ] && [ -s $W/on.fasm ] && ok "both nextpnr runs wrote a FASM" || bad "both nextpnr runs wrote a FASM" "see $W/*.log"
    a=$(grep -v '^#' $W/off.fasm | sha256sum | cut -c1-16); b=$(grep -v '^#' $W/on.fasm | sha256sum | cut -c1-16)
    [ "$a" = "$b" ] && ok "FASM identical with and without -o cell-hold ($a)" || bad "FASM identical with and without -o cell-hold" "$a vs $b"
    grep -q "cell-hold:" $W/off.log && bad "no cell-hold lines without the option" || ok "no cell-hold lines without the option"
    calof() { awk -F'\t' -v c="$1" '$1==c { print $7 }' $REF; }
    chk() {
      local v; v=$(grep "cell-hold: $1:" $W/on.log | head -1 | sed -E 's/.*hold (-?[0-9.]+) ns.*/\1/')
      if [ -z "$v" ]; then bad "log line for $1" "no 'cell-hold: $1:' line in $W/on.log"; return; fi
      if awk -v a="$v" -v b="$(calof $2)" 'BEGIN { d = a - b; exit !(d < 0.0011 && d > -0.0011) }'; then ok "binary $1 = $v ns (table $2)"
      else bad "binary $1" "logged $v ns, table $(calof $2) ns"; fi
    }
    chk "RAMB36E1_RAMB36E1 ADDRARDADDR" RAMB_ADDR
    chk "RAMB36E1_RAMB36E1 ADDRBWRADDR" RAMB_ADDR
    chk "RAMB36E1_RAMB36E1 DIADI" RAMB_DI_READ_FIRST
    chk "RAMB36E1_RAMB36E1 WEA" RAMB_WE
    chk "RAMB36E1_RAMB36E1 ENARDEN" RAMB_EN
    chk "DSP48E1_DSP48E1 A" DSP_A
    chk "DSP48E1_DSP48E1 B" DSP_B
    chk "DSP48E1_DSP48E1 CEA2" DSP_CEA2
    chk "DSP48E1_DSP48E1 CEB2" DSP_CEB2
    chk "DSP48E1_DSP48E1 PCIN" DSP_PCIN
  fi
fi
echo "holdarc_check: $PASS passed, $FAIL failed, $SKIP skipped"
[ $FAIL = 0 ]
