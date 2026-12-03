#!/usr/bin/env bash
set -euo pipefail
SRC=$1; TAG=$2; OUT=$3
R=~/open-dfx-xc7
INC=$R/toolchain/oss-cad-suite/share/yosys/include
PY=$R/toolchain/buildenv/env/bin/python3.12
[ -x $PY ] || PY=python3
mkdir -p $OUT/techlibs/xilinx
for n in xilinx_dsp xilinx_dsp48a xilinx_dsp_CREG xilinx_dsp_cascade; do
  $PY $SRC/passes/pmgen/pmgen.py -o $OUT/techlibs/xilinx/${n}_pm.h $SRC/techlibs/xilinx/$n.pmg
done
sed "s/Pass(\"xilinx_dsp\"/Pass(\"xilinx_dsp_$TAG\"/" $SRC/techlibs/xilinx/xilinx_dsp.cc > $OUT/xilinx_dsp_$TAG.cc
grep -q "xilinx_dsp_$TAG" $OUT/xilinx_dsp_$TAG.cc
free_mb=$(free -m | awk '/Mem:/{print $7}'); [ "$free_mb" -ge 1500 ] || { echo "low memory ($free_mb MB)"; exit 1; }
g++ -std=c++20 -fPIC -O2 -D_YOSYS_ -DYOSYS_VER="0.70+186" -DYOSYS_MAJOR=0 -DYOSYS_MINOR=70 -DYOSYS_COMMIT=186 \
  -I$INC -I$OUT -shared -o $OUT/xilinx_dsp_$TAG.so $OUT/xilinx_dsp_$TAG.cc
echo "built $OUT/xilinx_dsp_$TAG.so"
