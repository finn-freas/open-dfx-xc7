# WIP: replication / location split of critical high-fanout flip-flops -- state file

## 2026-11-11: fifth stage, worst-path mode (`wpr=1`) -- FINISHED, NOT ADOPTED
Owner: the worst-path replication agent (started 2026-11-11 01:30). Everything below this section is the earlier
agents' and is unchanged.

**Verdict (04:40).** Three variants of the oracle-shaped loop, each 3 seeds x 5 designs against cb_all2 on the same
seed, gate on the calibrated cell timing (cal2): none is adopted. cb2_wpr +0.31 % (t 1.1), cb2_wpc (candidate
settings) +0.24 % (t 1.1), cb2_wpce (+ equivalence rewiring) +0.00 % (t 0.0); in all three hft_tick's seed mean is
below cb_all2 (-0.38 / -0.10 / -1.28 %), which the acceptance forbids, and no design mean has t >= 2. What did
work: the pass is an exact no-op where it keeps nothing (10-11 of 15 runs), it never made more than 10 cells, no run
lost more than 2 % except wpce hft_tick s2 (-2.9 %), and where the model's worst path is one Vivado also sees as
worst (rv_soc s1 / s2, rv_mul s3) Vivado agrees with the gate (+0.07..+0.29 ns WNS). The gain is far below the
oracle (+7.9 % on rv_soc, +4.0 % on rv_mul, +6.0 % on rv_big) because the model's worst path is not where the
oracle's gain is: on rv_mul / rv_big the only copyable flip-flop on it fails legality without its D LUT, bram's
has nothing to copy, and on hft_tick the model is ~3 ns pessimistic on LUTRAM write paths and copies for them.


Task: the oracle's shape (Vivado's critical-cell phase: 6-10 new cells per run, each copy takes 1-4 critical
loads) as an iterative loop on the release tree, gated on the best timer available, 3 seeds x 5 designs against
cb_all2 on the same seed.

### What is built (frozen 2026-11-11 ~02:00, before any run of it)
- Base: worktree build/src/nextpnr-wpr = RELEASE tree e5304312 (patches 0001-0041; the tree of
  build/src/nextpnr-rel41) + replicate.cc of build/src/nextpnr-kmr (all earlier modes, kmr3's exact undo) + the
  hooks (xilinx.cc option and postPlace call, xilinx.h, hardblock_timing.cc carry-DI stand-in, CMakeLists).
  Build build/nextpnr-build/wpr (build/nextpnr-build/wpr_build.sh). Variants in flow/wpr_bench.py (binary `wpr`,
  cb_all2 arguments, chipdb build/chipdb-rcal-a6pd = the control's). Patch: docs/drafts/nextpnr-replicate-worstpath.patch.
- Loop (Beraudo & Lillis, DAC 2003, critical-cell replication, one change at a time):
  1. worst endpoint of the model and its worst path (back through the input of least slack, as the cc mode);
  2. candidates: every flip-flop (Q) or LUT (O6) on the path whose net has >= 2 sinks and that the earlier modes'
     driver test accepts (plain FDRE/FDSE/FDCE/FDPE on a BUFG clock; plain LUT not in a carry / mux / pair cluster;
     no KEEP-like attribute; no timing exception); the copy takes the path's sink and the other sinks of that net
     within `wprwin` = 100 ps of it, at most `wprmax` = 4 (LUT inputs, FF D, carry, BRAM / DSP inputs; never CE /
     SR, never a sink in the driver's own tile); the original keeps the rest (at least one sink) and does not move;
  3. placements per candidate: copy on the free legal bel nearest to the centroid of its sinks; for a flip-flop
     fed by a LUT of its tile also with that LUT copied along; and the free legal bel nearest to the original
     (load relief);
  4. every candidate x placement is made, the design re-timed (a full analysis, which is exact for the model),
     then taken back in the reverse order of apply (kmr3's exact undo); trials ranked by the model's worst slack;
     the first one that passes the gate is made again for real; trials ranked above it that fail count as
     rejects;
  5. stop after `wprn` = 10 kept changes, `wprk` = 8 rejects in a row, or when the worst path has no candidate /
     no trial passes. At most 10 copies (+ at most 10 D-LUT copies) per run.
- Gate (all on the pass's model; frozen with the defaults above):
  - G1: the design's worst slack (every endpoint, the copies' own D / CE / SR pins included) rises by `wpreps` =
    30 ps (set from 10 to 30 before any run, on the coordinator's note that cal2 leaves clock skew unmodelled and 21 % of endpoints ~119 ps optimistic);
  - G2: no endpoint that existed before loses more than `wprallow` = 20 ps if its new slack is within `wprband` =
    500 ps of the new worst slack (this is the term the k-means gate lacked: the other sinks of the input nets, and
    every path whose arcs the copy's extra load lengthens, are endpoints of this check);
  - G3: the copy's D / CE / SR pins, against the original's same pin before, under the same rule.
  CE / SR are therefore IN the gate (conservative: a copy whose control arrival gets critical is refused).
- Timer the gate uses: the pass's own arc model (Vivado-fitted arcs: -228 + 1.711 x delay matrix + 102 x
  log2(sinks / 2), CE / SR -275 ps; unchanged from the earlier stages) with the CELL timing read from a second
  chipdb, `gatedb=FILE`: the pass maps that chipdb and swaps the speed-grade pointer while it times (ids, cell
  types and speed grade are checked to match the loaded chipdb; placement and routing never see it). Main variant
  `cb2_wpr`: gatedb = build/wpr/chipdb-cal2-59914138.bin, a frozen copy of the timer-accuracy agent's
  build/tmr/chipdb-cal2 (sha256 59914138...; LUT 124 ps, O5 150, FF CE setup 16, SR setup 335, CARRY4 DI arcs
  present; its pip-class changes do not matter here because no net is routed when the pass runs). The placement
  and routing chipdb of every run is the control's, build/chipdb-rcal-a6pd (sha256 974a2480...).
- Control and why the cal2 code patch is NOT in this binary (coordinator's message 02:10 asked for cal2 as the gate's
  timing source with CE / SR included: done as above). The control is cb_all2 itself (ua_dxy / ua_dxy_dq /
  cb_all2 hft_tick runs, binary `combo`, chipdb build/chipdb-rcal-a6pd), whose Vivado exact imports exist. The
  wpr binary without the option must give exactly that FASM (checked by cb2_wpnoop). docs/drafts/nextpnr-timer-cal2.patch
  would change the control itself: its init_clock_tree() sets a 35 ps system-jitter uncertainty by default, which
  moves the timing-driven router and placer, so no run of a cal2-patched binary can share cb_all2's placement and
  FASM. Its other parts (generator, LUT-input route delay after fixup_routing, clock tree) act only on chipdb
  generation and routed nets, not on a post-placement analysis. What cal2 changes in a post-placement analysis is
  the cell timing in the chipdb, and that is exactly what `gatedb` swaps in. Its uncertainty (35 ps on every
  same-clock path) is a constant that cancels in G1-G3. So: same placement, same placement/routing chipdb, only
  the gate's cell timing is cal2.
- Candidate settings (coordinator's message 02:20; implemented as `wpc=1`, variant `cb2_wpc`, binary
  build/nextpnr-build/wpr2 = the same worktree built again so that the running wpr chain is not relinked; the wpr
  variants are unaffected by the added code). Per step, on the worst path: one candidate per copyable driver whose
  net's worst slack is within `wpcmargin` (0.4) x the period of the worst slack; candidates tried one at a time in
  the order of their path arc's model delay (longest first), the first that passes is kept, `wprk` rejects in a
  row stop. The copy takes the net's most critical movable sink plus the sinks of the same cluster of a 2-means
  split of the net's movable sinks by position that are within min(`wpcpull` 600, `wpcfar` 400) = 400 ps of it
  (as stated the two ranges overlap, so the smaller one decides), at most 4; the copy sits on the free legal bel
  nearest to that cluster's centre (a flip-flop alone first, with its D LUT if alone it does not fit); the
  original stays. Gate: G1 as above (30 ps), G2 / G3 with allowance `wprallow` = 150 ps on EVERY endpoint (no
  band). The margin has no effect in this formulation (every net on the worst path has a sink at the worst slack),
  so the 2-3 % form is the same run and is not made. Point (5) (equivalence rewiring, "driver replaced") is
  second priority: not started.
- No-op checks (to be run): `cb2_wpnoop` (no option) and `cb2_wpz` (the pass runs, every trial is made, timed
  and taken back, eps 1000 ns so none passes) must give the cb_all2 FASM on rv_soc, rv_mul, bram, rv_big,
  hft_tick seed 1.

### State (keep current)
- 04:40 FINISHED. All 45 runs placed, every run with changes timed by Vivado (5 + 5 + 1 exact imports; the others
  have the FASM of the control or of cb2_wpc). Nothing running. WSL restarts at 04:11-04:27 killed the wpc queue
  twice; the runs in flight were checked (status rc 0, unplaced cells = the control's) or re-queued.
- No-op checks PASSED: cb2_wpnoop (binary wpr, no option), cb2_wpz (pass on, every trial made / timed / taken back,
  none kept), cb2_wpcz (wpr2), cb2_wpcez (wpr3) give the cb_all2 FASM on all 5 designs at seed 1; base placement
  (last sa-refine line) = the control's on all 45 runs (rv_big included: the release tree reproduces it).
- Functional check (flow/dpl_check.sh, rv_soc firmware): cb2_wpr s1 / s2, cb2_wpc s1 / s2: fails=0.

### cb2_wpr, 15 runs (Vivado timer, exact import, % vs cb_all2 on the same seed; `python3 build/wpr/tab.py cb2_wpr`)
Every timed run: base placement = the control's, the copies placed by place_cell, the unplaced cells are exactly the
control's (build/kmr/fails.sh), 0 routing errors, 0 errors / critical warnings (build/kmr/chk.sh). Runs that keep no
change have the control's FASM (checked) and so the control's Vivado result. Oracle = Vivado's phys_opt on the
same placement. Placement / routing chipdb build/chipdb-rcal-a6pd for every run; gate cell timing
build/wpr/chipdb-cal2-59914138.bin.

| design | seed | cb_all2 MHz | cb2_wpr MHz | gain % | oracle % | changes, cells | model WNS ns | worst path after (Vivado) |
|---|---|---|---|---|---|---|---|---|
| rv_mul | 1 | 124.81 | 124.81 | +0.0 | +3.8 | 0 kept / 3 trials (3 rej), 0 cells (0 FF) (= control) | -3.859 -> -3.859 | 337:slice$12011/C -> $auto$ff.cc:337:slice$11886/S |
| rv_mul | 2 | 113.90 | 113.90 | +0.0 | +4.6 | 0 kept / 3 trials (3 rej), 0 cells (0 FF) (= control) | -4.104 -> -4.104 | 337:slice$12010/C -> $auto$ff.cc:337:slice$11886/S |
| rv_mul | 3 | 114.65 | 115.57 | +0.8 | +3.6 | 2 kept / 11 trials (1 rej), 2 cells (1 FF) | -3.714 -> -3.517 | ram.0.0/CLKARDCLK -> $auto$ff.cc:337:slice$17547/D |
| rv_mul | mean | | | **+0.27** (n 3, t 1.0) | | | | |
| rv_soc | 1 | 115.25 | 119.23 | +3.5 | +7.3 | 2 kept / 16 trials (4 rej), 2 cells (0 FF) | -3.732 -> -3.299 | 337:slice$10967/C -> $auto$ff.cc:337:slice$10845/S |
| rv_soc | 2 | 109.43 | 111.10 | +1.5 | +10.6 | 2 kept / 10 trials (2 rej), 2 cells (0 FF) | -4.311 -> -3.908 | 337:slice$10926/C -> $auto$ff.cc:337:slice$10845/S |
| rv_soc | 3 | 112.17 | 112.17 | +0.0 | +5.8 | 0 kept / 4 trials (4 rej), 0 cells (0 FF) (= control) | -3.980 -> -3.980 | 337:slice$10967/C -> $auto$ff.cc:337:slice$10845/S |
| rv_soc | mean | | | **+1.66** (n 3, t 1.7) | | | | |
| bram | 1 | 149.10 | 149.10 | +0.0 | +0.4 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= control) | -1.734 -> -1.734 | .mem.0.0/CLKBWRCLK -> $auto$ff.cc:337:slice$3008/D |
| bram | 2 | 150.33 | 150.33 | +0.0 | +0.0 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= control) | -1.802 -> -1.802 | .mem.0.0/CLKBWRCLK -> $auto$ff.cc:337:slice$3126/D |
| bram | 3 | 142.19 | 142.19 | +0.0 | +5.8 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= control) | -2.020 -> -2.020 | .mem.0.0/CLKBWRCLK -> $auto$ff.cc:337:slice$3254/D |
| bram | mean | | | **+0.00** (n 3, t nan) | | | | |
| rv_big | 1 | 88.90 | 88.90 | +0.0 | +13.4 | 0 kept / 4 trials (4 rej), 0 cells (0 FF) (= control) | -5.591 -> -5.591 | 337:slice$14212/C -> $auto$ff.cc:337:slice$14087/S |
| rv_big | 2 | 98.38 | 98.38 | +0.0 | +4.5 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= control) | -5.657 -> -5.657 | 337:slice$14211/C -> $auto$ff.cc:337:slice$14087/S |
| rv_big | 3 | 105.56 | 105.56 | +0.0 | +0.0 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= control) | -5.323 -> -5.323 | 337:slice$13954/C -> $auto$ff.cc:337:slice$16702/D |
| rv_big | mean | | | **+0.00** (n 3, t nan) | | | | |
| hft_tick | 1 | 109.27 | 109.27 | +0.0 | - | 0 kept / 10 trials (8 rej), 0 cells (0 FF) (= control) | -7.700 -> -7.700 | pos_ram.0.2.genblk1.genblk1[0].genblk1.slice/SP/WE |
| hft_tick | 2 | 110.60 | 111.42 | +0.7 | - | 3 kept / 25 trials (6 rej), 4 cells (1 FF) | -8.234 -> -7.293 | 337:slice$12978/C -> $auto$ff.cc:337:slice$11942/R |
| hft_tick | 3 | 112.64 | 110.51 | -1.9 | - | 5 kept / 41 trials (7 rej), 6 cells (3 FF) | -7.876 -> -6.863 | 337:slice$12274/C -> $auto$ff.cc:337:slice$12478/R |
| hft_tick | mean | | | **-0.38** (n 3, t -0.5) | | | | |

all 15 runs: mean +0.31 %, t 1.1; mean of the 5 design means +0.31 %, t over designs 0.9; designs below cb_all2 on their seed mean: 1; runs below -2 %: 0

**Verdict cb2_wpr: NOT adopted.** 15 runs mean +0.31 %, t 1.1; hft_tick's seed mean is below cb_all2 (-0.38 %, s3
-1.9 %), which the acceptance forbids. What it does: 10 of 15 runs keep nothing (the pass is then an exact no-op);
copies are made on 5 runs, 2-6 cells each (oracle 0-11). rv_soc gains on 2 of 3 seeds (+3.5 / +1.5 %; mean
+1.66 %, t 1.7) with 2 LUT copies each, where the oracle gains +7.3 / +10.6 / +5.8; rv_mul s3 +0.8 % (the copied LUT
reintegrate$87353 is one the oracle copies too).

Does Vivado agree with the gate (`python3 build/wpr/agree.py cb2_wpr`, build/wpr/agree_wpr.txt): every kept change
raised the model's worst slack by >= 30 ps, so the gate predicted a gain on all 5 runs with copies. Vivado's WNS rose
on 4 of 5 (rv_soc s1 +0.290 / model +0.433 ns, rv_soc s2 +0.137 / +0.403, rv_mul s3 +0.069 / +0.197, hft_tick s2
+0.067 / +0.941) and fell on hft_tick s3 (-0.171 / +1.013). Per kept step, Vivado's slack at the endpoint the model
improved: rv_soc s1 slice$10982 -2.481 -> -1.395, rv_soc s2 slice$10993 -2.504 -> -1.830, rv_mul s3 slice$11886
-3.722 -> -3.511 (agree); hft_tick s2 / s3: the LUTRAM write-enable endpoints the model improved got WORSE in Vivado
(e.g. -4.700 -> -4.897, -4.455 -> -4.575, -4.602 -> -4.716): disagree. On hft_tick the model's worst slack is
-7.7..-8.2 ns against Vivado's -4.9..-5.2 ns: the gate's model is ~3 ns pessimistic on the LUTRAM ADDR / WE paths
(cal2 changed cell timing only; the arc model of the pass was never fitted on LUTRAM pins), so it chases a path
class Vivado does not see as worst.
Functional check (flow/dpl_check.sh, rv_soc firmware): cb2_wpr s1 / s2 and cb2_wpc s1 / s2: fails=0.

### cb2_wpc (candidate settings), 15 runs (`python3 build/wpr/tab.py cb2_wpc`)
Same checks as above, all clean (unplaced cells = the control's, 0 routing errors).

| design | seed | cb_all2 MHz | cb2_wpc MHz | gain % | oracle % | changes, cells | model WNS ns | worst path after (Vivado) |
|---|---|---|---|---|---|---|---|---|
| rv_mul | 1 | 124.81 | 124.81 | +0.0 | +3.8 | 0 kept / 2 trials (2 rej), 0 cells (0 FF) (= control) | -3.859 -> -3.859 | 337:slice$12011/C -> $auto$ff.cc:337:slice$11886/S |
| rv_mul | 2 | 113.90 | 113.90 | +0.0 | +4.6 | 0 kept / 2 trials (2 rej), 0 cells (0 FF) (= control) | -4.104 -> -4.104 | 337:slice$12010/C -> $auto$ff.cc:337:slice$11886/S |
| rv_mul | 3 | 114.65 | 115.71 | +0.9 | +3.6 | 2 kept / 5 trials (3 rej), 2 cells (0 FF) | -3.714 -> -3.499 | ram.0.0/CLKARDCLK -> $auto$ff.cc:337:slice$17547/D |
| rv_mul | mean | | | **+0.31** (n 3, t 1.0) | | | | |
| rv_soc | 1 | 115.25 | 118.62 | +2.9 | +7.3 | 1 kept / 6 trials (5 rej), 1 cells (0 FF) | -3.732 -> -3.605 | 337:slice$10967/C -> $auto$ff.cc:337:slice$10845/S |
| rv_soc | 2 | 109.43 | 109.47 | +0.0 | +10.6 | 1 kept / 4 trials (3 rej), 1 cells (0 FF) | -4.311 -> -4.214 | 337:slice$10925/C -> $auto$ff.cc:337:slice$10845/S |
| rv_soc | 3 | 112.17 | 112.17 | +0.0 | +5.8 | 0 kept / 2 trials (2 rej), 0 cells (0 FF) (= control) | -3.980 -> -3.980 | 337:slice$10967/C -> $auto$ff.cc:337:slice$10845/S |
| rv_soc | mean | | | **+0.99** (n 3, t 1.0) | | | | |
| bram | 1 | 149.10 | 149.10 | +0.0 | +0.4 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= control) | -1.734 -> -1.734 | .mem.0.0/CLKBWRCLK -> $auto$ff.cc:337:slice$3008/D |
| bram | 2 | 150.33 | 150.33 | +0.0 | +0.0 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= control) | -1.802 -> -1.802 | .mem.0.0/CLKBWRCLK -> $auto$ff.cc:337:slice$3126/D |
| bram | 3 | 142.19 | 142.19 | +0.0 | +5.8 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= control) | -2.020 -> -2.020 | .mem.0.0/CLKBWRCLK -> $auto$ff.cc:337:slice$3254/D |
| bram | mean | | | **+0.00** (n 3, t nan) | | | | |
| rv_big | 1 | 88.90 | 88.90 | +0.0 | +13.4 | 0 kept / 2 trials (2 rej), 0 cells (0 FF) (= control) | -5.591 -> -5.591 | 337:slice$14212/C -> $auto$ff.cc:337:slice$14087/S |
| rv_big | 2 | 98.38 | 98.38 | +0.0 | +4.5 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= control) | -5.657 -> -5.657 | 337:slice$14211/C -> $auto$ff.cc:337:slice$14087/S |
| rv_big | 3 | 105.56 | 105.56 | +0.0 | +0.0 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= control) | -5.323 -> -5.323 | 337:slice$13954/C -> $auto$ff.cc:337:slice$16702/D |
| rv_big | mean | | | **+0.00** (n 3, t nan) | | | | |
| hft_tick | 1 | 109.27 | 109.27 | +0.0 | - | 0 kept / 5 trials (5 rej), 0 cells (0 FF) (= control) | -7.700 -> -7.700 | pos_ram.0.2.genblk1.genblk1[0].genblk1.slice/SP/WE |
| hft_tick | 2 | 110.60 | 111.35 | +0.7 | - | 10 kept / 17 trials (7 rej), 10 cells (0 FF) | -8.234 -> -7.371 | pos_ram.0.0.genblk1.genblk1[0].genblk1.slice/SP/WE |
| hft_tick | 3 | 112.64 | 111.52 | -1.0 | - | 3 kept / 9 trials (6 rej), 4 cells (2 FF) | -7.876 -> -6.977 | 337:slice$12265/C -> $auto$ff.cc:337:slice$12478/R |
| hft_tick | mean | | | **-0.10** (n 3, t -0.2) | | | | |

all 15 runs: mean +0.24 %, t 1.1; mean of the 5 design means +0.24 %, t over designs 1.2; designs below cb_all2 on their seed mean: 1; runs below -2 %: 0

### cb2_wpce (cb2_wpc + equivalence rewiring), 15 runs (`python3 build/wpr/tab.py cb2_wpce cb2_wpc`)
Rewiring found an equivalent driver once in 15 runs (hft_tick s2, step 9: a copy's input moved to an earlier copy of
the same LUT); no copy was left without loads. 14 of the 15 runs have the FASM of cb2_wpc or of the control
(build/wpr/cesame.sh) and take that result; only hft_tick s2 was timed on its own.

| design | seed | cb_all2 MHz | cb2_wpce MHz | gain % | oracle % | changes, cells | model WNS ns | worst path after (Vivado) |
|---|---|---|---|---|---|---|---|---|
| rv_mul | 1 | 124.81 | 124.81 | +0.0 | +3.8 | 0 kept / 2 trials (2 rej), 0 cells (0 FF) (= cb2_wpc) (= control) | -3.859 -> -3.859 | 337:slice$12011/C -> $auto$ff.cc:337:slice$11886/S |
| rv_mul | 2 | 113.90 | 113.90 | +0.0 | +4.6 | 0 kept / 2 trials (2 rej), 0 cells (0 FF) (= cb2_wpc) (= control) | -4.104 -> -4.104 | 337:slice$12010/C -> $auto$ff.cc:337:slice$11886/S |
| rv_mul | 3 | 114.65 | 115.71 | +0.9 | +3.6 | 2 kept / 5 trials (3 rej), 2 cells (0 FF) (= cb2_wpc) | -3.714 -> -3.499 | ram.0.0/CLKARDCLK -> $auto$ff.cc:337:slice$17547/D |
| rv_mul | mean | | | **+0.31** (n 3, t 1.0) | | | | |
| rv_soc | 1 | 115.25 | 118.62 | +2.9 | +7.3 | 1 kept / 6 trials (5 rej), 1 cells (0 FF) (= cb2_wpc) | -3.732 -> -3.605 | 337:slice$10967/C -> $auto$ff.cc:337:slice$10845/S |
| rv_soc | 2 | 109.43 | 109.47 | +0.0 | +10.6 | 1 kept / 4 trials (3 rej), 1 cells (0 FF) (= cb2_wpc) | -4.311 -> -4.214 | 337:slice$10925/C -> $auto$ff.cc:337:slice$10845/S |
| rv_soc | 3 | 112.17 | 112.17 | +0.0 | +5.8 | 0 kept / 2 trials (2 rej), 0 cells (0 FF) (= cb2_wpc) (= control) | -3.980 -> -3.980 | 337:slice$10967/C -> $auto$ff.cc:337:slice$10845/S |
| rv_soc | mean | | | **+0.99** (n 3, t 1.0) | | | | |
| bram | 1 | 149.10 | 149.10 | +0.0 | +0.4 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= cb2_wpc) (= control) | -1.734 -> -1.734 | .mem.0.0/CLKBWRCLK -> $auto$ff.cc:337:slice$3008/D |
| bram | 2 | 150.33 | 150.33 | +0.0 | +0.0 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= cb2_wpc) (= control) | -1.802 -> -1.802 | .mem.0.0/CLKBWRCLK -> $auto$ff.cc:337:slice$3126/D |
| bram | 3 | 142.19 | 142.19 | +0.0 | +5.8 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= cb2_wpc) (= control) | -2.020 -> -2.020 | .mem.0.0/CLKBWRCLK -> $auto$ff.cc:337:slice$3254/D |
| bram | mean | | | **+0.00** (n 3, t nan) | | | | |
| rv_big | 1 | 88.90 | 88.90 | +0.0 | +13.4 | 0 kept / 2 trials (2 rej), 0 cells (0 FF) (= cb2_wpc) (= control) | -5.591 -> -5.591 | 337:slice$14212/C -> $auto$ff.cc:337:slice$14087/S |
| rv_big | 2 | 98.38 | 98.38 | +0.0 | +4.5 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= cb2_wpc) (= control) | -5.657 -> -5.657 | 337:slice$14211/C -> $auto$ff.cc:337:slice$14087/S |
| rv_big | 3 | 105.56 | 105.56 | +0.0 | +0.0 | 0 kept / 0 trials (0 rej), 0 cells (0 FF) (= cb2_wpc) (= control) | -5.323 -> -5.323 | 337:slice$13954/C -> $auto$ff.cc:337:slice$16702/D |
| rv_big | mean | | | **+0.00** (n 3, t nan) | | | | |
| hft_tick | 1 | 109.27 | 109.27 | +0.0 | - | 0 kept / 5 trials (5 rej), 0 cells (0 FF) (= cb2_wpc) (= control) | -7.700 -> -7.700 | pos_ram.0.2.genblk1.genblk1[0].genblk1.slice/SP/WE |
| hft_tick | 2 | 110.60 | 107.43 | -2.9 | - | 9 kept / 20 trials (11 rej), 9 cells (0 FF) | -8.234 -> -7.415 | .pos_ram.0.3.genblk1.genblk1[2].genblk1.slice/SP/I |
| hft_tick | 3 | 112.64 | 111.52 | -1.0 | - | 3 kept / 9 trials (6 rej), 4 cells (2 FF) (= cb2_wpc) | -7.876 -> -6.977 | 337:slice$12265/C -> $auto$ff.cc:337:slice$12478/R |
| hft_tick | mean | | | **-1.28** (n 3, t -1.5) | | | | |

all 15 runs: mean +0.00 %, t 0.0; mean of the 5 design means +0.00 %, t over designs 0.0; designs below cb_all2 on their seed mean: 1; runs below -2 %: 1

hft_tick s2 shows the routing noise of one run: wpc and wpce differ by one rewired LUT pin and read +0.7 / -2.9 %.

### Gate statistics (15 runs each; the pass's own counters)
| variant | steps | trials | not legal | kept | rejected: worst slack not up 30 ps / an endpoint worse / a copy's own pin worse |
|---|---|---|---|---|---|
| cb2_wpr | 29 | 127 | 10 | 14 (5 runs; 4 FF + 10 LUT copies, 3 FF with their D LUT) | 42: 41 / 1 / 0 |
| cb2_wpc | 31 | 54 | 0 | 17 (5 runs) | 37: 31 / 0 / 6 |
| cb2_wpce | 31 | 57 | 0 | 16 + 1 rewire (5 runs) | 41: 35 / 0 / 6 |

Vivado vs the gate, per run with changes (model WNS gain / Vivado WNS gain, ns; build/wpr/agree_*.txt):
wpr rv_soc s1 +0.433 / +0.290, rv_soc s2 +0.403 / +0.137, rv_mul s3 +0.197 / +0.069, hft_tick s2 +0.941 / +0.067,
hft_tick s3 +1.013 / -0.171; wpc rv_soc s1 +0.127 / +0.247, rv_soc s2 +0.097 / +0.003, rv_mul s3 +0.215 / +0.080,
hft_tick s2 +0.863 / +0.061, hft_tick s3 +0.899 / -0.089; wpce hft_tick s2 +0.819 / -0.266. Sign agrees on 8 of
11; the 3 disagreements are all hft_tick (LUTRAM write-enable endpoints, where the model is ~3 ns pessimistic).

### If this is taken further (not started)
1. Gate only on path classes whose model error is known to be small (on hft_tick the pass's arc model was never
   fitted to LUTRAM ADDR / WE pins); or fit the pass's arc model again with cal2's cell timing on the lock-free
   imports and with LUTRAM / CE / SR sinks as their own classes.
2. rv_mul / rv_big: the copy the oracle makes (pcpi_rs1[0/1]) needs the flip-flop copied WITHOUT its D LUT, and
   the tile check refuses that when the D LUT is a 5LUT whose xMUX exit is taken; a copy that re-places the D LUT
   pair next to the original (one more placement) or a legaliser move of the 5LUT would open it.
3. Work on the next-worst endpoints too: Vivado's worst path differs from the model's on hft_tick and rv_soc s3;
   the oracle acts on its own worst paths, which our model ranks lower.

### Resume commands
```
cd ~/open-dfx-xc7
python3 build/wpr/tab.py cb2_wpr          # 15-run table vs cb_all2 with the oracle (cb2_wpc / cb2_wpce likewise)
cat build/wpr/npr_wpr.out                 # per run: FASM = control?, base = control?, pass summary
# restart after a stop (all skip finished work; remove build/exact/claims/<name> of a killed Vivado run first):
setsid nohup bash build/wpr/npr.sh "1 2 3" "wpr" >> build/wpr/npr_wpr.out 2>&1 < /dev/null &
bash build/wpr/start_vq.sh build/wpr/npr_wpr.out                    # Vivado queue (RTE_NET_DELAYS=0)
setsid nohup bash build/wpr/chain_wpc.sh > build/wpr/chain_wpc.out 2>&1 < /dev/null &
RTE_NET_DELAYS=0 setsid nohup bash build/wpr/vq2.sh build/wpr/npr_wpc.out >> build/wpr/vq_wpc.out 2>&1 < /dev/null &
setsid nohup bash build/wpr/chain_wpce.sh > build/wpr/chain_wpce.out 2>&1 < /dev/null &
```
Builds: build/nextpnr-build/wpr_build.sh, wpr2_build.sh, wpr3_build.sh (one worktree, three directories; never
relink one under a running chain).

## 2026-11-10 night / 11-11: fourth stage, k-means mode (`kmr=1`) -- FINISHED, NOT ADOPTED
Owner: the k-means replication agent (2026-11-10 21:00 - 2026-11-11 01:35). Everything below this section is the
earlier agent's and is unchanged.

**Verdict.** The formulation as specified (all sinks split by position, copy at the centroid, gate on the
model's worst slack) is NOT adoptable: the gate keeps nothing for flip-flop drivers, and without the gate bram loses
10 %. The variant that came out of reading the oracle, `cb2_kmy4` = only the critical sinks leave the net
(`kmcrit=1:kmcwin=300`), copy at their centroid, gate 4, was +4.3 % on seed 1 and does NOT hold on three seeds
and five designs: mean +1.09 %, t 1.1, bram -0.1 % and hft_tick -0.9 % on their seed means, rv_mul s3 -2.2 %,
rv_big s3 -4.8 % (section "cb2_kmy4, three seeds"). Nothing is adopted, no patch in install/patches, no default,
no ofx option.

Formulation under test (published technique: fanout partitioning by sink location, replication framework of
Beraudo & Lillis, DAC 2003): candidates = drivers of the `kmnets` (100) worst nets with fanout >= `kmminfo` (4),
worst sink slack within `kmfrac` (0.4) of the clock period of the design's worst slack and >= `kmmincrit` (2) sinks
in that window; split purely by position (k-means, <= 100 iterations, k = 2..`kmk` (4), each k made and timed, best
kept); each copy on the free legal bel nearest to its group's centroid; the original stays with the group nearest to
its fan-in; kept per replication and per pass only if the model's WORST slack improves by `kmeps` (10 ps).
Keys added to `-o replicate=` (all inert without `kmr=1`): kmr, kmfrac, kmwin, kmnets, kmminfo, kmmincrit, kmk,
kmiters, kmlut (LUT drivers too), kmeps, kmpasses (2), kmgate (0 = design worst slack per replication and per pass;
1 = the net's own worst slack per replication, design not worse, design per pass; 2 = per pass only; 3 = none;
4 = the net's own worst slack without the CE / SR pins of the driver and its copies, per replication only),
kmcrit (only the sinks inside the window are clustered, k = 1..kmk, every group gets a copy, the original keeps
the rest), kmcwin (kmcrit: and within this many ps of the net's own worst sink). "Timed" = the pass's own timing
analysis on its arc model (there is no routing at this point); a flip-flop copy takes its D LUT along as in the
earlier modes.

State (keep current):
- Source: worktree build/src/nextpnr-kmr (= build/src/nextpnr-afo at e0a13c17 + its uncommitted edits, copied
  2026-11-10 21:00, + the kmr edits in replicate.cc only; diff = docs/drafts/nextpnr-replicate-kmeans.patch, on
  top of nextpnr-replicate.patch + nextpnr-replicate-split.patch). Builds: build/nextpnr-build/kmr_build.sh ->
  build/nextpnr-build/kmr (source before gate 4) and kmr2_build.sh -> build/nextpnr-build/kmr2 (final source; a
  second directory because a relink of `kmr` under running bench chains made 7 runs fail with "Permission
  denied"). The earlier worktree and binaries (afo, split, split2) are untouched.
- Variants: flow/kmr_bench.py (`cb2_km*`, place_bench.py is not touched). Scratch scripts, untracked: build/kmr/
  (npr.sh = nextpnr + export, viv.sh = Vivado queue through the slot locks, table.py, paths.sh, chk.sh,
  fcheck.sh, hifo_km.py, pod.sh = oracle re-run with route dump, oracle_tab.py, mkpatch.sh).
- No-op: FASM of cb2_kmnoop (binary kmr, no option) identical to cb_all2 on rv_soc s1 and rv_mul s1 (bodies
  without `#` lines). NOT an exact no-op: a run in which the gate keeps nothing (0 copies) has the control's
  placement but another routing / LUT pin choice (rv_mul s1 kmg0: 9043 of 53082 FASM lines differ, nextpnr Fmax
  equal; bram kml0: 122.55 vs 120.06 MHz on nextpnr's timer): making and undoing a trial copy reorders the
  net's users. **FIXED 2026-11-11 (binary kmr3, build/nextpnr-build/kmr3_build.sh, the final source):** undo()
  now takes everything back in the reverse order of apply() (sinks reconnected last-moved-first, the D LUT copy
  before the flip-flop copy, each copy's input ports in reverse connection order). A net's user store reuses
  freed slots last in, first out, so every sink returns to its slot and the free lists of the input nets are as
  before. Checked with runs that time splits and keep none: FASM identical to cb_all2 for cb2_kmz0 (= kmg0
  options) on rv_mul s1 (6 splits timed), rv_soc s1 (9), bram s1 (41) and cb2_kmzy0 (= kmy0) on rv_soc s1 (8),
  rv_mul s1 (22). The Vivado-timed kmy4 runs are from kmr2 (before the fix): same placement of the kept copies
  is expected from kmr3, routing may differ (cb2_kmz4 = kmy4 on kmr3; comparison in build/kmr/npr_z.out).
- Trap: rv_big's global placement is not reproducible run to run (the first cb2_kmg3 run started from another
  placement than the control: model worst slack before the pass -6.155 instead of -6.200 ns; the log differs
  from the first placer iteration on). Every rv_big run here was checked for -6.200 ns before it was timed;
  cb2_kmg3 rv_big s1 is replaced by cb2_kmg3b.

### What Vivado's phys_opt replicated in the oracle runs (logs vivado_<d>_p5_cb2po_s<s>_exact.log, 12 runs)
`phys_opt_design -fanout_opt -critical_cell_opt` on our cb_all2 placements. "replaced" = message Physopt 32-601
"Net driver ... was replaced" (no new cell). WNS gain = phys_opt's own estimate before routing.

| run | fanout opt | critical-cell opt: flip-flop nets (copies) | LUT nets | new cells | WNS gain ns |
|---|---|---|---|---|---|
| rv_mul s1 | 0 | pcpi_rs1[1] (3), pcpi_rs1[0] (2) | 1 copied, 1 refused | 6 | 0.292 |
| rv_mul s2 | 0 | pcpi_rs1[0] (2), pcpi_rs1[1] (3), pcpi_rs2[1] (2) | 1 copied, 1 replaced | 8 | 0.528 |
| rv_mul s3 | 0 | pcpi_rs1[0] (1), pcpi_rs1[1] (1), pcpi_rs2[0] (3) | 2 nets, 3 copies | 8 | 0.355 |
| rv_soc s1 | 0 | pcpi_rs1[1] (1) | 2 replaced | 1 | 0.626 |
| rv_soc s2 | 0 | pcpi_rs2[1] (1), pcpi_rs2[0] (1) | 2 replaced | 2 | 0.780 |
| rv_soc s3 | 0 | pcpi_rs1[1] (2), pcpi_rs2[1] (1) | 3 replaced | 3 | 0.534 |
| rv_big s1 | pcpi_rs1[1] (1), 0.398 ns | pcpi_rs1[0] (3), pcpi_rs2[0] (3), pcpi_rs1[1]_repN (4) | 2 replaced, 1 refused | 11 | 1.234 |
| rv_big s2 | 0 | pcpi_rs1[0] (3) | 2 nets 3 copies, 1 replaced | 6 | 0.370 |
| rv_big s3 | 0 | pcpi_rs1[1] (2), pcpi_rs1[0] (1), 1 FF replaced | 3 nets, 3 copies | 6 | 0.000 |
| bram s1 / s2 / s3 | 0 | none | 1 copied / 1 replaced / 1 copied | 1 / 0 / 1 | 0.151 / 0 / 0.278 |

- The fanout phase (the one that partitions a high-fanout net) acted once in 12 runs. Everything else is the
  critical-cell phase: 1-4 flip-flop nets per run, always the low operand bits pcpi_rs1[0/1] / pcpi_rs2[0/1]
  (fanout 13-35), 1-4 copies each, plus 1-3 LUTs on the worst path (copied or re-placed). 0-11 new cells per run.
- Where the copies went and what they drive: two oracle runs repeated with the route dump (names
  `rv_mul_p5_cb2pod_s2_exact`, `rv_soc_p5_cb2pod_s1_exact`, same WNS as the originals; build/kmr/pod.sh,
  build/kmr/oracle_tab.py; tile coordinates):

  | net | cell | at | loads | driver -> centroid of its loads (tiles) |
  |---|---|---|---|---|
  | rv_mul s2 pcpi_rs1[1] (28 loads) | original | (36,29) | 21 | 10.6 |
  | | copy | (36,22) | 2 | 2.0 |
  | | copy | (33,28) | 1 | 13.0 |
  | | copy | (33,35) | 4 | 12.2 |
  | rv_mul s2 pcpi_rs1[0] (27) | original | (33,35) | 22 | 13.8 |
  | | copy | (36,23) | 4 | 1.2 |
  | | copy | (33,35) | 1 | 25.0 |
  | rv_mul s2 pcpi_rs2[1] (13) | original | (35,17) | 9 | 7.3 |
  | | copy | (35,23) | 1 | 2.0 |
  | | copy | (35,17) | 3 | 0.7 |
  | rv_mul s2 LUT 5362 (5) | original | (31,31) | 4 | 4.5 |
  | | copy | (35,27) | 1 | 8.0 |
  | rv_soc s1 pcpi_rs1[1] (29) | original | (32,36) | 27 | 1.2 |
  | | copy | (38,31) | 2 | 1.0 |

- So Vivado's copies are NOT a partition of the fanout by location: a copy takes the 1-4 critical loads (all LUT
  inputs), the original keeps 75-93 % of the loads and does not move. About half of the copies sit next to their
  loads (0.7-2 tiles), the others stay at or near the original (one in the original's own tile, 25 tiles from its
  single load): there the gain is the load taken off the net, not the position. Same nets as our split mode picks
  on rv_mul (pcpi_rs1[0/1], pcpi_rs2[0/1]), but a different sink assignment (split mode: all sinks in 2-4 location
  groups, 25 copies on 10 nets on rv_mul s2 against Vivado's 8 cells on 5 nets) and LUTs as well as flip-flops.
  This is the sink choice of the cc=1 mode, without its margin rules. A k-means partition of all sinks is therefore
  not what the oracle does; `kmcrit=1` (below) is the positional variant closest to it.

### Variants (flow/kmr_bench.py; all = cb_all2 arguments + `-o replicate=cc=0:kmr=1:verbose=1:...`)
| variant | keys | meaning |
|---|---|---|
| cb2_kmnoop | (no option) | no-op control |
| cb2_kmg0 / kmg1 / kmg3 | kmgate=0 / 1 / 3 | the formulation: all sinks split by position; gate on design worst slack / net's own / none |
| cb2_kmh0 / kmh3 | kmminfo=30:kmmincrit=10 | the 30 / 10 setting |
| cb2_kmo0 / kmo1 / kmo3 | kmminfo=12:kmmincrit=1 | one critical sink is enough (rv_mul's operand registers then qualify) |
| cb2_kml0 / kml1 / kml3 | kmlut=1 | LUT drivers too |
| cb2_kmy0 / kmy3 / kmy4 | kmminfo=4:kmmincrit=1:kmcrit=1:kmcwin=300 | only the critical sinks leave (what the oracle does); gate 0 / none / 4 (kmy4: binary kmr2) |

rv_mul uses the `_dq` forms. Also registered, nextpnr only or not run: kmc3, kmx3, kmyl3, kmn8, kmhn8, km*r (resa=1).

### Gate statistics (the pass's own model; seed 1; rv_mul / rv_soc / bram / rv_big)
| variant | candidates | kept | best split raises the model's design worst slack | raises the net's own |
|---|---|---|---|---|
| kmg0 (flip-flops, all sinks, gate 0) | 2 / 3 / 22 / 5 | **0 / 0 / 0 / 0** | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 2 |
| kmg1 (gate 1) | 2 / 3 / 22 / 5 | 0 / 0 / 0 / 0 (rv_big: 2 passed, the pass was taken back) | | |
| kmh0 (30 / 10) | 0 / 0 / 0 / 0 | - | | |
| kmo0 (fanout >= 12, 1 critical sink) | 22 / 3 / 10 / - | 0 / 0 / 0 / - | 0 | 4 / 0 / 10 / - |
| kml0 (LUT drivers too, gate 0) | 46 / 30 / 23 / 24 | 2 / 3 / 0 / 4 nets (5 / 5 / 0 / 5 copies) | 2 / 3 / 0 / 4 | 25 / 18 / 0 / 13 |
| kml1 (LUTs, gate 1) | 36 / 27 / 23 / 19 | 16 / 14 / 0 / 9 | | |
| kmy0 (critical sinks only, gate 0) | 22 / 8 / 38 / 25 | 0 / 0 / 0 / 0 | 0 | 4 / 2 / 10 / 10 |
| kmy4 (critical sinks only, gate 4) | 22 / 8 / 66 / 26 | 22 / 8 / 10 / 22 | 0 | 22 / 8 / 10 / 22 (without CE / SR pins) |

- The gate as specified (worst slack, gate 0) keeps **no flip-flop copy at all**, in any formulation: 0 of 32
  (kmg0), 0 of 35 (kmo0), 0 of 93 (kmy0). No split of a flip-flop net ever raised the model's design worst slack.
  Reason: the copy sits at its sinks, so its own D / CE / SR arcs get longer, and the model rates the register
  banks' CE / SR paths as the design's worst already (rv_mul s1: -4.516 -> -6.238 ns for a pcpi_rs1 copy).
- It keeps LUT copies (kml0: 9 of 123 nets), which have no control pins.
- Is the gate right? Against Vivado on the ungated runs of the same candidates (table below): right on bram
  (kmg3 -10.4 %, kmy3 -10.9 %: the worst path then ends at a copy's D, fed from a block RAM) and on rv_mul kmo3
  (mean -2.9 %: the worst path ends at a copy's S pin); wrong on rv_soc (+4.7 / +2.2 %), rv_big (+6.1 /
  +13.4 %) and rv_mul kmy3 (+3.1 %). And what it accepted (kml0) is +3.2 % rv_soc, +4.0 % rv_big, **-4.1 %**
  rv_mul. So acceptance on the model's worst slack neither finds the gains nor screens the losses reliably.
- Gate 4 (the net's own slack, CE / SR pins of the driver and the copies left out of it: the D side and the sinks
  decide) keeps every copy of kmy3 on rv_mul and rv_soc (FASM identical to kmy3), 22 of 24 on rv_big, and on bram
  drops the 52 block-RAM-fed register nets and keeps 10 lfsr nets.

### Gate 4, stated as a rule (written 2026-11-11 00:13, before any seed 2-3 Vivado result had been read; the first of them finished at 00:13:56)
History, so that the test is honest: gates 0-3 were defined before any Vivado run. Gate 4 was added at 22:50 on
2026-11-10, after the ungated seed-1 runs showed bram -10.4 / -10.9 % next to gains on the RISC-V designs; its
seed-1 numbers are therefore not a test of it. The rule below was frozen in binary kmr2 (built 23:02); the seed 2-3
runs of cb2_kmy4 were placed with that binary before this section was written and nothing was tuned afterwards.
kmminfo=4, kmmincrit=1, kmcrit=1, kmcwin=300 were set from the oracle logs (copies with 1-4 loads) before the first
kmy run was timed. hft_tick was not looked at by anyone in this work before its kmy4 runs.

Rule. A split of net N (driver F, copies F', each flip-flop copy with a copy of the LUT that feeds its D) is kept
if and only if, on the pass's arc model, re-timed with the split made,

    min slack over P_after  >=  min slack over P_before + kmeps (10 ps)

- P_before = every sink pin of N; the input pins of F; the input pins of F's D LUT when F is a flip-flop fed by a
  LUT of its own tile.
- P_after = the same sink pins (now on N or on a copy's net); the input pins of F, of F's D LUT, of every F' and
  of every copied D LUT.
- Left out of both sets: the CE and SR pins of F and of every F'. (LUTs have neither; the clock pin is not timed.)
- No condition on the design's worst slack and none per pass; a split whose sinks cannot leave legally, or whose
  copy finds no legal bel, is not made.

Why these pins are in. The set is every path that the split can change in the first order: paths that leave
through N (their last arc before the sink is the one the copy shortens, the sinks that stay keep a lighter net),
and paths that arrive at F's data input, which the copy duplicates and has to reach from where it now sits. A copy
is worth making only if the worse of the two sides gets better; this is the usual local condition of
replication for timing (the copy must not turn its own input into the new critical arc).

Why CE / SR are out, from what was known before this stage:
1. Measured model error on exactly these arcs. docs/drafts/nextpnr-replicate.md ("Not fixed", written for the cc
   stage on rv_soc): the model puts the CE paths of the pcpi_rs1 register bank at -4.4 ns where Vivado has -2.5 ns;
   1.3 ns of that is arc delay on the 128-sink control net and short LUT arcs, 0.65 ns is cell / setup, and the
   chipdb's setup values for the control pins (CE 169, SR 100 ps) differ from Vivado's (SR 430-520 ps). An error
   of about 1.9 ns on a pin is several times the effect a split is judged on (0.1-1.3 ns in the oracle). The data
   arcs do not have this problem: the fit between tiles has bias 0 and rms 0.39 ns.
2. Consequence, seen before gate 4 existed: with those pins in, the pass's worst slack IS a register bank's
   control path on rv_soc / rv_mul / rv_big, and a copy adds one more endpoint of that kind; gate 0 then passed
   0 of 160 flip-flop candidates and gate 1 0 of 32. The earlier split stage met the same thing and has the
   switch `sctrl` (control arcs out of its estimate, default out) for it.
3. Structure: a copy's CE and SR nets are its original's, fanout 30-130, driven from decode logic that is not
   placed for any single register. One more sink somewhere in the bank's area changes that net's routed delay to
   the copy by an amount the model cannot resolve (its fanout term is a function of sink count only).

What the rule therefore does NOT see, and what seeds 2-3 and hft_tick can show to be a real cost: a copy whose
CE or SR arrival is truly critical and gets longer at the new position. That happens: in the ungated all-sinks
runs on rv_mul (kmo3) Vivado's worst path ended at a copy's S pin on two of three seeds. In kmcrit mode a copy
sits on 1-2 sinks instead of the middle of 5-20, which makes the move shorter but does not remove the risk. If
kmy4 loses on a seed with the worst path ending at a copy's CE / S pin, that is this blind spot, and the remedy is
a control-arc model that can be trusted (per-pin setup values from Vivado's reports, a distance term for the
bank's net), not a retuned window.

### Vivado timer, exact import, 5 ns, Fmax excl. ICAPE2 (MHz), % vs cb_all2 on the same seed
Every run: all copies placed by place_cell (the only failures are the 2-3 cells the control also fails on), 0
routing errors, 0 errors / critical warnings (build/kmr/chk.sh).

| variant | rv_mul s1 | rv_soc s1 | bram s1 | rv_big s1 | mean s1 | copies (FF + D LUT pairs or LUTs) |
|---|---|---|---|---|---|---|
| cb_all2 (control) | 124.81 | 115.25 | 149.10 | 88.90 | | |
| oracle cb2po (Vivado phys_opt) | +3.8 | +7.3 | +0.4 | +13.4 | +6.2 | 6 / 1 / 1 / 11 cells |
| splc (earlier split mode) | +5.0 | +0.6 | 0.0 | +0.1 | +1.4 | 11 / 4 / 16 / 0 |
| kmg0, kmg1, kmh0 (the formulation, gated) | 0 copies | 0 copies | 0 copies | 0 copies | 0 (not timed) | 0 |
| kmg3 (all sinks, no gate) | 125.30 +0.4 | 120.71 +4.7 | 133.53 **-10.4** | 94.29 +6.1 (kmg3b) | +0.2 | 2 / 3 / 25 / 7 |
| kml0 (LUTs too, gate 0) | 119.72 **-4.1** | 118.99 +3.2 | 0 copies | 92.44 +4.0 | +1.0 (3 runs) | 5 / 5 / 0 / 5 |
| kmy3 (critical sinks only, no gate) | 128.68 +3.1 | 117.81 +2.2 | 132.82 **-10.9** | 100.86 +13.4 | +2.0 | 22 / 8 / 40 / 24 |
| **kmy4** (critical sinks only, gate 4) | = kmy3 +3.1 | = kmy3 +2.2 | 148.96 -0.1 | 99.56 +12.0 | **+4.3** | 22 / 8 / 10 / 22 |

kmo3 (all sinks, fanout >= 12, one critical sink, no gate) on rv_mul, seeds 1 / 2 / 3: 113.58 / 116.14 / 112.76 =
**-9.0 / +2.0 / -1.6 %, mean -2.9 %** (28 / 67 / 100 copies).

kmy4 on rv_mul / rv_soc s1 is the kmy3 run (FASM identical, timed once). bram kmy4: worst path = the control's
(block RAM -> slice$3008/D, -1.713 vs -1.707 ns). rv_big kmy4: -6.248 -> -5.044 ns.
Runs: 2 oracle re-runs with route dump + 17 exact imports (one of them, cb2_kmg3 rv_big s1, unusable: other base
placement). No variant has seeds 2-3 except kmo3 on rv_mul, so no t value is given; one seed per design does not
separate +2 % from noise (the sa-refine-twice control of the earlier stage moved -0.8 / -0.5 %).

### cb2_kmy4, three seeds (2026-11-11; `python3 build/kmr/tab4.py`) -- does NOT hold
Seeds 2-3: binary kmr2, placed 2026-11-10 23:16-23:35; timed 00:10-00:38 with RTE_NET_DELAYS=0. Every run: base
placement = the control's (build/kmr/base.sh), all copies placed, the unplaced cells are the control's own
(build/kmr/fails.sh), 0 routing errors. Oracle = Vivado's phys_opt on the same placement.

| design | seed | cb_all2 MHz | cb2_kmy4 MHz | gain % | oracle % | nets kept / candidates, copies | worst path after |
|---|---|---|---|---|---|---|---|
| rv_mul | 1 | 124.81 | 128.68 | +3.1 | +3.8 | 22 / 22, 22 | block RAM -> slice$17551/D |
| rv_mul | 2 | 113.90 | 122.10 | +7.2 | +4.6 | 35 / 36, 35 | -> slice$11886/S |
| rv_mul | 3 | 114.65 | 112.08 | **-2.2** | +3.6 | 60 / 64, 64 | block RAM -> slice$17552/D |
| rv_mul | mean | | | +2.7 (t 1.0) | +4.0 | | |
| rv_soc | 1 | 115.25 | 117.81 | +2.2 | +7.3 | 8 / 8, 8 | copy -> copy's S pin (xr_7/S) |
| rv_soc | 2 | 109.43 | 110.05 | +0.6 | +10.6 | 7 / 7, 7 | -> copy's S pin (xr_9/S) |
| rv_soc | 3 | 112.17 | 112.92 | +0.7 | +5.8 | 9 / 9, 9 | -> copy's S pin (xr_7/S) |
| rv_soc | mean | | | +1.2 (t 2.1) | +7.9 | | |
| bram | 1 | 149.10 | 148.96 | -0.1 | +0.4 | 10 / 66, 10 | block RAM -> slice$3008/D (the control's) |
| bram | 2 | 150.33 | 150.04 | -0.2 | 0.0 | 13 / 31, 13 | block RAM -> slice$3126/D |
| bram | 3 | 142.19 | 142.19 | 0.0 | +5.8 | 0 / 11, 0 | the control's |
| bram | mean | | | -0.1 (t -1.7) | +2.1 | | |
| rv_big | 1 | 88.90 | 99.56 | +12.0 | +13.4 | 22 / 26, 22 | copy -> slice$14087/S |
| rv_big | 2 | 98.38 | 99.00 | +0.6 | +4.5 | 40 / 47, 42 | -> slice$14087/S |
| rv_big | 3 | 105.56 | 100.53 | **-4.8** | 0.0 | 29 / 41, 31 | copy -> copy's S pin (xr_57 -> xr_8/S) |
| rv_big | mean | | | +2.6 (t 0.5) | +6.0 | | |
| hft_tick (4 ns) | 1 | 109.27 | 107.40 | -1.7 | - | 68 / 82, 76 | -> LUTRAM pos_ram ... /SP/I |
| hft_tick | 2 | 110.60 | 110.14 | -0.4 | - | 71 / 76, 100 | -> LUTRAM pos_ram ... /SP/I |
| hft_tick | 3 | 112.64 | 111.91 | -0.6 | - | 59 / 70, 101 | -> LUTRAM pos_ram ... /SP/WE |
| hft_tick | mean | | | **-0.9** (t -2.3) | | | |

hft_tick: design registered by flow/hft_bench.py, control = its cb_all2 runs; cb2_kmnoop has the control's FASM
on all three seeds, and each kmy4 run's last sa-refine line equals its kmnoop run's (build/kmr/q7.sh), so the
bases are the control's. No oracle run exists for it.

**15 runs: mean +1.09 %, t 1.1; mean of the five design means +1.09 % (t over designs 1.5). Two designs are
below cb_all2 on their seed mean (bram -0.1 %, hft_tick -0.9 %), two runs are below -2 % (rv_mul s3, rv_big s3).
The four 5 ns designs alone: +1.59 %, t 1.3. The acceptance (a gain on the 3-seed mean, no design losing) is
NOT met.** Not adopted. cb2_kmyl4 (kmr2) / cb2_kmzl4 (kmr3) stay registered and unrun, as agreed for this
outcome.

What the seeds show:
- The gain is real where the oracle gains through the same nets and the copy count is small: rv_mul s1 / s2,
  rv_big s1 (+3.1 / +7.2 / +12.0 against the oracle's +3.8 / +4.6 / +13.4).
- The two losses are the two things the rule cannot see, both named before the runs were read:
  - rv_big s3 (-4.8 %): the control's worst path is logic-bound (7.58 ns of logic, 1.93 ns of net, through the
    multiplier), so there is nothing to gain -- the oracle gains 0.0 -- and the new worst path ends at a copy's
    S pin (xr_57 -> ... -> xr_8/S, 5.98 ns of net). This is gate 4's blind spot (CE / SR arcs left out).
  - rv_mul s3 (-2.2 %): 64 copies. The worst path is block RAM -> slice$17552/D, a path with no copy on it; it
    was -3.196 ns in the control and is -3.922 ns now, its net delay 4.77 -> 5.46 ns on unchanged cell
    positions. So the loss comes from the nets that the copies and their D LUT copies load or reroute (one more
    sink on each input net, the new cells' routing), an effect of tens of ps in the model and 0.7 ns in the
    routed result. The rule has no term for the other sinks of the input nets (the earlier modes'
    "inputs bear the copy" test is not part of gate 4).
- rv_soc gains little (+1.2 % against the oracle's +7.9 %) and on all three seeds the worst path then ends at
  a copy's S pin: the same blind spot, as a cap on the gain instead of a loss. The oracle gets its rv_soc gain
  mostly from LUTs on the worst path (2-3 "replaced" per run), which flip-flop-only kmy4 does not touch.
- hft_tick, the least noisy design, loses on all three seeds (-1.7 / -0.4 / -0.6 %). Its worst paths end at
  LUTRAM write pins (pos_ram .../SP/I, /SP/WE; 6.1-7.3 ns of net) before and after; 76-101 copies are made
  on other nets and none of them is on the path that sets Fmax. So on a design where replication has nothing
  to offer the pass costs about 1 %.
- The number of copies grows with the seed's candidate count (22 / 35 / 64 on rv_mul) because the window is
  relative (2 ns below the worst slack, 100 nets); the oracle makes 6-8 cells on each of those seeds. More
  copies, more side effects, no more gain.

If this is taken further (not started; each is a new variant that needs its own 3 seeds):
1. Few copies: only the nets on the worst path(s), re-timed after each (the cc mode's walk with kmcrit's sink
   choice and positional placement), 6-10 copies per run as the oracle does, instead of 100 nets in a window.
2. A control-arc model that can be trusted, then CE / SR back into the rule (per-pin setup from Vivado's
   reports; a distance term for a register bank's control net).
3. The "inputs bear the copy" term for the other sinks of the input nets, or no D LUT copy when the D LUT's
   inputs are critical elsewhere.
4. LUT drivers (cb2_kmyl4 / cb2_kmzl4): the oracle's rv_soc gain is there.

### rv_mul's operand registers (pcpi_rs1 / pcpi_rs2 -> carry LUTs), as asked by the coordinator
- Candidate filter: they are plain FDRE on the BUFG clock and pass the driver test; the LUT+FF pair is handled
  (the copy takes its D LUT along). What kept them out is `kmmincrit` = 2: each of pcpi_rs1[3..28] /
  pcpi_rs2[0, 1, 26, 27] has exactly ONE sink inside the window (fanout 13-15, worst sink -2.5..-3.4 ns on the
  model), so only pcpi_rs1[0] and [1] (fanout 27-28) were candidates of kmg*. With `kmmincrit=1` (kmo*, kmy*)
  they are in: 21 of the 22 candidates on s1 are pcpi_rs nets (43 of 45 on s2, 58 of 62 on s3). Vivado's own
  placer pass replicates 12 pcpi_rs2 bits in the s1 control, and its phys_opt copies pcpi_rs1[0/1] and
  pcpi_rs2[0/1] on every rv_mul seed (table above), so "phys_opt declined to replicate them" holds only for the
  higher bits.
- All-sinks k-means split (kmo3): k = 2 for 17 / 31 / 33 nets, k = 3-4 for the rest; 28 / 67 / 100 copies.
  The arcs "flip-flop of fanout > 12 -> LUT feeding a carry" (build/kmr/hifo_km.py; 300 in the control, 223
  found again in the variant): placed distance mean 11.0 -> 10.8 (s1), 9.0 -> 6.5 (s2), 11.2 -> 5.4 tiles (s3);
  Vivado's routed delay of those pins mean 1477 -> 1470, 1496 -> 1168, 1540 -> 1077 ps. So on s2 / s3 the hop
  is shortened as intended (12 / 107 / 98 of the arcs are then driven by a copy), and Fmax still does not gain:
  -9.0 / +2.0 / -1.6 %. The worst path then ENDS at a copy (s1 xr_25/S, s3 xr_89/S: the copy's set/reset pin,
  net delay 5.05 / 5.31 ns): these registers are critical on their input side as well, and a copy moved to its
  sinks pays there what it gains on the output. TNS gets worse on all three seeds (-841 -> -1009, -949 -> -1146,
  -1073 -> -1354 ns).
- Critical-sinks-only split (kmy3 = kmy4 on rv_mul s1): one copy per operand bit with its 1-2 critical sinks,
  22 copies, next to those sinks. +3.1 % on s1 (128.68, oracle 129.60); the worst path is then the block-RAM
  output path, as after phys_opt. Seeds 2-3 not timed yet (exports ready).

### Reading
- The oracle does not partition fanout by location, and neither should we: the all-sinks k-means split moves a
  flip-flop copy (with its D LUT) to the middle of 5-20 sinks, away from its own inputs. Where the inputs are
  critical too (bram's block-RAM-fed sums, rv_mul's operand registers through their reset / enable logic) the
  copy becomes the new worst endpoint.
- What works on seed 1 is the oracle's own shape made positional: a copy for the 1-2 sinks within 300 ps of the
  net's worst sink, placed on them (kmy3 / kmy4). rv_big s1 reaches the oracle's Fmax exactly (100.86 MHz, another
  worst path), rv_mul s1 128.68 against 129.60.
- A gate on the model's worst slack cannot be used with the current model (it over-rates CE / SR paths of the
  register banks, noted by the earlier stages as well). Gate 4 looks at the D side only; on seed 1 it removes
  the bram loss (-10.9 -> -0.1 %) and keeps the gains but for 1.4 points on rv_big (+13.4 -> +12.0 %, 2 of 24
  nets dropped). It is one data point per design, and gate 4 was added after the ungated bram result was seen:
  it has to hold on seeds 2-3 before it means anything. (It did not: section "cb2_kmy4, three seeds".)
- sa-refine again after the copies (`resa=1`, variants km*r) was not run: the earlier stage measured it harmful
  on rv_mul (-4.0 / -6.1 %) and neutral on rv_soc with the same hook, and the Vivado budget went to the gate
  question instead.

### Functional check (flow/dpl_check.sh: bitstream decoded back to a netlist, rv_soc firmware test bench)
rv_soc s1 cb2_kmg3 (3 FF copies with their D LUTs), cb2_kml0 (5 LUT copies), cb2_kmy3 = cb2_kmy4 (8 FF copies
with their D LUTs): each `DONE ... xor vectors=11 fails=0`. cb2_kmy4 rv_soc s2 (7 copies) and s3 (9 copies):
fails=0 (build/kmr/fcheck.out, fcheck2.out). rv_mul / rv_big cannot be checked this way (no DSP tile decoder in fasm2bels).

### Reproduce / resume (nothing is running; nothing is open for kmy4 itself)
```
cd ~/open-dfx-xc7
python3 build/kmr/tab4.py             # the 3-seed table of cb2_kmy4 (5 designs) with t
python3 build/kmr/table.py            # all variants, 5 ns designs + gate counts from the nextpnr logs
bash build/kmr/base.sh cb2_kmy4       # base-placement fingerprint of each run (must equal the control's)
bash build/kmr/chk.sh NAME...         # import check;  bash build/kmr/fails.sh RUN CONTROL ...  unplaced cells
bash build/kmr/fcheck.sh cb2_kmy4 3   # functional check, rv_soc
# a new variant: add it to flow/kmr_bench.py on binary kmr3 (EXTRA3), then nextpnr + export, then Vivado:
setsid nohup bash build/kmr/npr.sh "1 2 3" "kmzl4" >> build/kmr/npr_more.out 2>&1 < /dev/null &
bash build/kmr/npr_hft.sh "1 2 3" "kmzl4"                       # hft_tick (4 ns)
RTE_NET_DELAYS=0 setsid nohup bash build/kmr/viv.sh build/kmr/LIST.txt 2 >> build/kmr/viv_more.out 2>&1 < /dev/null &
```
- Never relink a build directory while a chain runs on it (kmr, kmr2, kmr3 each exist for that reason), and
  give a re-run a fresh variant name (flow/xroute.py caches exports under build/exact/src/<name>).
- kmr3 = the final source (the patch). Its kmy4-equivalent cb2_kmz4 gives the kmy4 FASM on rv_soc, rv_mul and
  bram s1, so the timed kmr2 results stand for it.
- Unused, on disk: exports of cb2_kmy3 s2-3 and cb2_kml0 s2-3 (untimed); registered, unrun: cb2_kmyl4 /
  cb2_kmzl4 (LUT drivers in kmcrit mode).
- The trial loop of kmy4 costs 7-135 timed splits per run, 2.5-37 s on the 5 ns designs on a loaded machine.
- A share-of-Vivado statement would need the lock-free full import; none is made here.

Owner: the replication agent (resumed 2026-11-10 11:40 after the hard stop; the first agent left no notes).
Earlier stages (v1 fanout mode, v2 critical-cell mode `cc=1`): docs/drafts/nextpnr-replicate.md and
docs/wip/gap-analysis.md. This file covers the third stage, **split mode**, and its evaluation.

Yardstick for every Fmax below unless marked: **Vivado 2025.2 timer on the exact import** (flow/exact_src.py +
vivado/build_rte.tcl mode `fixed`: Vivado places nothing of ours, routes with -preserve; Fmax = 1000 / (5 - WNS excl.
ICAPE2), slack.txt `wns_noicap`). "nextpnr timer" is marked where used and decides nothing.

## What the killed agent had done (reconstructed from disk)
- Source: worktree build/src/nextpnr-afo (HEAD e0a13c17 + uncommitted edits). replicate.cc there = the cc=1 pass of
  docs/drafts/nextpnr-replicate.patch + ~250 lines:
  - `split=1` (runs before cc): the `snets` (16) worst flip-flop nets with fanout >= `sminfo` (8) whose worst sink slack
    is within `swin` (800 ps) of the worst such net; movable sinks k-means-clustered by position into k = 2..`skmax` (4)
    groups; the original keeps the nearest group, every other group gets a copy (FF, together with its D LUT) on the
    free bel that serves it best by the model bound; the k with the best bound is made if it beats the unsplit bound
    by `sgain` (30 ps) per copy. No margin rules ("loose").
  - `ssettle` (1: the cc pass's settle step after the split; the bench uses 0), `sctrl`, `sins` (0: the copy's own
    D/CE/SR arcs are left out of the estimate, the copy goes where its sinks are), `resa` (1: `-o sa-refine` once more
    after the pass if copies were made; 2: always = control). xilinx.cc/.h: `replicate_resa` hook in postPlace.
  - The other uncommitted edits in that worktree (placer_static.*, sa_refine.cc, xilinx.cc options arc-fanout /
    chain-*) are the earlier, not-adopted afo / chain experiments (docs/wip/gap-analysis.md).
- Binaries: build/nextpnr-build/split (10:35, before `sins` existed) and split2 (10:46, current source).
- Bench variants (flow/place_bench.py, uncommitted; all = cb_all2 arguments + `-o replicate=...`):

  | variant | binary | replicate= | meaning |
  |---|---|---|---|
  | cb2_splnoop | split | (none) | no-op control: FASM identical to ua_dxy (= cb_all2) rv_soc s1-3, rv_mul s1-2 (re-checked) |
  | cb2_resa | split | cc=0:resa=2 | control: sa-refine twice, no copies |
  | cb2_splnr | split | cc=0:split=1:ssettle=0 | split only |
  | cb2_spl | split | cc=0:split=1:ssettle=0:resa=1 | split + sa-refine again |
  | cb2_splcc | split | split=1:ssettle=0:resa=1 | split + critical-cell pass + sa-refine again |
  | cb2_splc | split2 | cc=0:split=1:ssettle=0:sins=0 | split, copy placed for its sinks only |
  | cb2_splcr | split2 | ...:sins=0:resa=1 | same + sa-refine again |

  rv_mul uses the `_dq` forms.
- Probes build/split_probe/ (nextpnr only): the pass does split the target registers on rv_mul s1: pcpi_rs1[1] (fanout
  28) into 3 groups, pcpi_rs1[0] (27) into 4, pcpi_rs2[1], pcpi_rs2[0]; 11 FF copies, each with its D LUT. Its own
  model's worst slack gets WORSE (-4.516 -> -5.273, sins=0: -6.255 ns): the copies' own D/CE input paths become worst.
- Runs (logs build/exact/spl_run.log, splc_run.log): nextpnr + exact export finished for seed 1, all four designs, all
  six option variants; seed 2 only in part. **No Vivado run of any split variant had been made**: there was no result.
- nextpnr timer, s1 (for the record only): rv_mul ua_dxy 102.09, resa 102.34, splnr 102.87, spl 96.87, splc 100.55,
  splcr 100.11, splcc 95.89; rv_soc 97.98 / resa 100.59 / splnr 100.18 / spl 95.78 / splc 100.18 / splcr 99.86 /
  splcc 100.45.
- Copies made at s1: rv_mul 11 FF (+11 D LUTs), rv_soc 4, bram 16-17, rv_big 0 (rv_big's split variants without resa
  are the cb_all2 placement itself).

## Oracle: Vivado's own replication on the cb_all2 placement (ceiling for this lever)
Already run by the first agent 2026-11-09 (build/exact/po_run.sh; mode `fixed_po` = our placement, then
`phys_opt_design -fanout_opt -critical_cell_opt`, then route; names `<d>_p5_cb2po_s<s>_exact`), all four designs,
seeds 1-3. WNS excl. ICAPE2, ns, Vivado timer:

| design | s1 base -> po | s2 | s3 | Fmax gain |
|---|---|---|---|---|
| rv_mul | -3.012 -> -2.716 | -3.780 -> -3.395 | -3.722 -> -3.415 | +3.8 / +4.6 / +3.8 %, mean +4.1 % |
| rv_soc | -3.677 -> -3.086 | -4.138 -> -3.259 | -3.915 -> -3.427 | +7.3 / +10.6 / +5.8 % |
| rv_big | -6.248 -> -4.915 | -5.165 -> -4.726 | -4.473 -> -4.473 | +13.4 / +4.5 / 0.0 % |

- On rv_mul phys_opt replicated pcpi_rs1[1] 1-3x, pcpi_rs1[0] 1-2x, pcpi_rs2[0/1] 2-3x (s2, s3) and one LUT net
  (reintegrate$87353.A[3]) -- 6-8 new cells per run. After it the worst path is a RAM-output path on s1 and s3.
  So the ceiling on rv_mul is about +4 %: the next path class (block-RAM outputs) sits ~0.3 ns behind.
- On Vivado's own placement (vref_po) phys_opt gains 0.
- **Caveat found now:** in the `fixed` exact import Vivado's place_design itself runs a fanout-replication step:
  on rv_mul ua_dxy_dq s1 (the control!) the log has "Processed net pcpi_rs2[N]. Replicated 1 times" for 12 pcpi_rs2
  bits ("Created 12 new instances"), and "Net pcpi_rs2[*] was not replicated" for the rest. Those replicas are new,
  unfixed cells that Vivado places. So the rv_mul control already contains a little Vivado replication, the same
  for every variant unless our pass has split the net first.

## Export of the copies (checked)
- flow/exact_src.py exports each copy as a new cell (xr_N; names.json maps `<cell>$repN` -> xr_N) with a row in
  place.txt; export.json `new_FDRE` = number of FF copies.
- build/splitres/prep.py appends `set_property DONT_TOUCH true [get_cells {xr_..}]` for every copy to the export's
  constraints.xdc before the Vivado run (the `fixed` mode runs no opt_design / phys_opt_design, but place_design's
  internal passes exist, see the caveat). Control sets: a copy has its original's C/CE/R nets (build/repl/cmp_copies.py).

## Evaluation -- FINISHED 2026-11-10 15:00, verdict: NOT ADOPTED
Scripts (all in build/splitres/, untracked scratch): npr.sh (nextpnr one at a time via place_bench / npwait +
exact export), prep.py (DONT_TOUCH on the copies), viv.sh (2 Vivado workers through flow/rte_dump_vivado.sh,
RTE_ANY_SLOT=1 = vivado/vivado_slot.sh locks), chain2.sh (seeds 2-3 list), chk.sh (import check), table.py (table).

Vivado timer, exact import, 5 ns, Fmax excl. ICAPE2 in MHz per seed 1 / 2 / 3; gain = % vs cb_all2 (ua_dxy) on the
same seed. `-` = not run. Each run: every copy placed by place_cell (place_log: the only failures are the 0-5 cells
the control also fails on), 0 errors / critical warnings.

| design | variant | s1 | s2 | s3 | gain s1 / s2 / s3 | mean |
|---|---|---|---|---|---|---|
| rv_mul | cb_all2 (control) | 124.81 | 113.90 | 114.65 | | |
| rv_mul | oracle cb2po (Vivado phys_opt) | 129.60 | 119.12 | 118.84 | +3.8 / +4.6 / +3.6 | +4.0 |
| rv_mul | resa (control, sa-refine twice) | 123.78 | - | - | -0.8 | |
| rv_mul | splnr (split) | 129.57 | 115.53 | 115.38 | +3.8 / +1.4 / +0.6 | +2.0 |
| rv_mul | splc (split, sins=0) | 131.10 | 112.50 | 115.19 | +5.0 / -1.2 / +0.5 | +1.4 |
| rv_mul | spl (split + sa-refine again) | 119.76 | - | - | -4.0 | |
| rv_mul | splcr (sins=0 + sa-refine again) | 117.26 | - | - | -6.1 | |
| rv_mul | splcc (split + cc + sa-refine) | 123.52 | - | - | -1.0 | |
| rv_mul | repl2 (cc=1, earlier stage) | 116.02 | 116.47 | 116.43 | -7.0 / +2.3 / +1.5 | -1.1 |
| rv_soc | cb_all2 | 115.25 | 109.43 | 112.17 | | |
| rv_soc | oracle cb2po | 123.67 | 121.08 | 118.67 | +7.3 / +10.6 / +5.8 | +7.9 |
| rv_soc | resa | 114.72 | - | - | -0.5 | |
| rv_soc | splnr | 112.06 | - | - | -2.8 | |
| rv_soc | splc | 115.94 | 107.67 | 109.52 | +0.6 / -1.6 / -2.4 | -1.1 |
| rv_soc | spl | 115.49 | - | - | +0.2 | |
| rv_soc | splcr | 115.02 | - | - | -0.2 | |
| rv_soc | splcc | 112.04 | - | - | -2.8 | |
| rv_soc | repl2 | 120.09 | 116.33 | 117.70 | +4.2 / +6.3 / +4.9 | +5.1 |
| bram | cb_all2 | 149.10 | 150.33 | 142.19 | | |
| bram | oracle cb2po | 149.77 | 150.33 | 150.40 | +0.4 / 0.0 / +5.8 | +2.1 |
| bram | splnr | 148.72 | - | - | -0.3 | |
| bram | splc | 149.10 | 149.32 | 142.21 | 0.0 / -0.7 / 0.0 | -0.2 |
| rv_big | cb_all2 | 88.90 | 98.38 | 105.56 | | |
| rv_big | oracle cb2po | 100.86 | 102.82 | 105.56 | +13.4 / +4.5 / 0.0 | +6.0 |
| rv_big | splc | 89.01 | 99.43 | 105.56 | +0.1 / +1.1 / 0.0 | +0.4 |

Mean over the four designs: splc +0.1 %, oracle +5.0 %, repl2 +0.2 %.
Not run (dropped to keep the shared Vivado queue short once the picture was clear): seeds 2-3 of spl, splcr, splcc,
resa (all negative or neutral at seed 1) and of splnr on rv_soc / bram / rv_big; s1 of bram spl / splcr / resa and
rv_big resa / splcc. rv_big s1 splnr / spl / splcr = the cb_all2 placement itself (0 copies), so only splc was timed
(89.01 vs 88.90: the same placement, 0.1 % from a different cell order in the netlist).
The nextpnr runs + exports for seeds 2-3 of splc, splcr, resa, spl, splnr exist (designs/exact on the Windows side).

Reading:
- rv_mul seed 1 is the case the pass was built for and it works there: the pcpi_rs1[0/1] / pcpi_rs2[0/1] splits
  remove the operand-register -> carry-chain path from the top and the block-RAM output path becomes worst, exactly
  as after Vivado's own phys_opt (129.6-131.1 vs oracle 129.60).
- It does not repeat: on seeds 2 and 3 the worst path after the split is still pcpi register -> chain -> chain ->
  slice$11886/S with the same net delay (s2 5.14 -> 5.16 ns, s3 5.28 -> 5.22 ns). There the first hop is not what
  makes the path long, and the pass made many more copies than at s1 (25 on s2: 10 nets) without touching it.
  Vivado's phys_opt gains +4.6 / +3.6 % on those same placements with 8 new cells, so the lever exists; our choice
  of which sinks go to which copy and where the copy sits (k-means by position, bound from the pass's own model)
  does not find it.
- rv_soc loses (-1.1 % mean, 2 of 3 seeds down; the worst path then starts or ends at a copy), bram / rv_big are
  neutral (their worst paths are RAM-output and carry paths no FF copy helps). The earlier cc=1 mode is the opposite:
  rv_soc +5.1 % on 3/3 seeds, rv_mul / rv_big negative.
- sa-refine again after the copies (`resa=1`) is harmful on rv_mul (-4.0 / -6.1 %) and gives nothing on rv_soc.
- The pass's own model does not rank these moves: it reports a WORSE worst slack after every split (e.g. rv_mul s1
  -4.516 -> -6.255 ns while Vivado improves by 0.38 ns), so it cannot be used to accept / reject a split either.

**Verdict: not adopted** -- no patch in install/patches/nextpnr, no default, no ofx option. Criterion was a
consistent exact-import gain without a loss elsewhere; split mode gives rv_mul +1.4..+2.0 % (1 of 3 seeds
clearly up), rv_soc -1.1 %, mean +0.1 %, all inside seed noise.
The code is kept as docs/drafts/nextpnr-replicate-split.patch (on top of docs/drafts/nextpnr-replicate.patch; the
same source as the uncommitted replicate.cc / `replicate_resa` hunks in worktree build/src/nextpnr-afo; binary
build/nextpnr-build/split2). The cb2_spl* variants in flow/place_bench.py are left uncommitted there (the file also
carries another agent's uncommitted dtab hunks).

Measurement notes:
- Vivado's place_design replicates on its own inside the `fixed` import where it finds a critical high-fanout net:
  13 nets in the rv_mul s1 control, 0-1 on s2 / s3, 25 on rv_big s3. The control and the variants get the same
  treatment, so variant-vs-control numbers stand, but "our placement, nothing added" is not strictly true on rv_mul
  s1 and rv_big s3.
- All numbers are relative, with nextpnr's LUT pin locks kept. For share-of-Vivado statements see the lock-free
  form in docs/wip/packing-decomposition.md; none is made here.

If someone picks this up again (ideas, not started):
1. Imitate what phys_opt does on rv_mul s2 / s3 (logs C:\Users\finnf\open-dfx-xc7-vivado\build\exact\
   vivado_rv_mul_p5_cb2po_s{2,3}_exact.log): 1-3 copies of pcpi_rs1[0/1] and pcpi_rs2[0/1] only, each copy taking
   just the critical sinks -- the cc=1 mode's sink choice with the split mode's freedom to ignore the margin rules.
2. Accept / reject by a timer that agrees with Vivado on these paths (the calibrated delay table work,
   docs/wip/delay-table.md), not by the pass's bound.

## Resume / reproduce
```
cd ~/open-dfx-xc7
python3 build/splitres/table.py                      # the table above from the Vivado results
# more seeds / variants: nextpnr + export, then Vivado (both skip what is finished)
setsid nohup bash build/splitres/npr.sh "4 5" "splc splnr" >> build/splitres/npr_s45.out 2>&1 < /dev/null &
# put the names (<design>_p5_cb2_<k>[_dq]_s<seed>_exact, one per line) in a list file, then:
setsid nohup bash build/splitres/viv.sh build/splitres/LIST.txt 2 >> build/splitres/viv_more.out 2>&1 < /dev/null &
# the not-run seed 2-3 exports of spl / splcr / resa / splnr are ready: list them the same way
#   (remove build/exact/claims/<name> first for names dropped with drop.sh)
```
