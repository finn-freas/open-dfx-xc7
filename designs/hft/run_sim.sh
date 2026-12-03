#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/../.."
export PATH=$PWD/toolchain/oss-cad-suite/bin:$PATH
D=designs/hft
B=build/hft/sim
mkdir -p $B
iverilog -g2005 -Wall -o $B/tb_hft_core.vvp -s tb_hft_core $D/hft_tick/hft_core.v $D/tb/tb_hft_core.v
vvp -n $B/tb_hft_core.vvp | tee $B/tb_hft_core.log
iverilog -g2005 -o $B/tb_hft_tick.vvp -s tb_hft_tick $D/hft_tick/hft_core.v $D/hft_tick/hft_tick.v $D/tb/tb_hft_tick.v
vvp -n $B/tb_hft_tick.vvp | tee $B/tb_hft_tick.log
! grep -h -E '^FAIL' $B/tb_hft_core.log $B/tb_hft_tick.log
grep -q '^PASS' $B/tb_hft_core.log && grep -q '^PASS' $B/tb_hft_tick.log
