#!/usr/bin/env bash
set -uo pipefail
VIVADO_BAT="/mnt/c/AMDDesignTools/2025.2/Vivado/bin/vivado.bat"
OUT="${B2N_TIME_OUT:-/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/b2n_time}"
DRY=1
if [ "${1:-}" = "--run" ]; then DRY=0; shift; fi
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PDB="$ROOT/toolchain/openxc7/share/nextpnr/external/prjxray-db/artix7"
LIST=()
if [ "${1:-}" = "--list" ]; then
  while read -r n b t x p i; do
    [ -n "${n:-}" ] && [ "${n#\#}" = "$n" ] || continue
    [ -n "${i:-}" ] || { echo "$2: $n: give PART and ICAP_SITES ('-' for none)"; exit 2; }
    LIST+=("$n|$(realpath "$b")|$t|$(realpath "$x")|$p|$i")
  done < "$2"
elif [ $# -ge 4 ]; then
  [ "${ICAP_SITES+set}" = set ] || { echo "set ICAP_SITES (the design's ICAPE2 sites, empty for none)"; exit 2; }
  LIST=("$1|$(realpath "$2")|$3|$(realpath "$4")|${5:-xc7a35tcsg324-1}|${ICAP_SITES:--}")
else
  sed -n '2,24p' "$0"; exit 2
fi
for e in "${LIST[@]}"; do
  IFS='|' read -r N BIT TOP XDC PART IC <<< "$e"
  echo "[$([ $DRY = 1 ] && echo dry || echo run)] $N: decode $BIT -> build/b2n_time/$N/b2n; vivado/b2n_time.tcl -> $OUT/$N"
done
[ $DRY = 1 ] && exit 0
cd "$ROOT"

decode() {
  local N=$1 BIT=$2 TOP=$3 XDC=$4 PART=$5 IC=$6 D="build/b2n_time/$1" ok_re rc
  mkdir -p "$D"
  [ "$IC" = "-" ] && IC=""
  env OUT="$D" PART="$PART" CONN_DB="build/b2n/conn_$PART.db" B2N_TOP="$TOP" B2N_XDC="$(realpath --relative-to="$ROOT" "$XDC")" \
    ICAP_SITES="$IC" bash flow/bit2netlist.sh b2n "$BIT" - - > "$D/b2n.log" 2>&1
  rc=$?
  echo "$rc" > "$D/b2n.rc"
  [ -f "$D/b2n/design.v" ] && [ -f "$D/b2n/design.xdc" ] || { echo "FAIL $N: decode wrote no design.v ($D/b2n.log)"; return 1; }
  ok_re=$(sed -nE 's/^ORPHAN_OK="\$\{ORPHAN_OK-(.*)\}"$/\1/p' flow/bit2netlist.sh)
  grep '^// ERROR, failed to find source' "$D/b2n/fasm2bels.log" | grep -vE "$ok_re" > "$D/orphans_bad.txt"
  local S="$OUT/src/$N"
  rm -rf "$S" "$OUT/$N"
  mkdir -p "$S" "$OUT/$N"
  cp "$D/b2n/design.v" "$D/b2n/design.xdc" "$S/"
  cp "$XDC" "$S/constraints.xdc"
  if [ -n "${PROBE:-}" ] && [ ${#LIST[@]} = 1 ]; then cp "$PROBE" "$S/probe.txt"; fi
  if [ -n "${PROBE_DIR:-}" ] && [ -f "$PROBE_DIR/$N.txt" ]; then cp "$PROBE_DIR/$N.txt" "$S/probe.txt"; fi
  return 0
}

gate() {
  local N=$1 D="build/b2n_time/$1" vbad cells crc norph nbo
  [ -f "$OUT/$N/status.txt" ] || { echo "FAIL $N: Vivado did not finish ($OUT/$N/vivado.log)"; return 1; }
  vbad=$(sed -nE 's/^summary bad ([0-9]+).*/\1/p' "$OUT/$N/gate_vivado.txt" | tr -d '\r')
  cells=$(python3 "$ROOT/flow/b2n_cells.py" "$D/b2n/design.v" "$OUT/$N/cells_loaded.txt"); crc=$?
  norph=$(grep -c '^// ERROR, failed to find source' "$D/b2n/fasm2bels.log")
  nbo=$(grep -c . "$D/orphans_bad.txt")
  pips=$(python3 "$ROOT/flow/b2n_pips.py" "$D/b2n/design.fasm" "$OUT/$N/pips_all.txt" "$PDB" \
         --report "$OUT/$N/pips_diff.txt"); prc=$?
  {
    if [ "$nbo" = 0 ] && [ "${vbad:-1}" = 0 ] && [ $crc = 0 ] && [ $prc = 0 ]; then echo "GATE CLEAN"
    else echo "GATE NOT CLEAN (no value)"; fi
    echo "$cells"
    echo "$pips"
    echo "decode: bit2netlist exit $(cat "$D/b2n.rc"), orphan sinks $norph, outside the allow-list $nbo"
    echo "vivado: $(tr -d '\r' < "$OUT/$N/gate_vivado.txt" | grep '^summary')"
    tr -d '\r' < "$OUT/$N/gate_vivado.txt" | grep -v '^summary' | cut -d' ' -f1-2 | sort | uniq -c | sed 's/^/  /' | head -12
    head -5 "$D/orphans_bad.txt" | sed 's/^/  orphan /'
  } > "$OUT/$N/gate.txt"
  echo "$(date +%T) $N: $(head -1 "$OUT/$N/gate.txt") | $(tr -d '\r' < "$OUT/$N/slack.txt" | grep -v noicap_path | tr '\n' ' ')"
  sed -n '2,20p' "$OUT/$N/gate.txt"
}

if [ "${GATE_ONLY:-0}" = 1 ]; then
  for e in "${LIST[@]}"; do gate "${e%%|*}"; done
  exit 0
fi
ok=()
for e in "${LIST[@]}"; do
  IFS='|' read -r N BIT TOP XDC PART IC <<< "$e"
  a=$(df --output=avail -BG /mnt/c | tail -1 | tr -dc 0-9); [ "$a" -lt 29 ] && { echo "STOP: C: $a GB free"; exit 3; }
  decode "$N" "$BIT" "$TOP" "$XDC" "$PART" "$IC" && ok+=("$e")
done
[ ${#ok[@]} -gt 0 ] || exit 1
source "$ROOT/vivado/vivado_slot.sh"
source "$ROOT/flow/tcl_stage.sh"
first=${ok[0]%%|*}
T=$(tcl_run_dir "$OUT" "$first") && tcl_stage "$T" "$ROOT/vivado/b2n_time.tcl" || { echo "tcl_stage failed"; exit 1; }
DRV="$T/b2n_driver.tcl"
{
  echo "set here [file dirname [file normalize [info script]]]"
  for e in "${ok[@]}"; do
    IFS='|' read -r N BIT TOP XDC PART IC <<< "$e"
    echo "set argv [list {$(wslpath -m "$OUT/src/$N")} {$(wslpath -m "$OUT/$N")} {$TOP} {$PART}]"
    echo "if {[catch { source \$here/b2n_time.tcl } err]} { puts \"b2n_time $N failed: \$err\" }"
    echo "catch { close_project }"
  done
} > "$DRV"
vivado_acquire
echo "$(date +%T) Vivado on $VIV_HELD for ${#ok[@]} design(s)"
(cd /mnt/c/Users/finnf && cmd.exe /c "$(wslpath -w "$VIVADO_BAT")" -mode batch -nojournal \
  -log "$(wslpath -m "$T/vivado.log")" -source "$(wslpath -m "$DRV")" > "$T/stdout.txt" 2>&1 < /dev/null)
vivado_release
for e in "${ok[@]}"; do gate "${e%%|*}"; done
