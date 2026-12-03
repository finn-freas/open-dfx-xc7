#!/usr/bin/env bash
cd ~/open-dfx-xc7 || exit 1
W=/mnt/c/Users/finnf/open-dfx-xc7-vivado/designs/exact
for n in "$@"; do
  src=build/exact/src/$n
  dst=$W/${n%_exact}_full_exact
  [ -f $src/routes.txt ] || { echo "no export $n"; continue; }
  [ -f $dst/routes.txt ] && { echo "exists ${n%_exact}_full_exact"; continue; }
  mkdir -p $dst
  cp $src/netlist.edf $src/constraints.xdc $src/top.txt $src/place.txt $src/macros.txt $src/lockpins.txt $src/const_routes.txt $dst/
  echo fixed > $dst/mode.txt
  cp $src/routes.txt $dst/routes.txt
  echo "${n%_exact}_full_exact $(wc -l < $dst/routes.txt) routes"
done
