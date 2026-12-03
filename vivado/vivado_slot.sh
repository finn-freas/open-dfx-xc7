#!/usr/bin/env bash
_viv_mkdir() { (cd /mnt/c && MSYS_NO_PATHCONV=1 cmd.exe /c "mkdir C:\\Users\\finnf\\${1}" >/dev/null 2>&1); }
_viv_rmdir() { (cd /mnt/c && MSYS_NO_PATHCONV=1 cmd.exe /c "rmdir C:\\Users\\finnf\\${1}" >/dev/null 2>&1); }
win_avail_mb() { (cd /mnt/c && timeout 30 powershell.exe -NoProfile -Command "[int](Get-Counter '\Memory\Available MBytes').CounterSamples.CookedValue" 2>/dev/null | tr -d '\r'); }
_VIV_TDIR=/home/finnf/open-dfx-xc7/build/vivwd/tickets
_VIV_ODIR=/home/finnf/open-dfx-xc7/build/vivwd/owners
_viv_rank() {
  local f pid r=0 now; now=$(date +%s)
  for f in $(ls "$_VIV_TDIR" 2>/dev/null | sort); do
    pid=${f##*_}
    if ! kill -0 "$pid" 2>/dev/null || [ $(( now - ${f:0:10} )) -gt 28800 ]; then rm -f "$_VIV_TDIR/$f"; continue; fi
    r=$((r+1)); [ "$_VIV_TDIR/$f" = "$VIV_TICKET" ] && { echo "$r"; return; }
  done
  echo 1
}
_viv_disk_low() {
  local min=${OFX_MIN_FREE_GB:-25} a
  [ "$min" -gt 0 ] 2>/dev/null || return 1
  a=$(df --output=avail -BG /mnt/c 2>/dev/null | tail -1 | tr -dc 0-9)
  [ -n "$a" ] && [ "$a" -lt "$min" ]
}
vivado_acquire() {
  mkdir -p "$_VIV_TDIR" 2>/dev/null
  VIV_TICKET="$_VIV_TDIR/$(date +%s%N)_$BASHPID"; : > "$VIV_TICKET" 2>/dev/null
  VIV_HELD=
  trap 'rm -f "$VIV_TICKET"; [ -n "$VIV_HELD" ] && _viv_rmdir "$VIV_HELD"' EXIT
  while true; do
    if _viv_disk_low; then sleep 60; continue; fi
    if [ "$(_viv_rank)" -le "${VIV_FAIR_WINDOW:-1}" ]; then
    a=$(win_avail_mb)
    if { [ -z "$a" ] || [ "$a" -ge 1500 ]; } && _viv_mkdir vivado.lock; then VIV_HELD=vivado.lock; break; fi
    if [ -n "$a" ] && [ "$a" -ge 3500 ] && _viv_mkdir vivado.lock2; then VIV_HELD=vivado.lock2; break; fi
    if [ -n "$a" ] && [ "$a" -ge 5000 ] && _viv_mkdir vivado.lock3; then VIV_HELD=vivado.lock3; break; fi
    if [ "${VIV_SLOTS:-5}" -ge 4 ] && [ -n "$a" ] && [ "$a" -ge 5500 ] && _viv_mkdir vivado.lock4; then VIV_HELD=vivado.lock4; break; fi
    if [ "${VIV_SLOTS:-5}" -ge 5 ] && [ -n "$a" ] && [ "$a" -ge 6500 ] && _viv_mkdir vivado.lock5; then VIV_HELD=vivado.lock5; break; fi
    fi
    sleep 10
  done
  rm -f "$VIV_TICKET"
  mkdir -p "$_VIV_ODIR" 2>/dev/null; echo "$BASHPID $(date +%s)" > "$_VIV_ODIR/$VIV_HELD" 2>/dev/null
  trap '_viv_rmdir "$VIV_HELD"; rm -f "$_VIV_ODIR/$VIV_HELD"' EXIT
}
vivado_acquire3() {
  while true; do
    a=$(win_avail_mb); if [ -n "$a" ] && [ "$a" -ge 5000 ] && _viv_mkdir vivado.lock3; then VIV_HELD=vivado.lock3; break; fi
    sleep 15
  done
  trap '_viv_rmdir "$VIV_HELD"' EXIT
}
vivado_release() { _viv_rmdir "$VIV_HELD"; rm -f "$_VIV_ODIR/$VIV_HELD" 2>/dev/null; trap - EXIT; sleep "${VIV_GAP_S:-45}"; }
