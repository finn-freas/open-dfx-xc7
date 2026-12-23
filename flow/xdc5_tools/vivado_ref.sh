#!/usr/bin/env bash
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
[ $# = 0 ] && set -- x_clk_pin x_clk_pin_drv x_clk_pin_in x_clk_redef x_clk_redef_one x_fwdclk_comb x_gen_names x_port_exc x_ddr_in x_fwdclk
VIVADO_BAT="/mnt/c/AMDDesignTools/2025.2/Vivado/bin/vivado.bat"
W="${OFX_WIN_HOME:-/mnt/c/Users/${HOME##*/}}/open-dfx-xc7-vivado"
TAG=xdc5ref
SRC_ROOT=$W/designs/$TAG; OUT_ROOT=$W/build/$TAG
source "$ROOT/vivado/vivado_slot.sh"
trap 'exit 143' INT TERM
mkdir -p "$SRC_ROOT" "$OUT_ROOT" "$W/vivado"
cp "$ROOT/vivado/build_xdc5.tcl" "$W/vivado/build_xdc5.tcl"
for n in "$@"; do
  rm -rf "$SRC_ROOT/$n"; mkdir -p "$SRC_ROOT/$n"; cp -r "$ROOT/designs/xdc/$n/." "$SRC_ROOT/$n/"
done
if [ -n "${VIV_ADOPT:-}" ]; then VIV_HELD=$VIV_ADOPT; trap '_viv_rmdir "$VIV_HELD"' EXIT; else vivado_acquire; fi
echo "$(date +%T) start on $VIV_HELD: $*"
t0=$(date +%s)
(cd "$W" && cmd.exe /c "$(wslpath -w "$VIVADO_BAT")" -mode batch -nojournal -log "$(wslpath -m "$OUT_ROOT/vivado.log")" \
  -source "$(wslpath -m "$W/vivado/build_xdc5.tcl")" -tclargs "$(wslpath -m "$SRC_ROOT")" "$(wslpath -m "$OUT_ROOT")" "$@" \
  > "$OUT_ROOT/stdout.txt" 2>&1)
rc=$?
vivado_release
echo "$(date +%T) rc=$rc wall $(( $(date +%s)-t0 ))s"
for n in "$@"; do echo "$n: $(tr '\n' ' ' < "$OUT_ROOT/$n/status.txt" 2>/dev/null | cut -c1-200)"; done
