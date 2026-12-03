# WIP: post-route timer accuracy against Vivado on the same routed design (timer agent, 2026-11-10 night)

Question: our post-route timer (nextpnr on the tuned chipdb) reads 10-15 % below Vivado's timer on the SAME placed and
routed design and ranks variants poorly. Where is the disagreement (cell arcs, net delays, clocking, corner), and
which chipdb timing data / timer terms fix it. Draft: docs/drafts/nextpnr-timer-cal2.patch + .md, generator inputs
docs/drafts/timer-cal2/.

## State (keep current; 2026-11-11 01:35)
- DONE: step 1 (decomposition), step 2 (fit, generator inputs, chipdb build/tmr/chipdb-cal2, patch on the worktree
  build/src/nextpnr-tmr = release head e5304312 + docs/drafts/nextpnr-timer-cal2.patch, binary
  build/nextpnr-build/tmr), step 3 on the generated chipdb (held-out paths, 37-run rank correlation, optimism,
  build change, DFX re-timing). Draft: docs/drafts/nextpnr-timer-cal2.{patch,md} + docs/drafts/timer-cal2/.
  NOT adopted, nothing installed, release inputs and build/chipdb* untouched.
- Result in one line: on the same routes our timer was 0.9 ns per path (10-17 % of Fmax) pessimistic, 71 % of it a
  constant of 0.2 ns on every routed arc; the draft brings held-out paths to +34 ps (sd 154), Fmax ours / Vivado to
  0.95-0.99, rank correlation over 37 imports 0.72 -> 0.83 (bram worse), 21 % of endpoints faster than Vivado by
  119 ps on average; on hft_tick (unseen design, 20971 verified sinks) the arc error goes +229 -> +17 ps.
- RUNNING (detached, survives the session): Vivado worker `flow/tmr_vq.sh a` = the 4 Vivado runs of this task,
  completed full imports with route dump and cell-arc dump, results in
  C:/Users/finnf/open-dfx-xc7-vivado/build/tmr/<name>, one line per finished run in build/tmr/vq_a.res:
  hft_tick_p4_cb_all2_s1_tmrf_exact (routed 01:10; net delays and route dump analysed below, cell-arc dump was
  still being written at 01:45, status.txt comes after it), then
  rv_big_p5_ua_dxy_s2_tmrf_exact, hft_tick_p4_cb_all2_s2_tmrf_exact, rv_mul_p5_ua_dxy_dq_s2_tmrf_exact.
  When they finish: the "after the Vivado runs" commands at the end.
- OPEN: QoR of builds made WITH the new chipdb under Vivado's timer (commands in "Build change"); clock skew for
  this die; tap load; FF clock-to-Q per bel and carry S / DI arcs (the cell-arc dumps of the 4 runs give the
  tables: `python3 flow/tmr_cellarcs.py <name>`); the other dies; re-tuning of static-delay / sa-refine constants.

## Method
- `flow/tmr_replay.py TAG CHIPDB NAME...`: re-times a finished build on its own placement and routing
  (-o preplaced / -o prerouted) with the tmr binary and any chipdb; writes the SDF and `-o arc-dump` (every routed
  arc with its pips, intrinsic and total delay, taken BEFORE fixup_routing = what the timer saw); checks that
  placement and routing are reproduced (all 12 base runs: identical, Fmax equal to the original run's).
  Tags: `base` = build/chipdb-rcal-a6pd (the chipdb the ua_dxy / cb_all2 runs were built with), `rel` =
  build/chipdb-rcal-a6pd-cdi (release timing: + CARRY4 DI arcs), `cal2` = build/tmr/chipdb-cal2.
- `flow/tmr_lib.py`: loaders, a setup STA over nextpnr's own arcs in Python (reproduces nextpnr's Fmax to the last
  digit: rv_soc s1 97.98 MHz), Vivado's outputs, and the check which sinks Vivado timed on OUR pips.
- `flow/tmr_cmp.py` (arc tables), `flow/tmr_vcells.py` (Vivado's cell arcs as hops), `flow/tmr_fit.py` (bounded
  least squares of class constants, fit on some runs, report on others), `flow/tmr_model.py` (applies a model to our
  arcs pip by pip with the generator's clamping), `flow/tmr_eval.py` (path level, Fmax, optimism),
  `flow/tmr_mkcal.py` (model -> generator inputs), `flow/tmr_base.py` (Fmax + rank correlation from status files).
- error = ours - Vivado, ps; positive = we are pessimistic. Corner: both tools report slow / max (Vivado: "Setup
  (Max at Slow Process Corner)", get_net_delays SLOW_MAX; nextpnr reads the slow_max value of every chipdb entry).

### Which Vivado numbers are the same route (three traps)
1. Old full imports (build/exact/*_full_exact, flow/pk_full.sh): 8-15 % of the nets are refused ("partial") and
   Vivado ESTIMATES them (docs/wip/router-reroute.md). Only sinks on accepted nets are ours.
2. Completed full imports (build/rrt2, vivado/build_rrt.tcl) are NOT all on our pips either: on rv_soc ua_dxy s1,
   478 of 6404 sinks on nets accepted in pass 1 read a different delay than in the old import of the same source
   (one 128-sink net: 830 ps old, 2208 ps completed for the same sink and the same pips of ours). With a route dump
   (bram cb2_cdi s1) 184 sinks on accepted nets have another route. So "on our pips" is decided per sink:
   route dump equal to our pips where there is a dump, else delay equal to the old import, else the log. Fmax of a
   completed import therefore still contains Vivado-routed nets; path statistics below use "clean" paths only
   (every net of the path verified on our pips).
3. Vivado's report moves delay between a net and the cell after it: a LUT reads 0.124 ns or 0.30 ns, and in the
   second case its input net is 0.175-0.19 ns shorter than get_net_delays says; a LUT -> FF D site net reads 0 in
   the path and 63-109 ps in get_net_delays. For a routed input the sum is stable: report net + report LUT -
   get_net_delays = 124 / 125 ps for every LUT size, physical pin and driver (sd 0, 85 arcs). So the comparable
   quantities are the per-sink get_net_delays value for a routed net and "hop" constants for cells
   (`flow/tmr_vcells.py`).

## Step 1: decomposition (release timing = tag rel)
Baseline Fmax, `python3 flow/tmr_base.py` (old full imports, Vivado side somewhat high because of trap 1):

| design | runs | nextpnr MHz mean | Vivado MHz mean | ours/Vivado mean (min..max) | Pearson | Spearman |
|---|---|---|---|---|---|---|
| bram | 12 | 122.2 | 139.7 | 0.875 (0.843..0.931) | 0.69 | 0.73 |
| rv_big | 5 | 84.3 | 93.9 | 0.902 (0.806..1.014) | -0.35 | -0.60 |
| rv_mul | 8 | 101.3 | 118.5 | 0.855 (0.833..0.900) | 0.62 | 0.54 |
| rv_soc | 10 | 98.8 | 115.0 | 0.861 (0.795..0.937) | -0.26 | -0.49 |
| pooled (each design normalised to its mean) | 35 | | | | 0.19 | 0.15 |

Completed imports: bram cb2_cdi s1 122.4 / 140.3 (0.872), rv_soc rrt_c3d s1 100.5 / 112.5 (0.893), rv_soc ua_dxy s1
98.0 / 112.3 (0.873).

### Per term (8 runs: rv_soc, bram, rv_big, rv_mul seeds 1-2; `flow/tmr_cmp.py`, `flow/tmr_vcells.py`)
| term | ours | Vivado | ours - Vivado | spread | note |
|---|---|---|---|---|---|
| (b) routed net, all sinks on our pips (n 54675 before per-sink verification; 25105 verified on seed 2) | | | +170 / +216 | sd 194 / 170 | THE term: about +0.2 ns on every routed arc |
| ... sink LUT A1 / A2 / A3 / A4 / A5 / A6 | | | +181 / +176 / +192 / +216 / +237 / +358 | sd 120-137 | A6 worst: Vivado's A6 is 0.15 ns faster than A5, ours equal |
| ... sink FF D through AX..DX / CE / SR / block RAM pin | | | +129 / +61 / +248 / +318 | sd 107 / 148 / 185 / 418 | |
| ... driver xQ / A-D direct / xMUX / hard block | | | +231 / +288 / +140 / +233 | sd 100 / 154 / 245 / 77 | xMUX exit is 0.15 ns slower in Vivado than a direct exit, ours equal |
| ... by interconnect pips 1 / 2 / 4 / 8+ | | | +243 / +239 / +219 / +230 | | flat: a constant per arc, not per wire |
| ... by fanout 1 / 2-3 / 4-8 / 9-20 / > 20 | | | +252 / +253 / +235 / +169 / +204 | | weak; high fanout slightly LESS pessimistic |
| (a) LUT O6, any pin (hop) | 200 | 124-125 (sd 0) | +76 per level | 0 | |
| (a) LUT O5 (hop) | 228 | 117-154 (mean 140-150) | +78 | 17 | |
| (a) CARRY4 CIN -> CO3 / O0..O3 | 117 / 219..315 | 117 / 219..315 | 0 | 1 | |
| (a) carry hop COUT -> CIN (site stubs) | 60 | 0 | +60 per CARRY4 of a chain | 0 | bram: +0.4 ns per path |
| (a) CARRY4 S -> O / CO | 330..623 | ours + 22 | -22 | 1 | Vivado books the LUT -> S site net in the arc |
| (a) CARRY4 DI0 -> CO3 (patch 0040, prjxray SDF) | 550 + 20 | 471 / 483 | +90 | 6 | DI1..DI3: +50..+70 |
| (a) FF clock-to-Q | 456 | 419 / 456 / 478 / 518 by bel (mean 469) | -13 | 37 | not changed (needs the bel table) |
| (a) FF D setup, D from the slice (site net + setup) | 20 + 1 | 0 + (-31 O6, -75 / -118 O5, -109 carry / F7) | +52 .. +139 | | left as the pessimism at the endpoint |
| (a) FF CE setup (with the net at get_net_delays) | 169 | 16 (report: 205 with the net 189 shorter) | +153 | 0 (n 3) | |
| (a) FF S / R setup (same convention) | 100 | 335 (report 429-727) | -235 | 0 (n 3) | we were optimistic here |
| (a) block RAM clock-to-DO / DI setup | 2454 / 241 | 2454 / 242 | 0 | 0 | |
| (a) DSP48E1 | - | A -> PCOUT 4.036, PCIN -> P 1.518, CLK -> PCOUT 4.206 | not compared | | open |
| (c) clock skew incl. early / late derating | 0 (no rates for this die in clock_tree.cc) | -39 mean (-96 .. +25); rv_soc s1 -66 | +39 .. +66 optimistic | 30 | CPR 0.26 ns is already inside Vivado's skew |
| (c) clock uncertainty | 0 unless the XDC sets a jitter | 35 (system jitter 0.05 ns) | +35 optimistic | 0 | |
| (d) corner | slow max | slow max | - | | same corner |

Path level, Vivado's 50 worst paths, clean ones only (`python3 flow/tmr_eval.py -k 50 rel:...`, build/tmr/eval_rel_k50.txt),
mean ps per path:

| design | paths | levels | total | routed nets | cells + site nets | setup + clock | share nets / cells / end |
|---|---|---|---|---|---|---|---|
| rv_soc ua_dxy s1 | 1 | 4.0 | +1319 | +928 | +497 | -106 | 70 / 38 / -8 % |
| bram cb2_cdi s1 | 8 | 9.5 | +1081 | +796 | +226 | +59 | 74 / 21 / 5 % |
| rv_big ua_dxy s1 | 1 | 6.0 | +1100 | +686 | +416 | -2 | 62 / 38 / 0 % |
| rv_mul ua_dxy s1 | 9 | 6.7 | +1569 | +1095 | +498 | -24 | 70 / 32 / -2 % |
| rv_soc ua_dxy s2 | 3 | 5.3 | +1343 | +885 | +486 | -27 | 66 / 36 / -2 % |
| bram ua_dxy s2 | 13 | 7.6 | +848 | +609 | +203 | +36 | 72 / 24 / 4 % |
| rv_mul ua_dxy s2 | 4 | 5.5 | +1848 | +1394 | +500 | -46 | 75 / 27 / -2 % |
| pooled | 39 | | +1221 | +871 | +341 | +9 | 71 / 28 / 1 % |

(Few of the 50 worst are clean; over the 200 worst: 309 clean paths, +956 mean, sd 405, never faster than Vivado.)
So: 71 % of the path gap is the routed-net constant, 28 % cell arcs (LUT 76 ps per level, the carry hop), the
endpoint / clock terms cancel (D setup pessimism against the missing skew and uncertainty).

### Root causes
1. Pin spread counted twice: the release LUT pin table (350, 330, 190, 160, 0, 0 on the permutation pips, patch
   0038) sits on top of the imux add (+413, patch 0037) that was fitted without a pin term and already held the
   mean pin delay. The fit below takes the imux pip back to 197 ps (prjxray's own 138 + 59) and gives the pins
   their whole spread (0 .. 492 ps).
2. LUT cell 0.200 ns is the mean of Vivado's 0.124 / 0.30 arc values (docs/drafts/nextpnr-cell-timing-cal.md
   "seems route-dependent"); the 0.30 is bookkeeping (trap 3), the hop is 0.124.
3. Small terms: carry hop 60 ps (three stub site pips), xMUX exit not distinguished, CE / S / R setup, no clock
   uncertainty, no skew.
4. Still in the release, not a cause of the numbers above: after fixup_routing a LUT input sits on its physical pin,
   whose site wire the route never reached, so Context::getNetinfoRouteDelay returns the placement ESTIMATE: the
   SDF's INTERCONNECT to a LUT input is 392 ps below the routed delay on average on rv_soc s1 (3770 of 5702 LUT
   inputs differ; other sinks 0 of 3595). The timer's Fmax is computed before fixup_routing and is not affected.
   Known as docs/drafts/nextpnr-lut-perm-timing.md (opt-in, never released; the 0037 fit used its SDF). This work
   reads the routed delays from `-o arc-dump` and fixes the query itself (no pip rebound).

## Step 2: changes (offline model build/tmr/model_b.json, inputs build/tmr/cal2 = docs/drafts/timer-cal2)
`python3 flow/tmr_fit.py rel --drop site,clb_lut,unclassed,clb_x,clb_we,clb_sr,out_direct --train rrt2:rv_soc_p5_ua_dxy_s1_full_exact rrt2:bram_p5_cb2_cdi_s1_full_exact exact:rv_big_p5_ua_dxy_s1_full_exact exact:rv_mul_p5_ua_dxy_dq_s1_full_exact --test <seed 2 of the four> --by --out build/tmr/model_b.json`
(24123 training sinks; lower bound per class = no pip below zero; A6 and bounce sit on their bound):

| class (regex on the pip's destination wire) | release add | fitted change | new add | resulting pip delay |
|---|---|---|---|---|
| imux | +413 | -354 | +59 (+15 guard = 74) | 138 -> 197 (+15) |
| byp | +98 | -158 | -60 (+15 guard = -44) | 179 -> 119 (+15) |
| ctrl (FAN / CTRL) | +280 | -185 | +95 (+15 guard = 110) | 179 / 189 -> 274 / 284 (+15) |
| single / double / quad / hex / long | +22 / +30 / +26 / +26 / +30 | -7 / -5 / +17 / +14 / +17 | +15 / +25 / +43 / +40 / +47 | |
| bounce / hard_out / bram_in | +5 / -10 / -44 | -5 / +20 / +13 | 0 / +10 / -31 | |
| out_q (LOGIC_OUTS0-7), new | - | +13 | +13 | |
| out_mux (LOGIC_OUTS16-23), new | - | +146 | +146 | the xMUX exit penalty (router agent: 0.2 ns) |
| clb_ce (pin CE), new | - | +121 | +121 | |
| clb_site_out | -56 | dropped | - | it only ever acted on the LUT route-through pips (124 -> 68) |
| LUT pin A1..A6 (--lut-pin-delay) | 350, 330, 190, 160, 0, 0 | +122, +122, +123, +72, +68, -20 | 472, 452, 313, 232, 68, -20 | |

Cells (cell-timing JSON): LUT O6 200 -> 124, O5 228 -> 150, FF CE setup 169 -> 16, SR setup 100 -> 335, new site-pip
class SITE_CARRY = 0 (generator: the three stub pips of the COUT -> CIN hop). Timer: Vivado's default system jitter
0.05 ns = 35 ps uncertainty on constrained clocks (`-o system-jitter`), routed delay of LUT inputs after
fixup_routing (root cause 4). Guard: +15 ps on imux / byp / ctrl (one per routed arc) so that the bias stays positive.
NOT changed: D setup / site nets (the remaining endpoint pessimism covers the unmodelled skew), FF clock-to-Q per
bel, carry S / DI arcs, block RAM, DSP, tap load.

Net arcs on held-out runs (seed 2, old imports, sinks on accepted nets), ours - Vivado before -> after (no guard):

| run | sinks | mean | sd | MAE | ours faster | faster by > 100 ps |
|---|---|---|---|---|---|---|
| rv_soc s2 | 5895 | +204 -> -4 | 139 -> 116 | 211 -> 71 | 6 -> 53 % | 12.3 % |
| bram s2 | 3871 | +263 -> +24 | 237 -> 239 | 266 -> 81 | 1 -> 48 % | 5.2 % |
| rv_big s2 | 7777 | +205 -> 0 | 170 -> 153 | 219 -> 82 | 8 -> 48 % | 12.9 % |
| rv_mul s2 | 7562 | +211 -> +3 | 146 -> 124 | 218 -> 75 | 6 -> 47 % | 13.1 % |
| pooled | 25105 | +216 -> +3 | 170 -> 155 | 224 -> 77 | 6 -> 49 % | 11.6 % |

By sink after the fit: LUT A1..A6 -3 / -11 / +6 / -14 / +1 / +33, D via AX +1, CE +7, SR +60, block RAM +89,
carry DI +53, LUT RAM -68; by driver: xQ -18, direct +31, xMUX +23, hard -1. What is left (sd 155) is not explained
by the classes: after the fit low-fanout arcs are +37, fanout >= 9 arcs -25, 1-pip arcs +31, 6-pip arcs -11. A tap
load term (other pips of the net on the arc's wires: +12 hex, +17 xQ output, +34 quad ps per tap) takes MAE 77 -> 70
only and is not in the draft (it needs the RC part of the pip model, not a class constant).

## Step 3: validation (generated chipdb build/tmr/chipdb-cal2, sha256 59914138..., patched binary; tag cal2)
Checks (`python3 flow/tmr_check.py build/tmr/model_b.json 15 hft_tick_p4_cb_all2_s3_exact`): the replay on the
generated chipdb equals the offline model arc by arc (54440 arcs, mean +0.45, max 4 ps); SDF INTERCONNECT - routed
delay on LUT inputs: release 18537 of 35497 differ (mean -322 ps), patched 0; nextpnr's Fmax = Python STA + 35 ps
uncertainty. No-op: the patched generator with the release inputs gives build/tmr/chipdb-ref, byte-identical to
build/chipdb-rcal-a6pd-cdi (sha256 b0e4dc65...). All 12 + 37 replays reproduce placement and routing.

### Held-out runs, same routes (`python3 flow/tmr_eval.py -k 200 [--model build/tmr/model_unc.json] <tag>:<root>:<name> ...`;
build/tmr/eval_heldout_{rel,cal2}.txt; model_unc only adds the 35 ps uncertainty that nextpnr itself applies)
Clean paths of Vivado's 200 worst per run; ours - Vivado, ps; release timing -> cal2:

| run | import | Fmax ours | Fmax Vivado | ours / Vivado | clean paths | along Vivado's path mean / sd / MAE | our endpoint arrival mean | ours faster (endpoints) | worst |
|---|---|---|---|---|---|---|---|---|---|
| bram cb2_cdi s1 | completed, route dump | 122.4 -> 138.2 | 140.3 | 0.872 -> 0.985 | 54 | +791 / 192 / 791 -> +91 / 61 / 101 | +891 -> +132 | 0 -> 4 % | +250 -> -128 |
| rv_soc ua_dxy s2 | old | 95.6 -> 103.0 | 105.1 | 0.910 -> 0.980 | 60 | +865 / 453 / 865 -> -56 / 141 / 98 | +1025 -> -1 | 0 -> 53 % | +244 -> -618 |
| bram ua_dxy s2 | old | 128.0 -> 145.7 | 144.5 | 0.886 -> 1.009 | 79 | +747 / 172 / 747 -> +59 / 82 / 77 | +883 -> +122 | 0 -> 3 % | +182 -> -256 |
| rv_big ua_dxy s2 | old | 79.0 -> 91.9 | 95.6 | 0.826 -> 0.962 | 14 | +1518 / 478 / 1518 -> +247 / 242 / 264 | +1525 -> +260 | 0 -> 7 % | +409 -> -121 |
| rv_mul ua_dxy s2 | old | 96.2 -> 107.2 | 109.9 | 0.875 -> 0.975 | 22 | +1490 / 478 / 1490 -> -87 / 218 / 187 | +1508 -> -84 | 0 -> 55 % | +729 -> -677 |
| pooled | | | | | 229 | +907 / 420 / 907 -> +34 / 154 / 110 | +1021 -> +81 | 0 -> 21 % (mean of those -119) | -677 |

"old" imports: Vivado's Fmax is high (it estimates the refused nets), so ours / Vivado is a lower bound there.
Optimism: along Vivado's own worst paths ours is now shorter on 37 % (by 103 ps on average); at the endpoint (what a
slack report shows) on 21 % (by 119 ps on average, worst 677 ps = 7 % of that path); the mean bias is +34 / +81 ps
pessimistic. Without the 15 ps guard: -7 / +39 ps, 45 % / 34 %; with 25 ps: +70 / +118, 20 % / 14 %.
Seed-1 runs (the fit's training arcs; paths are not fitted): bram ua_dxy s1 +923 -> +93 (135 paths), rv_big s1
+1022 -> -140 (45), rv_mul s1 +1097 -> +32 (20), rv_soc s1 +1319 -> -130 (15, one path family ending on CE).

The other direction, OUR 200 worst endpoints' critical paths (what the timing-driven placer and router look at),
net part only, paths with every routed arc on our pips (`--ourpaths 200`), ours - Vivado's per-sink net delays:

| run | paths rel / cal2 | per path, release timing: mean / sd | per arc | per path, cal2: mean / sd | per arc | cal2 nets faster than Vivado |
|---|---|---|---|---|---|---|
| bram cb2_cdi s1 | 129 / 57 | +514 / 98 | +257 | +44 / 50 | +22 | 2 % |
| rv_soc ua_dxy s2 | 16 / 29 | +998 / 239 | +222 | +76 / 52 | +18 | 3 % |
| bram ua_dxy s2 | 140 / 111 | +496 / 59 | +250 | +9 / 58 | +4 | 45 % |
| rv_big ua_dxy s2 | 11 / 11 | +2026 / 655 | +384 | +586 / 327 | +124 | 0 % |
| rv_mul ua_dxy s2 | 18 / 9 | +1796 / 261 | +302 | +104 / 91 | +19 | 0 % |
| pooled | 314 / 217 | +657 / 440 | | +60 / 155 | | 24 % (mean of those -43 ps) |

### hft_tick (a design the fit has not seen; cb_all2 seed 1, 4 ns; completed full import of this task)
Run hft_tick_p4_cb_all2_s1_tmrf_exact (build/tmr on the Windows side; set_routes 23 min for 7896 nets, the
net-delay dump 23 min, route dump 9 min; the cell-arc dump was still running at 01:45). Numbers below: every sink
verified against the route dump (`python3 flow/tmr_cmp.py <tag> tmr hft_tick_p4_cb_all2_s1_tmrf_exact`,
`python3 flow/tmr_eval.py -k 10 --ourpaths 4000 <tag>:tmr:<name>`).
- The completed import's Fmax is useless here: wns -10.746 ns on a net Vivado routed itself around our fixed
  routes (net delay 14.1 ns, logic 0.5 ns). 1688 of 7896 nets were refused in pass 1, 637 ended Vivado-routed, 163
  were unfixed for blocking, and 2300 sinks on ACCEPTED nets have another route in the dump (on those ours - Vivado
  is -314 ps, sd 601); none of Vivado's 200 worst paths is clean. A completed full import does not give the
  bitstream's Fmax on a design this size; only per-sink and clean-path comparisons mean anything.
- Routed sinks verified on our pips: 20971 of 27135 (77 %). ours - Vivado: release timing +229 ps (sd 129, median
  +261) -> cal2 +17 ps (sd 95, median +44, p10 -67, p90 +85); the 15 ps guard is in the +17.

  | class | n | release timing mean (sd) | cal2 mean (sd), includes the 15 ps guard |
  |---|---|---|---|
  | LUT A1 / A2 / A3 | 2794 / 2714 / 3305 | +193 (114) / +201 (100) / +224 (98) | +8 (108) / +12 (89) / +35 (87) |
  | LUT A4 / A5 / A6 | 3749 / 4156 / 2201 | +256 (101) / +263 (97) / +352 (112) | +19 (84) / +25 (76) / +24 (102) |
  | FF D via AX / CE / S-R | 798 / 824 / 405 | +132 (143) / +8 (131) / +68 (165) | +7 (123) / -15 (129) / -73 (122) |
  | driver xQ / direct / xMUX | 13933 / 3265 / 3771 | +269 (91) / +209 (176) / +97 (105) | +32 (76) / -22 (154) / -3 (78) |

  The class constants carry over to the unseen design (LUT pins +8 .. +35 with the guard). Two classes end up
  optimistic here: S / R pins (-73; on the fitted designs +60) and direct-output arcs (-22).
- Net delay along OUR worst endpoints' critical paths (4000 endpoints, the clean ones): release timing 336 paths,
  +763 ps per path (sd 396, +217 per arc, never faster than Vivado) -> cal2 326 paths, +25 ps per path (sd 160, +8
  per arc), faster than Vivado on 30 % (by 164 ps on average, worst 384 ps).
- nextpnr's own Fmax on the three hft_tick seeds, same routes: builds' reports 85.08 / 86.40 / 87.34 MHz, release
  timing with DI arcs 83.58 / 85.79 / 85.77, cal2 94.73 / 100.05 / 98.74. Vivado's exact import (Vivado ROUTES the
  placement, so not the same routes) reads 109.3 / 110.6 / 112.6 MHz (docs/wip/hft-bench.md); a same-route Vivado
  Fmax does not exist for hft_tick (previous point). What can be said: the timer's pessimism accounted for 10-14 %
  of the 22-25 % the task started from on this design; the remaining 10-14 % between our routing under the
  recalibrated timer and Vivado's routing under Vivado's timer is not separable here into routing loss and
  residual timer error (on rv_soc s1 the routing loss is 2.5 %: exact 115.2, completed full import 112.3 MHz).

### Fmax and rank correlation over 37 full imports (4 designs, variants ua_dxy / cb2_cdi / pk_*, seeds 1-3)
`python3 flow/tmr_base.py --only build/tmr/rank_names.txt [--replay rel|cal2]`; nextpnr on the same routes against
Vivado's old full import. Two "before" columns: the builds' own reports (mostly the chipdb without CARRY4 DI arcs,
what the baseline table above shows) and the release timing replayed with the same binary (tag rel = with patch
0040's DI arcs), which is the fair one:

| design | runs | ours / Vivado: own report | release timing | cal2 (min..max) | Spearman: own report | release timing | cal2 | Pearson: own / release / cal2 |
|---|---|---|---|---|---|---|---|---|
| bram | 12 | 0.875 | 0.855 (0.838..0.886) | 0.985 (0.948..1.046) | 0.73 | 0.94 | 0.75 | 0.69 / 0.89 / 0.81 |
| rv_big | 7 | 0.908 | 0.837 (0.803..0.868) | 0.967 (0.953..0.990) | 0.00 | 0.93 | 0.96 | 0.24 / 0.96 / 0.99 |
| rv_mul | 8 | 0.855 | 0.837 (0.807..0.875) | 0.961 (0.909..0.975) | 0.54 | 0.73 | 0.93 | 0.62 / 0.63 / 0.81 |
| rv_soc | 10 | 0.861 | 0.843 (0.792..0.910) | 0.945 (0.909..0.988) | -0.49 | 0.24 | 0.63 | -0.26 / 0.25 / 0.80 |
| pooled (each design normalised to its mean) | 37 | | | | 0.20 | 0.72 | 0.83 | 0.32 / 0.73 / 0.86 |

Read honestly: most of the jump from the old baseline (0.20) is patch 0040 (the builds' own reports did not time the
carry DI arcs); against the release timing cal2 moves the pooled rank correlation 0.72 -> 0.83 and the level
0.84-0.86 -> 0.95-0.99. bram gets WORSE in rank (0.94 -> 0.75; one run, pk_ps7n s2, reads 141.0 against Vivado's
134.9: its 200 worst paths are unbiased, mean -14 ps, but Vivado's single worst is 0.36 ns longer than ours); bram's
critical paths are block RAM + carry chain, where the release timing was already consistent. Ours above Vivado on 2
of 37 (bram ua_dxy s2 +0.9 %, bram pk_ps7n s2 +4.6 %). 33 of the 37 are builds the fit has not seen (same four
designs).

### DFX rv_pr, release stack (the builds behind "`ofx dfx` stack = release stays opt-in"; nextpnr only)
build/rel0040/dfx/anc/seed{1,2,3}/rel41, re-timed on their own placement and routing
(`python3 build/tmr/dfx_retime_tmr.py build/tmr/dfx/<out> <chipdb> <config dir>...`, placement and routing
reproduced), 10 ns clock:

| seed | anchors xor / andn / add: release report -> cal2 | rot: release -> cal2 |
|---|---|---|
| 1 | 94.02 -> 107.19 MHz | 90.44 -> 106.75 |
| 2 | 89.57 -> 101.88 | 84.53 -> 97.75 (still below 100) |
| 3 | 94.82 -> 110.72 | 85.38 -> 101.91 |

(Vivado's timer read 112.6-120.1 MHz on such placements with its own routing; the same-route Vivado number of a DFX
build does not exist: a full import of a DFX configuration is not set up. Control: seed 1 xor on the release-timing
chipdb with the patched binary 93.71 = 94.02 with the 35 ps uncertainty.)

### Build change (nextpnr only; `python3 flow/tmr_build.py run <tag> <chipdb> build/qor/oxc7/ua_dxy/<d>_p5/s1 --run`, `cmp rel cal2`)
The same command (cb_all2 = ua_dxy, seed 1) with the tmr binary on the release-timing chipdb and on cal2, each
result then timed with both chipdbs (`flow/tmr_replay.py xcal2 / xrel` on build/tmr/pnr/<tag>/<name>), MHz:

| design | built rel, timed rel | built rel, timed cal2 | built cal2, timed cal2 | built cal2, timed rel | cal2 build vs rel build (cal2 timer / rel timer) | cells on the same bel | nets with identical pips |
|---|---|---|---|---|---|---|---|
| rv_soc | 93.89 | 107.64 | 121.92 | 95.23 | +13.3 % / +1.4 % | 1 % | 17 % |
| bram | 121.91 | 138.24 | 143.80 | 125.64 | +4.0 % / +3.1 % | 1 % | 45 % |
| rv_mul | 93.64 | 107.48 | 116.69 | 100.10 | +8.6 % / +6.9 % | 1 % | 19 % |

The builds are different placements altogether (mean cell move 12-26 site units), as with any change of the timing
data; one seed, so the +1..+7 % under the OLD timer is within seed noise and only says the new data does not hurt.
The variant constants fitted on the old delays (`-o static-delay=816,40,40,18,18`, sa-refine site / tile / alpha /
beta) were NOT re-tuned. QoR under Vivado's timer is not measured (no Vivado runs spent on it); commands:
1. register a place_bench variant = cb_all2 with `chipdb` build/tmr/chipdb-cal2/chipdb-xc7a50t.bin and binary
   build/nextpnr-build/tmr (copy of flow/place_bench.py's cb_all2 entry; e.g. `tm_cal2`), seeds 1-3 of the four
   designs + hft_tick: `python3 flow/place_bench.py --designs rv_soc bram rv_big --variants tm_cal2 --seeds 1 2 3 --run`
   (rv_mul: `tm_cal2_dq`; hft_tick: `python3 flow/hft_bench.py ...` as docs/wip/hft-bench.md)
2. `python3 flow/exact_src.py <design> tm_cal2 <seed> --run` (fresh names: the xroute export cache), then the exact
   import `SRC=$W/designs/exact RTE_OUT=$W/build/exact RTE_ROUTE_DUMP=0 bash flow/rte_dump_vivado.sh --run <name>_exact`
   and the completed full import `bash build/tmr/mkfull.sh <name>; bash flow/tmr_vq.sh q <name>_tmrf_exact`
3. compare with cb_all2 on the same seeds (`python3 flow/pk_cmp.py tm_cal2`, `python3 flow/tmr_eval.py ...`).

## Resume commands
- build: `bash build/nextpnr-build/tmr_build.sh`; source edits `python3 build/tmr/patch_cal2.py` (idempotent; the
  worktree already has them) = docs/drafts/nextpnr-timer-cal2.patch
- fit: the tmr_fit command in step 2; inputs + chipdb: `python3 flow/tmr_mkcal.py build/tmr/model_b.json build/tmr/cal2 --guard 15;
  bash build/tmr/gen.sh build/tmr/chipdb-cal2 build/tmr/cal2` (gen.sh skips an existing chipdb; needs 4.5 GB free)
- replay: `python3 flow/tmr_replay.py <tag> <chipdb.bin> <name>_full_exact ... --run` (tags rel / cal2 exist for the 12
  base runs and the 37 of build/tmr/rank_names.txt)
- tables: `python3 flow/tmr_eval.py -k 200 --ourpaths 200 rel:exact:<name>_full_exact ...` (cal2: add
  `--model build/tmr/model_unc.json`, which is only the 35 ps uncertainty nextpnr applies itself),
  `python3 flow/tmr_cmp.py <tag> <root> <names>`, `python3 flow/tmr_vcells.py <tag> <root> <names>`,
  `python3 flow/tmr_base.py --only build/tmr/rank_names.txt --replay cal2`, `python3 flow/tmr_check.py build/tmr/model_b.json 15 <name>`
- after the Vivado runs (each name with a status.txt under build/tmr on the Windows side):
  `python3 flow/tmr_eval.py -k 200 --ourpaths 200 rel:tmr:<name>` and the same with `cal2:tmr:<name> --model build/tmr/model_unc.json`
  (hft_tick s2, rv_big s2, rv_mul s2: the rel / cal2 replays exist), `python3 flow/tmr_cmp.py cal2 tmr <name>`,
  `python3 flow/tmr_cellarcs.py <name>`; a refit with them as test sets: add `--test tmr:<name>` to the tmr_fit command
- Vivado worker: `setsid nohup bash flow/tmr_vq.sh a <names> > build/tmr/vq_a.out 2>&1 &` (skips finished names;
  a stopped run leaves build/tmr/claims/<name>: remove it). Do not start new Vivado names without a fresh budget.
- DFX re-timing: `python3 build/tmr/dfx_retime_tmr.py build/tmr/dfx/<out> <chipdb.bin> build/rel0040/dfx/anc/seed<N>/rel41/<config>`
  (one out directory per seed: the replay caches by configuration name)
