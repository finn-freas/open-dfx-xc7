# nextpnr-carry-macro.patch (draft, experiments only, NOT for the patch stack as it is)

`git diff` of the worktree build/src/nextpnr-cmac against release tree 9c382b6e (4 files, about +880 lines). The
name is the workstream's (docs/wip/carry-macro.md); no carry macro was built - the patch holds the prototypes of
its second part, all opt-in. Without the options the FASM is identical to cb_all2 (rv_mul and rv_soc, seed 1,
checked on the first two builds; the later additions are behind the same keys).

- `-o hifo-pull=FANOUT[,WEIGHT[,MINCRIT[,EXP[,CONE[,CONESCALE]]]]]` (common/place/placer_static.cc): every net
  with at least FANOUT users gets a 2-pin wirelength term between its driver and each sink with criticality >=
  MINCRIT, weight WEIGHT x crit^EXP in units of one net pin's weight (not rescaled, not divided by fanout); with
  CONE > 0 such a driver also pulls the drivers of its inputs, CONE levels deep. Result: loses rv_mul in every form.
- `-o hifo-log=FILE`: diagnostic, forces on the drivers of nets with 13 or more users at the end of the global
  placement.
- sa-refine keys `crp=ROUNDS`, `crpn`, `crpwin`, `crpr`, `crpwl`, `crptry`, `crpgain`, `crptime`, `crpchain`,
  `crpdbg`, and the group mode `crpg=DEPTH`, `crpgn`, `crpgmax`, `crpgwl` (himbaechel/uarch/xilinx/sa_refine.cc):
  critical-cell re-placement after the annealing. Candidates around the cell, around the criticality-weighted
  centroid of its connections and around its worst neighbours; units single cell / LUT + flip-flop cluster / whole
  slice swap / (crpchain=1) whole carry chain / (crpg) a group of slices around the cell's near-critical arcs;
  scored by a slack bound from the arc model (groups: weighted delay change), kept only when a full timing
  analysis confirms it.

Result (docs/wip/carry-macro.md, part 2): `crp=8` alone is the candidate (+1.8 % over 15 runs, no design below
cb_all2 on its seed mean); the rest is not adoptable. For the stack the crp part has to be cut out into its own
tree first. Build: build/nextpnr-build/cmac2_build.sh (binary `cmac2`); variants in flow/cmac_bench.py.
