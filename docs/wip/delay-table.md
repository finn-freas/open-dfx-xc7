# WIP: Vivado-calibrated arc delay table (`-o dtab`) -- state file

Owner: the delay-table agent (resumed 2026-11-10 after the hard stop). The idea is the delay lookup table filled from
routed data of Marquardt, Betz, Rose, "Timing-Driven Placement for FPGAs" (FPGA 2000), calibrated against the vendor
router as AMF-Placer 2.0 does (Liang et al., IEEE TCAD 2024). Updated at every milestone; the resume commands are at
the end.

## What it is
An arc delay table fitted on Vivado's routed net delays, used instead of the linear `static-delay=816,40,40,18,18`
estimate by the static global placer's timing update and by sa-refine. All opt-in:
- `-o dtab=FILE` loads the table; `-o static-delay=dtab` (global placer timing update); sa-refine key `dtab=1`;
  `-o dtab-fo=K` scales the fanout term (0 = off); `-o dtab-predict` (predictDelay); `-o dtab-eval` (logs the worst
  setup slack of the final placement under each arc model, no effect on the result).
- Model between tiles: `G[|dix|][|diy|] + src[pin class] + dst[pin class] + crossings + fo[log2 sinks]`; dix = distance
  in INT columns, diy = rows without HCLK/BRKH rows; crossings = a cost per BRAM / DSP / clock / break column and per
  HCLK / BRKH row passed. Inside a tile: dedicated in-slice path `direct`, routed same slice `site[src][dst]`, other
  slice `tile[src][dst]`.
- The table only feeds the timing analysis that sets criticalities (arc weights 1 + W crit^E); the placer's gradient
  is still wirelength, so the table needs no smoothing for this use.

## Where things are
- nextpnr source: worktree `build/src/nextpnr-dtab` (base e0a13c17 = the replication tree), UNCOMMITTED edits in
  common/place/placer_static.{cc,h} (`predict_arc` hook), himbaechel/uarch/xilinx/{xilinx.cc,xilinx.h,sa_refine.cc,
  CMakeLists.txt} and the new himbaechel/uarch/xilinx/dtab.cc. Binary `build/nextpnr-build/dtab/nextpnr-himbaechel`.
- Scripts: `flow/dtab/` (rescued from the killed agent's scratchpad, paths made relative):
  build_ds.py (dataset), fit.py (fit + table file), dtab.py (Python twin of the C++ lookup), dl.py (geometry, pin
  classes, the old models), measure.py (per-arc error by class), pathlev.py (path level), eval_run.py + corr.py
  (placer-side slack under each model vs Vivado), noop.py, lodo.sh (leave-one-design-out), dt_run.sh + dt_viv.sh (bench).
- Data: `build/dtab/` (not in git): arcs/ (624 runs), t_mean.txt, t_crit.txt, t_fo.txt (= t_fo_v1.txt, the table the
  bench variants use), fit_*.log, m_test.md, path_s3.md, noop/, eval/.
- Bench variants (flow/place_bench.py, uncommitted hunk next to the replication agent's `split` hunk): `cb2_dt`
  (table + fanout term), `cb2_dtnf` (dtab-fo=0), `cb2_dt_tw10`, `cb2_dt_tw20`, `cb2_dt_tw20ce4` (the timing weights
  that failed with the linear model), each with a `_dq` twin for rv_mul. Control = `ua_dxy` (= cb_all2).

## What the killed agent had finished (reconstructed 2026-11-10)
1. **Dataset, no new Vivado runs.** There were no dedicated probe nets: build_ds.py takes every routed sink pin of the
   exact imports already timed by Vivado (C:\Users\finnf\open-dfx-xc7-vivado\build\exact\<run>\net_delays.txt, SLOW_MAX
   net delay) with driver/sink cell type, BEL, tile position, sink count and the rank of the worst Vivado path it is on.
   624 runs (4 designs x ~45 placement variants x seeds, plus Vivado's own placements `vref`), ~3.9 M arcs.
2. **Fit** (fit.py): train = seeds 1,2,4,5,6 (440 runs, 2.46 M arcs between tiles); alternating least squares on
   bin means, G shrunk toward the additive X[dix] + Y[diy] with weight 30. Training rms: t_mean 179.6 ps,
   t_crit (arcs on Vivado's 50 worst paths weighted x20) 182.7 ps, t_fo (per-log2-fanout term) 198.4 ps on the finer
   bins. Fitted terms (t_fo): one INT column ~+52..70 ps, one row ~+53 ps, BRAM column +76 ps, HCLK row +39 ps,
   fanout +35 / +111 / +231 / +352 / +459 / +633 / +753 ps for 2-3 / 4-7 / ... / 128+ sinks, direct in-slice 52 ps.
3. **Held-out test** (seed 3 of every variant + vref, 184 runs, 1.48 M arcs; m_test.md, path_s3.md) -- see the
   accuracy section.
4. **nextpnr integration** built; **no-op verified**: the dtab binary without the options, and with
   `-o dtab=... -o dtab-eval` only, gives FASM identical to ua_dxy (cb_all2) on rv_soc s1 and rv_mul s1 (only the
   version comment differs; re-checked 2026-11-10 with build/dtab/s_noop.sh). So the existing ua_dxy exact-import
   results are the control "same binary, table off".
5. Started, nothing finished: `-o dtab-eval` re-runs of old placements (6 logs, rv_soc only), and the first bench
   run (cb2_dt rv_soc s1 was in the router when killed). **No Vivado-timed result of any dtab variant existed.**

## Table accuracy (Vivado's routed net delay, SLOW_MAX; error = model - Vivado)
**Which import the data comes from:** training and held-out arcs are from the exact import WITH the LUT pin locks
(flow/exact_src.py, nextpnr's LUT input pins locked; Vivado only routes), all but the 3 `vref` runs (Vivado's own
placement and pins, held-out only). The packing agent found (docs/wip/packing-decomposition.md) that those locks cost
5-16 % Fmax, so the table has the pin-lock penalty in it. Measured: on the `vref` arcs (32125 arcs, free pins) the
table is pessimistic by +63 ps per arc overall, +79 ps between tiles, +81 ps for routed same-slice LUT inputs, +106 ps
at distance 1-2 (mean |error| 213 ps, r 0.90, still better than static 408 / 0.69). A table for a flow without the
locks must be refitted on lock-free imports (`pk_mix.py --tags nfree` sources); none of that data existed in volume.
Held-out seed 3 + vref, 184 runs. Cell = mean error / mean |error| ps / Pearson r.

| arc class | n | Vivado mean ps | static 816,40,40,18,18 | sa-refine 313+1.235*matrix | table (t_mean) | table + fanout (t_fo) |
|---|---|---|---|---|---|---|
| all | 1476771 | 986 | +66 / 403 / 0.75 | -20 / 261 / 0.84 | +1 / 230 / 0.88 | +1 / 214 / 0.90 |
| between tiles | 1034783 | 1307 | -140 / 332 / 0.70 | -31 / 331 / 0.72 | +1 / 298 / 0.77 | +2 / 277 / 0.81 |
| CLB->CLB distance 17-32 | 165400 | 1883 | -442 / 544 / 0.39 | -318 / 491 / 0.40 | -28 / 443 / 0.46 | -24 / 384 / 0.63 |
| CLB->CLB distance 33+ | 39214 | 2449 | -333 / 587 / 0.22 | -371 / 568 / 0.23 | +22 / 512 / 0.36 | +4 / 456 / 0.52 |
| crosses BRAM/DSP column | 399787 | 1549 | -239 / 397 / 0.67 | -126 / 379 / 0.67 | +3 / 339 / 0.76 | +2 / 310 / 0.80 |
| crosses HCLK row | 195733 | 1800 | -276 / 467 / 0.63 | -198 / 450 / 0.64 | -6 / 410 / 0.72 | -3 / 367 / 0.78 |
| fanout >= 16 | 395221 | 1637 | -340 / 488 / 0.64 | -234 / 453 / 0.66 | -135 / 384 / 0.75 | +4 / 375 / 0.77 |
| same slice, direct | 291063 | 52 | +764 / 766 | -52 / 52 | 0 / 34 | 0 / 34 |
| on Vivado's 50 worst paths | 7973 | 960 | +72 / 212 / 0.69 | +155 / 243 / 0.69 | +133 / 244 / 0.69 | +65 / 219 / 0.71 |

(full table: build/dtab/m_test.md.) Reading:
- The table removes the bias the linear model has on long, column-crossing and high-fanout arcs (-240..-440 ps ->
  within 30 ps) and cuts the mean |error| between tiles by 17 % (332 -> 277 ps); r 0.70 -> 0.81.
- **On the arcs that matter (Vivado's 50 worst paths) it is no better than the linear model** (219 vs 212 ps mean
  |error|, r 0.71 vs 0.69) and it is pessimistic by +65 ps per arc: Vivado's router gives critical arcs better routes
  than the average arc of the same geometry, and no geometry-only table can know which arcs those are.
- Path level (Vivado's 50 worst paths of each seed-3 run, 9000 paths, path_s3.md), path delay error mean / mean |.|:
  static +18.5 / 18.9 % (it charges 816 ps for every dedicated in-slice hop), sa-refine's model +8.9 / 12.5 %,
  table + fanout +5.6 / 9.7 %; by design, table + fanout: bram -3.8 / 4.4 %, rv_big +1.1 / 6.7 %,
  rv_mul +11.9 / 13.7 %, rv_soc +13.5 / 14.0 %.

### Leave-one-design-out (2026-11-10, flow/dtab/lodo.sh)
Table + fanout fitted on the other three designs (seeds 1,2,4,5,6), tested on every arc of the held-out design's
control placements (ua_dxy seeds 1-6). Mean error / mean |error| ps / r; "in-sample" = t_fo (design seen in training).

| held-out design | class | n | static | sa-refine model | table, design held out | table in-sample |
|---|---|---|---|---|---|---|
| rv_soc | between tiles | 29770 | -195 / 345 / 0.67 | -8 / 317 / 0.70 | +15 / 264 / 0.76 | +19 / 262 / 0.77 |
| rv_soc | CLB->CLB d 17-32 | 4901 | -645 / 671 / 0.35 | -340 / 487 / 0.38 | -20 / 355 / 0.62 | -11 / 354 / 0.62 |
| rv_soc | fanout >= 16 | 11850 | -423 / 504 / 0.64 | -208 / 400 / 0.70 | +33 / 342 / 0.72 | +35 / 339 / 0.73 |
| rv_big | between tiles | 42085 | -202 / 365 / 0.71 | -28 / 340 / 0.73 | -3 / 278 / 0.81 | +10 / 275 / 0.81 |
| rv_big | CLB->CLB d 33+ | 662 | -853 / 945 / 0.26 | -572 / 724 / 0.19 | -91 / 497 / 0.47 | -52 / 475 / 0.53 |
| rv_mul | between tiles | 40128 | -172 / 328 / 0.71 | +2 / 309 / 0.75 | +47 / 269 / 0.80 | +40 / 265 / 0.81 |
| rv_mul | fanout >= 16 | 16071 | -376 / 466 / 0.72 | -184 / 385 / 0.77 | +81 / 348 / 0.78 | +65 / 339 / 0.79 |
| bram | between tiles | 22044 | -112 / 320 / 0.76 | +51 / 316 / 0.76 | +55 / 327 / 0.82 | +55 / 269 / 0.85 |
| bram | crosses HCLK row | 4280 | -89 / 411 / 0.61 | -17 / 405 / 0.61 | +331 / 491 / 0.71 | +139 / 366 / 0.79 |
| bram | CLB->CLB d 33+ | 1479 | -47 / 351 / 0.39 | -114 / 338 / 0.34 | +409 / 513 / 0.46 | +80 / 301 / 0.56 |
| bram | fanout >= 16 | 4598 | -263 / 565 / 0.56 | -22 / 522 / 0.52 | +282 / 507 / 0.73 | +146 / 448 / 0.79 |

- The three CPU designs generalise to each other (held-out = in-sample within 5 ps): there the table is a real
  model of the device, 20-25 % lower mean |error| between tiles than the linear model and no bias on long arcs.
- **bram does not transfer**: a table that never saw bram is +330..+410 ps pessimistic on its long / HCLK-crossing /
  high-fanout arcs and no better than the linear model overall (327 vs 320 ps). Long arcs in the congested CPU
  placements are slower than long arcs in bram's regular RAM-column layout; (dx, dy, fanout) does not carry that.
  So the table is partly a model of these placements, not only of the device: congestion is the missing feature.
- Path level, held-out design, Vivado's 50 worst paths of its seed-3 runs (path delay error mean / mean |.|):
  rv_soc +13.1 / 13.7 % (in-sample +13.5 / 14.0), rv_mul +12.3 / 14.0 (+11.9 / 13.7), rv_big +0.8 / 6.5 (+1.1 / 6.7),
  bram -6.4 / 6.9 (-3.8 / 4.4). Files build/dtab/lodo_*.md, lodo_path_*.md.

### Critical-arc-weighted fit (t_fo_c200.txt: arcs on Vivado's 50 worst paths weighted x200)
All held-out arcs: unchanged (mean |error| 226 vs 214 ps for t_fo; between tiles 284 vs 277). Path level (same 9000
paths): mean |path error| 9.7 % -> 8.1 % (bram 2.4, rv_big 5.6, rv_mul 12.2, rv_soc 12.3 %), still +11..12 % pessimistic
on rv_soc / rv_mul. x5000 gives 7.6 % but a ragged, non-monotone table (X[dix] 623 .. 4460 ps), rejected.
Whatever the weighting, a geometry table over-predicts the CPU designs' critical paths by ~11 %: Vivado's router
gives those arcs the fast wires. Bench variant `cb2_dtc` uses t_fo_c200.

## Bench (exact import, Vivado timer) -- RUNNING
Yardstick: Vivado 2025.2 timer (`wns_noicap` of slack.txt, Fmax = 1000 / (5 - WNS) MHz) on the exact import of our
placement (flow/exact_src.py + vivado/build_rte.tcl "fixed" mode, Vivado only routes), same seed against `ua_dxy`.
All numbers below are with the LUT pin locks (the standard exact import); they are valid as variant-vs-control.
Table: `python3 flow/dtab/dt_table.py cb2_dt cb2_dtnf cb2_dt_tw20ce4 cb2_dt_tw10 cb2_dt_tw20`.

State 2026-11-10 14:53 (Fmax MHz seeds 1 / 2 / 3; % = mean of variant / ua_dxy same seed - 1; "-" = not timed yet):

| variant | rv_soc | bram | rv_big | rv_mul | mean % (t) | runs |
|---|---|---|---|---|---|---|
| ua_dxy (control = cb_all2) | 115.2 / 109.4 / 112.2 | 149.1 / 150.3 / 142.2 | 88.9 / 98.4 / 105.6 | 124.8 / 113.9 / 114.7 | | |
| cb2_dt (table + fanout term) | 115.5 / 119.8 / 125.4 (+7.2 %) | 140.9 / 151.8 / 152.7 (+1.0 %) | 93.1 / 94.1 / 101.1 (-1.3 %) | 109.1 / 112.8 / 115.5 (-4.3 %) | +0.6 (0.3) | 12 of 12 |
| cb2_dtnf (table, no fanout term) | 116.4 / 118.0 / 114.7 (+3.7 %) | 144.9 / 146.6 / 149.2 (-0.1 %) | 92.0 / 92.6 / 93.9 (-4.5 %) | 116.0 / 98.6 / 114.5 (-6.9 %) | -1.9 (-1.0) | 12 of 12 |
| cb2_dt_tw20ce4 (W 20, E 4), state 15:38 | 110.4 / 107.4 / - (-3.1 %) | 150.5 / 147.4 / - (-0.5 %) | 99.4 / 97.8 / - (+5.6 %) | 112.0 / - / - (-10.2 %) | -0.9 (-0.3) | 7 of 12 |
| cb2_dt_tw10 (W 10) | 96.0 (-16.7 %) | 147.9 (-0.8 %) | 102.2 (+15.0 %) | 113.6 (-9.0 %) | -2.9 (-0.4) | 4 of 12 |
| cb2_dt_tw20 (W 20) | - | - | - | - | - | 0 of 12 |

Reading of the complete row (cb2_dt, 12 runs):
- **The table alone is neutral in the mean (+0.6 %, t 0.3) and has the old signature**: rv_soc gains (+0.3 / +9.5 /
  +11.8 %, to 81 % of Vivado's own placement), rv_mul loses (-12.6 / -1.0 / +0.7 %), rv_big -1.3 %, bram +1.0 %.
  Per seed the spread (-12.6 .. +11.8 %) is as large as the control's seed spread, so only the rv_soc gain is
  likely real (2 of 3 seeds, and its worst path changes, below).
- What changes on rv_soc: the control's worst Vivado path is always the fanout-29 operand register -> carry chains
  path (slice$10967/C -> slice$10845/S, net delay 5.1-5.3 ns). With the table + fanout term the worst path becomes a
  block-RAM output path or a CE path in all 3 seeds: the fanout term makes the placer see that path as critical and
  shorten it. Without the fanout term (cb2_dtnf s1) it stays the operand path.
- rv_mul: the worst path stays the operand register -> two carry chains path in dt s1, dtnf s1, tw20ce4 s1, tw10 s1,
  with more net delay than the control (5.0-5.5 ns against 4.4 ns in ua_dxy s1). A more accurate estimate of that path
  does not give the placer a way to shorten it (one register, ~28 sinks along two chains).
- The timing weights that failed with the linear model fail the same way with the table (seed 1): tw10 rv_soc
  -16.7 %, rv_mul -9.0 %; tw20ce4 rv_soc -4.2 %, rv_mul -10.2 %. The hypothesis "the wrong delay model is why the
  timing pull hurts rv_mul" is not supported so far: rv_mul loses with the calibrated model too, and now rv_soc
  loses as well under the stronger pull.
- cb2_dtnf complete (12 runs): -1.9 % (t -1.0), rv_big -4.5 %, rv_mul -6.9 %. The fanout term is the useful part of
  the table (dt +0.6 against dtnf -1.9); the (dx, dy) + crossing part alone does not help.

### Without the LUT pin locks (lock-free exact import, seed 1 only)
`pk_mix.py DESIGN 1 --variant cb2_dt --tags nfree --prefix dt` against the packing agent's control `pknfree`
(same thing for ua_dxy); Vivado timer, Vivado's router picks the LUT pins. Show: `bash build/dtab/s_nfree_show.sh`.

| design | ua_dxy lock-free | cb2_dt lock-free | % | share of Vivado's own placement: control -> cb2_dt |
|---|---|---|---|---|
| rv_soc | 133.3 | 132.9 | -0.3 | 90 -> 89 % |
| bram | 157.7 | 148.5 | -5.8 | 96 -> 90 % |
| rv_big | 100.8 | 106.1 | +5.3 | 91 -> 96 % |
| rv_mul | 130.9 | 128.3 | -2.0 | 82 -> 81 % |

Mean -0.7 % (one seed): the same picture as with the locks at seed 1 (+0.3 / -5.5 / +4.7 / -12.6), neutral.

## Per-arc timing terms on top of the table (`-o arc-adapt`, 2026-11-10 15:20)
Tried because the table alone is neutral. In the worktree (common/place/placer_static.{cc,h}, xilinx.cc), opt-in:
`-o arc-adapt=RATIO[,START[,ALPHA,BETA,PCT,MOM,CLAMP]]` (defaults 0.5, 0.3, 0.9, 3, 0.3, 0.5, 0.002). It reuses the
existing 2-pin arc term of the static placer (`--placer-static-arc-ratio`: tanh-smoothed |x_d - x_s| per arc, scaled to
RATIO of the wirelength gradient, ramped 0.1 per timing update, active once the logic overlap is below START) with
new weights:
- negative-slack arcs only (table-estimated slack), weight (1 - s/T)^max(ALPHA, BETA * s / s_thr), T = clock period,
  s_thr = slack at quantile PCT of the negative arcs: the adaptive exponent of AMF-Placer 2.0 (Liang et al., TCAD 2024);
- s clamped at quantile CLAMP (0.2 %) of the negative arcs so the ICAPE2 paths do not take all the weight; weights
  normalised to 1 at the clamp;
- momentum MOM over the timing updates (every 10 iterations), as DREAMPlace 4.0 (Liao et al., DATE 2022) smooths
  net weights; an arc that turns positive decays instead of vanishing.
The damper against wirelength loss is the RATIO cap. Not done: the arcs in the preconditioner.
No-op: the rebuilt binary without the option reproduces cb2_dt rv_soc s1 (FASM identical) and ua_dxy rv_soc / rv_mul
s1 (flow/dtab/noop.py: only the version line differs).
A first version read the slack of unconstrained ports as -2147 s (largest delay_t cast to float and back), which
zeroed every weight; those runs were deleted before any reached Vivado.
Variants (START 0.5 = about the last 120 of ~480 iterations, 9-13 timing updates; 2200-2800 negative arcs):
`cb2_dtap` = cb2_dt + `-o arc-adapt=0.5,0.5` (net weights W 5 kept), `cb2_dtap0` = the same with
`--placer-static-timingweight 0` (arcs instead of net weights). nextpnr runs done for seeds 1-3.

Trap found on the way: flow/xroute.py caches an export in build/exact/src/<name>, so re-running a variant under the
same name and calling exact_src.py again hands Vivado the OLD placement. The first 13 Vivado results of cb2_dtap* were
of the zero-weight runs (9 of them equal to cb2_dt to 0.1 MHz, which also shows the yardstick is reproducible); they
are moved to C:\...\build\exact_stale_dtap. To redo a variant: build/dtab/s_redo_ap.sh (removes build/exact/src,
npr, claims, designs/exact and the result directories, re-exports, checks place.txt differs).

Result, Vivado timer, exact import with pin locks, state 17:03 (Fmax seeds 1 / 2 / 3, % vs ua_dxy same seed):

| variant | rv_soc | bram | rv_big | rv_mul | mean % (t) | runs |
|---|---|---|---|---|---|---|
| cb2_dt (for reference) | 115.5 / 119.8 / 125.4 (+7.2 %) | 140.9 / 151.8 / 152.7 (+1.0 %) | 93.1 / 94.1 / 101.1 (-1.3 %) | 109.1 / 112.8 / 115.5 (-4.3 %) | +0.6 (0.3) | 12 |
| cb2_dtap (arcs + net weights) | 114.9 / 115.3 / 114.2 (+2.3 %) | 150.0 / 146.1 / 150.4 (+1.2 %) | 102.6 / 100.3 / 101.8 (+4.6 %) | 113.9 / 113.3 / 121.1 (-1.2 %) | +1.7 (1.0) | 12 |

- Best row of this workstream and the first without a large loser, but not a proven gain: t 1.0, and rv_mul is
  -8.7 / -0.5 / +5.6 % per seed. The seed spread is much smaller than the control's on rv_soc (114-115 against 109-115)
  and rv_big (100-103 against 89-106). Share of Vivado's own placement (with locks): 77 / 91 / 92 / 73 %.
- **Seeds 4-6 did not confirm it** (the control has seeds 1-6; stopped at 9 of 12 runs, Vivado timer):

| cb2_dtap | rv_soc | bram | rv_big | rv_mul | mean % (t) | runs |
|---|---|---|---|---|---|---|
| ua_dxy seeds 4 / 5 / 6 | 122.4 / 117.8 / 119.2 | 146.3 / 148.3 / 148.9 | 96.8 / 90.0 / 105.2 | 107.8 / 122.8 / 121.0 | | |
| cb2_dtap seeds 4 / 5 / 6 | 110.2 / 110.2 / 113.1 (-7.2 %) | 146.2 / 149.2 / - (+0.3 %) | 102.5 / 85.6 / - (+0.4 %) | 98.2 / 115.1 / - (-7.6 %) | -3.9 (-2.3) | 9 |
| cb2_dtap seeds 1-6 | -2.5 % | +0.8 % | +2.9 % | -3.8 % | -0.7 (-0.5) | 21 |

  The +1.7 % of seeds 1-3 was seed luck of the control (rv_soc control 109-115 on seeds 1-3, 118-122 on 4-6). What
  the arc terms do reproducibly is narrow rv_soc to 110-115 MHz on all six seeds, below the control's better seeds.
- cb2_dtap0 (arcs instead of net weights), 6 of 12 runs: rv_soc 119.3 / 109.2, bram 148.3 / 149.5, rv_big 99.1 (s1),
  rv_mul 105.4 (s1, -15.6 %); mean -0.3 % (t -0.1). Not continued.

## VERDICT (2026-11-10 evening): not adopted
Rule: adopt as an opt-in option with a patch in install/patches/nextpnr only on a consistent exact-import gain with
no design losing. Vivado timer, exact import with pin locks, % vs ua_dxy (= cb_all2, same binary with the table off)
on the same seed:

| variant | rv_soc | bram | rv_big | rv_mul | mean % (t) | runs |
|---|---|---|---|---|---|---|
| cb2_dt (table + fanout term in global placer and sa-refine) | +7.2 | +1.0 | -1.3 | -4.3 | +0.6 (0.3) | 12 |
| cb2_dtnf (no fanout term) | +3.7 | -0.1 | -4.5 | -6.9 | -1.9 (-1.0) | 12 |
| cb2_dt_tw20ce4 (W 20, E 4 on the table) | -1.7 (3 seeds) | +1.4 (3) | +5.6 (2) | -5.8 (2) | -0.1 (-0.1) | 10 |
| cb2_dt_tw10 (W 10 on the table) | -16.7 (s1) | -0.8 (s1) | +15.0 (s1) | -9.0 (s1) | -2.9 (-0.4) | 4 |
| cb2_dtap (per-arc adaptive terms + table), seeds 1-6 | -2.5 | +0.8 | +2.9 | -3.8 | -0.7 (-0.5) | 21 |
| cb2_dtap0 (arcs instead of net weights) | +1.6 (2) | -0.6 (2) | +11.4 (s1) | -15.6 (s1) | -0.3 (-0.1) | 6 |

- No variant is a consistent gain; rv_mul loses in every one. No patch was added to install/patches/nextpnr; the
  code stays as docs/drafts/nextpnr-delay-table.patch (worktree build/src/nextpnr-dtab) and is a no-op when off.
- The table itself is a better delay model than the linear one (mean |error| between tiles 332 -> 277 ps, no bias on
  long / column-crossing / high-fanout arcs, path-level error 18.9 -> 9.7 %), and that did not turn into Fmax. Like
  route calibration, the carry DI arcs and the fanout-aware arc delay before it: placement quality here is not
  limited by the accuracy of the placer's delay estimate.
- The hypothesis that the timing-weight settings failed because of the delay model is not supported on these designs:
  with the table they fail the same way (rv_mul -6..-10 %), and per-arc / adaptive-exponent / momentum weighting
  does not change that.
- Only reproducible effect: with the fanout term rv_soc's worst Vivado path stops being the fanout-29 operand
  register path (3 of 3 seeds, +7.2 %); the same term costs rv_mul, where that register cannot be placed near its
  sinks at all. That points again at replication (the replication agent's work), not at the model.
- Worth keeping from this work: the dataset + fit + measure scripts (flow/dtab) as the way to score any placer delay
  model against Vivado; `-o dtab-eval`; the finding that the calibration data carries the LUT pin-lock penalty
  (+63 ps per arc on free-pin placements), so a refit on lock-free imports is the first step if the table is revisited.

## Unfinished (stopped on purpose; 31 Vivado runs not timed)
nextpnr runs and exact sources exist for all of them; names in build/dtab/q_dt.txt without a result:
cb2_dtap s6 (bram, rv_big, rv_mul), cb2_dtap0 s2 (rv_big, rv_mul) and s3 (all 4), cb2_dt_tw20ce4 s3 (rv_big, rv_mul),
cb2_dt_tw10 s2-s3 (8), cb2_dt_tw20 s1-s3 (12). Defined but never run: cb2_dtgp, cb2_dtsa, cb2_dtc. None of them can
change the verdict (every completed row has a losing design). To finish them anyway:
`rm -f build/dtab/STOP; TAG=dt setsid nohup bash flow/dtab/dt_viv.sh 1 > build/dtab/dt_viv_1.out 2>&1 &`
then `python3 flow/dtab/dt_table.py cb2_dtap0 cb2_dt_tw20ce4 cb2_dt_tw10 cb2_dt_tw20`.
flow/place_bench.py is NOT committed by this agent: its uncommitted diff also holds the replication agent's
`split` / `split2` hunk. My hunks: the `"dtab"` binary line and the three blocks of `cb2_dt*` variants.
Final state 2026-11-10 20:32: nothing of this workstream is running; build/dtab/STOP is present.

## Log
- 2026-11-10 11:50 resumed. Scripts rescued to flow/dtab/. No-op re-checked. Started the bench: producer
  flow/dtab/dt_run.sh (V = cb2_dt cb2_dtnf cb2_dt_tw10 cb2_dt_tw20ce4 cb2_dt_tw20, seeds 1-3, 4 designs, nextpnr one at a
  time) + 2 Vivado workers flow/dtab/dt_viv.sh (each run takes a vivado_slot.sh lock). Leave-one-design-out fits
  started (flow/dtab/lodo.sh).
- 12:50 interim, seed 1 only (Vivado timer, % vs ua_dxy s1): cb2_dt rv_soc +0.3, bram -5.5, rv_big +4.7, rv_mul -12.6;
  cb2_dtnf +1.0 / -2.8 / +3.5 / -7.1; cb2_dt_tw10 -16.7 / -0.8 / +15.0 / -9.0. Vivado slots are shared with two other
  agents (about one of my runs per 4 min); each of my runs is its own rte_dump_vivado.sh process, so it sources the
  current vivado_slot.sh (45 s release gap). Extra variants defined, not run: cb2_dtgp, cb2_dtsa, cb2_dtc.

## Resume commands
```
cd ~/open-dfx-xc7
# state: what is running, queue, results so far
ps -eo pid,etime,args | grep -E "[d]t_run|[d]t_viv|nextpnr-build/[d]tab"; cat build/dtab/q_dt.txt; tail build/dtab/dt_run.log
# (re)start the bench; finished runs are skipped (slack.txt present), a stale claim of a killed Vivado run must go first:
#   rmdir build/exact/claims/<name>  for names without C:\...\build\exact\<name>\status.txt
V="cb2_dt cb2_dtnf cb2_dt_tw10 cb2_dt_tw20ce4 cb2_dt_tw20" TAG=dt SEEDS="1 2 3" setsid nohup bash flow/dtab/dt_run.sh > build/dtab/dt_run.log 2>&1 &
TAG=dt setsid nohup bash flow/dtab/dt_viv.sh 1 > build/dtab/dt_viv_1.out 2>&1 &
TAG=dt setsid nohup bash flow/dtab/dt_viv.sh 2 > build/dtab/dt_viv_2.out 2>&1 &
# stop everything of this workstream: touch build/dtab/STOP (loops leave after the current run)
# rebuild the binary: see "Build" below; refit: python3 flow/dtab/fit.py build/dtab/t_fo.txt --fo
```
Build: `cmake -S build/src/nextpnr-dtab -B build/nextpnr-build/dtab -G Ninja -DARCH=himbaechel -DHIMBAECHEL_UARCH=xilinx
-DCMAKE_BUILD_TYPE=Release ...` (same flags as the other worktrees; toolchain/buildenv/env/bin on PATH), then
`ninja -C build/nextpnr-build/dtab nextpnr-himbaechel`.
