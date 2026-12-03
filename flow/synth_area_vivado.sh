#!/usr/bin/env bash
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TAG=synarea; SCRIPT=build_synx.tcl; SRCREL=build/qor/synarea/src
VIVADO_BAT="/mnt/c/AMDDesignTools/2025.2/Vivado/bin/vivado.bat"
W=/mnt/c/Users/finnf/open-dfx-xc7-vivado
SRC_ROOT=$W/designs/$TAG; OUT_ROOT=$W/build/$TAG
source "$ROOT/vivado/vivado_slot.sh"
HELD=""
release() { [ -n "$HELD" ] && _viv_rmdir vivado.lock; HELD=""; }
trap 'release; exit 143' INT TERM
trap 'release' EXIT
mkdir -p "$SRC_ROOT" "$OUT_ROOT" "$W/vivado"
cp "$ROOT/vivado/$SCRIPT" "$W/vivado/$SCRIPT"
rm -f "$ROOT/build/qor/synarea/vq.stop"
for n in "$@"; do
  [ -f "$ROOT/build/qor/synarea/vq.stop" ] && { echo "$(date +%T) stop"; break; }
  [ -f "$OUT_ROOT/$n/status.txt" ] && { echo "$(date +%T) $n skip (status.txt)"; continue; }
  [ -d "$ROOT/$SRCREL/$n" ] || { echo "$(date +%T) $n no source"; continue; }
  rm -rf "$SRC_ROOT/$n" "$OUT_ROOT/$n"; mkdir -p "$SRC_ROOT/$n"; cp -r "$ROOT/$SRCREL/$n/." "$SRC_ROOT/$n/"
  while true; do
    a=$(win_avail_mb)
    if { [ -z "$a" ] || [ "$a" -ge 1500 ]; } && _viv_mkdir vivado.lock; then HELD=1; break; fi
    sleep 10
  done
  echo "$(date +%T) $n start on vivado.lock"
  t0=$(date +%s)
  (cd "$W" && timeout 3000 cmd.exe /c "$(wslpath -w "$VIVADO_BAT")" -mode batch -nojournal -log "$(wslpath -m "$OUT_ROOT/vivado_$n.log")" \
    -source "$(wslpath -m "$W/vivado/$SCRIPT")" -tclargs "$(wslpath -m "$SRC_ROOT")" "$(wslpath -m "$OUT_ROOT")" "$n" \
    > "$OUT_ROOT/stdout_$n.txt" 2>&1)
  rc=$?
  release
  echo "$(date +%T) $n rc=$rc wall $(( $(date +%s)-t0 ))s $(head -1 "$OUT_ROOT/$n/status.txt" 2>/dev/null)"
  sleep 90
done
echo "$(date +%T) queue done"
