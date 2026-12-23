#!/usr/bin/env bash
_VIV_LB=${VIV_LOCK_BASE:-vivado.lock}
_VIV_WH=${OFX_WIN_HOME:-/mnt/c/Users/${HOME##*/}}
_VIV_WHW=${_VIV_WH#/mnt/}; _VIV_WHW=${_VIV_WHW%%/*}:/${_VIV_WHW#*/}; _VIV_WHW=${_VIV_WHW^}; _VIV_WHW=${_VIV_WHW//\//\\}
_viv_mkdir() { (cd /mnt/c && MSYS_NO_PATHCONV=1 cmd.exe /c "mkdir $_VIV_WHW\\${1}" >/dev/null 2>&1); }
_viv_rmdir() {
  (cd /mnt/c && MSYS_NO_PATHCONV=1 timeout "${VIV_RMDIR_TIMEOUT:-60}" cmd.exe /c "rmdir $_VIV_WHW\\${1}" >/dev/null 2>&1)
  [ ! -d "$_VIV_WH/$1" ]
}
win_avail_mb() { (cd /mnt/c && timeout 30 powershell.exe -NoProfile -Command "[int](Get-Counter '\Memory\Available MBytes').CounterSamples.CookedValue" 2>/dev/null | tr -d '\r'); }
viv_win_state() {
  local k=$1 f r q=${VIV_QCLASS:-Win32_Process}
  if [ -n "${VIV_STATE_CMD:-}" ]; then "$VIV_STATE_CMD" "$k"; return; fi
  if [ "${VIV_STATE_ANY:-0}" != 1 ]; then case "$k" in *[!A-Za-z0-9_.:/-]*|"") echo FAIL; return ;; esac; fi
  case "$q" in *[!A-Za-z0-9_]*|"") echo FAIL; return ;; esac
  f="try { \$a = @(Get-CimInstance -ClassName $q -ErrorAction Stop) } catch { 'FAIL'; exit 1 }; if (-not (\$a | Where-Object { \$_.ProcessId -eq \$PID })) { 'FAIL'; exit 1 }; "
  if [ "${VIV_STATE_ANY:-0}" = 1 ]; then
    f+="\$p = @(\$a | Where-Object { \$_.Name -like 'vivado*.exe' }); if (\$p.Count -gt 0) { 'TOOL ' + ((\$p | ForEach-Object { \$_.Name + ':' + \$_.ProcessId }) -join ',') } else { 'NONE' }"
  else
    f+="\$p = @(\$a | Where-Object { \$_.ProcessId -ne \$PID -and \$_.CommandLine -like '*$k*' }); \$s = @('cmd.exe','conhost.exe','powershell.exe','pwsh.exe','wsl.exe','wslhost.exe','bash.exe'); \$t = @(\$p | Where-Object { \$s -notcontains \$_.Name.ToLower() }); if (\$t.Count -gt 0) { 'TOOL ' + ((\$t | ForEach-Object { \$_.Name + ':' + \$_.ProcessId }) -join ',') } elseif (\$p.Count -gt 0) { 'SHELL ' + ((\$p | ForEach-Object { \$_.Name + ':' + \$_.ProcessId }) -join ',') } else { 'NONE' }"
  fi
  r=$(cd /mnt/c && timeout "${VIV_QTIMEOUT:-30}" powershell.exe -NoProfile -Command "$f" 2>/dev/null | tr -d '\r' | tail -1)
  case "$r" in TOOL*|SHELL*|NONE) echo "$r" ;; *) echo FAIL ;; esac
}
_VIV_TDIR=${VIV_TICKET_DIR:-$HOME/open-dfx-xc7/build/vivwd/tickets}
_VIV_ODIR=${VIV_OWNER_DIR:-$HOME/open-dfx-xc7/build/vivwd/owners}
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
_viv_slots() { echo "$_VIV_LB ${_VIV_LB}2 ${_VIV_LB}3 ${_VIV_LB}4 ${_VIV_LB}5"; }
_viv_pid_alive() {
  local pid=$1 t=$2 bt st hz
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null || return 1
  [ -n "$t" ] || return 0
  bt=$(awk '/^btime/{print $2}' /proc/stat 2>/dev/null); hz=$(getconf CLK_TCK 2>/dev/null)
  st=$(sed 's/.*) //' "/proc/$pid/stat" 2>/dev/null | awk '{print $20}')
  [ -n "$bt" ] && [ -n "$st" ] && [ -n "$hz" ] || return 0
  [ $(( bt + st / hz )) -le $(( t + 5 )) ]
}
_viv_run_alive() {
  local o=$1 strict=${2:-} k lg s n=0 i
  while read -r w k lg; do
    [ "$w" = key ] || continue; n=$((n+1))
    for i in 1 2 3; do s=$(viv_win_state "$k"); [ "$s" = FAIL ] || break; sleep 2; done
    case "$s" in
      TOOL*) echo "key $k: $s"; return 0 ;;
      SHELL*cmd.exe:*) echo "key $k: $s"; [ "$strict" = strict ] && return 0 ;;
      FAIL) if [ -n "$lg" ] && [ -f "$lg" ] && grep -q "Exiting Vivado" "$lg" 2>/dev/null; then echo "key $k: query failed, log ended"
            else echo "key $k: query failed"; return 0; fi ;;
      *) echo "key $k: $s" ;;
    esac
  done < "$o"
  if [ "$n" = 0 ]; then
    s=$(VIV_STATE_ANY=1 viv_win_state "*")
    echo "no run key recorded; any vivado*.exe: $s"
    case "$s" in NONE) return 1 ;; *) return 0 ;; esac
  fi
  return 1
}
vivado_slot_key() {
  [ -n "$VIV_HELD" ] && [ -n "$1" ] || return 1
  echo "key $1 ${2:-}" >> "$_VIV_ODIR/$VIV_HELD"
}
_viv_free_held() {
  local o=$_VIV_ODIR/$VIV_HELD ev
  [ -n "$VIV_HELD" ] || return 0
  if [ -f "$o" ] && grep -q "^key " "$o" && ev=$(_viv_run_alive "$o"); then
    echo "$(date +%s) kept: $(echo "$ev" | tail -1)" >> "$o"
    echo "vivado_slot: $VIV_HELD kept, a tool process of its run may be alive ($(echo "$ev" | tail -1)); see vivado_slot.sh --report" >&2
    return 1
  fi
  _viv_rmdir "$VIV_HELD" && rm -f "$o" 2>/dev/null
}
vivado_lock_status() {
  local l=$1 d=$_VIV_WH/$1 o=$_VIV_ODIR/$1 pid t age ev keys
  [ -d "$d" ] || { echo "FREE $l"; return; }
  age=$(( $(date +%s) - $(stat -c %Y "$d") ))
  if [ ! -f "$o" ]; then echo "UNKNOWN $l age ${age}s: no owner record"; return; fi
  read -r pid t < "$o"
  if [ $(( $(stat -c %Y "$d") )) -gt $(( ${t:-0} + 30 )) ]; then
    echo "UNKNOWN $l age ${age}s: owner record ($pid, $(date -d @"${t:-0}" '+%F %T')) older than the lock directory"; return
  fi
  keys=$(awk '$1=="key"{printf "%s ", $2}' "$o")
  if _viv_pid_alive "$pid" "$t"; then echo "HELD $l age ${age}s owner $pid alive (since $(date -d @"${t:-0}" '+%F %T')) keys ${keys:-none}"; return; fi
  if ev=$(_viv_run_alive "$o" strict); then
    echo "RUNNING_ORPHAN $l age ${age}s owner $pid dead keys ${keys:-none}: $(echo "$ev" | tr '\n' ';')"; return
  fi
  echo "STALE $l age ${age}s owner $pid dead (record $(date -d @"${t:-0}" '+%F %T')) keys ${keys:-none}: $(echo "$ev" | tr '\n' ';')"
}
vivado_slot_report() { local l; for l in $(_viv_slots); do vivado_lock_status "$l"; done; }
vivado_reclaim_stale() {
  mkdir -p "$_VIV_ODIR" 2>/dev/null
  (
    flock -w 600 9 || { echo "reclaim: mutex busy, nothing done"; exit 1; }
    local l s o d m1 h1
    for l in $(_viv_slots); do
      o=$_VIV_ODIR/$l; d=$_VIV_WH/$l
      m1=$(stat -c %Y "$d" 2>/dev/null); h1=$(md5sum "$o" 2>/dev/null | cut -c1-32)
      s=$(vivado_lock_status "$l"); case "$s" in STALE*) ;; *) continue ;; esac
      sleep "${VIV_RECLAIM_HOLD:-0}"
      if [ "$(stat -c %Y "$d" 2>/dev/null)" != "$m1" ] || [ "$(md5sum "$o" 2>/dev/null | cut -c1-32)" != "$h1" ]; then
        echo "reclaim skipped (lock or owner record changed since the check): $l"; continue
      fi
      if _viv_rmdir "$l"; then mv -f "$o" "$o.reclaimed.$(date +%s)" 2>/dev/null; echo "reclaimed: $s"
      else echo "reclaim failed: $s"; fi
    done
  ) 9>>"$_VIV_ODIR/.reclaim.mutex"
}
vivado_acquire() {
  local lr=0
  mkdir -p "$_VIV_TDIR" 2>/dev/null
  VIV_TICKET="$_VIV_TDIR/$(date +%s%N)_$BASHPID"; : > "$VIV_TICKET" 2>/dev/null
  VIV_HELD=
  trap 'rm -f "$VIV_TICKET"; [ -n "$VIV_HELD" ] && _viv_rmdir "$VIV_HELD"' EXIT
  while true; do
    if _viv_disk_low; then sleep 60; continue; fi
    if [ "${VIV_RECLAIM_STALE:-0}" = 1 ] && [ $(( $(date +%s) - lr )) -ge 60 ]; then vivado_reclaim_stale >&2; lr=$(date +%s); fi
    if [ "$(_viv_rank)" -le "${VIV_FAIR_WINDOW:-1}" ]; then
    a=$(win_avail_mb)
    if { [ -z "$a" ] || [ "$a" -ge 1500 ]; } && _viv_mkdir $_VIV_LB; then VIV_HELD=$_VIV_LB; break; fi
    if [ -n "$a" ] && [ "$a" -ge 3500 ] && _viv_mkdir ${_VIV_LB}2; then VIV_HELD=${_VIV_LB}2; break; fi
    if [ -n "$a" ] && [ "$a" -ge 5000 ] && _viv_mkdir ${_VIV_LB}3; then VIV_HELD=${_VIV_LB}3; break; fi
    if [ "${VIV_SLOTS:-5}" -ge 4 ] && [ -n "$a" ] && [ "$a" -ge 5500 ] && _viv_mkdir ${_VIV_LB}4; then VIV_HELD=${_VIV_LB}4; break; fi
    if [ "${VIV_SLOTS:-5}" -ge 5 ] && [ -n "$a" ] && [ "$a" -ge 6500 ] && _viv_mkdir ${_VIV_LB}5; then VIV_HELD=${_VIV_LB}5; break; fi
    fi
    sleep 10
  done
  rm -f "$VIV_TICKET"
  mkdir -p "$_VIV_ODIR" 2>/dev/null; echo "$BASHPID $(date +%s)" > "$_VIV_ODIR/$VIV_HELD" 2>/dev/null
  trap '_viv_free_held' EXIT
}
vivado_acquire3() {
  while true; do
    a=$(win_avail_mb); if [ -n "$a" ] && [ "$a" -ge 5000 ] && _viv_mkdir ${_VIV_LB}3; then VIV_HELD=${_VIV_LB}3; break; fi
    sleep 15
  done
  mkdir -p "$_VIV_ODIR" 2>/dev/null; echo "$BASHPID $(date +%s)" > "$_VIV_ODIR/$VIV_HELD" 2>/dev/null
  trap '_viv_rmdir "$VIV_HELD" && rm -f "$_VIV_ODIR/$VIV_HELD"' EXIT
}
vivado_release() {
  local rc=0
  _viv_free_held || rc=1
  trap - EXIT
  [ "$rc" = 0 ] && sleep "${VIV_GAP_S:-45}"
  return $rc
}
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  case "${1:-}" in
    --report) vivado_slot_report ;;
    --reclaim-stale) vivado_slot_report; vivado_reclaim_stale ;;
    *) echo "usage: bash vivado/vivado_slot.sh --report | --reclaim-stale (or source it for vivado_acquire / vivado_release)"; exit 2 ;;
  esac
fi
