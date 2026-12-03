# nextpnr-timer-cal2 (released as nextpnr patch 0045, docs/wip/cal2-release.md; not posted upstream)

Base: release tree e5304312 (patches 0001-0041; worktree build/src/nextpnr-tmr, binary build/nextpnr-build/tmr).
+126/-4 in himbaechel/uarch/xilinx/{clock_tree.cc, xilinx.cc, xilinx.h, gen/xilinx_gen.py}, plus new generator
inputs for xc7a35t / xc7a50t in docs/drafts/timer-cal2/ (they would replace install/patches/chipdb/*-xc7a50t.*).
Measurements, method and resume commands: docs/wip/timer-accuracy.md.

## Problem
On the same placed and routed design nextpnr's post-route timer reads 10-17 % below Vivado's (ours / Vivado Fmax
0.83-0.91 on 8 runs, never above), and nextpnr's Fmax ranks variants only moderately against Vivado's (Spearman 0.72 pooled
over 37 full imports with the release timing, 0.24 on rv_soc; 0.20 with the builds' own pre-0040 reports). Path by path on the identical routes (Vivado's worst paths whose
every net is verified to be on our pips): ours is 0.9-1.2 ns longer, 71 % of it in the routed net delays (a
constant of about +0.2 ns on every routed arc, whatever its length or fanout), 28 % in cell arcs (LUT 0.200 against
0.124 ns per level, 60 ps per carry-chain hop), and the endpoint / clock terms cancel.
Causes:
1. The LUT pin table of 0038 (350, 330, 190, 160, 0, 0 ps on the permutation pips) was put on top of the imux add of
   0037 (+413 ps), which had been fitted without a pin term and so already held the mean pin delay: every LUT
   input arc got the pin spread twice. Measured now, per physical pin: A1 +181, A2 +176, A3 +192, A4 +216, A5 +237,
   A6 +358 ps too slow (Vivado's A6 is 0.15 ns faster than A5, ours are equal).
2. The LUT cell value 0.200 ns (cell-timing JSON) is the mean of Vivado's two report values 0.124 and 0.30; the 0.30
   is bookkeeping (Vivado then reports the LUT's input net 0.175 ns shorter); the sum is 0.124 for every LUT.
3. Small terms: the carry hop COUT -> CIN is three stub site pips (60 ps, Vivado 0), the xMUX slice exit is not
   distinguished from the direct one (Vivado +0.15 ns), CE / S / R setup, no clock uncertainty.
Also still in the release: after fixup_routing a LUT input sits on its physical pin, whose site wire the route never
reached, so Context::getNetinfoRouteDelay returns the placement estimate and the SDF's INTERCONNECT to LUT inputs is
an estimate (rv_soc: 392 ps below the routed delay on average, 3770 of 5702 LUT inputs; hft_tick 18537 of 35497).
This is the defect of docs/drafts/nextpnr-lut-perm-timing.md (opt-in rebinding of the permutation pips, never
released); the timer's own Fmax is computed before fixup_routing and is not affected. Any calibration has to read
the routed delays, not the release SDF (`-o arc-dump` below).

## Change
nextpnr:
- `XilinxImpl::lut_input_route_delay` (through getArcDelayOverride, active once fixup_routing has run): the routed
  delay of a LUT input = route to the physical pin's tile wire + that pin's permutation pip. SDF and every report
  written after routing now carry the delay the timer used; no pip is rebound (the lut-perm-timing draft's way), so
  FASM and routing are untouched and it needs no option.
- `-o system-jitter=NS` (default 0.050 = Vivado's default system jitter; 0 = off; set_system_jitter in the XDC still
  overrides): 35 ps clock uncertainty on constrained clocks, with the formula the tree already has for XDC jitter.
- `-o arc-dump=FILE`: diagnostic, every routed arc with its pips, intrinsic and total delay (before fixup_routing);
  what the calibration reads instead of the SDF.
chipdb generator:
- site-pip class `SITE_CARRY` (taken when the cell-timing JSON has site_pips.SITE_CARRY) on the three stub pips of
  the COUT -> CIN hop (CARRY4 CO3 -> COUT -> CIN), which Vivado times at 0 and the stub class at 3 x 20 ps.
- `--lut-pin-delay` values may go down to -20 (the permutation pip then has 0 ps).
- with the release inputs the generated chipdb is byte-identical to the release-timing chipdb
  (build/tmr/chipdb-ref = build/chipdb-rcal-a6pd-cdi, sha256 b0e4dc65...).
generator inputs (docs/drafts/timer-cal2/, made by `flow/tmr_mkcal.py` from the fit `model.json`):
- route-timing: imux +413 -> +74, byp +98 -> -44, ctrl +280 -> +110, single / double / quad / hex / long
  +22 / +30 / +26 / +26 / +30 -> +15 / +25 / +43 / +40 / +47, bounce +5 -> 0, hard_out -10 -> +10, bram_in -44 -> -31;
  new classes out_q (LOGIC_OUTS0-7) +13, out_mux (LOGIC_OUTS16-23, the xMUX exit) +146, clb_ce +121; class
  clb_site_out (-56) dropped: its regex also matched every CLB input pin (delay 0, clamped) and the LUT
  route-through pips, which it made 68 instead of 124 ps. imux / byp / ctrl contain a guard of +15 ps (one per routed
  arc) that keeps the timer on the pessimistic side; without it the fit is centred (mean error +3 ps per arc).
- lut-pin-delay: 472, 452, 313, 232, 68, -20 (Vivado's A6 is 0.15 ns faster than A5, A1-A3 0.25-0.4 ns slower).
- cell-timing: LUT O6 124, O5 150, FF CE setup 16, S / R setup 335 (both in the convention "net = Vivado's per-sink
  net delay"; Vivado's report shows 205 and 429 with shorter nets), SITE_CARRY 0.
Each constant is a least-squares class constant (bounded: no pip below 0) on arcs that Vivado timed on our pips, fitted
on seed 1 of four designs and tested on seed 2; there is no global scale factor.

## Evidence
- Applies to e5304312 (`git apply --check`); no-op chipdb as above; a replay on the generated chipdb agrees with the
  offline model arc by arc (hft_tick s3: 54440 arcs, max 4 ps); SDF INTERCONNECT - routed delay on LUT inputs:
  release 18537 of 35497 differ (mean -322 ps), patched 0 differ.
- Net arcs, held-out seed 2 (25105 sinks on our pips): mean +216 -> +3 ps (no guard), MAE 224 -> 77, sd 170 -> 155.
- Paths, held-out (bram cb2_cdi s1 completed import with route dump; rv_soc, bram, rv_big, rv_mul ua_dxy seed 2; 229
  clean paths of Vivado's 200 worst per run), generated chipdb + patched binary, ours - Vivado:

  | | along Vivado's path: mean / sd / MAE | our worst arrival at the endpoint: mean | ours faster than Vivado | by (mean / worst) |
  |---|---|---|---|---|
  | release timing | +907 / 420 / 907 ps | +1021 | 0 % | - |
  | this draft | +34 / 154 / 110 ps | +81 | 21 % of endpoints (37 % along the path) | -119 / -677 ps |

- Fmax ours / Vivado on the same routes: 0.826-0.910 -> 0.962-1.009 (held-out; the Vivado side of the four old
  imports is itself high because Vivado estimates the nets it refused).
- Ranking, 37 full imports of four designs (33 of them builds the fit has not seen), nextpnr's Fmax on the same
  routes against Vivado's, release timing -> this draft (same binary): Spearman pooled 0.72 -> 0.83 (rv_big 0.93 ->
  0.96, rv_mul 0.73 -> 0.93, rv_soc 0.24 -> 0.63, bram 0.94 -> 0.75: worse, one run 4.6 % above Vivado), Pearson
  0.73 -> 0.86; ours / Vivado mean 0.84-0.86 -> 0.95-0.99, above Vivado on 2 of 37 (+0.9 %, +4.6 %). (Against the
  builds' own reports, made without patch 0040's DI arcs, the pooled Spearman was 0.20.)
- DFX rv_pr on the release stack (build/rel0040/dfx/anc, the builds that kept `stack = "release"` opt-in), re-timed
  on their own placement and routing: seed 1 anchors xor / andn / add 94.02 -> 107.19 MHz, rot 90.44 -> 106.75 MHz
  (seeds 2 / 3: 89.57 -> 101.88, 84.53 -> 97.75; 94.82 -> 110.72, 85.38 -> 101.91: 5 of the 6 configurations now meet
  the 10 ns clock, none did; Vivado's timer read 112.6-120.1 MHz on such placements with its own routing).
- hft_tick (a design the fit has not seen; cb_all2 seed 1, completed full import with route dump): 20971 sinks
  verified on our pips, ours - Vivado +229 ps (sd 129) -> +17 ps (sd 95); net delay along our own critical paths
  +763 -> +25 ps per path (326 clean paths, 30 % of them faster than Vivado, by 164 ps on average). nextpnr's Fmax on
  the three seeds 83.6 / 85.8 / 85.8 -> 94.7 / 100.1 / 98.7 MHz; a same-route Vivado Fmax does not exist for this
  design (Vivado re-routes what it refuses, worst net 14 ns).
- Per-run tables: docs/wip/timer-accuracy.md.

## Not done / open
- Clock skew is still not modelled on this die (clock_tree.cc has rates for xc7vx485t only): Vivado's skew with
  early / late derating is -39 ps on average (-96 .. +25); the remaining D-endpoint pessimism (site net 20 + setup 1
  against Vivado's negative setup of 31-118 ps) covers it for D endpoints, not for CE / S / R / block RAM ones.
- Per-arc spread stays at sd 155 ps: classes explain the mean, not the spread. A tap-load term (+12..34 ps per other
  pip of the net on a wire of the path) brings MAE 77 -> 70 and is not in the draft; high-fanout arcs are 25 ps
  optimistic on average after the fit, low-fanout ones 37 ps pessimistic (before the guard).
- FF clock-to-Q per bel (Vivado 419 / 456 / 478 / 518, ours 456), CARRY4 S arcs (-22 ps) and DI arcs (+50..+90 ps,
  patch 0040's prjxray values), LUT RAM write pins, DSP48E1: not touched.
- One die, one speed grade, slow corner. The other dies' tuned inputs are unchanged.
- QoR: the chipdb drives timing-driven placement and routing, and the tuned variant constants (static-delay,
  sa-refine site / tile / alpha / beta) were fitted on the old delays. The builds change (see the note, "Build
  change"); their Fmax under Vivado's timer has to be re-measured before adoption:
  `python3 flow/tmr_build.py run cal2 build/tmr/chipdb-cal2/chipdb-xc7a50t.bin build/qor/oxc7/ua_dxy/<design>_p5/s<N> --run`,
  then export + exact / full import of build/tmr/pnr/cal2/<name> as for any variant (flow/exact_src.py needs the
  run registered as a place_bench variant with `chipdb` = build/tmr/chipdb-cal2 and the tmr binary).
- A release would also need the SDF fix reviewed against `ofx sim --sdf` users (their LUT input delays grow to the
  routed values) and the 35 ps jitter default against the regression's Fmax expectations.
