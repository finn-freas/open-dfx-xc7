#!/usr/bin/env bash
np_count() {
  { pgrep -x 'nextpnr-.*'; pgrep -f 'ld-linux[^ ]* .*bin/nextpn[r]'; } 2>/dev/null | sort -u | wc -l
}
disk_low() {
  local min=${OFX_MIN_FREE_GB:-25} a
  [ "$min" -gt 0 ] 2>/dev/null || return 1
  a=$(df --output=avail -BG /mnt/c 2>/dev/null | tail -1 | tr -dc 0-9)
  [ -n "$a" ] && [ "$a" -lt "$min" ]
}
if [ "$1" != "--version" ]; then
  w0=$(date +%s)
  while [ "$(np_count)" -ge "${OFX_MAX_NEXTPNR:-6}" ]; do sleep 20; done
  n=0
  while disk_low; do
    [ $n -eq 0 ] && echo "npwait: C: below ${OFX_MIN_FREE_GB:-25} GB free, holding this job" >&2
    n=1; sleep 60
  done
  [ -n "$OFX_NPWAIT_LOG" ] && echo "waited $(( $(date +%s) - w0 ))" >> "$OFX_NPWAIT_LOG"
fi
exec "$OFX_NEXTPNR_BIN" "$@"
