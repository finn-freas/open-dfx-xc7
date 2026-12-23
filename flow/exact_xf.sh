#!/usr/bin/env bash
set -uo pipefail
W="${OFX_WIN_HOME:-/mnt/c/Users/${HOME##*/}}/open-dfx-xc7-vivado"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PREP=0; RUN=0
while [ $# -gt 0 ]; do
  case "$1" in --prep) PREP=1; shift;; --run) RUN=1; shift;; *) break;; esac
done
names=()
for n in "$@"; do
  n=${n#xf_}
  s=$W/designs/exact/$n; d=$W/designs/exact/xf_$n
  [ -f "$s/netlist.edf" ] || { echo "no export $n"; continue; }
  if [ ! -f "$d/netlist.edf" ]; then
    mkdir -p "$d"
    for f in constraints.xdc top.txt mode.txt place.txt lockpins.txt macros.txt routes.txt const_routes.txt loc.txt dump.flag; do
      [ -f "$s/$f" ] && cp "$s/$f" "$d/$f"
    done
    echo "$n" > "$d/xf.flag"
    cp "$s/netlist.edf" "$d/netlist.edf"
  fi
  names+=("xf_$n")
done
[ ${#names[@]} = 0 ] && exit 0
echo "sources: ${names[*]}"
if [ $PREP = 1 ] || [ $RUN = 0 ]; then exit 0; fi
export SRC=$W/designs/exact RTE_OUT=${RTE_OUT:-$W/build/exact} RTE_ROUTE_DUMP=0 RTE_ANY_SLOT=${RTE_ANY_SLOT:-1} RTE_NET_DELAYS=0
export WSLENV="RTE_NET_DELAYS${WSLENV:+:$WSLENV}"
cd "$ROOT" && bash flow/rte_dump_vivado.sh --run "${names[@]}"
