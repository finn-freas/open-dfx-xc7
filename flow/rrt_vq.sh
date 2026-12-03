#!/usr/bin/env bash
cd ~/open-dfx-xc7 || exit 1
ROOT=$PWD
W=/mnt/c/Users/finnf/open-dfx-xc7-vivado
SRC=$W/designs/exact
OUT=$W/build/${RRT_OUT:-rrt}
VIVADO_BAT="/mnt/c/AMDDesignTools/2025.2/Vivado/bin/vivado.bat"
source "$ROOT/vivado/vivado_slot.sh"
mkdir -p "$OUT" build/rrt/claims_${RRT_OUT:-rrt}
cp "$ROOT/vivado/build_rrt.tcl" "$OUT/build_rrt.tcl"
export RTE_ROUTE_DUMP="${RRT_DUMP:-0}" RTE_LUT_ARCS=0
export WSLENV="${WSLENV:+$WSLENV:}RTE_ROUTE_DUMP:RTE_LUT_ARCS"
tag=$1; shift
for n in "$@"; do
  [ -f "$OUT/$n/status.txt" ] && continue
  t0=$(date +%s)
  until [ -f "$SRC/$n/routes.txt" ] || [ $(( $(date +%s) - t0 )) -ge 2700 ]; do sleep 15; done
  [ -f "$SRC/$n/routes.txt" ] || { echo "$n no source" >> "build/rrt/vq_${tag}.res"; continue; }
  mkdir "build/rrt/claims_${RRT_OUT:-rrt}/$n" 2>/dev/null || continue
  vivado_acquire
  echo "$(date +%T) $n on $VIV_HELD" >> "build/rrt/vq_${tag}.log"
  (cd /mnt/c/Users/finnf && cmd.exe /c "$(wslpath -w "$VIVADO_BAT")" -mode batch -nojournal \
    -log "$(wslpath -m "$OUT/vivado_$n.log")" -source "$(wslpath -m "$OUT/build_rrt.tcl")" \
    -tclargs "$(wslpath -m "$SRC")" "$(wslpath -m "$OUT")" "$n" > "$OUT/stdout_$n.txt" 2>&1 < /dev/null)
  vivado_release
  [ -f "$OUT/$n/status.txt" ] || rmdir "build/rrt/claims_${RRT_OUT:-rrt}/$n" 2>/dev/null
  echo "$n $(head -1 "$OUT/$n/status.txt" 2>/dev/null | tr -d "\r") $(grep wns_noicap "$OUT/$n/slack.txt" 2>/dev/null | tr -d "\r") | $(grep -E "^(ok|final|route_design)" "$OUT/$n/route_log.txt" 2>/dev/null | tr -d "\r" | tr "\n" ";")" >> "build/rrt/vq_${tag}.res"
done
echo "RRTVQ_DONE $tag" >> "build/rrt/vq_${tag}.res"
