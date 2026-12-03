# WIP: the long tail of critical connections (tail agent, started 2026-11-15 ~03:45)

Brief: docs/wip/slice-fill.md found that our worst paths carry long hops (8+ tiles hft_tick / rv_soc, 16+ rv_big)
that Vivado's placement of the same cells does not have. (1) Diagnose at which placement stage each long hop becomes
long and why refinement leaves it; (2) build one or two opt-in mechanisms the diagnosis supports; (3) screen on our
timer + hop tail, Vivado timer only for a variant that shrinks the tail and looks positive; (4) DFX / determinism.
Scratch `build/tail/`; nextpnr worktree `build/src/nextpnr-tail` (branch `tail`, from rel47 d493c819). Nothing
installed, no default changed, no push.

## State (keep current)
- Installed binary at start: ~/ofx-test/prefix/bin/nextpnr-himbaechel sha256 3f7cea4747943b65 (release 0047), = copy
  build/r47/bin/nextpnr-rel47. Not touched.
- Branch `tail` commits: c43b2cf7 diagnostics (env TAIL_DUMP = stage placement dumps, TAIL_PATHS = post-route worst
  1000 endpoints with their critical path from the final timing analysis, crp log), 1bda580d the static placer FFT
  table draft (docs/drafts/nextpnr-placer-static-fft-init.patch, applied unchanged, coordinator's note: used on both
  sides of every A/B), a0c73515 crp tail mode + crp guard (opt-in keys, below), 7fd52b11 model arc dump,
  e05b1850 sa-refine `casc=1`, 724cdfd0 static placer `-o static-conn-weight=N,W[,F[,START]]` (2026-11-19, 1e).
- Binaries (build/tail/bin): nextpnr-tdiag (eaa8a496, rel47 + diagnostics only; its 9 diagnostic runs give FASM
  IDENTICAL to the release runs r47_crr, 9 / 9), nextpnr-tail1 (82b4c82d, + FFT draft + tail mode), nextpnr-tail2
  (de017b0e, + arc dump), nextpnr-tail3 (7cfb08ef, + casc), nextpnr-tail4 (0fa7e042, + static-conn-weight).
  Off = release: tail_b (tail2) = tail_diag (tdiag) FASM identical 9 / 9; tail_off (tail3) rv_big / rv_soc s1 and
  tail_off4 (tail4, no option) rv_soc s1 FASM identical to tail_b. So every binary's base is the tail_b runs.
- 2026-11-15 ~04:55 the agent was cut off; resumed 2026-11-19 01:00 by a second tail agent. tail_tg (both keys) had
  not started; tail_b rv_big s4-6 were half-written (deleted, queued again).
- Done 2026-11-19: tail_tg, tail_cw, tail_cw2, tail_cw3 (9 / 9 each), LUT-RAM measurement (1d), connection weight
  (1e), screen (3). No variant passes the screen, so no Vivado verdict was run (step 4 not triggered).
- Also done: casc=1 on six seeds of rv_big / rv_mul and three of rv_soc / bram / hft_tick, tail_g3 cross-binary
  check. Nothing running (2026-11-19 02:12). build/tail = 1.8 GB (no routed JSON written; dump.arcs.txt are the big
  files, keep for the diagnosis or delete).
- Open leads: (1) a SLICEM-aware density resource for LUT-RAM in the static placer (1d); (2) casc=1 under the
  Vivado timer on rv_big / rv_mul only if the coordinator wants it (fails the hop-tail criterion); (3) the
  hft_tick tail (LUT-RAM WE / DI, CE / SR on fanout >= 32 nets) needs a fanout / replication answer, not crp or a
  GP connection pull.
- Screen commands: `python3 build/tail/screen.py tail_b tail_t tail_g tail_tg tail_cw tail_cw2 tail_cw3` and
  `python3 build/tail/screen.py tail_b tail_c --designs rv_big_p5 rv_mul_p5 --seeds 1 2 3 4 5 6`.

## 1. Diagnosis (our timer, release placements: the r47_crr runs re-run with diagnostics, FASM identical)
Method: build/tail/run.sh (r47_crr's command, i.e. cb_all2 + crp=8 + crit-bel-repair + critReroute=3, cal2 chipdb,
bench netlists) with DIAG=1. Placement dumped after global placement (continuous positions, before the final logic
legalisation), after legalisation, after placer1 refine, after replace_around_brams, after SA annealing, after crp,
after the bel repair, final. Worst paths = our post-route timer's 200 worst endpoints (one path each, walked back on
the max arrival). Long hop = a driver -> sink connection on those paths whose cells are >= 8 CLB tiles apart in the
final placement (rv_big >= 16), tiles as fill_hops.py (x = SLICE_X // 2, y = SLICE_Y; GP positions interpolated).
"First long at" = the stage after which the hop is long and stays long to the end. Tool: build/tail/stage_hops.py,
build/tail/cause_table.py, build/tail/far_cell.py, build/tail/model_vs_route.py, build/tail/mvr2.py.

### 1a. rv_big's far cell
`$auto$abc_ops_reintegrate.cc:718:reintegrate$97504`, a LUT driven by a CARRY4 O2 (`replace_alu$9241` ...
slice[0]) and driving a 137-load net; on 43-67 of the 200 worst paths per seed, 1570-2034 tile-hops summed. It is
not fixed, not a hard block, not I/O and not constrained: it sits in the tile of its carry (same place in GP: s1 GP
(72.3, 59.3) -> final (71, 60) grid), and its 137 loads are spread 12-27 tiles around it (routed hops 1.2-2.3 ns).
So the "far cell" is a wide-net driver whose loads are spread; the long hops are LUT -> its loads. Other repeated
cells on the rv_big paths: the pcpi_mul DSP48E1 (19-30 paths), block RAMs ram.0.11 / ram.0.3.

### 1b. Stage at which each long hop becomes long (unique hops on the 200 worst paths)
| design | seed | thr | long hops | GP | legal | placer1 | SA | crp | repair | fanout >= 32 | LUT->FF ctrl |
|---|---|---|---|---|---|---|---|---|---|---|---|
| hft_tick | s1 | 8 | 131 | 80 | 8 | 14 | 15 | 12 | 2 | 107 | 28 |
| hft_tick | s2 | 8 | 125 | 62 | 13 | 6 | 23 | 18 | 3 | 101 | 29 |
| hft_tick | s3 | 8 | 145 | 72 | 25 | 9 | 8 | 29 | 2 | 115 | 35 |
| rv_big | s1 | 16 | 22 | 19 | 0 | 0 | 2 | 1 | 0 | 12 | 0 |
| rv_big | s2 | 16 | 29 | 15 | 5 | 1 | 7 | 1 | 0 | 14 | 9 |
| rv_big | s3 | 16 | 17 | 15 | 0 | 0 | 2 | 0 | 0 | 8 | 0 |
| rv_soc | s1 | 8 | 61 | 30 | 0 | 2 | 14 | 15 | 0 | 28 | 29 |
| rv_soc | s2 | 8 | 37 | 17 | 4 | 5 | 10 | 1 | 0 | 16 | 13 |
| rv_soc | s3 | 8 | 43 | 20 | 3 | 5 | 8 | 5 | 2 | 25 | 21 |
Sum over the 9 runs: 610 long hops; already long in the global placement 330 (54 %), made long by legalisation 58
(10 %), by placer1 refine 42 (7 %), by the SA annealing 89 (15 %; hft_tick 46), by crp 82 (13 %; hft_tick 59 = 15 %
of its 401), by the repair 9 (1.5 %). (The stage columns sum to the long-hop count; a hop counts at its LAST transition
to long.)

Why refinement left them long (crp's view; each hop counted once, by the status of its two cells in crp's log):
| design | seed | not a crp candidate (> 1 ns above window / not movable) | not a crp candidate (<= 1 ns above) | beyond crpn | above window in the round tried | tried: no candidate with model gain | tried: rejected by the timing check | crp moved an end, still long |
|---|---|---|---|---|---|---|---|---|
| hft_tick | s1 | 10 | 15 | 2 | 30 | 37 | 11 | 26 |
| hft_tick | s2 | 2 | 21 | 8 | 5 | 60 | 0 | 29 |
| hft_tick | s3 | 18 | 15 | 9 | 2 | 61 | 0 | 40 |
| rv_big | s1 | 12 | 8 | 0 | 0 | 2 | 0 | 0 |
| rv_big | s2 | 19 | 8 | 0 | 0 | 2 | 0 | 0 |
| rv_big | s3 | 16 | 1 | 0 | 0 | 0 | 0 | 0 |
| rv_soc | s1 | 40 | 4 | 0 | 11 | 6 | 0 | 0 |
| rv_soc | s2 | 27 | 6 | 0 | 0 | 3 | 0 | 1 |
| rv_soc | s3 | 33 | 1 | 0 | 1 | 7 | 1 | 0 |
- On rv_big and rv_soc almost every long hop is outside crp's candidate set (rv_big 64 of 68, rv_soc 111 of 141;
  both cells never within the window in any round): crp takes the cells within 0.3 ns of the model slack at the 0.2 % quantile, and the model's worst
  paths are not the post-route worst ones (below). On hft_tick half the hops have an end that crp tried: "no
  candidate with model gain" is the largest class (37-61), i.e. no single / cluster / slice move within its search
  area improves the cell's model slack bound by 20 ps.
- crp itself made 12-29 hops per hft_tick seed long (and 15 on rv_soc s1): moves that gained model slack on one
  connection and stretched another that is critical after routing.

Mean hop sum of the 200 worst paths (tiles) at each stage (same cells tracked back):
| design | seed | GP | legal | placer1 | bram | SA | crp | repair | final |
|---|---|---|---|---|---|---|---|---|---|
| hft_tick | s1 | 40.6 | 45.1 | 34.6 | 34.6 | 30.9 | 33.2 | 33.3 | 33.3 |
| hft_tick | s2 | 32.2 | 37.1 | 32.9 | 32.9 | 31.8 | 31.8 | 32.1 | 32.1 |
| hft_tick | s3 | 36.1 | 40.9 | 34.0 | 34.0 | 32.8 | 33.8 | 34.0 | 34.0 |
| rv_big | s1 | 32.9 | 35.0 | 30.1 | 30.1 | 29.4 | 29.4 | 29.5 | 29.5 |
| rv_big | s2 | 28.5 | 32.2 | 29.7 | 29.7 | 26.6 | 26.7 | 27.8 | 27.8 |
| rv_big | s3 | 30.5 | 35.2 | 33.7 | 33.7 | 30.2 | 30.2 | 30.5 | 30.5 |
| rv_soc | s1 | 18.7 | 19.0 | 18.0 | 18.0 | 15.2 | 16.2 | 16.3 | 16.3 |
| rv_soc | s2 | 17.5 | 18.9 | 15.9 | 15.9 | 14.7 | 14.4 | 14.5 | 14.5 |
| rv_soc | s3 | 14.9 | 15.9 | 15.3 | 15.3 | 13.9 | 13.5 | 13.9 | 13.9 |
The paths are long from the global placement on; legalisation adds 0.3-4.7 tiles, placer1 + SA take back 3-14, crp
adds 0-2.3 on hft_tick / rv_soc s1. (Vivado's placement of our worst paths: 19-21.6 hft_tick, 11.8-12.5 rv_big,
11.8-16.6 rv_soc, slice-fill.md E2.)

Model vs route (sa-refine's arc model after SA + crp, `dump=` key; post-route timer):
| design | seed | model worst / q0.2 % (ns) | route worst (ns) | route worst 10 / 50 / 200 endpoints inside crp's window |
|---|---|---|---|---|
| hft_tick | s1 | -6.18 q | -4.62 | 3/8, 3/32, 5/127 (rest: LUT-RAM DI / WE ends, no model dump) |
| hft_tick | s2 | -5.60 q | -4.87 | 3/3, 14/27, 35/116 |
| hft_tick | s3 | -5.77 q | -4.56 | 2/8, 5/27, 15/124 |
| rv_big | s1 | -6.09 q | -4.84 | 10/10, 10/50, 10/200 |
| rv_big | s2 | -5.95 q | -4.79 | 10/10, 12/50, 12/198 |
| rv_big | s3 | -6.03 q | -5.45 | 10/10, 13/50, 13/200 |
| rv_soc | s1 | -4.32 q | -2.84 | 7/9, 16/49, 16/189 |
| rv_soc | s2 | -4.46 q | -3.02 | 9/10, 16/49, 16/196 |
| rv_soc | s3 | -4.17 q | (r47_crr) | 0/9, 9/49, 9/188 |
The model is 0.8-1.2 ns (median) more pessimistic than the routed timer on the route's 200 worst endpoints, and its
ranking differs: crp's 0.3 ns window holds the worst few route endpoints but only 5-35 of the route's worst 200.

### 1c. Control pins
- The timers see CE / SR: the post-route worst endpoints include CE 50-85 and SR 12-40 of 200 per run, and the model
  endpoint slacks include CE / SR (on hft_tick the model's 200 worst ports are all CE / SR). sa-refine's arc model has
  no special case for CE / SR outside the tile (alpha + beta * matrix like any routed pin), so their criticality
  enters SA and crp like a data pin.
- Every long LUT -> FF control hop on hft_tick is on a net of fanout >= 32 (28-35 per seed); on rv_soc all of them
  have fanout >= 8 (17 of 29 >= 32 on s1). The driver is a wide-net LUT (the `fire` cones of docs/wip/hft-fanout.md on
  hft_tick); the long hop is the distance from that driver to its farthest critical loads. Overall 101-115 of the
  125-145 long hft_tick hops are on fanout >= 32 nets.
- So the fix is where the loads sit (or a copy of the driver), as hft-fanout.md found: wide-pull in the global
  placer (+0.8 %, t 1.2, not adopted) and replication (docs/wip/replication.md, not adopted) were tried. Not
  repeated here.

### 1d. LUT-RAM at legalisation (hft_tick, 2026-11-19; hypothesis from a competitor's notes)
hft_tick has 736 LUT-RAM macros (648 RAM64X1S + 88 RAM64M = 1000 SLICE_LUTX cells, names `.../ADDR`,
`.../DPR0-3`) besides 7906 plain LUTs. Tool build/tail/lutram_disp.py on the tail_diag dumps (tile units as 1b;
GP = continuous global-placement position, legal = after the final logic legalisation):

| seed | cells | gp -> legal mean / median / p90 / max (tiles) | >= 4 | >= 8 | gp -> final mean / p90 |
|---|---|---|---|---|---|
| s1 | LUT-RAM 1000 | 3.11 / 2.33 / 6.26 / 13.2 | 285 | 56 | 3.02 / 6.50 |
| s1 | plain LUT 7906 | 3.05 / 2.00 / 7.23 / 28.5 | 2370 | 582 | 3.64 / 6.89 |
| s2 | LUT-RAM 1000 | 2.88 / 2.28 / 5.79 / 14.5 | 226 | 48 | 2.65 / 5.34 |
| s2 | plain LUT 7906 | 2.72 / 1.58 / 7.44 / 16.2 | 1914 | 664 | 3.38 / 7.67 |
| s3 | LUT-RAM 1000 | 2.49 / 1.98 / 4.97 / 12.4 | 193 | 12 | 2.39 / 4.97 |
| s3 | plain LUT 7906 | 3.06 / 1.70 / 7.86 / 31.2 | 2149 | 751 | 3.40 / 7.53 |

- On average a LUT-RAM moves no farther at legalisation than a plain LUT (mean 2.5-3.1 vs 2.7-3.1 tiles; its p90
  and max are smaller). The legaliser places memory first (xilinx.cc get_cell_legalisation_weight: LUT-RAM 100,
  others 1), so LUT-RAM gets the nearest free SLICEM and the plain LUTs absorb the displacement.
- The global placer does NOT reserve SLICEM area: LUT-RAM is a SLICE_LUTX in the COMB group with the same cell area
  as any LUT (xilinx.cc configurePlacerStatic cell_groups), the density map has no SLICEM-only resource. Final
  LUT-RAM sits in 12-13 SLICEM columns (SLICE_X 2-14 and 30-52).
- Where it matters is the critical tail: 73-84 of the 200 worst post-route endpoints per seed are LUT-RAM DI1 / WE
  pins; 33-38 of the 125-145 long hops per seed end at a LUT-RAM (WE 24-29, DI1 6-11; WE nets have fanout 65),
  18-22 of them long already in GP. Of the 46 hft_tick hops that legalisation made long (1b), 24 end at a LUT-RAM
  (5 / 10 / 9 per seed), all but one fanout-1 DI hops; on those the LUT-RAM end moved 7.7-10.5 tiles (mean per
  seed) and the driver 4.9-12.8 at legalisation, against 2.5-3.1 for the average LUT-RAM.
- So: no general LUT-RAM displacement problem, but LUT-RAM DI / WE ends are ~40 % of the hft_tick worst endpoints,
  half of the legalisation-made long hops, and the GP does not see SLICEM scarcity. A SLICEM-aware density term
  (a separate resource map for LUT-RAM, as elfPlace / AMF do for SLICEM) is the lever this points to; not built.

### 1e. A connection-level timing weight in the static placer (2026-11-19)
- Net-level today: wirelen_grad weights each pin's WA gradient by 1 + 5 crit^2 (input pin: its own criticality; a
  driver only takes its users' worst criticality below fanout 5, driverCritFanout). On a 30-150 pin net the driver
  is therefore unweighted and a critical sink's weighted pin only pulls on the net's smoothed bounding box, not
  towards the driver.
- A per-(driver, sink) term exists already: `--placer-static-arc-ratio` (DREAMPlaceFPGA style, tanh-smoothed
  |x_d - x_s| per arc with crit >= 0.5, weight crit^8, scaled to RATIO of the wirelength gradient), off in the
  release; its variants were tried on all arcs (placement-global.md pl8: not a win under Vivado; delay-table.md
  cb2_dtap per-arc adaptive weights: seeds 1-6 -0.7 %, t -0.5, not adopted).
- New, wide nets only: `-o static-conn-weight=N,W[,F[,START]]` (commit 724cdfd0, 66 lines): at each timing update
  (every 10 iterations) once the logic overlap is below START (0.5), the N most critical driver -> sink connections
  of nets with >= F users (default 16) get a 2-pin pseudo-net (same tanh term) of weight W * crit, added unscaled to
  the wirelength gradient (not to the preconditioner). Off (no option) = FASM identical (tail_off4 rv_soc s1).
  On rv_soc 300 of 3005 wide-net connections with crit > 0 are taken (crit >= 0.64-0.67), 10 updates.

## 2. What was built (opt-in, sa-refine keys, crp only; default off = release behaviour)
- `crptail=PS`: each crp round, after the usual window cells, also takes the cells at either end of a connection
  whose model delay is >= PS ps and whose setup slack is within `crptailwin` ns (default 1.5) of the quantile slack,
  worst connection first, at most `crptailn` (200) cells, and searches the tiles within crpr of the far end of up to
  three such connections besides crp's usual targets (swaps with occupied single cells, cluster moves, slice swaps
  as crp). Accept: crp's gate (worst and 0.5 % model slack no worse, the cell's slack better) AND the endpoint TNS no
  worse than before minus `crptns` ps (default 0). Addresses "not a crp candidate" (rv_big / rv_soc) and gives
  hft_tick's "no candidate" cells the far end as a target.
- `crpguard=PS`: no crp candidate may lengthen a connection whose slack is within crptailwin of the quantile slack to
  a model delay >= PS ps when it was shorter. Addresses the 12-29 long hops per hft_tick seed made by crp.
- No wall-clock limit added (the tail loop is bounded by crptailn; crp's existing crptime cap is kept and checked in
  the logs).

## 3. Screen (own timer + own-path hop tail)
Own timer = nextpnr's post-route "Max frequency" (the last one in the log). Hop tail = build/tail/screen.py on the
run's own 200 worst post-route paths: unique hops >= thr tiles (8; rv_big / rv_mul 16) / path hops on them / mean
hop sum per path (tiles). Base = tail_b (= release FASM, see State). Per-seed pairs under ~3 % are noise.

| variant | rv_soc s1 / s2 / s3 (mean) | rv_big s1 / s2 / s3 (mean) | hft_tick s1 / s2 / s3 (mean) | all: mean %, sd, t, n |
|---|---|---|---|---|
| tail_t crptail=1100 | +0.00 / -0.19 / +2.76 (+0.86) | +0.20 / +0.00 / +0.47 (+0.22) | -6.15 / -0.08 / +0.99 (-1.75) | -0.22, 2.40, -0.28, 9 |
| tail_g crpguard=1100 | +0.00 / +5.66 / +2.20 (+2.62) | +0.20 / +1.10 / +2.11 (+1.14) | -7.50 / +0.12 / -6.14 (-4.51) | -0.25, 4.12, -0.18, 9 |
| tail_tg both | +0.00 / +6.50 / +1.03 (+2.51) | +0.20 / +1.10 / +2.11 (+1.14) | -2.85 / -3.64 / -5.52 (-4.00) | -0.12, 3.55, -0.10, 9 |
| tail_cw static-conn-weight=300,5,16 | -1.32 / -0.57 / +4.71 (+0.94) | -1.79 / -1.40 / +2.14 (-0.35) | -2.10 / +2.68 / -3.51 (-0.98) | -0.13, 2.69, -0.14, 9 |
| tail_cw2 =1000,5,16 | -5.79 / +4.47 / +5.72 (+1.47) | +2.02 / -0.43 / +8.88 (+3.49) | -1.71 / -5.24 / +1.19 (-1.92) | +1.01, 4.90, 0.62, 9 |
| tail_cw3 =300,20,16 | +0.84 / -1.47 / +6.40 (+1.92) | -1.81 / -2.90 / +9.74 (+1.68) | -1.32 / -2.59 / -2.05 (-1.99) | +0.54, 4.48, 0.36, 9 |

casc=1 (tail_c, s1-3; rv_soc s1 FASM-equal Fmax, no cascades there):
| design | s1 / s2 / s3 % | mean |
|---|---|---|
| rv_big | +2.52 / +0.31 / +6.38 | +3.07 |
| rv_mul | +4.25 / -5.86 / -1.45 | -1.02 |
all (incl. rv_soc s1 +0.00): mean +0.88 %, sd 4.00, t 0.58, n 7.

Hop tail (base -> variant; long uniq / path hops / mean hop sum):
| design | seed | base | tail_t | tail_g | tail_tg | tail_cw |
|---|---|---|---|---|---|---|
| rv_soc | 1 | 61 / 156 / 16.3 | 62 / 139 / 14.6 | 48 / 149 / 14.5 | 42 / 136 / 14.0 | 48 / 91 / 13.7 |
| rv_soc | 2 | 37 / 90 / 14.5 | 38 / 78 / 13.2 | 40 / 84 / 14.2 | 45 / 104 / 14.4 | 49 / 97 / 13.6 |
| rv_soc | 3 | 43 / 103 / 13.9 | 43 / 111 / 15.0 | 36 / 108 / 14.9 | 45 / 131 / 16.2 | 28 / 63 / 11.8 |
| rv_big | 1 | 22 / 109 / 29.5 | 25 / 90 / 27.8 | 15 / 95 / 27.8 | 24 / 79 / 25.9 | 41 / 154 / 30.8 |
| rv_big | 2 | 29 / 115 / 27.8 | 34 / 111 / 28.4 | 29 / 120 / 29.2 | 37 / 118 / 27.2 | 18 / 68 / 28.5 |
| rv_big | 3 | 17 / 120 / 30.5 | 38 / 121 / 31.7 | 17 / 138 / 33.8 | 17 / 138 / 33.8 | 40 / 107 / 29.8 |
| hft_tick | 1 | 131 / 250 / 33.3 | 151 / 358 / 35.4 | 149 / 211 / 35.6 | 149 / 362 / 39.6 | 131 / 291 / 34.0 |
| hft_tick | 2 | 125 / 296 / 32.1 | 131 / 319 / 36.3 | 115 / 281 / 36.4 | 132 / 305 / 35.4 | 129 / 246 / 32.3 |
| hft_tick | 3 | 145 / 278 / 34.0 | 129 / 184 / 31.2 | 117 / 300 / 31.0 | 114 / 287 / 33.7 | 119 / 289 / 36.5 |

tail_cw2 / tail_cw3 hop tail (same columns): rv_soc 19/41/9.8, 26/74/14.6, 16/112/13.7 | 41/208/19.0, 25/108/13.5,
42/165/23.6; rv_big 29/132/24.5, 21/107/28.6, 32/138/28.6 | 32/109/28.5, 49/141/35.1, 37/85/24.9; hft_tick
93/291/29.1, 108/404/39.8, 97/245/29.1 | 137/281/35.3, 132/390/40.1, 116/306/38.1.
casc=1 hop tail: rv_big 22/109/29.5 -> 18/85/26.5, 29/115/27.8 -> 20/91/26.6, 17/120/30.5 -> 21/145/34.8;
rv_mul 13/37/22.9 -> 17/60/24.6, 14/71/22.4 -> 11/84/26.7, 9/108/27.8 -> 13/92/26.5.

Reading:
- No variant shrinks the hop tail on every design, and none is positive on every design mean on our timer, so
  none goes to the Vivado verdict (step 4 not triggered).
- crp-side keys (tail_t / tail_g / tail_tg) help rv_soc and rv_big a little (+0.2 .. +2.6 % design means, with
  tail_g and tail_tg giving the same rv_big placements) and lose on hft_tick (-1.8 .. -4.5 %): on hft_tick the
  guard / tail moves lengthen the hop sum (33.3 -> 35-40 on s1). The crp layer is not where hft_tick's tail is made
  (1b: 54 % already long in GP).
- tail_cw (wide-net connection weight in the GP) is the only variant that consistently shortens rv_soc's paths
  (hop sum 16.3 / 14.5 / 13.9 -> 13.7 / 13.6 / 11.8, path hops on long hops 349 -> 251) but the Fmax effect is
  noise-level (-1.3 / -0.6 / +4.7 %) and rv_big / hft_tick are unchanged or worse.
- More connections (cw2, N 1000) cut the number of long hops on every hft_tick seed (131 / 125 / 145 -> 93 / 108 /
  97) and the hop sum on 2 of 3, but hft_tick's Fmax mean is still -1.92 % (s2 -5.24 % with a longer tail 39.8);
  a heavier weight (cw3, W 20) lengthens the tail on most runs. The seed spread of every variant (sd 4.5-4.9 for
  cw2 / cw3) is larger than its mean; nothing here is distinguishable from seed noise on our timer.
- All five variants lose on hft_tick's design mean (-1.0 .. -4.5 %). With 1d, the hft_tick tail is LUT-RAM WE / DI
  ends and CE / SR of fanout >= 32 nets, which neither crp nor a GP pull on the N most critical connections fixes.
- casc=1 over six seeds (tasks4 / tasks8 / tasks9, nextpnr-tail3 both sides): FASM identical to the base on
  rv_soc s1-3, bram s1-3 and hft_tick s1-3 (no DSP / RAMB cascade input is timed there), so it only acts on rv_big and
  rv_mul:

| design | s1 | s2 | s3 | s4 | s5 | s6 | mean % | mean hop sum base -> casc |
|---|---|---|---|---|---|---|---|---|
| rv_big | +2.52 | +0.31 | +6.38 | -0.01 | -0.82 | +1.66 | +1.67 | 26.9 -> 27.3 |
| rv_mul | +4.25 | -5.86 | -1.45 | +0.95 | +0.05 | +5.19 | +0.52 | 24.7 -> 25.7 |
  rv_big + rv_mul: mean +1.10 %, sd 3.28, t 1.16, n 12 (our timer). Every design mean is >= 0 (three exactly 0), but
  the hop tail does not shrink (the mean hop sum grows on both), so by the brief's rule it does not go to the Vivado
  verdict either. It is the only variant here without a losing design mean; if the coordinator wants it timed by
  Vivado, the comparison reduces to rv_big + rv_mul (the other three are FASM identical, 0 by construction).
- Cross-binary check: tail_g rv_soc s2 rerun on nextpnr-tail3 (tail_g3) is FASM identical to the nextpnr-tail1 run,
  so the keys behave the same on every tail binary.

## Commands
```bash
cd ~/open-dfx-xc7
python3 build/tail/patch_diag.py; python3 build/tail/patch_diag2.py; python3 build/tail/patch_tail.py  # (applied, committed)
J=6 CRP_SRC=build/src/nextpnr-tail bash build/nextpnr-build/crp_build.sh tail   # -> build/nextpnr-build/tail
DIAG=1 bash build/tail/run.sh NAME BIN DESIGN_DIR SEED [args]   # one run of the release stack (r47_crr command)
SAEXTRA="crptail=1100" ...                                      # extra sa-refine keys
bash build/tail/batch.sh BIN TASKFILE                           # NAME DESIGN SEED [SAEXTRA] per line, 3 at a time
python3 build/tail/stage_hops.py RUNDIR... --thr 8 --json OUT   # stage table input
python3 build/tail/cause_table.py JSON...                       # tables of 1b
python3 build/tail/screen.py tail_b tail_t tail_g tail_tg       # screen table
python3 build/tail/patch_conn.py   # static-conn-weight (applied, committed 724cdfd0; diff in build/tail/conn.diff)
bash build/tail/batch2.sh /abs/path/BIN TASKFILE                # as batch.sh, 2 at a time (BIN must be absolute)
bash build/tail/batch3.sh /abs/path/BIN TASKFILE                # lines NAME DESIGN SEED NPEXTRA ('@' = space)
python3 build/tail/lutram_disp.py build/tail/runs/tail_diag/hft_tick_p4/s{1,2,3}   # table 1d
```
