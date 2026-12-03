#!/usr/bin/env bash
cd ~/open-dfx-xc7 || exit 1
ROOT=$PWD
W=/mnt/c/Users/finnf/open-dfx-xc7-vivado
SRC=$W/designs/exact
OUT=$W/build/tmr
VIVADO_BAT="/mnt/c/AMDDesignTools/2025.2/Vivado/bin/vivado.bat"
source "$ROOT/vivado/vivado_slot.sh"
mkdir -p "$OUT" build/tmr/claims
cp "$ROOT/vivado/build_tmr.tcl" "$OUT/build_tmr.tcl"
export RTE_ROUTE_DUMP=1 RTE_LUT_ARCS=0 RTE_CELL_ARCS=1
export WSLENV="${WSLENV:+$WSLENV:}RTE_ROUTE_DUMP:RTE_LUT_ARCS:RTE_CELL_ARCS"
tag=$1; shift
for n in "$@"; do
  [ -f "$OUT/$n/status.txt" ] && continue
  [ -f "$SRC/$n/routes.txt" ] || { echo "$n no source" >> "build/tmr/vq_${tag}.res"; continue; }
  mkdir "build/tmr/claims/$n" 2>/dev/null || continue
  vivado_acquire
  echo "$(date +%T) $n on $VIV_HELD" >> "build/tmr/vq_${tag}.log"
  (cd /mnt/c/Users/finnf && cmd.exe /c "$(wslpath -w "$VIVADO_BAT")" -mode batch -nojournal \
    -log "$(wslpath -m "$OUT/vivado_$n.log")" -source "$(wslpath -m "$OUT/build_tmr.tcl")" \
    -tclargs "$(wslpath -m "$SRC")" "$(wslpath -m "$OUT")" "$n" > "$OUT/stdout_$n.txt" 2>&1 < /dev/null)
  vivado_release
  [ -f "$OUT/$n/status.txt" ] || rmdir "build/tmr/claims/$n" 2>/dev/null
  echo "$n $(head -1 "$OUT/$n/status.txt" 2>/dev/null | tr -d "\r") $(grep wns_noicap "$OUT/$n/slack.txt" 2>/dev/null | tr -d "\r") | $(grep -E "^(ok|final|route_design)" "$OUT/$n/route_log.txt" 2>/dev/null | tr -d "\r" | tr "\n" ";")" >> "build/tmr/vq_${tag}.res"
done
echo "TMRVQ_DONE $tag $(date +%T)" >> "build/tmr/vq_${tag}.res"
