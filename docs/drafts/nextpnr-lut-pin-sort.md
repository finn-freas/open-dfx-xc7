# nextpnr-lut-pin-sort (draft, not posted, opt-in)

Base: release tree 49a2d45e (install/patches/nextpnr 0001-0039, TREE 114b9705). nextpnr-lut-pin-sort.patch is
commit ce37d3c0 of the clean worktree build/src/nextpnr-pinsort as a `git format-patch` file
(himbaechel/uarch/xilinx/xilinx.cc +160, xilinx.h +5; applies with `git am` on 49a2d45e, tree e85eb04e after it). Binary build/nextpnr-build/pinsort (build/pk/mk_pinsort_tree.sh). The
experiment tree build/src/nextpnr-pack carries the same code plus the other packing experiments
(docs/drafts/nextpnr-pack-experiments.patch).

## Why
With the LUT pin locks of nextpnr's routing removed, Vivado's router reaches +4.9 .. +15.7 % more Fmax on the very
same sites and bels (docs/wip/packing-decomposition.md, "nfree"): about half of the gap between cb_all2 and Vivado's
own placement in the exact import is the pin assignment. nextpnr's router already permutes LUT inputs
(LUT_PERMUTATION pips with per-pin delays), but the result is not ordered by criticality: on rv_soc s1 only 25 of 812
single LUTs have their inputs in slack order.

## What `-o lut-pin-sort=ROUNDS[,MODE]` does
After router2 has finished (XilinxImpl::postRoute, before fixup_routing):
1. a setup timing analysis on the routed design gives the slack of every LUT input;
2. for every letter position the logical inputs are sorted by slack and assigned the physical pins fastest first:
   A6 (only for a LUT alone on the 6LUT that does not use its own A6, and only with -o lut-a6-perm), then A5, A4, A3,
   A2, A1. MODE bit 0: single-input LUTs too; bit 1: 5LUT + 6LUT pairs too (shared inputs, A5 .. A1); bit 2:
   every routed net is ripped up for the second route, not only the nets of the reordered LUTs;
3. the chosen pins are stored in `lut_pin_force`; is_pip_unavail() closes every other permutation pip of those inputs;
4. the nets of the reordered inputs are ripped up and router2 runs again (incremental).
LUT RAM / SRL letters and LUTs with constant inputs are skipped. Without the option nothing runs (FASM identical to
cb_all2 on rv_soc, bram, rv_mul, rv_big seeds 1-3). The run used for the numbers is `lut-pin-sort=1,3` (pk_ps1m3 in
flow/pk_bench.py). Cost: +10-20 s per design (one more timing analysis and an incremental route).

## Checks
- rv_soc s1, s2, s3 bitstreams decode (fasm2bels) and pass the firmware bench 11/11 (flow/dpl_check.sh).
- The second route ends with 0 overused wires and router1's legality check routes 0 arcs.
- Not run: release_regress.sh, eth / DSP designs' functional checks (rv_mul / rv_big cannot be decoded: DSP tiles).

## Results (Vivado timer; docs/wip/packing-decomposition.md "Evaluation" has the tables)
- Exact import (Vivado routes to our pins), `lut-pin-sort=1,3`, 3 seeds x 4 designs against cb_all2 on the same seed:
  rv_soc +12.2 +8.0 +11.5, bram -0.3 -0.9 +3.2, rv_big +13.7 +4.8 -0.9, rv_mul +4.4 +8.7 +14.1 %; mean +6.5 % (t 4.0).
  `1,7` gives the same pins on all 12 runs, hence the same exact import.
- Full import (nextpnr's own routes), `lut-pin-sort=1,7`, seeds 1-2: rv_soc +7.8 +7.4, bram -2.1 -2.9, rv_big +16.4
  +3.8, rv_mul +2.5 +8.9 %; mean +5.2 % (t 2.3). `1,3`, seed 1: rv_soc +5.5, bram -0.5, rv_mul -0.4 %.
- Not adopted into install/patches: bram loses in its real routing. The patch file is ready for the stack
  (as 0040, TREE e85eb04e6c67f4d7a6cb901d14122cc7374d890d) for when that is solved.

## Open
- bram: the pin order gains nothing there and the second route is worse than the first. Next: reorder only LUTs with
  an input near the critical slack.
- Ordering uses nextpnr's slack, which ranks paths differently from Vivado's timer; nextpnr's own Fmax after the pass
  does not predict Vivado's verdict (rv_big -5 to -8 % own timer, +4 to +16 % Vivado).
- A LUT6's own A6 input stays on physical A6 (the A6 permutation pips are only legal for LUTs that leave A6 free).
- Checks: rv_soc s1 with 1,7 also passes decode + firmware 11/11. release_regress.sh not run.
