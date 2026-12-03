# HLS (Bambu) workstream: state and resume commands

User-facing doc: docs/hls.md (usage, comparison table, checks, install). This file is the working state.

## 2026-11-10 afternoon: resumed after the hard stop, finished

State found on disk (the earlier agent left no notes):
- Bambu 2026.11 built (`toolchain/bambu/install/bin/bambu`, 10:48). Not rebuilt.
- Uncommitted: docs/hls.md, ofx/hls.py, flow/hls_compare.py, install/bambu.sh (and the "cycles per call" wording in
  ofx/cli.py, left to the equivalence agent, who has committed that file since).
- Vitis HLS 2025.2 IS installed and ran (build/hls_eval/vitis_run.log, 00:42-00:49: csim/csynth/cosim OK for all
  five kernels). The Vitis side was fully measured in the night: ofx builds (ours_vitis.log), Vivado implementation
  (vivado_run1.log), Vivado timer on our placement (xtime_vitis.log).
- Bambu side: RTL + co-simulation for all five kernels (bambu_kernels.log, 11:00), ofx builds (ours_bambu.log,
  11:06); the Vivado run of the Bambu RTL (vivado_run2.log, 11:08) was killed after bambu_fir. No xtime for Bambu.
- docs/hls.md "Results" held TABLE_PLACEHOLDER (also in the committed version).

Done:
1. Review of the diff. Correct as far as checked, plus four defects found and fixed:
   - flow/hls_vivado.sh did not copy `kcells.txt` (written by flow/hls_vivado.tcl) back to
     build/hls_eval/vivado/<n>/, so `hls_compare.py vivado-collect` never saw the per-cell counts and the table
     fell back to Vivado's "Total LUTs" (LUT sites), against the method text; four Bambu kernels and vitis_dotprod
     had no row at all in `report_utilization -hierarchical`. The copy now includes kcells.txt.
   - Two [[hls]] kernels in one build failed in yosys: Bambu's library modules sit in include guards
     (`_<module>_DEFINED`), ofx prefixed the module names but not the guard macros. ofx/hls.py prefixes the guards
     too (cache key `rtl_format` 4).
   - examples/hls_isqrt missed timing with the release defaults (90-92 MHz at a 100 MHz clock, three seeds); the
     development tree's uncalibrated timer said 125.5 MHz, which is why it went unnoticed. `clock_ns = 7.0` in the
     example: 111.46 MHz on the calibrated timer, 34 cycles per call instead of 18 (8 ns: 103.87 MHz, 34 cycles).
   - No regression stage ran `ofx hls`. The `ofx` stage of install/release_regress.sh now runs examples/hls_isqrt
     through `ofx hls --sim --run` and `ofx build --run` when Bambu is installed (SKIP line otherwise).
   Not re-verified: the claim that libbambu fails to build with clang-19 without `CCC_OVERRIDE_OPTIONS` (it would
   need a rebuild), and the remote facts in the install table (latest tag, AppImage signature).
2. End to end (flow/hls_e2e.py, scratch projects in build/hls_e2e): 9 of 9 PASS. isqrt: co-simulation PASS 34 cycles
   per call, bitstream. Two kernels in one design (fir with its 16-word tap ROM + dotprod): co-simulation PASS
   (10258 and 260 cycles per call), ROM words in yosys identical to Bambu's array_428932.mem, second `ofx hls`
   skips both, bitstream (nextpnr timer 277 MHz, plain flow).
   Regression: `release_regress.sh --stages ofx` PASSED (blinky, blinky_off, blinky_seeds, blinky_miss, hls_isqrt),
   logs in ~/ofx-test/regress-hls/logs. Its first run FAILED on hls_isqrt (the timing miss above).
3. Comparison: all ten Vivado implementations OK (vivado_run3.log, 1020 s in one slot), five Vivado-timer runs on
   the Bambu placements OK (xtime_bambu.log; queued 12:21-14:38 behind the placement agents). Table in docs/hls.md.
   The Bambu ofx builds are the 11:05 ones (same collect() code except the guard-macro rename).

Open / not done:
- The yosys netlist of a kernel is not simulated against the C testbench (Bambu co-simulates its own RTL copy).
  A post-synthesis check would be `ofx check equiv` on a kernel or a Verilator run of the collected file.
- The comparison's ofx builds use the development tree's plain flow; with the release defaults (calibrated timer)
  the nextpnr-timer column would be lower and closer to the Vivado-timer column. Not rerun.
- Bambu with pragmas / `--pipelining` to close the latency gap on fir, crc32 and matmul: not tried.
- Dynamatic: not installed (docs/hls.md).

## Resume commands

```
# end-to-end check of ofx hls (scratch projects in build/hls_e2e, about 3 minutes when nextpnr is free)
python3 flow/hls_e2e.py > build/hls_e2e.log 2>&1; cat build/hls_e2e.log
# regression stage that covers ofx hls (release defaults; about 3 minutes)
bash install/release_regress.sh --run --prefix ~/ofx-test/prefix-cb2 --cache ~/ofx-test/cache-cb2 \
  --work ~/ofx-test/regress-hls --stages ofx
# comparison from scratch
bash flow/hls_vitis.sh build/hls_eval/vitis fir matmul crc32 hist dotprod          # Vitis HLS, in a Vivado slot
python3 flow/hls_compare.py bambu fir matmul crc32 hist dotprod                    # Bambu RTL + co-simulation
python3 flow/hls_compare.py ours vitis fir matmul crc32 hist dotprod               # ofx builds
python3 flow/hls_compare.py ours bambu fir matmul crc32 hist dotprod
rm -f /mnt/c/Users/finnf/open-dfx-xc7-vivado/hls_impl/*/status.txt                 # else finished designs are skipped
bash flow/hls_vivado.sh > build/hls_eval/vivado_run.log 2>&1                       # Vivado flow, one slot, ~17 min
rm -rf /mnt/c/Users/finnf/open-dfx-xc7-vivado/build/hls_xtime/bambu_*_placed       # same skip rule
bash flow/hls_xtime.sh bambu_fir bambu_matmul bambu_crc32 bambu_hist bambu_dotprod # Vivado timer on our placement
python3 flow/hls_compare.py table                                                  # markdown table for docs/hls.md
```
