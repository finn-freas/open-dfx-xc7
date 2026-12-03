# WIP: elfPlace mechanisms against our static placer (elfPlace-audit agent, started 2026-11-10 evening)

Scope: GLOBAL placement only. Ownership split (coordinator, 2026-11-10): the packing-decomposition agent
(docs/wip/packing-decomposition.md) owns legalisation and detailed placement (cost-based collision resolution, slice
swaps, pin congestion, long-net exclusion, the sa-refine xMUX-output penalty); this note owns the global placer
(common/place/placer_static.cc). Nothing below changes the legaliser or sa-refine.

Yardstick for every "adopt" decision: Vivado's timer on the exact import (flow/exact_src.py), % vs cb_all2 on the
same seed, seeds 1-3 x rv_soc / bram / rv_big / rv_mul. nextpnr-side numbers are only a screen.

Sources read: Li, Lin, Pan, "elfPlace: Electrostatics-based Placement for Large-Scale Heterogeneous FPGAs",
ICCAD 2019 (full text; equation numbers below are that paper's); Meng, Li, Lin, Pan, same title, IEEE TCAD 41(1)
2022 (abstract only: adds deterministic GPU acceleration; the PDF text could not be extracted here); Mai et al.,
"Multi-Electrostatic FPGA Placement Considering SLICEL-SLICEM Heterogeneity, Clock Feasibility, and Timing
Optimization" (arXiv 2303.09305, the clock / timing follow-up); DREAMPlaceFPGA README and
dreamplacefpga/paramsFPGA.json (github.com/rachelselinar/DREAMPlaceFPGA, read on the web, nothing cloned).
Our code: build/src/nextpnr-combo @ 51875c16 (the tree of the `combo` binary = cb_all2), files
common/place/placer_static.{cc,h}, common/kernel/timing.cc, himbaechel/uarch/xilinx/xilinx.cc
(configurePlacerStatic, line 1330), xilinx_place.cc, sa_refine.cc. Line numbers are that tree's.

Whether any commercial placer uses these mechanisms is not known to us; the rows marked "candidate" are untested
assumptions to screen, not statements about any tool.

## Audit table: elfPlace mechanisms

| # | elfPlace mechanism (paper) | ours today | where | relevance to the measured gap |
|---|---|---|---|---|
| 1 | One electrostatic field per resource type {LUT, FF, DSP, RAM} (Sec. III) | yes: groups COMB, FF, RAM, DSP, each with its own density map, FFT and field | placer_static.cc PlacerGroup l.58, compute_density l.726, run_fft l.798; groups in xilinx.cc l.1400-1448 | none missing. Mai et al. add LUTM / CARRY fields; we fold carries into COMB as rigid macros and LUTRAM into COMB areas. Chain handling was measured neutral (gap-analysis "Carry chains", 4 variants -0.7..+0.1 %) |
| 2 | Fillers per type up to the bin capacity; cells end at target density 1.0 (Sec. III) | yes with cb_all2 (`--placer-static-target-util 1.0`); per-group target exists (`-o static-group-util`) but is unused | insert_spacer l.649; xilinx.cc l.1449 | tu 1.0 is part of cb_all (+3.6 % mean vs off). One global 0.75 was neutral (2026-11-09). Per-type targets: not tried (candidate row C1) |
| 3 | Augmented Lagrangian density term lambda_s (Phi_s + c_s/2 Phi_s^2), c_s = beta / Phi_s(0), beta 2e3 (Eq. 9, 12, 13) | no: plain multiplier method, gradient = lambda_s x field | update_gradients l.1097-1113 ("TODO: ALM as well as simple penalty") | paper's own ablation: 1.2 % routed wirelength. Our legalised HPWL is not the bottleneck (DREAMPlaceFPGA GP was 21-30 % shorter and gained nothing under Vivado's timer, dreamplace.md), so expected Fmax effect is small; cheap to try |
| 4 | Per-type multiplier update by normalised sub-gradient, step t x [1.05, 1.06] (Eq. 20-22) | no: every group gets the same schedule, x1.025 per iteration below 50 then +1. A multiplicative variant of Eq. 21-22 exists as `update_penalties()` but its call is commented out | place() l.1903-1911; update_penalties l.1203-1228 | changes how COMB / FF / RAM spread relative to each other; with ip-wait the RAMs are legalised early so mostly a COMB-vs-FF balance. Unknown effect, cheap |
| 5 | Initial multiplier eta x |grad W| / |grad D|, eta 1e-4, equal for all types (Eq. 18) | yes, eta 1e-3 | update_gradients init_penalty l.1083-1096 | none |
| 6 | Preconditioner max(1, sum over nets 1/(deg-1) + lambda_s q_i) (Eq. 16) | partly: RePlAce form max(1, pins + lambda_s x area); optional summed net weights (`--placer-static-weighted-precond`, off in cb_all2) | l.1105-1110 | paper: needed for convergence, quality equal to ePlace's when both converge. Ours converges. weighted-precond (pl9) did not fix the stretched paths (placement-global.md diagnosis item 3). Low |
| 7 | Wirelength smoothing gamma tied to bin size / overflow (ePlace; DREAMPlaceFPGA `gamma` 5.0 x bin size) | no: fixed coefficient 0.5 per tile (gamma = 2 tiles), the decay is commented out | wl_coeff l.879, l.1912 | unknown; cheap (candidate row C5 second reading) |
| 8 | Instance-area adjustment for routing congestion (RUDY/RISA, Eq. 29) | no | - | low: 2-6 k cells on a 35T, router congestion is not what limits Fmax (gap-analysis: the gap is route delay of stretched critical hops, not detours) |
| 9 | Instance-area adjustment for pin density (Eq. 30) | no | - | low for the same reason; pin congestion inside slices is the packing agent's |
| 10 | Clustering-compatibility area: LUT area 1/16..1/8 CLB by the share of nearby LUTs it can share a LUT6 with (Eq. 32); FF area from the tightest control-set packing of its neighbourhood (Eq. 33-35); applied each time overflow < 15 % until the change is < 1 %, at most the filler area (Eq. 23-26), multipliers reset (Eq. 27-28) | partly: static only. LUT area by input count (6/5: 0.125, 4: 0.1, 3: 0.08, 2: 0.06, 1: 0.04 tile), FF 1.4 bels for every FF regardless of control set; no neighbourhood term, no adjustment during placement | xilinx.cc get_cell_area_override l.1461-1486, FF l.1421-1428 | medium, uncertain. Our slices hold different cells than Vivado's and we pack tighter (rv_soc s1 433 slices vs 456 for Vivado's contents, bram 290 vs 295, packing-decomposition table.py). First hybrids (s1 only, Vivado timer): Vivado's slice contents at our positions 123.3 vs our contents with free pins 133.3 MHz (rv_soc), 144.3 vs 149.1 (bram): Vivado's packing alone is NOT better at our positions, so "less merging" has no direct support yet. Control-set-aware FF area would change where FFs can legalise (the legaliser moves cells 9-27 % HPWL, nextpnr-legal-ring.md) |
| 11 | DSP / RAM legalised by min-cost flow once their overflow < 20 %, then LUT/FF placement continues (Sec. III) | partly: same order (ip-wait), random-search legaliser for IP; optional cost-based greedy RAM assignment (`-o static-ram-assign`, off in cb_all2) | legalise_step l.1527, assign_legalise l.1426 | RAM-fed paths are one of the two critical classes (gap-analysis "Which paths"); ra variants measured only nextpnr-side (bram -6 %). Legalisation: packing agent's area |
| 12 | LUT/FF direct legalisation: cost-based, into slices, with packing decided there (ref. [16] of the paper) | no: largest-first random tile search in a growing radius, first legal bel, input-wirelength tie-break | legalise_placement_strict l.1594 | high by earlier evidence (legalisation costs 9-27 % HPWL; DREAMPlaceFPGA's better GP was lost in it) but the ring legaliser (displacement + neighbour cost) was neutral under Vivado's timer (+0.7 / -0.4 %). OWNED BY THE PACKING AGENT now; not prototyped here |
| 13 | Clock-region / half-column legality (TCAD line of work; Mai et al.: region assignment + quadratic penalty) | no | - | none for these benchmarks: one clock, far below 12 clocks per region. A correctness item for many-clock designs, not a QoR lever |
| 14 | Timing: net / arc weighting during GP (Mai et al.: w_e x exp(crit) accumulated per timing iteration; DREAMPlaceFPGA: arcs crit^9, start at overflow 0.15, every 5 iterations, at most 20, beta_ratio 1.1) | yes: weight 1 + 5 x crit^2 per pin recomputed from scratch every 10 iterations (no memory), criticality relative to the worst slack; DREAMPlace-style arc term exists (`--placer-static-arc-ratio`, off in cb_all2) | wirelen_grad l.960-973, update_timing l.1380, step l.1366; timing.cc compute_criticality l.995 | already swept: W 10 / 20, E 1 / 4 -> -2.2..+0.3 % mean, rv_soc up, rv_mul down (gap-analysis). A stronger pull is not the lever. A bounded, accumulated weight has not been tried (candidate row C3) |
| 15 | Carry-chain column alignment each iteration (Mai et al.) | yes: update_chains pulls chunks to the rigid fit | l.1296 | measured: chains already near-rigid; chain variants neutral |

## Candidate mechanisms and settings to screen (untested assumptions, not facts about any tool)

| # | candidate | ours today | cheap opt-in? |
|---|---|---|---|
| C0 | electrostatic analytical GP, smoothed HPWL + one density term per resource type | yes (rows 1, 2): weighted-average wirelength, 4 fields | - |
| C1 | per-type target utilisation: LUT / FF 0.75, BRAM / DSP 0.8, CARRY / LUTRAM 1.0 | one global target (1.0 in cb_all2); `-o static-group-util=C,F,R,D` exists; carries and LUTRAM share the COMB group | yes: existing option + a scale on macro-LUT areas so they stay at 1.0 |
| C2 | area bloat budget 0.2 in GP (0.1 in detailed placement) | no area adjustment at all (row 10) | yes with row 10: cap the summed area increase at 0.2 x the group's cell area |
| C3 | timing weights refreshed periodically with slack rebudgeting; bounded scheme: absolute slack window 2 ns (0.5 ns in detailed placement), weight step capped at 0.05, x0.8 per update, first update at iteration 10 | refresh every 10 iterations from iteration 0, relative criticality, weight up to 1 + 5 = 6x, no memory between updates, no per-arc budget | yes: per-pin accumulated weight w <- 0.8 w + min(0.05, 0.05 x (1 - (slack - worst) / window)) (max 1.25x) |
| C4 | solver: preconditioned CG, 50 inner iterations, tolerance 5e-4, diagonal preconditioner | Nesterov with Barzilai-Borwein step (get_steplen l.1118), diagonal preconditioner (row 6), one gradient step per outer iteration; stop when logic overlap < 0.1 (or < 0.2 and no improvement for 50 iterations) | no: a CG inner loop is a solver-family change (line search on a non-convex density term); not a cheap variant. Not prototyped |
| C5 | augmented-Lagrangian multipliers with a theta ramp starting at 0.3 | no AL term (rows 3, 4); the only ramp is lambda x1.025 | yes under two readings: (a) weight theta on the quadratic AL term; (b) wirelength smoothing coefficient 0.3 instead of 0.5 |
| C6 | quadratic placement + iterative local refinement (FastPlace family) instead of electrostatics | nextpnr's HeAP is the quadratic option (solve + cut spreading + legalise each iteration). Measured earlier (placement-global.md "Heap vs static", Vivado timer, older import): DDR 84.46 (HeAP) vs 83.92 (static), eth 67.39 vs 68.64 MHz: equal within seed noise; static has 15-28 % less wirelength, fewer router iterations, and HeAP does not route mc12_a100. A greedy bin-based refinement on the pre-legalisation result is ~150 lines in placer_static.cc (move a cell to the neighbouring bin with the best wirelength gain if density allows), but placer1_refine and sa-refine already do a cost-driven local search after legalisation with real legality, and the pre-legalisation HPWL is not what limits us (row 3). Ranked below C1 / C3; not screened |
| C7 | architecture groups formed before GP: LUT+FF pairs as rigid shapes, carry chains, RAM / DSP macros | partly. The packer (pack.cc pack_lutffs l.575, pack_carries, pack_muxfs, pack_dram) hands the placer clusters: a LUT with the flipflops it drives, carry chains with their LUTs and flipflops, MUXF trees, LUTRAM groups. In GP each cluster is split into chunks per (dx, dy, group), so a LUT and its FF are two movable cells in two fields, pulled toward the rigid fit by update_chains (alpha = 1.0005^iter - 1, about 0.27 at the end); the legaliser then places the cluster rigidly (getClusterPlacement). Measured: chunks stay within 0.6-1.1 tiles of the rigid fit (gap-analysis) | already tried as `chain-rigid=0.5` / `chain-snap` (-0.7 / -0.6 %, not adopted); nothing new to screen |
| C8 | interleaved loop: timing-weighted solve -> shape enforcement -> local refinement in a window -> timing sync, refined positions kept only if worst slack improved, best iteration kept at the end | no. One Nesterov step per iteration, shapes by update_chains, timing every 10 iterations, no refinement before legalisation, no snapshot; the final placement is the last iteration. A keep-best snapshot would have to rank by the placer's own pre-route estimate, whose rank correlation with Vivado's Fmax is -0.33..+0.31 (gap-analysis "Which of our own numbers predict Vivado's"): it would select on noise. Pre-legalisation snapshots also differ in overlap, so the estimate is not comparable across iterations | not cheap to do meaningfully; not screened |
| C9 | super-long nets treated separately (legalised first / left out of the pull) | no: only nets driven by global buffers and constants are skipped (init_nets l.438) | yes: `-o static-long-net=SPAN` drops nets whose bounding-box half perimeter exceeds SPAN tiles from the wirelength gradient |
| C10 | pin weights by cell type in the pin-density / preconditioner term: LUT 1, FF 2, LUTRAM 2, carry 0 | no: every port counts 1 (init_cells pin_count) | yes: `-o static-pin-w=1,2,2,0` |
| C11 | congestion bloat starting at iteration 5 | no congestion term (row 8) | no (needs a routing-demand map); low relevance here |
| C12 | smoothed bounding-box wirelength: log-sum-exp / weighted average / power mean | weighted average (update_nets l.881, RePlAce derivatives in wirelen_grad) | LSE / power mean would be a ~40-line variant; elfPlace and DREAMPlaceFPGA use WA as well; not screened |

## Ranking (GP-side, by expected Fmax gain per effort given our measurements)
1. Row 10 + C2: clustering-compatibility area adjustment with a bloat budget (the only elfPlace GP mechanism wholly
   missing that changes WHERE cells can legalise; evidence mixed, see the row).
2. C3: bounded accumulated timing weights (every stronger pull so far split rv_soc up / rv_mul down; this one is gentler).
3. Rows 3-4 + C5a: ALM with per-type normalised sub-gradient multipliers.
4. C1: per-type target utilisation.
5. Row 7 / C5b: smoothing coefficient.
6. Row 6 / C10: elfPlace preconditioner, per-type pin weights.  7. C9 long-net exclusion.  8. C6 ILR, C8 keep-best,
   C12 (not screened).  9. Rows 8, 9, 13, C11 (not relevant to these designs).  C4 not cheap.
Rows 11, 12: packing agent.

## Prototype (Phase 2)
Worktree build/src/nextpnr-elf (branch `elf` from 51875c16, the `combo` tree), binary build/nextpnr-build/elf
(build/nextpnr-build/elf_build.sh). Files touched: common/place/placer_static.{cc,h}, himbaechel/uarch/xilinx/xilinx.cc.
All opt-in through `-o`; nothing in the legaliser or sa-refine changes.

| option | what it does | audit row |
|---|---|---|
| `-o static-area-adj=BUDGET[,ROUNDS[,RESET[,SIGMA[,KINDS]]]]` (default rounds 3, reset 0.1, sigma 1 tile, kinds 3 = LUT + FF) | each time the logic overlap falls below 0.15: for every non-carry, non-LUTRAM LUT the Gaussian-weighted share of LUTs in the 5 x 5 tile window it can share a LUT6 with (both <= 5 inputs, <= 5 distinct nets) gives a target area between 1/16 and 1/8 tile (Eq. 32); for every FF the expected number n of FFs with its control set in the window gives 0.5 tile x sdc(n, 8) / n (7-series: one control set per slice of 8 FFs; Eq. 34-35 reduced to one level). Areas only grow, scaled so the summed growth per group stays within BUDGET x the group's cell area and 0.9 x its spacer area (Eq. 23-26); spacers shrink by the same area; multipliers reset to RESET x abs(grad W) / abs(grad D) if lower (Eq. 27) | 10, C2 |
| `-o static-alm=BETA[,AL,AH[,THETA[,ETA]]]` | density gradient lambda_s (1 + THETA x BETA x Phi_s / Phi_s(0)), initial eta 1e-4, multipliers by the normalised sub-gradient with step growth AL..AH (Eq. 13, 18, 20-22) | 3, 4, C5a |
| `-o static-precond-elf` | preconditioner sum 1/(deg-1) + lambda q | 6 |
| `-o static-wl-coeff=X` | wirelength smoothing coefficient (built-in 0.5) | 7, C5b |
| `-o static-tw-bounded=WINDOW_PS[,CAP,DECAY,START]` | pin weight 1 + w, w <- DECAY w + CAP x clamp(1 - (slack - worst) / WINDOW, 0, 1) at every timing update from iteration START | C3 |
| `-o static-macro-lut-scale=F` (with the existing `-o static-group-util`) | area factor for carry / LUTRAM LUTs, so they stay at density 1.0 under a 0.75 COMB target | C1 |
| `-o static-pin-w=LUT,FF,LUTRAM,CARRY` | pin-count weights in the preconditioner | C10 |
| `-o static-long-net=SPAN` | nets with a bounding box over SPAN tiles (half perimeter) leave the wirelength pull | C9 |

Not implemented: the sa-refine half of C3 (0.5 ns window in detailed placement: packing agent's area), C4, C6, C8, C11, C12.

No-op (binary `elf` without any new option = variant el_off, against cb_all2 = ua_dxy on the `combo` binary):
FASM identical on rv_soc, bram, rv_big, rv_mul seed 1 (build/elf/noop.sh; 38276 / 43904 / 64074 / 53079 lines).

Bench: flow/elf_bench.py (wrapper around place_bench.py / exact_src.py, variants el_*; place_bench.py untouched).

## Screen 1: nextpnr side, seed 1 (NOT a QoR result; nextpnr's routed Fmax has rank correlation 0.2-0.5 with Vivado's)
`python3 build/elf/screen_table.py "1" <variants>`: % vs cb_all2 same seed: nextpnr routed Fmax / HPWL after logic
legalisation / GP iterations. For scale: cb_all2's HPWL differs by up to 21 % between seeds on one design (rv_mul).

| variant | rv_soc | bram | rv_big | rv_mul | mean Fmax % | mean HPWL % |
|---|---|---|---|---|---|---|
| el_aa (area-adj 0.2) | +3.4 / -4.7 / 604 | +2.2 / -3.3 / 793 | -4.2 / -17.3 / 640 | -7.1 / +1.1 / 587 | -1.4 | -6.0 |
| el_aaf (FF only) | +1.2 / +1.2 / 513 | +2.9 / -2.5 / 769 | -1.6 / -15.0 / 646 | +0.5 / -0.2 / 525 | +0.7 | -4.1 |
| el_alm (2000, 1.05-1.06) | +1.2 / +94.7 / 317 | -5.2 / +8.8 / 225 | +3.4 / +66.5 / 266 | -3.8 / +64.7 / 326 | -1.1 | +58.7 |
| el_alms (2000, 1.02-1.03) | +3.1 / +87.1 / 570 | +2.8 / +8.8 / 461 | +6.4 / +24.2 / 456 | -2.7 / +54.8 / 546 | +2.4 | +43.7 |
| el_almt3 (theta 0.3) | -3.2 / +78.9 / 319 | +2.0 / +10.0 / 245 | +0.4 / +65.4 / 275 | -3.9 / +58.3 / 288 | -1.2 | +53.1 |
| el_gu (0.75,0.75,0.8,0.8 + macro LUT 0.75) | +2.8 / +16.3 / 451 | +5.8 / +11.5 / 499 | -0.2 / -1.3 / 498 | -6.7 / +1.1 / 467 | +0.4 | +6.9 |
| el_wl3 (smoothing 0.3) | +1.2 / +29.0 / 478 | +3.4 / -4.6 / 510 | +1.4 / -7.6 / 508 | -8.9 / +1.5 / 492 | -0.7 | +4.6 |
| el_pre | +6.4 / +14.8 / 470 | +1.4 / +6.4 / 507 | +4.0 / +17.0 / 519 | -8.7 / +9.6 / 493 | +0.8 | +12.0 |
| el_twb (2000,0.05,0.8,10) | -1.9 / +4.7 / 462 | +6.8 / -0.6 / 501 | +2.8 / +5.7 / 492 | -14.3 / +33.6 / 474 | -1.7 | +10.9 |
| el_pinw (1,2,2,0) | -1.6 / +69.9 / 478 | +6.3 / +13.2 / 513 | +4.3 / -3.0 / 512 | -8.3 / +5.9 / 479 | +0.2 | +21.5 |
| el_ln40 | -3.2 / +13.0 / 468 | +4.5 / +0.4 / 494 | +2.3 / -1.9 / 501 | -10.8 / +5.4 / 482 | -1.8 | +4.2 |

Reading:
- ALM as implemented (paper constants) is clearly worse in wirelength (+44..+59 %): the multipliers ramp 2-4x faster
  than our x1.025 and the (1 + beta Phi) factor makes the initial density force 0.2 of the wirelength force, so cells
  spread before the wirelength has formed. Dropped from the Vivado queue; a retuned beta / eta was not tried.
- Pin weights (FF 2, carry 0) raise the legalisation cost on rv_soc (+12.9 k vs +2.9 k HPWL) and rv_mul: dropped.
- Area adjustment is the only variant with lower legalised HPWL on 3 of 4 designs, and the legalisation delta falls
  (rv_big +2.5 k vs +5.1 k, bram +1.1 k vs +2.0 k): the control-set-aware FF area is most of it (el_aaf).
  rv_soc s1 round 1: COMB wants +5.8 % area (granted), FF wants +24 % (capped at +20 %).
- Vivado queue (one slot): el_aa, then el_twb, then el_gu.

## Screen 2: nextpnr side, seeds 1-3, with controls (same columns)
| variant | rv_soc | bram | rv_big | rv_mul | mean Fmax % | mean HPWL % |
|---|---|---|---|---|---|---|
| el_aa (LUT + FF, reset 0.1) | +2.6 / -6.1 / 589 | -0.5 / -1.4 / 706 | -1.4 / -7.2 / 602 | -2.9 / +2.4 / 559 | -0.6 | -3.1 |
| el_aaf (FF only) | +2.5 / -5.0 / 502 | -1.1 / -1.2 / 626 | -0.7 / -8.9 / 602 | +1.0 / +1.2 / 534 | +0.4 | -3.5 |
| el_aal (LUT only) | -1.5 / -6.2 / 559 | +0.3 / +0.8 / 621 | +5.2 / -12.5 / 633 (s1 only) | -2.4 / +2.7 / 586 (s1 only) | -0.1 | -3.2 |
| el_aanr (LUT + FF, NO multiplier reset) | +1.5 / +0.8 / 462 | -2.0 / -0.2 / 503 | -0.3 / -2.4 / 508 | +0.3 / +2.0 / 486 | -0.1 | +0.1 |
| el_rst (control: budget 0.0001 = reset only) | +1.0 / -4.3 / 499 | -1.5 / -0.8 / 561 | -1.2 / -5.5 / 554 | -3.8 / -0.5 / 532 | -1.4 | -2.8 |
| el_gu | +1.4 / +7.7 / 445 | +0.4 / +3.1 / 486 | -1.8 / +1.3 / 497 | -6.8 / +18.2 / 473 | -1.7 | +7.6 |
| el_twb | -1.3 / -4.9 / 451 | -3.2 / -3.3 / 491 | -2.6 / +1.3 / 492 | -7.2 / +52.3 / 472 | -3.6 | +11.3 |

- **The HPWL gain of the area adjustment is the multiplier reset, not the area model**: reset alone (el_rst) -2.8 %,
  area change without reset (el_aanr) +0.1 %, both (el_aa) -3.1 %. What the option really adds is a second
  convergence phase: once overlap < 0.15 the density multipliers drop to 0.1 x abs(grad W) / abs(grad D) and ramp up
  again (+50..+200 iterations), which lets the wirelength re-contract before legalisation.
- Footprint (flow/place_shape.py, 3 seeds, slices ua_dxy -> el_aa / el_aaf / el_gu): rv_soc 435 -> 420 / 408 / 430;
  bram 287 -> 292 / 280 / 314; rv_big 641 -> 635 / 610 / 687; rv_mul 594 -> 610 / 582 / 634. So el_aa / el_aaf pack
  slightly TIGHTER, not looser; the variant that spreads (the "less merging" test) is el_gu (+0..+9 % slices).
- el_twb and el_gu are both worse on rv_mul on this side (HPWL +52 % / +18 %, routed Fmax -7 %).

## Vivado timer, exact import (the yardstick)
Runner: `bash build/elf/viv.sh "<seeds>" <variant>...` (one slot at a time, watchdog build/elf/watchdog.sh for hung
interop stubs); table `python3 build/elf/table.py <variant>...` (% vs cb_all2 = ua_dxy, same seed; share of Vivado
WITH our LUT pin locks, see the note below).

| variant | rv_soc | bram | rv_big | rv_mul | mean (t) | runs | share of Vivado (locked form) |
|---|---|---|---|---|---|---|---|
| el_aa (`-o static-area-adj=0.2`), seeds 1-3 | +0.9 (+3.4 / +5.3 / -6.1) | +0.5 (+0.9 / -3.8 / +4.3) | +3.4 (+8.6 / +6.2 / -4.6) | +0.9 (-0.6 / +2.8 / +0.5) | +1.4 (1.1) | 12 | 76 / 90 / 91 / 75 % |

| el_aa, seeds 1-6 (`SEEDS="1 2 3 4 5 6" python3 build/elf/table.py el_aa`) | -0.1 (+3.4 / +5.3 / -6.1 / -5.5 / +2.5 / -0.5) | +0.8 (+0.9 / -3.8 / +4.3 / +0.1 / +2.2 / +1.4) | +1.8 (+8.6 / +6.2 / -4.6 / +4.4 / +7.5 / -11.0) | +0.0 (-0.6 / +2.8 / +0.5 / +7.9 / -1.6 / -8.7) | +0.6 (0.6) | 24 | 78 / 91 / 89 / 74 % |
| el_rst (reset-only control), seed 1 | +2.6 | -3.4 | +12.8 | -5.4 | +1.6 (0.4) | 4 | - |

**Verdict el_aa (clustering-compatibility area adjustment, budget 0.2): NOT adopted.** After 3 seeds it looked like
+1.4 % with every design positive; seeds 4-6 brought it to +0.6 % (t 0.6, 24 runs), rv_soc -0.1, rv_mul 0.0. It is
neutral under Vivado's timer, like the HPWL-only gains before it (legalised HPWL -3 %, slices -1..-6 %). The single-run
spread on one design and seed is about +-6 % (sd of the 24 paired differences 5.2 %), so 3 seeds x 4 designs resolve
only effects of about 3 % and more; a "+1.4 %, no design losing" on 12 runs is not evidence.

## Later prototypes (same worktree, commit 87758d59 on branch `elf`; draft docs/drafts/nextpnr-elf-gp.patch)
| option | what it does | row | build |
|---|---|---|---|
| `-o static-ilr=EVERY[,WINDOW[,FRAC[,OVERLAP]]]` (10, 4 tiles, 0.05, 0.3) | every EVERY iterations once logic overlap < OVERLAP: the FRAC of the movable single cells (not cluster chunks) with the worst pin slack each try a move of <= WINDOW tiles toward the timing-weighted centroid of their connections (taken if their own weighted arc delay falls and the target tile has room); the pass is kept only if the slack metric improved, else reverted | C8 | elf2 |
| `-o static-keep-best` | among the iterations with logic overlap < 2 x the stop threshold, legalise the one with the best slack metric instead of the last | C8 | elf2 |
| `-o static-tw-quad=WINDOW_PS,CAP,DECAY,MAXFRAC[,START]` | fresh at every timing update from iteration START: critical pins = setup slack < WINDOW (absolute), at most the MAXFRAC most critical; extra weight CAP x c^2, c = position in the window (worst pin = 1); a pin no longer critical keeps DECAY x its old extra weight (the reading "max(fresh, DECAY x old)" is not implemented) | C3 second form | elf3 |

Slack metric of both C8 gates: setup slack at the 0.2 % quantile of all sink pins under the placer's own distance
delay estimate. That estimate ranks placements poorly against Vivado (rank correlation -0.33..+0.31,
gap-analysis.md), so both gates may select on noise; rv_soc s1: 7 refinement passes (30 candidate cells each, most
cells are cluster chunks), 1 kept, metric moves by 20-50 ps per pass; keep-best took iteration 460 of 475.
No-op: el2_off / el3_off (builds elf2 / elf3 without options) FASM identical to cb_all2 on all four designs, seed 1
(build/elf/noop2.sh, noop3.sh).
nextpnr side, seed 1 (routed Fmax % / HPWL % / iterations; mean Fmax, mean HPWL):
el_twq005 +2.7/-1.4, -5.0/+1.0, +4.7/+13.6, -8.8/+26.4 (-1.6, +9.9); el_twq05 +2.4/-4.3, -0.1/+0.3, +0.3/+5.0,
-12.1/+11.4 (-2.4, +3.1); el_twq5 -4.8/+17.2, -0.1/-9.9, +1.6/-12.6, -6.7/+2.7 (-2.5, -0.6); el_ilr +8.7/-0.4,
0.0/0.0, -3.3/+1.4, -2.8/+1.2 (+0.6, +0.5); el_kb +2.9/+1.1, +1.1/-1.8, +4.5/-3.3, -8.8/-0.9 (-0.1, -1.2);
el_ilrkb +2.5/+1.8, +1.1/-1.8, +0.2/-4.0, -2.5/+4.6 (+0.3, +0.1). HeAP (el_heap, C6): routed Fmax -0.6, +4.6,
-5.7, -0.7 %.

Why every timing-weight variant loses rv_mul (another agent's finding, docs/wip/carry-macro.md part 2): in cb_all2 a
wide net's driver gets no timing pull from its critical sinks, because `driver_crit_fanout` = 5 cuts the driver's
weight off above fanout 4 and the 2-pin arc term is off; rv_mul's worst paths start at the fanout-28 operand
registers. That agent is building `-o hifo-pull`; not duplicated here. The bounded / quadratic schemes above keep the
same driver cut-off (they only change the sink-pin weights), so they inherit the problem.

## Screen protocol from 22:00 (coordinator)
- Every built candidate goes through the exact import; none is dropped on the nextpnr-side screen.
- Screen points per variant: rv_soc s1, bram s1, rv_mul s1, rv_big s2. rv_big s1 is a low-baseline outlier
  (cb_all2 88.9 MHz against 98.4-105.6 on seeds 2-6: every variant shows +3..+14 % there) and is not counted.
- Early stop: a variant with two screen points below -2 % is recorded as failed and its remaining points are skipped.
- Variants with all four points >= -2 % get seeds 1-3 in full.
- Order: el_twq005 / 05 / 5, el_ilrkb, el_ilr, el_kb, el_heap, then el_gu, el_pre, el_pinw, el_ln40, el_wl3, el_alms,
  el_almt3, el_aaf.
- Queue: `build/elf/chain9.sh` (runner `build/elf/viv4.sh`, RTE_NET_DELAYS=0 so only slack.txt is produced; state `python3 build/elf/pct.py <variant>...`, one Vivado
  at a time; log build/elf/chain9.log, viv_20.log, viv_21.log). Restartable: `bash build/elf/swap2.sh chain9.sh`
  (or `setsid nohup bash build/elf/chain9.sh &` when nothing of this queue runs); finished runs are skipped.
  Stop: `touch build/elf/CHAIN9_STOP` (takes effect between stages) and `touch build/elf/WD_STOP` (watchdog).

Screen results (exact import, Vivado timer, % vs cb_all2 same seed):
| variant | rv_soc s1 | bram s1 | rv_mul s1 | rv_big s2 | state |
|---|---|---|---|---|---|
| el_twb (C3 additive bounded) | -7.6 | -0.3 | -8.4 | (rv_big s1 +14.0, not counted) | FAILED (two points below -2 %) |
| el_gu (C1 per-type density) | -10.7 | -0.5 [15/3] | -7.5 | - | FAILED (two points below -2 %) |
| el_aaf (FF-only area) | +0.0 | -1.0 | -5.0 | (rv_big s1 +3.1, not counted) | not qualified (rv_mul -5.0); rv_big s2 not run |
| el_rst (reset-only control) | +2.6 | -3.4 | -5.4 | (rv_big s1 +12.8, not counted) | control; two points below -2 % |
| el_twq005 (C3 quadratic) | -2.2 | +0.0 | -14.9 | - | FAILED (early stop) |
| el_twq05 | +2.7 | -3.9 | -12.9 | - | FAILED (early stop) |
| el_twq5 | -6.9 | -0.8 | -16.7 | - | FAILED (early stop) |
| el_ilrkb (C8 ILR + keep-best) | +5.0 | +1.3 | +0.9 | +3.4 [22/4] INVALID | the only variant with no point below -2 %; rv_big s2 import not exact (22 refused placements vs the control's 4) |
| el_ilr (C8 ILR) | -4.3 | +0.0 | -6.1 | - | FAILED (early stop) |
| el_kb (C8 keep-best) | +0.6 | +1.3 | -5.7 | -0.8 [18/4] INVALID | not qualified (rv_mul -5.7) |
| el_heap (C6 HeAP) | +1.1 | -2.5 | -4.5 | - | FAILED (early stop) |
| el_pre (elf preconditioner) | +1.9 | +1.7 | -8.5 | +4.3 | not qualified (rv_mul -8.5) |
| el_pinw (C10 pin weights) | +0.4 | +1.1 | -11.3 | -2.9 | FAILED (two points below -2 %) |
| el_ln40 (C9 long nets) | -4.8 | -3.1 | - | - | FAILED (early stop) |
| el_wl3 (C5b smoothing 0.3) | -2.0 (-1.999) [10/3] | -1.4 | -7.8 | not run | not qualified (rv_mul -7.8) |
| el_alms, el_almt3 (ALM retuned / theta) | - | - | - | - | NOT MEASURED (queue stopped at 08:17; already dropped on the nextpnr side, HPWL +44..+53 %) |
[a/b] = refused placements ("failed N" in place_log.txt) of the variant / of cb_all2, shown where they differ by
more than 10; every other point is within 0-10 on both sides.

## COLLECTED 2026-11-11 (bookkeeping after the 08:15 disk-full stop; no new runs)
- Queue state: `build/elf/chain9.sh` is not running (WSL restarted about 10:27, no CHAIN9_STOP). chain9.log ends
  at 06:15 STAGE_A_DONE; viv_21.log ends at 08:17 with rv_mul el_wl3 s1 started. That run completed on the Windows
  side (status rc 0, slack.txt, timing.rpt, place_log "failed 1", Vivado exit line, files 08:19) and is counted.
  Every screen point above was checked the same way (`status.txt`, `slack.txt`, `place_log.txt`, exit line): all
  complete. Runs written after 08:10: bram el_wl3 s1 (08:10) and rv_mul el_wl3 s1 (08:19), both complete.
- `python3 build/elf/qualify.py` logic (all four points >= -2 %): only el_ilrkb qualifies, and only on three
  valid points (rv_soc +5.0, bram +1.3, rv_mul +0.9 %); its rv_big s2 point is not an exact import (22 refused vs
  4). Its seeds 1-3 (nextpnr runs for seeds 2-3 + 12 exact imports) were NOT run; chain9's stage 22 never started.
- Verdicts: NOTHING ADOPTED. Failed the screen: el_twq005, el_twq05, el_twq5, el_ilr, el_heap, el_gu, el_pinw,
  el_ln40 (two points below -2 %). Not qualified (one point at -5..-9 %, always rv_mul): el_kb, el_pre, el_wl3,
  el_aaf. Not measured: el_alms, el_almt3. Open: el_ilrkb = the only candidate left (screen mean +2.4 % on 3
  valid single runs; single-run sd is about 5 %, so this is not evidence yet); next step is its 3-seed table and
  a re-import of rv_big s2.
- Pattern (measured): 12 of the 13 variants screened lose rv_mul s1 by 4.5-16.7 %, as every timing-pull and
  global-placement change before them (see "Why every timing-weight variant loses rv_mul").

## STATE AT HANDBACK (2026-11-10 ~23:35) and how to collect
- Vivado throughput collapsed in the evening: the queue's runner waited from 22:02 to the handback (90+ min) for
  rv_soc el_twq005 s1 without winning a slot. About 14 other `rte_dump_vivado.sh` runners wait on the same four
  slots, slots 2-4 are gated on free Windows memory, and each waiter gets a freed slot with probability ~1/15.
  Runners that poll faster than vivado_slot.sh's 10 s loop win more often; this queue uses the stock loop.
- Left RUNNING on purpose (coordinator's decision): `build/elf/chain9.sh` (-> `build/elf/viv4.sh`, one Vivado at a
  time, early stop, no net-delay dump) and `build/elf/watchdog.sh`. No nextpnr of this workstream is running.
  Stop them: `touch build/elf/CHAIN9_STOP build/elf/WD_STOP`, then, only while `pgrep -f 'cmd.exe /c .*vivado.bat.*_p5_el_'`
  prints nothing, `pkill -f 'bash build/elf/chain9.sh'; pkill -f 'bash build/elf/viv4.sh'` (a runner killed while
  waiting holds no slot; its `flow/rte_dump_vivado.sh --run <name>_p5_el_*` child must be killed too).
- Collect:
  - screen state of every variant: `python3 build/elf/pct.py el_twq005 el_twq05 el_twq5 el_ilrkb el_ilr el_kb el_heap el_gu el_pre el_pinw el_ln40 el_wl3 el_alms el_almt3 el_aaf`
    (prints "<points below -2 %> <points done> | variant design_seed:pct ...");
  - progress: `tail build/elf/chain9.log; grep -h "SCREENED\|EARLY_STOP" build/elf/viv_20.log build/elf/viv_21.log`;
  - who qualifies for full seeds 1-3: `python3 build/elf/qualify.py <variants>` (chain9 does this itself after the
    screen and runs them: build/elf/viv_22.log); table of a fully run variant: `python3 build/elf/table.py <variant>`
    (`SEEDS="1 2 3 4 5 6"` for more seeds);
  - result sanity: `bash build/elf/verify.sh [name-part]` (status.txt, slack, Vivado exit line per run).
- Restart after a reboot / sleep: `cd ~/open-dfx-xc7 && rm -f build/elf/WD_STOP build/elf/CHAIN9_STOP &&
  (setsid nohup bash build/elf/watchdog.sh > build/elf/watchdog.log 2>&1 &) && bash build/elf/swap2.sh chain9.sh`.
- Verdicts so far: el_aa not adopted (+0.6 %, t 0.6, 24 runs); el_twb failed the screen; el_rst (control) two points
  below -2 %; el_gu one point at -10.7 % (second pending); el_aaf one point at -5.0 % (rv_big s2 pending). Nothing
  adopted, nothing added to install/patches.
- Not built: C4 (CG inner solver; not cheap), C11 (congestion bloat; not needed), C12 (LSE / power-mean wirelength),
  the star net model for HeAP (step 3 of C6; only if el_heap comes within ~3 % of cb_all2 on every screen point),
  the "max(fresh, decay x old)" reading of the quadratic timing weights, the 0.5 ns detailed-placement window of C3.

Yardstick note (packing agent, packing-decomposition.md): about half of the cb_all2-vs-Vivado gap in the exact import
is the LUT pin locks, not placement (locks removed, seed 1: placement alone = 90 / 96 / 91 / 82 % of Vivado). The
"share of Vivado" column here is the locked form; relative % vs cb_all2 is unaffected. A lock-free share for a
variant: `python3 flow/pk_mix.py DESIGN SEED --variant <variant> --tags nfree --prefix <p>`.

## el_ilrkb on the release base (0045 = cal2 + crp=8), 3 seeds x 5 designs (ilrkb agent, 2026-11-11 afternoon)

**VERDICT: NOT adopted. The gain is not real.** On the current release base el_ilrkb is +0.1 % (sd 4.3, t 0.05,
n 15) against the release default on the same seed. rv_mul is below baseline on all three seeds (seed mean -4.8 %)
and rv_big is below too (-3.0 %; -3.2 % on the only valid pair). The acceptance rule fails on two designs. The screen's
+5.0 / +1.3 / +0.9 % were single runs, mostly the control's low rv_soc s1 point (see below). Nothing in
install/patches, defaults or the regression was touched. Step 4 (stack with crit-bel-repair, firmware bench, DFX
anchor) was not run because the rule failed.

### What the variant is
- Options `-o static-ilr=10 -o static-keep-best` (audit row C8, "Later prototypes" table above), binary `elf2` =
  build/src/nextpnr-elf commit 87758d59. That commit is a draft on the `combo` tree 51875c16 (cb_all2's tree,
  before 0040-0045). Code: common/place/placer_static.cc only, plus option parsing in xilinx.cc.
  - ILR: every 10 GP iterations once the logic overlap is < 0.3, the 5 % of movable single cells (no cluster chunks)
    with the worst estimated pin slack each try one move of at most 4 tiles toward the timing-weighted centroid of
    their connections. The cell takes the full or half step if its weighted predicted arc delay falls and the target
    tile has room. The whole pass is kept only if the slack metric improved, otherwise it is reverted. The slack
    metric is the setup slack at the 0.2 % quantile of all sink pins, from the placer's distance estimate.
  - keep-best: among the iterations with logic overlap < 2 x the stop threshold, at each timing update, it snapshots
    the one with the best slack metric. That snapshot is legalised instead of the last iteration.
- Measured behaviour on the release base: keep-best always legalises an iteration 6-39 iterations before the last
  (e.g. rv_soc 430/461, rv_mul 450/489, hft_tick 550/556), i.e. a slightly less spread placement. ILR keeps 0-6 of 6-10
  passes (bram: 0 kept on all three seeds, so there ek_ilrkb is keep-best alone).
- Port: worktree build/src/nextpnr-ilr (branch `ilr` from d3353876 = patches 0001-0045, TREE fc8d270e; c2rel left
  as it was), commit 3d921066, only the ILR + keep-best hunks of 87758d59 (the tw-quad hunks were left out). About 200
  lines, no conflicts. Both options default off. Binary build/ek/bin/nextpnr-ilr (sha d4e2a686). Draft
  docs/drafts/nextpnr-static-ilr-keep-best.patch.
- No-op proof (build/ek/proofs.sh, FASM without comment lines): ek_off (ilr binary, release arguments, no new
  option) = ek_rel (installed 0001-0045 binary, build/stk/rel45) on rv_soc, bram, rv_big, rv_mul, hft_tick s1:
  IDENTICAL 5 / 5. It also equals sk_crp on the same 5 points, so sk_crp is the release default and is the control.
  Determinism: ek_ilrkb = a second identical run (ek_ilrkbb) on rv_soc s1 and rv_mul s1: IDENTICAL 2 / 2.

### Table: Vivado timer, exact import, % Fmax vs sk_crp (release default, cal2 + crp=8) on the same seed
`python3 build/ek/table.py ek_ilrkb` (bench build/ek/ek_bench.py, chain build/ek/chain.sh, queue build/ek/vq.sh;
[a/b] = refused placements of variant / control)
| design | s1 | s2 | s3 | seed mean |
|---|---|---|---|---|
| rv_soc | +8.4 (121.1 -> 131.3) [1/2] | +2.1 [2/2] | +2.1 [3/2] | +4.2 |
| bram | +0.3 [2/0] | -1.7 [2/2] | +0.2 [2/2] | -0.4 |
| rv_big | -5.4 [6/20] doubtful | -3.2 [4/1] | -0.5 [23/17] doubtful | -3.0 (valid s2 only: -3.2) |
| rv_mul (_dq) | -3.4 [6/2] | -6.0 [4/2] | -4.8 [3/1] | **-4.8** |
| hft_tick (4 ns) | +1.7 [11/10] | +6.4 [11/9] | +4.6 [10/9] | +4.2 |
All 15: mean +0.06 % (sd 4.30, t 0.05, n 15). Without the two doubtful rv_big pairs: +0.52 % (sd 4.34, t 0.43,
n 13). Without rv_big s1 only: +0.45 % (t 0.40, n 14). Every reading has rv_mul (and rv_big) below baseline.
- rv_soc s1's +8.4 % comes mostly from the control: sk_crp rv_soc s1 = 121.1 MHz, the low outlier of its seeds
  (126.6 / 129.1; c2_all2 s1 131.8). The other two rv_soc seeds give +2.1 % each.
- Old base vs new base on the same seed-1 points: rv_soc +5.0 -> +8.4, bram +1.3 -> +0.3, rv_mul +0.9 -> -3.4.
  The screen's single rv_mul point was within the single-run spread of about +-5 %, and three seeds put it at -4.8 %.

### Ablation (seed 1, same control)
| variant | rv_soc | rv_mul | hft_tick | mean |
|---|---|---|---|---|
| ek_ilr (refinement only) | -2.9 [0/2] | -0.5 [3/2] | -1.2 [12/10] | -1.5 |
| ek_kb (keep-best only) | -2.6 [4/2] | -4.6 [0/2] | +0.2 [9/10] | -2.3 |
| ek_ilrkb (both) | +8.4 | -3.4 | +1.7 | +2.2 |
Neither sub-feature alone gains: each is below the control on rv_soc s1, where the combination's best point is. A
real effect would need a strong interaction between the two, and the 3-seed table does not show one, so the
combination's rv_soc s1 point is read as noise (inferred). The rv_mul loss goes with keep-best (kb -4.6, both -3.4,
ilr alone -0.5; inferred from n 1 per cell). That fits keep-best ranking snapshots by the placer's own estimate:
even after cal2 corrected the routed timer, the GP-stage distance estimate is what ranks the snapshots.

### Validity: rv_big's refused placements (task 3)
- The re-import does not fix it. The screen's rv_big el_ilrkb s2 run was exported again under a new name
  (rv_big_p5_ek_elre_s2_exact): the export is byte-identical (netlist.edf, constraints.xdc, lockpins, macros,
  const_routes) and Vivado's result is identical (22 refused, the same cells, WNS -4.827 ns both times). The import
  is deterministic, so a re-import cannot change the count.
- The variant is not what causes it. 53 of 268 rv_big exact imports in build/exact have >= 15 refused placements,
  and every one of the 53 is a CARRY4 cascade. 45 of them start at the same chain (xr_821, the chain in SLICE_X52
  around Y76-Y91). The release default itself has 20 / 1 / 17 on seeds 1-3 (sk_crp; c2_all2 has the same counts),
  and ua_dxy s4 has 24. The screen's control ua_dxy s2 happened to be a low (4) point.
- Mechanism (measured on el_ilrkb rv_big s2): the refused slices (SLICE_X52Y81-Y84 = CLBLM_R_X33Y81-84) are fully
  packed carry slices. Each letter has its 5LUT on the carry DI (CARRY4.xCY0 = O5), the sum in xFF (xFFMUX.XOR),
  and an x5FF fed from xX (x5FFMUX.IN_B) leaving through xOUTMUX.x5Q. That is legal hardware, but Vivado's
  place_cell refuses the x5FF ("Routing contention at pips element DOUTMUX") and then the whole CARRY4 macro and
  its 5LUTs ("contention at COUTMUX/AOUTMUX"). This fits the "CARRY4/O5 export gap": the 5LUT -> DI route through
  xCY0 is not imposed, so Vivado's site router claims the xOUTMUX for the O5 net (inferred from the error text;
  the Tcl was not traced).
- Rate per placement (build/ek/c5ff.py, letters with xCY0 = O5 and xOUTMUX = x5Q in the same letter, vs refused
  count): ua_dxy s1-s6 3/3, 9/4, 3/5, 13/24, 2/0, 3/1; sk_crp s1-s3 11/20, 5/1, 13/17; el_ilrkb s2 15/22, el_kb s2
  8/18; el_pre s2 5/2; el_pinw s2 7/5. Roughly 8 or more such letters gives a cascade (one exception: ua_dxy s2,
  9 letters, 4 refused). On s2 el_ilrkb does pack more of them than ua_dxy (15 vs 9), but the release default is
  just as prone on s1 / s3. So 22 vs 4 was placement luck in that one chain, not a property of the variant.
- Rule used above: a pair is valid when both sides are < 10 refused (rv_big s2 [4/1]). s1 [6/20] has an invalid
  control. s3 [23/17] has both sides cascaded; their counts match, but the import is not exact on either side, so it
  is shown and left out of the "valid" reading. All other designs are within 0-6 of the control (hft_tick's normal
  is 8-12).

### Cost (not cleanly measured)
nextpnr wall times on the loaded machine (16 cores saturated by other agents) varied 2-10x between runs of the
same arguments, so they are not quoted. By construction the extra work is 6-10 refinement passes, each 2-3 timing
updates plus a scan of 5 % of the cells, and a snapshot every 10 late iterations: small next to about 500 GP
iterations (inferred, not timed).

### Files
build/ek/ (ek_bench.py, chain.sh, vq.sh, names.txt, proofs.sh, table.py, c5ff.py, port.py, logs/); binaries
build/ek/bin/nextpnr-ilr and nextpnr-ikr (ilr + crit-bel-repair: worktree build/src/nextpnr-ikr, branch `ikr` =
1f359a7f + the port, cd6fb751; built for step 4 but not used). Runs build/qor/oxc7/ek_*; imports
.../build/exact/*_ek_*_exact. Routed JSONs, frames and the export intermediates are deleted.
