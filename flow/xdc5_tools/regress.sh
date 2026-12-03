#!/usr/bin/env bash
cd ~/open-dfx-xc7
[ $# = 0 ] && set -- base build/xdc5/bin/nextpnr-base new build/xdc5/bin/nextpnr-new
while [ $# -ge 2 ]; do
  TAG=$1; BIN=$2; shift 2
  ls designs/xdc | xargs -P 2 -I{} bash flow/xdc5_tools/run1.sh $TAG $BIN {}
done
echo REGRESS_DONE
