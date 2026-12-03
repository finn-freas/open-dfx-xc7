#!/usr/bin/env bash
cd ~/open-dfx-xc7
P=$1; I=$2
mkdir -p $P
[ -f $P/chipdb-xc7a50t.bin ] && { echo "exists $P"; exit 0; }
source toolchain/buildenv/env.sh 2>/dev/null
until [ $(free -m | awk '/Mem:/{print $7}') -ge 4500 ]; do sleep 30; done
PYTHONDONTWRITEBYTECODE=1 python3 build/src/nextpnr-tmr/himbaechel/uarch/xilinx/gen/xilinx_gen.py --xray toolchain/openxc7/share/nextpnr/external/prjxray-db/artix7 --device xc7a50t --metadata build/chipdb/meta/artix7 --bba $P/chipdb-xc7a50t.bba --cell-timing $I/cell-timing-xc7a50t.json --route-timing $I/route-timing-xc7a50t.json --lut-a6-perm --lut-pin-delay "$(tr -d ' \n' < $I/lut-pin-delay-xc7a50t.txt)" > $P/gen.log 2>&1 &&
build/nextpnr-build/stock/bba/bbasm --le $P/chipdb-xc7a50t.bba $P/chipdb-xc7a50t.bin >> $P/gen.log 2>&1
echo "GEN rc=$?" >> $P/gen.log
rm -f $P/chipdb-xc7a50t.bba
tail -1 $P/gen.log
