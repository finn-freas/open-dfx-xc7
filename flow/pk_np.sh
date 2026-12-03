#!/usr/bin/env bash
cd ~/open-dfx-xc7 || exit 1
v=$1
for d in $2; do
  vv=$v; [ $d = rv_mul ] && vv=${v}_dq
  for s in $3; do
    python3 flow/pk_bench.py --designs $d --variants $vv --seeds $s --run 2>&1 | grep -v "^\[run\]"
  done
done
echo NP_DONE $v
