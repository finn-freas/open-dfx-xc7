# WIP: does building WITH the cal2 timing data make our builds faster under Vivado's timer? (cal2 QoR agent, 2026-11-11)

Question: the timer agent's draft "cal2" (docs/drafts/nextpnr-timer-cal2.md, docs/wip/timer-accuracy.md) makes our
post-route timer agree with Vivado's on the same routes. Every timing-driven step (global placement arcs, sa-refine,
router criticality) has been optimising against the old, ~0.2 ns per arc / 76 ps per LUT pessimistic delays. Does a
build steered by the cal2 data place and route FASTER under Vivado's timer (exact import: our placement, Vivado routes
and times)? Measurement rule (RESUME): 3-seed means paired with the control on the same seed, 15 pairs with hft_tick.

## State (keep current)
- RELEASED 2026-11-11 as nextpnr patch 0045 + tuned chipdb inputs (docs/wip/cal2-release.md); the "Release change" below was executed as described (0045 instead of 0044: crp took 0044).
- FINISHED 2026-11-11 ~05:55. Neutrality pass; c2j0_all2 = c2_all2 FASM on all 15; c2_all2 +5.36 % (t 2.72) over
  15 pairs, no design below cb_all2 -> acceptance met; c2r_all2 re-fit neutral against c2_all2 (-0.1 %, t -0.1), not
  adopted. Timer-gate numbers (step 4) and the release-change description below. Nothing installed.
  (The first c2r chain died in the WSL outages of 04:11-04:27; rerun from 04:28, all 15 c2r imports are post-outage.)
- Nothing installed; install/patches, TREE, sources.toml, build/chipdb*, the prefix untouched.

## Setup
- `flow/cal2_bench.py`: cb_all2's arguments on build/nextpnr-build/tmr (release tree e5304312 + the cal2 patch),
  variants (rv_mul: `<name>_dq`):
  - `c2nz_all2`: tmr binary + cb_all2's own chipdb build/chipdb-rcal-a6pd + `-o system-jitter=0` (neutrality);
  - `c2rz_all2`: tmr binary + release-timing chipdb build/chipdb-rcal-a6pd-cdi + jitter 0 (neutrality vs cb2_cdi);
  - `c2_all2`: tmr binary + build/tmr/chipdb-cal2 (sha256 59914138...), binary default jitter 0.050 ns (35 ps);
  - `c2j0_all2`: the same + `-o system-jitter=0` (the data alone);
  - `c2r_all2`: c2_all2 with the placer's pre-route estimate re-fitted on cal2 routed delays (only if step 2 is
    positive or mixed).
- Controls (exist, not re-run): exact imports `<d>_p5_ua_dxy[_dq]_s{1,2,3}_exact` (ua_dxy = cb_all2's arguments,
  binary combo, chipdb rcal-a6pd) and `hft_tick_p4_cb_all2_s{1,2,3}_exact`; second control `cb2_cdi` (the release
  timing chipdb with patch 0040's CARRY4 DI arcs; 4 designs, no hft_tick). NOTE: cb_all2 is built on the chipdb
  WITHOUT the DI arcs, and cal2 was generated from the release (DI-arc) inputs, so c2 vs cb_all2 = DI arcs + cal2;
  cb2_cdi vs ua_dxy over 12 pairs is -0.3 % (t -0.1), i.e. the DI arcs alone are neutral.
- Vivado: `vivado/build_rte.tcl` fixed mode through `flow/rte_dump_vivado.sh` (RTE_ANY_SLOT=1, RTE_ROUTE_DUMP=0,
  RTE_NET_DELAYS=0 in WSLENV); results in C:/Users/finnf/open-dfx-xc7-vivado/build/exact/<name>.
- Tables: `python3 flow/cal2_cmp.py c2_all2 [c2j0_all2 ...] [--ctl cb2_cdi]`, timer agreement
  `python3 flow/cal2_cmp.py --agree c2_all2 ...`.

## Step 1: neutrality (tmr binary is neutral)
FASM of the tmr binary with jitter 0, seed 1, against the control's FASM (only difference: the header comment line
`# nextpnr-himbaechel tmr` / `combo`, which names the build directory; every other line identical):

| run | against | FASM (header excluded) | nextpnr Fmax |
|---|---|---|---|
| rv_soc c2nz_all2 s1 (chipdb rcal-a6pd) | ua_dxy s1 (= cb_all2) | IDENTICAL (38276 lines) | 97.98 = 97.98 |
| rv_mul c2nz_all2_dq s1 (rcal-a6pd) | ua_dxy_dq s1 | IDENTICAL (53079 lines) | 102.09 = 102.09 |
| rv_soc c2rz_all2 s1 (release chipdb rcal-a6pd-cdi) | cb2_cdi s1 | IDENTICAL (38593 lines) | 94.20 = 94.20 |
| rv_mul c2rz_all2_dq s1 (rcal-a6pd-cdi) | cb2_cdi_dq s1 | IDENTICAL (53291 lines) | 93.95 = 93.95 |

So the binary (release tree + cal2 patch, jitter 0) reproduces the combo-binary builds bit for bit on both chipdbs;
c2 vs cb_all2 isolates the timing data (+ the 35 ps jitter default in c2_all2).

## Step 1b: the 35 ps jitter default does not change the build
c2j0_all2 (cal2 + `-o system-jitter=0`) against c2_all2 (cal2, binary default 0.050 ns): FASM byte-identical on all
15 runs (5 designs x seeds 1-3); nextpnr's Fmax differs only by the 35 ps uncertainty (rv_soc s1 121.92 -> 122.44 MHz
= 8.202 -> 8.167 ns). A uniform setup uncertainty shifts every slack by the same amount and leaves the placer's and
router's criticalities unchanged on this flow. So the build effect below is the timing data alone, and the
c2j0_all2 Vivado runs are not needed (they would time the same placements as c2_all2).

## Step 2: exact import, c2_all2 vs cb_all2 (DONE 04:20, 15 / 15)
Vivado timer, exact import (our placement with LUT pin locks, Vivado routes), `python3 flow/cal2_cmp.py c2_all2`;
control = the existing ua_dxy (= cb_all2) imports, cb_all2 for hft_tick; % = c2 / control - 1 on the same seed:

| design | s1 | s2 | s3 | design mean | MHz control (s1 / s2 / s3) | MHz c2_all2 | share of vref: control -> c2 |
|---|---|---|---|---|---|---|---|
| rv_soc | +14.4 | +15.1 | +15.4 | **+15.0** | 115.25 / 109.43 / 112.17 | 131.84 / 125.99 / 129.42 | 75 -> 87 % |
| bram | -1.2 | -1.2 | +3.9 | **+0.5** | 149.10 / 150.33 / 142.19 | 147.30 / 148.46 / 147.71 | 90 -> 90 % |
| rv_big | +15.5 | +3.5 | -6.4 | **+4.2** | 88.90 / 98.38 / 105.56 | 102.69 / 101.86 / 98.84 | 88 -> 91 % |
| rv_mul | -1.6 | +13.9 | +7.2 | **+6.5** | 124.81 / 113.90 / 114.65 | 122.80 / 129.74 / 122.94 | 74 -> 79 % |
| hft_tick (4 ns) | -1.2 | -0.3 | +3.3 | **+0.6** | 109.27 / 110.60 / 112.64 | 107.94 / 110.28 / 116.39 | 84 -> 85 % |
| all 15 pairs | | | | **+5.36 % (sd 7.6, t 2.72)** | | | |

Share of vref = mean Fmax / Vivado placing the same netlist itself (rv_soc 148.8, bram 164.1, rv_big 110.9, rv_mul
159.2, hft_tick 132.0 MHz); our side is the pin-locked exact import (the lock-free yardstick would be higher).
Against the release-timing chipdb's builds (cb2_cdi, patch 0040's DI arcs, 4 designs, 12 pairs): +7.2 % (t 2.83),
design means +13.9 / -1.0 / +5.2 / +10.7 (`--ctl cb2_cdi`).
Spread: rv_soc is uniform (+14..+15 on every seed), the others are seed noise around a small gain (rv_big s3 -6.4,
rv_mul s1 -1.6, bram s1-2 -1.2, hft_tick s1 -1.2). No design is below cb_all2 on its 3-seed mean.

Validity: all 15 c2_all2 imports finished 02:24-03:57, before the WSL outages of 04:11-04:27 (status rc 0, full
logs). Refused placements (place_log.txt "fail", cells Vivado then places itself): controls 0-5 per run (hft_tick
8-11), c2_all2 0-2 except rv_big s1 / s3 with 20 / 17 (11 CARRY4 + 7 O5 LUTs on "routing contention at xOUTMUX", 2 FFs
on xFFMUX: an export legality gap on slice output muxes, not a cal2 defect, but cal2's placements hit it more on
rv_big). Leaving those two pairs out: +5.5 % over 13 pairs, so the verdict does not rest on them.

Where the gain comes from (Vivado's 50 worst paths per run, endpoint pin): in the controls Vivado's single worst path
ends on an FF **S** pin in rv_soc s1-3, rv_big s1-2 and rv_mul s1-3 (it is the only S endpoint among the 50 worst);
with cal2 the worst endpoint becomes D or CE in rv_soc s1-3 and rv_big s1-2 (rv_mul s1 still S). That is the
S / R setup correction of cal2 (100 -> 335 ps; the old data was 235 ps OPTIMISTIC on S / R pins, so the placer and
router under-weighted exactly the path family Vivado finds worst). bram (all D endpoints, block RAM + carry, where
the release timing was already consistent) and hft_tick move within noise.

## Step 4: our timer as a gate on the placements it built (cal2 timer)
- Levels: nextpnr's own Fmax (own routes, cal2 timer) / Vivado's exact-import Fmax (Vivado's routes): rv_soc 0.942,
  bram 0.943, rv_big 0.972, rv_mul 0.939 (0.900-0.986 over the 12 runs), hft_tick 0.837 (0.83-0.85). Never above
  Vivado. (The exact import is NOT the same route; the remaining 3-6 % (16 % on hft_tick) is routing quality plus
  residual timer error, not separable here.)
- Ranking of builds, 30 builds (the 15 c2 builds + the 15 controls re-timed with cal2), Spearman / Pearson within a
  design: rv_soc 0.89 / 0.98, bram 0.26 / 0.31, rv_big 0.83 / 0.91, rv_mul 0.77 / 0.90, hft_tick 0.77 / 0.70; pooled
  (each design normalised to its mean) **0.86 / 0.88**.
- As a gate on the variant decision itself: nextpnr's % (c2 build vs control re-timed with cal2, same seed) against
  Vivado's % over the 15 pairs: Spearman **0.78**, Pearson 0.84, means +5.6 % (t 2.2) vs +5.4 % (t 2.7); per design
  +14.6 / -0.7 / +10.4 / +8.1 / -4.5 vs +15.0 / +0.5 / +4.2 / +6.5 / +0.6. The sign of the 15-run verdict and the
  per-design ranking (rv_soc >> rv_mul ~ rv_big > bram ~ hft_tick) agree; hft_tick is read 5 % too pessimistic and
  bram is the weak design (as in the timer agent's 37-import table). With the release timing the same kind of
  comparison had pooled Spearman 0.20 (own reports) / 0.72 (release timing replayed).
  `python3 flow/cal2_cmp.py --npr c2_all2`, `--agree c2_all2`.

nextpnr's own view (no Vivado) (no Vivado): the c2_all2 build's report (cal2 timer) against the cb_all2 build re-timed with
cal2 on its own placement and routing (`flow/cal2_estfit.py replay ctl`, all 15 replays reproduce placement and
routing), `python3 flow/cal2_cmp.py --npr c2_all2`:

| design | s1 / s2 / s3 % | mean |
|---|---|---|
| rv_soc | +13.8 / +16.3 / +13.8 | +14.6 |
| bram | +4.6 / -3.0 / -3.9 | -0.7 |
| rv_big | +25.1 / +8.1 / -1.8 | +10.4 |
| rv_mul | +0.3 / +10.1 / +14.0 | +8.1 |
| hft_tick | -5.9 / -8.0 / +0.3 | -4.5 |
| all 15 | | +5.6 (sd 9.7, t 2.2) |

(nextpnr MHz: c2_all2 rv_soc 121.9 / 119.8 / 123.1, bram 143.8 / 141.4 / 132.9, rv_big 101.2 / 99.3 / 94.3, rv_mul
116.7 / 118.0 / 117.7, hft_tick 89.1 / 92.0 / 99.1; controls on cal2 107.1 / 103.0 / 108.2, 137.5 / 145.7 / 138.3,
80.9 / 91.9 / 96.1, 116.4 / 107.2 / 103.3, 94.7 / 100.1 / 98.7.) Whether Vivado agrees is the question below.

## Step 3 groundwork: are the placer's pre-route estimates fitted to the old timing? (offline, no Vivado)
`flow/cal2_estfit.py`: replays a finished build on its own placement and routing (copy of flow/tmr_replay.py writing
to build/cal2q/replay; placement and routing reproduced, Fmax equal on all 8 c2_all2 replays) and compares each routed
arc's delay (`-o arc-dump`, the timer's view) with the two pre-route estimates of the placer, computed as in the
source: the global placer's `static-delay` formula and sa-refine's arc model (site / siteother / tile constants,
alpha + beta x the chipdb's measured delay matrix, dumped with `-o delay-matrix=FILE`: build/cal2q/dm_{old,cal2}.txt).
Clock nets, CO3 -> CIN and dedicated in-slice arcs left out; fit on seed 1 of the four designs, scored on seed 2.

Finding 1: the measured delay matrix hardly moves with cal2 (1-step 487 -> 479, 6 rows 716 -> 722, 20 columns
874 -> 900 ps), so sa-refine's between-tile estimate is unchanged; the global placer's formula never reads the chipdb.
What cal2 changes for the placer is the cell delays (LUT 200 -> 124 ps etc.); for the router, the pip costs.

Finding 2 (estimate - routed delay, held-out seed 2, ~28-30k arcs, ps):

| routed delays timed with | static-delay 816,40,40,18,18 (cb_all2) | its least-squares re-fit | sa-refine cb_all2 keys (site 750, tile 850, 313 + 1.235 m) | its re-fit |
|---|---|---|---|---|
| old chipdb (rcal-a6pd, what cb_all2 built with; ua_dxy builds) | mean -251, MAE 301 | 955,58,38,26,26: mean -4, MAE 247 | mean -138 (site -122, tile -19, between tiles -146), MAE 249 | site 873, tile 886, 243 + 1.496 m: MAE 243 |
| cal2 (c2_all2 builds) | mean -35, MAE 247 | 735,62,36,35,8: mean +14, MAE 252 | mean +71 (site +74, tile +162, between tiles +67), MAE 256 | site 673, tile 695, 170 + 1.350 m: MAE 243 |

So the placer's constants were NOT fitted to our old timing: they were fitted to Vivado's routed delays (RESUME
2026-11-09, docs/qor-vivado.md "Placer delay model"), and against our old timer they were 250 ps (global) / 140 ps
(sa-refine) optimistic. cal2 brings our routed delays to them (-35 / +71 ps). A least-squares re-fit on cal2 routed
delays gains nothing held-out for the global placer (MAE 247 -> 252) and, for sa-refine, mainly removes the +75 /
+160 ps on site / tile that sa4 put there on purpose (docs/wip/placement-sa.md: with the fitted 665 / 682 ps the
SA crowds local arcs that Vivado routes slower; sa4 750 / 850 measured better).
Per distance (seed 2, between tiles, cal2 routed / static / sa): 1 step 783 / 851 / 912, 2-3: 876 / 894 / 965,
4-6: 983 / 953 / 1083, 7-12: 1130 / 1083 / 1221, 13-24: 1405 / 1310 / 1452, >= 25: 1929 / 1847 / 1923.
Commands: `python3 flow/cal2_estfit.py replay c2 <build dirs>`, `python3 flow/cal2_estfit.py fit c2 --train _s1 --test _s2`,
old timer: `python3 flow/cal2_estfit.py fit base --root build/tmr/replay --matrix build/cal2q/dm_old.txt --train ua_dxy_s1 ua_dxy_dq_s1 --test ua_dxy_s2 ua_dxy_dq_s2`
(reads the timer agent's replays read-only).

## Verdict
- **cal2 as the build's timing data: ACCEPTED by the acceptance rule** (mean gain with no design below cb_all2 on
  its seed mean): +5.4 % over 15 pairs (t 2.7), design means +15.0 / +0.5 / +4.2 / +6.5 / +0.6 (rv_soc / bram /
  rv_big / rv_mul / hft_tick), +7.2 % (t 2.8) against the release-timing chipdb's builds. It is the gain case, not
  only the correctness case; the correctness case holds as well (our reports move from 0.83-0.91 to 0.94-0.97 of
  Vivado's exact-import Fmax, rank of builds pooled Spearman 0.86). bram and hft_tick are flat: the gain is real for
  designs whose worst Vivado path ends on S / R / CE pins (cal2's setup corrections), not a general speed-up.
- The jitter default (35 ps) changes nothing in the build (FASM identical, 15 / 15); it only changes the reported
  slack, which now matches Vivado's uncertainty.
- Re-fit of the placer's pre-route estimate (step 3): NOT adopted, neutral. c2r_all2 (static-delay=735,62,36,35,8;
  sa-refine site=758:siteother=812:tile=863:alpha=170:beta=1.35, from `flow/cal2_estfit.py fit c2`; timed 04:28-05:50,
  15 / 15, all after the outage) against c2_all2 on the same seed: **-0.1 % (sd 3.3, t -0.1)**, design means
  -0.9 / +1.2 / -2.1 / 0.0 / +1.3. Against cb_all2: +5.2 % (t 3.0), design means +14.0 / +1.7 / +1.7 / +6.4 / +1.9
  (a second, independent set of cal2 placements that reproduces the cal2 gain). As the groundwork predicted: the
  placer's estimates were Vivado-fitted and are already centred on cal2's routed delays, so there was nothing to
  re-fit; keep cb_all2's constants.

| variant (Vivado exact, % per seed s1 / s2 / s3) | rv_soc | bram | rv_big | rv_mul | hft_tick | mean (sd, t, n) |
|---|---|---|---|---|---|---|
| c2_all2 vs cb_all2 | +14.4 / +15.1 / +15.4 | -1.2 / -1.2 / +3.9 | +15.5 / +3.5 / -6.4 | -1.6 / +13.9 / +7.2 | -1.2 / -0.3 / +3.3 | +5.36 (7.6, 2.72, 15) |
| c2r_all2 vs cb_all2 | +11.9 / +21.1 / +8.8 | -1.1 / +0.1 / +6.1 | +9.6 / -0.1 / -4.2 | +1.2 / +10.2 / +7.7 | +3.0 / -1.1 / +3.9 | +5.15 (6.6, 3.02, 15) |
| c2r_all2 vs c2_all2 | -2.2 / +5.2 / -5.7 | +0.1 / +1.4 / +2.2 | -5.1 / -3.5 / +2.3 | +2.8 / -3.2 / +0.5 | +4.2 / -0.8 / +0.5 | -0.09 (3.3, -0.10, 15) |

  nextpnr's own cal2 timer on c2r vs control: +5.6 % (t 3.0); Spearman of its per-pair % against Vivado's 0.66
  (Pearson 0.81), c2_all2 0.78 / 0.84.

## Release change (to be executed as one step; NOT done here)
What "cal2 becomes the release timing data" consists of:
1. nextpnr patch **0044** = docs/drafts/nextpnr-timer-cal2.patch (clock_tree.cc, xilinx.cc, xilinx.h,
   gen/xilinx_gen.py; +126/-4). Checked 2026-11-11 in a scratch clone (build/cal2q/relcheck, `--shared` clone of the
   tmr worktree): `git am` 0042 + 0043 on e5304312 gives tree c331c2c9 (= install/patches/nextpnr/TREE now), and the
   draft `git apply --check`s cleanly on it; it also applies with 0040 reverted (what the noop stage builds). Only
   xilinx.h is shared with 0042 / 0043. Contents: routed delay of LUT inputs after fixup_routing
   (getArcDelayOverride: SDF and post-route reports carry the delay the timer used), `-o system-jitter=NS` (default
   0.050 = Vivado's default system jitter, 35 ps uncertainty), `-o arc-dump=FILE`, generator site-pip class
   SITE_CARRY and `--lut-pin-delay` values down to -20. New TREE after `git am` of 0044.
2. Generator inputs (install/patches/chipdb/, xc7a50t only, the tuned flavour): route-timing-xc7a50t.json and
   lut-pin-delay-xc7a50t.txt (472,452,313,232,68,-20) replaced by docs/drafts/timer-cal2/'s; the cal2 cell-timing
   (LUT O6 124 / O5 150, FF CE setup 16, SR setup 335, SITE_CARRY 0) must go to the TUNED chipdb only:
   install.sh step_chipdb passes the same `cell-timing-$dev.json` to the "cal" flavour (no route-timing), where
   the 124 ps LUT with the uncalibrated nets would be optimistic. So: a new file (e.g.
   `cell-timing-tuned-xc7a50t.json`) read by the tuned branch of step_chipdb (one line in install.sh), old
   cell-timing file kept for "cal". (Alternative: switch both; then [chipdb-sha256-cal] changes too and the cal
   flavour needs its own accuracy check.)
3. install/sources.toml: only `[chipdb-sha256-tuned] xc7a50t` changes (pinned from the regression's install; it is
   NOT 59914138..., which is the pristine-meta chipdb of build/tmr/gen.sh; the installed tuned chipdb carries the meta
   additions, as c71918eb vs 974a2480 today). Stock [chipdb-sha256], -nightly, -ofx, -cal unchanged: the generator
   change is a no-op without the new inputs (timer agent: release inputs -> byte-identical chipdb-ref = b0e4dc65...).
4. Regression stages that change, and why:
   - install: new tuned sha (pin it); series: 0044 + new TREE.
   - noop: should stay PASS (stock/nightly chipdb unchanged; 0044 applies without 0040). Risk: the 35 ps jitter
     default applies to every constrained clock in every flow. On this bench it left the static-placer + router2 build
     bit-identical (15 / 15), but noop/identity also run other placers (DFX, heap/SA) whose criticality could depend
     on absolute slack: if frames differ there, run those stages with `-o system-jitter=0` or accept and re-pin.
   - defaults / ofx / cli: ofx default builds on xc7a35t-1 use the tuned chipdb (placer_tuning on) -> different
     placements and nextpnr Fmax ~+10-17 % on the same routes; `ofx_blinky_miss` (must miss timing) and
     `seeds = "auto"` (seeds 2-3 only on a miss) can change outcome; timing / report outputs change.
   - smoke / smoke_rvpr / revalidate / identity: DFX defaults use the old variants (not tuned) -> unchanged unless the
     jitter default moves them (see noop). `[dfx] stack = "release"` builds would now meet 10 ns on 5 of 6 rv_pr
     configurations on nextpnr's timer (timer agent), which reopens the "stack = release default" decision.
   - `ofx sim --sdf` users: LUT-input INTERCONNECT now the routed value (+322 ps mean where it differed).

## Resume commands
- chain (restartable; skips finished nextpnr runs, exports and Vivado results):
  `cd ~/open-dfx-xc7 && setsid nohup bash build/cal2q/chain.sh c2_all2 3 > build/cal2q/chain_c2_all2.out 2>&1 < /dev/null &`
  (a killed Vivado run leaves build/exact/claims/<name>: chain.sh removes claims of unfinished names at start;
  do not run two chains for the same variant at once)
- c2r_all2 (re-fit, step 3): `cd ~/open-dfx-xc7 && setsid nohup bash build/cal2q/chain.sh c2r_all2 3 > build/cal2q/chain_c2r_all2b.out 2>&1 < /dev/null &`
  (check first that no chain.sh / rte_dump_vivado.sh of c2r_all2 is alive: `pgrep -fa "chain.sh c2r|c2r_all2"`)
- table: `python3 flow/cal2_cmp.py c2_all2 c2r_all2; python3 flow/cal2_cmp.py c2_all2 --ctl cb2_cdi; python3 flow/cal2_cmp.py --agree c2_all2;
  python3 flow/cal2_cmp.py --npr c2_all2 c2r_all2`; c2r against c2: `python3 flow/cal2_cmp.py c2r_all2 --ctl c2_all2`
  (hft_tick's control name mapping only applies to ua_dxy; with --ctl c2_all2 every design pairs with its c2 run)
