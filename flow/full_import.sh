#!/usr/bin/env bash
cd "$(dirname "$(readlink -f "$0")")/.." || exit 1
ROOT=$PWD
tag=fimp1
[ "$1" = "-t" ] && { tag=$2; shift 2; }
case "$tag" in *fimp*) ;; *) echo "TAG must contain fimp"; exit 1 ;; esac
W=/mnt/c/Users/finnf/open-dfx-xc7-vivado
SRC=$W/designs/fimp
OUT=$W/build/fimp
VIVADO_BAT="/mnt/c/AMDDesignTools/2025.2/Vivado/bin/vivado.bat"
source "$ROOT/vivado/vivado_slot.sh"
source "$ROOT/flow/tcl_stage.sh"
mkdir -p "$OUT/claims"
claim_take() { (cd /mnt/c && MSYS_NO_PATHCONV=1 cmd.exe /c "mkdir $(wslpath -w "$OUT/claims/$1")" >/dev/null 2>&1); }
claim_drop() { rmdir "$OUT/claims/$1" 2>/dev/null; }
mkdir -p build/fimp
log_res() { echo "$1" >> "$OUT/results.txt"; echo "$1" >> build/fimp/results.txt; }
log_queue() { echo "$1" >> "$OUT/queue.log"; echo "$1" >> build/fimp/queue.log; }
export FIMP_NET_DELAYS="${FIMP_NET_DELAYS:-1}" FIMP_DUMP="${FIMP_DUMP:-0}"
export WSLENV="${WSLENV:+$WSLENV:}FIMP_NET_DELAYS:FIMP_DUMP:FIMP_DCP:FIMP_ROUTES:FIMP_SWITCH:FIMP_SPLIT_DUMP:FIMP_SPLIT_MARGIN:FIMP_CLEAN_DEPTH"
for e in "$@"; do
  n=${e%_exact}_$tag
  [ -f "$OUT/$n/status.txt" ] && { echo "done $n"; continue; }
  python3 flow/fimp_src.py "$e" --tag "$tag" || { log_res "$n no source"; continue; }
  claim_take "$n" || { echo "claimed $n"; continue; }
  ftcl=${FIMP_TCL:-$ROOT/vivado/full_import.tcl}
  T=$(tcl_run_dir "$OUT" "$n") && tcl_stage "$T" "$ftcl" "$(dirname "$ftcl")/mux_group.tcl"     || { echo "tcl_stage failed for $n"; claim_drop "$n"; continue; }
  vivado_acquire
  log_queue "$(date +%T) $n on $VIV_HELD"
  (cd /mnt/c/Users/finnf && cmd.exe /c "$(wslpath -w "$VIVADO_BAT")" -mode batch -nojournal \
    -log "$(wslpath -m "$OUT/vivado_$n.log")" -source "$(wslpath -m "$T/$(basename "$ftcl")")" \
    -tclargs "$(wslpath -m "$SRC")" "$(wslpath -m "$OUT")" "$n" > "$OUT/stdout_$n.txt" 2>&1 < /dev/null)
  vivado_release
  [ -f "$OUT/$n/status.txt" ] || claim_drop "$n"
  log_res "$n $(head -1 "$OUT/$n/verdict.txt" 2>/dev/null | tr -d '\r') $(grep wns_noicap "$OUT/$n/slack.txt" 2>/dev/null | tr -d '\r') $(date +%F\ %T)"
  if [ "${FIMP_AUTO_PAIR:-1}" = 1 ] && [ -z "${FIMP_SWITCH:-}" ] && head -1 "$OUT/$n/verdict.txt" 2>/dev/null | grep -q "^INVALID_FMAX"; then
    FIMP_AUTO_PAIR=0 FIMP_SWITCH=0 FIMP_SPLIT_DUMP=1 FIMP_CLEAN_DEPTH="${FIMP_CLEAN_DEPTH:-200}" bash "$0" -t "${tag}a" "$e"
    FIMP_AUTO_PAIR=0 FIMP_SWITCH=0 FIMP_SPLIT_DUMP=1 FIMP_CLEAN_DEPTH="${FIMP_CLEAN_DEPTH:-200}" FIMP_SPLIT=xmux bash "$0" -t "${tag}b" "$e"
    per=$(grep -o "period [0-9.]*" "build/exact/src/$e/constraints.xdc" | head -1 | cut -d" " -f2)
    python3 "$(dirname "$0")/fimp_compose.py" "$OUT/${e%_exact}_${tag}a" "$OUT/${e%_exact}_${tag}b" --period "$per" \
      --json "build/exact/npr/$e/routed.json" --pinmap "build/exact/src/$e/pinmap.json" > "$OUT/$n/compose.txt" 2>&1
    log_res "$n COMPOSED ${tag}a/${tag}b $(tail -1 "$OUT/$n/compose.txt") $(grep -E 'composed WNS|full WNS' "$OUT/$n/compose.txt" | sed 's/;.*//' | tr -s ' ' | tr '\n' ' ') $(date +%F\ %T)"
  fi
done
