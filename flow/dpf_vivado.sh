#!/usr/bin/env bash
set -uo pipefail
VIVADO_BAT="/mnt/c/AMDDesignTools/2025.2/Vivado/bin/vivado.bat"
WIN_HOME="${OFX_WIN_HOME:-/mnt/c/Users/${HOME##*/}}"
SRC="$WIN_HOME/open-dfx-xc7-vivado/designs/exact"
OUT="$WIN_HOME/open-dfx-xc7-vivado/build/exact"
DRY=1
if [ "${1:-}" = "--run" ]; then DRY=0; shift; fi
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
echo "[$([ $DRY = 1 ] && echo dry || echo run)] build_rte.tcl on: $*"
[ $DRY = 1 ] && exit 0
source "$ROOT/vivado/vivado_slot.sh"
source "$ROOT/flow/tcl_stage.sh"
mkdir -p "$OUT"
export RTE_ROUTE_DUMP=0
export WSLENV="${WSLENV:+$WSLENV:}RTE_ROUTE_DUMP"
for n in "$@"; do
  [ -f "$OUT/$n/status.txt" ] && continue
  [ -d "$SRC/$n" ] || { echo "no source $n"; continue; }
  FLAG="$ROOT/build/dpf/logs/last_dpf_run"
  while true; do
    if [ "$(date +%H%M)" -ge 2105 ] && _viv_mkdir vivado.lock; then VIV_HELD=vivado.lock; break; fi
    a=$(win_avail_mb)
    if [ -n "$a" ] && [ "$a" -ge 3500 ]; then
      if ! pgrep -f "place_vivado.s[h]" >/dev/null; then ok=1
      elif [ ! -f "$FLAG" ] || [ -n "$(find "$WIN_HOME/open-dfx-xc7-vivado/build/place_xtime2" "$WIN_HOME/open-dfx-xc7-vivado/build/exact" -maxdepth 2 -name status.txt -newer "$FLAG" 2>/dev/null | grep -v pl_dpf_ | head -1)" ]; then ok=1
      else ok=0; fi
      if [ $ok = 1 ] && _viv_mkdir vivado.lock2; then VIV_HELD=vivado.lock2; break; fi
    fi
    sleep 5
  done
  trap '_viv_rmdir "$VIV_HELD"' EXIT
  echo "$(date +%T) $n on $VIV_HELD"
  T=$(tcl_run_dir "$OUT" "$n") && tcl_stage "$T" "$ROOT/vivado/build_rte.tcl" "$ROOT/vivado/mux_group.tcl" || { echo "tcl_stage failed for $n"; vivado_release; continue; }
  (cd "$WIN_HOME" && cmd.exe /c "$(wslpath -w "$VIVADO_BAT")" -mode batch -nojournal \
    -log "$(wslpath -m "$OUT/vivado_$n.log")" -source "$(wslpath -m "$T/build_rte.tcl")" \
    -tclargs "$(wslpath -m "$SRC")" "$(wslpath -m "$OUT")" "$n" > "$OUT/stdout_$n.txt" 2>&1 < /dev/null)
  vivado_release
  touch "$FLAG"
  echo "$(date +%T) $n $(head -1 "$OUT/$n/status.txt" 2>/dev/null)"
done
echo VIVDONE
