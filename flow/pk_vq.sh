#!/usr/bin/env bash
cd ~/open-dfx-xc7 || exit 1
W=/mnt/c/Users/finnf/open-dfx-xc7-vivado
export SRC=$W/designs/exact RTE_OUT=$W/build/exact RTE_ROUTE_DUMP=0 RTE_ANY_SLOT=1
export RTE_NET_DELAYS=${PK_NET_DELAYS:-0}
export WSLENV="${WSLENV:+$WSLENV:}RTE_NET_DELAYS"
tag=$1; shift
for n in "$@"; do
  t0=$(date +%s)
  until [ -f "$SRC/$n/routes.txt" ] || [ $(( $(date +%s) - t0 )) -ge 2700 ]; do sleep 15; done
  bash flow/rte_dump_vivado.sh --run "$n" >> "build/pk/vq_${tag}.log" 2>&1
  echo "$n $(head -1 $RTE_OUT/$n/status.txt 2>/dev/null) $(grep wns_noicap $RTE_OUT/$n/slack.txt 2>/dev/null) | $(tail -1 $RTE_OUT/$n/place_log.txt 2>/dev/null)" >> "build/pk/vq_${tag}.res"
done
echo "PKVQ_DONE $tag" >> "build/pk/vq_${tag}.res"
