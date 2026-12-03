# WIP: adopting the post-route critical re-route (rrb agent, 2026-11-11)

RELEASED 2026-11-11 as nextpnr patch 0047 (docs/wip/release-0047.md): this draft
(docs/drafts/nextpnr-router-reroute.patch) + `critRerouteKeepGain` (default 0) - `outmuxMain`; `ofx` default
`[build] crit_reroute` (not in DFX builds). On the crp + repair stack: +4.3 % (t 3.4, 9 certified pairs).

VERDICT: READY FOR THE RELEASE REGRESSION (coordinator schedules). The final candidate (`--router2-opt
critReroute=3`, patch docs/drafts/nextpnr-router-reroute.patch, on 0046 and on 0045) passes the acceptance rule on the faithful
full import: certified pairs mean +5.1 % Fmax (sd 4.9, t 3.1, n 9 of 12), every design at or above base on its seed
mean (rv_soc +6.6 % n 2, bram +8.4 % n 3, rv_big +1.5 % n 3, rv_mul +3.1 % n 1). Option off = installed 0045 binary
(FASM 5 / 5); deterministic; rv_soc firmware 11 / 11 seeds 1-3; DFX anchor flow pr_check 6 / 6, no partition route
outside its region, native_check 20 / 0. Open: run time over 10 s on hft_tick and some seed-2 runs under today's
machine load (2.2-2.9 M search steps; budget lever below); only 9 of 12 pairs certifiable (rv_soc s2 base, rv_mul s2
variant, rv_mul s3 base); xMUX extra sweep inconclusive (default 40 kept).

## State (keep current)
- Patch: `docs/drafts/nextpnr-router-reroute.patch` = commit c6c861e9 on branch `rrb46` (worktree
  `build/src/nextpnr-rrb46`): one commit on 0001-0046 (another agent was installing 0046 crit-bel-repair at the end
  of this run: TREE fc8d270e -> bf01e773, uncommitted in the repo then; `git am` of 0046 on d3353876 gives exactly
  bf01e773, the cherry-pick was clean, tree after it 4e38495f). The same change on 0045 is commit 2053741a on branch
  `rra` (worktree `build/src/nextpnr-rra`, tree c5f5c967); the patch file applies to both (`git apply --check` on
  `build/src/nextpnr-c2rel` = 0045 too; identical +/- lines). Measured binary `build/rrb/bin/nextpnr-rrb6` (0045
  base); `nextpnr-rrb7` = commit 2053741a (comments only differ); `nextpnr-rrb8` = commit c6c861e9 (0046 base).
- 0046 rebase proof (seed 1, 5 designs): with the pass (rrb46_fin, binary rrb8) FASM = rrb_fin (0045 base, the measured runs) 5 / 5 IDENTICAL; option off
  (rrb46_noop) = pcr_rel45 (installed 0045 binary) and = pcr46_c2 (the 0046 candidate binary, no options) 5 / 5 each.
  So every measurement below carries over to the 0046 base unchanged.
- Usage: `--router2-opt critReroute=3` (off by default; every other setting has its measured default, below).
- Not touched: install/patches, ofx defaults, the release regression. Nothing pushed.
- Bench wrapper `flow/rrb_bench.py` (variants rrb_*; rv_mul `<v>_dq`, hft_tick `--periods 4`). Paired base =
  `sk_crp` (cal2 chipdb build/tmr/chipdb-cal2 + crp=8 = the release default build); `rrb_noopc` gives its FASM on all
  5 designs x 3 seeds (15 / 15 IDENTICAL).
- Scratch: build/rrb (scripts, logs, binaries, import queue). The previous agent's partial work (build/rra,
  flow/rra_bench.py, rra* runs) was reused for the source (its uncommitted worktree diff was sound and built) and
  otherwise left as is.

## What changed against the draft measured as "rrt-run3"
1. Rebased: one commit on d3353876 (= 0045 release tree). With the option off, FASM = the installed 0045 binary
   (`build/pcr/bin/nextpnr-rel45`, sha 12ddeecf, run pcr_rel45) on rv_soc, bram, rv_big, rv_mul, hft_tick seed 1:
   5 / 5 IDENTICAL (rrb3 and the final rrb6, runs rrb_noop / rrb_fnoop). With crp=8: = sk_crp, 15 / 15.
2. Run time bounded, all deterministic (no wall clock in any decision):
   - exact A* lower bound: a backward shortest-delay search from the sink over the pips in the box, stopped after
     `critRerouteBack` (256) settled wires; settled wires get their exact remaining delay, all others the smallest
     key left in the backward queue. Admissible, so the result is the same shortest route (same moves and gain sums
     as plain Dijkstra; FASM may differ on ties: 8 lines on rv_soc). rv_soc s1: 1.97 M -> 0.75 M search steps.
     A Manhattan-distance bound is NOT admissible on the xc7 chipdb (a wire's location is one tile of a node that
     spans up to 18; the least delay per tile over all pips is 0); it is kept as an off-by-default estimate
     (`critRerouteLb`, ps per tile) and lost 2-3 of ~85 improvements at 20 ps/tile (previous agent's runs).
   - search box: source / sink box + `critRerouteMargin` (3) tiles, widened to cover the connection's old route
     (`critRerouteBoxRoute`, 1). Margin 2 or 3 alone lost bram's whole gain (block-RAM nets need a wider box), margin 6
     costs 2x the steps; margin 3 + old-route box keeps every gain of margin 6 / the draft search.
   - budget `critRerouteBudget` (3 000 000 search steps for the pass; the search that exhausts it fails, its
     connection keeps the old route, no further connection is tried); `critRerouteRetry` 0 (a connection searched
     before is skipped while its net is unchanged).
3. xMUX exit charge: `-o reroute-outmux-delay=PS` is now an EXTRA on top of the chipdb (the draft topped the site
   pip up to a total, which on cal2 would double-count: cal2 already charges the xMUX exit 146 ps in route class
   out_mux + 20 ps site pip = 166 ps). Default 40 (166 + 40 ~ Vivado's 190-210). Sweep below.
4. CE / SR shared-pin groups kept (one arc stands for the group, with the group's worst slack).
5. New: `critRerouteNoSplit` (1): a re-routed connection keeps the site exit its net already uses. Without it the
   pass newly splits 6LUT outputs over both pins (nextpnr count rv_soc 9 -> 16, rv_big 19 -> 23, rv_mul 23 -> 30,
   hft 53 -> 66), which makes the faithful import uncertifiable more often; with it never more (9 -> 9, 1 -> 1,
   19 -> 19, 23 -> 22, 49 -> 46) at the same own-timer Fmax. The pass logs the count before / after.
6. New, experiment only: `--router2-opt outmuxMain=1` charges the same extra in the main routing (see "Output pin").

## Run time per setting (seed 1, nextpnr side; xMUX extra 40)
Search steps (M = million wires taken off a queue, deterministic) / pass seconds (wall clock, machine at load
9-17 from other agents: seconds are NOT comparable between rows) / own cal2 timer Fmax gain over sk_crp.
| setting | rv_soc | bram | rv_big | rv_mul | hft_tick |
|---|---|---|---|---|---|
| draft search (margin 6, Dijkstra, no budget, retry) rrb_d0 | 12.7 M / 80 s / +12.6 % | 7.9 M / 50 s / +8.4 % | 9.0 M / 59 s / +1.4 % | 13.9 M / 76 s / +0.9 % | 15.2 M / 98 s / +4.7 % |
| margin 6 + bound rrb_m6 | 2.06 / 15 / +12.6 | 2.23 / 20 / +8.4 | 1.04 / 8 / +1.4 | 1.93 / 13 / +0.9 | 3.00 (budget) / 25 / +4.7 |
| margin 3 + bound rrb_m3 | 0.98 / 4.5 / +12.6 | 1.26 / 7.4 / 0.0 | 0.53 / 3.0 / +1.4 | 1.05 / 5.0 / +0.9 | 2.24 / 13 / +4.7 |
| margin 2 + bound rrb_x40 | 0.75 / 5.0 / +12.6 | 0.60 / 7.8 / 0.0 | 0.33 / 2.2 / +0.1 | 0.80 / 3.0 / +0.9 | 1.68 / 11 / +4.7 |
| margin 2 + old-route box (+noSplit) rrb_br2 | 0.84 / 3.4 / +13.0 | 1.02 / 5.8 / +8.4 | 0.36 / 1.7 / +0.1 | 0.98 / 3.7 / +0.9 | 1.85 / 12 / +4.7 |
| **final: margin 3 + old-route box + noSplit rrb_fin** | **1.06 / 5.2 / +13.0** | **1.34 / 9.1 / +8.4** | **0.54 / 4.0 / +1.4** | **1.22 / 5.9 / +0.9** | **2.38 / 18 / +4.7** |
| margin 4 / 6 + noSplit rrb_n4 / rrb_n6 | 1.19 / 1.98 | 1.63 / 2.23 | 0.66 / 1.03 | 1.36 / 1.91 | 2.83 / 3.00 |
| final with budget 0.5 M rrb_b05 (margin 2) | 0.50 / 2.5 / +12.6 | 0.50 / 3.7 / 0.0 | 0.33 / 1.8 / +0.1 | 0.50 / 2.5 / +0.9 | 0.50 / 3.8 / +4.7 |
| budget 0.2 M rrb_b02 (margin 2) | 0.20 / 1.1 / +3.0 | 0.20 / 1.3 / 0.0 | 0.20 / 1.4 / +0.1 | 0.20 / 1.1 / +0.9 | 0.20 / 1.7 / +4.7 |
Final, seeds 2 / 3 (steps, s): rv_soc 0.98 / 0.76 M (6.4 / 3.9 s), bram 0.49 / 0.39 (2.9 / 2.5), rv_big 1.71 / 0.93
(19.6 / 7.4), rv_mul 2.27 / 2.17 (17.1 / 11.3), hft_tick 2.89 / 2.43 (24 / 18). The draft pass took 35-95 s.
Target "under 10 s added": met on the four Vivado designs at seed 1 under load; NOT met under this load for hft_tick
(13-24 s) and rv_big / rv_mul seed 2 (17-20 s). The step rate under load was 0.1-0.25 M/s; on an idle machine
(inferred, not measured) ~0.3 M/s would put every run but hft_tick under 10 s. A tighter budget (0.5 M) keeps the
own-timer gain everywhere except bram (whose gain needs ~1.3 M) - the lever if build time matters more.

## xMUX extra sweep (seed 1, margin 2 without noSplit; faithful import, Vivado timer; base sk_crp)
| extra | rv_soc (base 104.8) | rv_big (base 98.4) | own timer rv_soc / bram / rv_big / rv_mul / hft |
|---|---|---|---|
| 0 | 119.0 (+13.6 %) | 98.2 (-0.2 %) | +13.0 / 0 / +0.1 / +1.3 / +5.0 |
| 40 | 116.4 (+11.1 %) | 98.2 (-0.2 %) | +12.6 / 0 / +0.1 / +0.9 / +4.7 |
| 120 | 119.3 (+13.9 %) | not imported | +12.6 / 0 / +0.1 / +0.9 / +4.7 |
| 240 | 119.3 (+13.9 %) | not imported | +12.6 / 0 / +0.1 / +0.9 / +2.9 |
Reading: no value is better on more than one pair; the spread (2.8 % on rv_soc) is one path, rv_big is flat, the
own timer is flat except hft_tick at 240 (-1.8 %). Cut to rv_soc / rv_big: Vivado imports took 7-20 min each with
other agents' queues (bram / rv_mul sweep imports dropped). Default kept at 40 (the measured cal2-vs-Vivado gap,
166 vs 190-210 ps); the sweep neither supports nor refutes it. Final runs use 40. (rv_big 120 / 240 not imported:
my clean-up of routed JSONs removed the files the import's source step links to - clean only after importing.)
Timer agent's note: with its skew table and in-slice D-pin correction, per-exit xMUX site-pip values of 41-62 ps no
longer hurt bram accuracy (docs/drafts/nextpnr-timer-skew-fanout.patch, not adopted); consistent with 40 here.

## Certified pairs (final candidate rrb_fin vs sk_crp, same seed; faithful full import)
`python3 build/rrb/cmp.py rrb_fin` (base sk_crp; base and variant share the first route: rrb_noopc = sk_crp FASM on
all 15 runs). Verdicts re-judged with flow/fimp_cmp.verdict; "merged" = flow/fimp_merge.py of the import with its
FIMP_SPLIT=xmux complement (tag rrbfimpa1; for the base, rv_mul s3's complement ran under the FASM-identical
rrb_noopc name because sk_crp's routed JSONs had been cleaned up by their owner).
| design seed | base sk_crp (MHz, import) | rrb_fin | gain |
|---|---|---|---|
| rv_soc s1 | 104.8 (FAITHFUL_FMAX) | 119.0 (FAITHFUL_FMAX) | +13.6 % |
| rv_soc s2 | not certified (INVALID_FMAX, merge INVALID) | not imported (base uncertifiable) | - |
| rv_soc s3 | 128.0 (merged) | 127.6 (merged) | -0.3 % |
| bram s1 | 131.4 (FAITHFUL_FMAX) | 143.5 (FAITHFUL_FMAX) | +9.2 % |
| bram s2 | 142.5 (FAITHFUL_FMAX) | 151.0 (FAITHFUL_FMAX) | +5.9 % |
| bram s3 | 133.1 (FAITHFUL) | 146.6 (FAITHFUL) | +10.1 % |
| rv_big s1 | 98.4 (FAITHFUL_FMAX) | 97.8 (FAITHFUL_FMAX) | -0.6 % |
| rv_big s2 | 101.3 (FAITHFUL_FMAX) | 103.6 (FAITHFUL_FMAX) | +2.2 % |
| rv_big s3 | 96.2 (FAITHFUL_FMAX) | 99.0 (FAITHFUL_FMAX) | +2.9 % |
| rv_mul s1 | 120.6 (merged) | 124.3 (merged) | +3.1 % |
| rv_mul s2 | 117.5 (FAITHFUL_FMAX) | not certified (INVALID_FMAX, merge INVALID) | - |
| rv_mul s3 | not certified (INVALID_FMAX; complement INVALID) | 121.1 (FAITHFUL_FMAX) | - |
**Mean +5.12 %, sd 4.91, t 3.1, n 9 of 12 pairs certified; seed means rv_soc +6.6 (n 2), bram +8.4 (n 3), rv_big +1.5
(n 3), rv_mul +3.1 (n 1). Acceptance rule met.** (Uncertified raw values, NOT results: rv_soc s2 base 115.9; rv_mul
s2 variant 128.1, s3 base 120.5.) The two bram s1 imports were repeated with per-sink delays (tag rrbfimpd1): the
same WNS to the ps (-2.610 / -1.970).
For comparison, the draft on the old base (rrtc_g3o24, cb2_cdi chipdb): +2.6 % on 7 certified pairs.

Secondary evidence (labelled; NOT certified): own cal2 timer, final vs base, all seeds (FASM-identical first
route, placements identical incl. hft_tick):
| design | s1 | s2 | s3 | mean |
|---|---|---|---|---|
| rv_soc | 104.7 -> 118.3 (+13.0 %) | 121.5 -> 123.9 (+2.0 %) | 127.2 -> 127.2 (0.0 %) | +5.0 % |
| bram | 135.9 -> 147.2 (+8.4 %) | 144.5 -> 148.7 (+2.9 %) | 142.4 -> 148.8 (+4.5 %) | +5.3 % |
| rv_big | 94.1 -> 95.4 (+1.4 %) | 100.9 -> 101.8 (+1.0 %) | 95.3 -> 95.6 (+0.3 %) | +0.9 % |
| rv_mul | 120.8 -> 121.9 (+0.9 %) | 118.8 -> 127.8 (+7.6 %) | 120.7 -> 120.7 (0.0 %) | +2.8 % |
| hft_tick | 105.6 -> 110.6 (+4.7 %) | 98.8 -> 106.8 (+8.1 %) | 100.3 -> 104.2 (+3.9 %) | +5.6 % |
The exact import with FIMP_ROUTES=0 is not applicable here (it discards our routes); the old exact import was not
used for this pass.

Where the pass can lose under Vivado (rv_big s1, -0.6 %): the worst path is the same in base and variant; one hop
(net `$abc$97307$aiger$o2826`, LUT1 -> LUT1, fo 2) went 1.260 -> 1.322 ns under Vivado although our timer rated
the new route faster. The pass picks the minimum under our model, so it prefers routes our model underestimates
(cal2 per-sink sd ~100 ps). A keep threshold (only keep a re-route that is faster by >= N ps) would trade some gain
for less of this; not built.

## Safety
- Determinism: rrb_fin vs rrb_finb (same command twice) FASM IDENTICAL on 5 / 5 designs (seed 1); also rrb_fin
  (defaults) = rrb_br3 (same values as options, binary rrb5) 5 / 5, rrb3 = rrb4 on 4 / 4 comparable designs.
- Found, not caused by this pass: hft_tick placement is not always reproducible. Run rrb4_x40 hft_tick s1 diverged
  at the static placer's first step (`initial steplen ... next steplen = 1.370914` against 1.375870 in 11 other runs
  of the same netlist / seed / placer options, incl. the same binary in rrb_ns), before routing. Rare (1 of 12),
  cause unknown (a threaded float reduction is a guess). Worth a look by whoever owns placer_static.
- rv_soc firmware bench (bitstream decode + test bench, flow/dpl_check.sh): rrb_fin seeds 1 / 2 / 3: 11 / 11 vectors
  each, 0 fails (also rrb_ns s1 11 / 11).
- DFX anchor flow rv_pr seed 1 with the pass on (build/rrb/dfx.sh, release stack + crp=8 + critReroute=3, installed
  tuned chipdb 795bcabe), final binary (build/rrb/bin/nextpnr-rrbF = rrb6): pr_check 6 / 6 STATIC IDENTICAL OUTSIDE
  REGION; RM pips outside the region 0 on all 5 builds (checks/pips_*.log); native_check 20 PASS / 0 FAIL (partials
  gate + CRC + simulated load, byteman, region2v SIM+PROVED). nextpnr Fmax unchanged against the release stack
  (xor_a = xor_n = andn_n = add_n 121.95, rot_n 103.38 MHz): the pass ran (xor_a static build 110 moves, 5.8 s) but
  the worst paths are not improvable there. Same result on a first try with the rrb4 binary (margin 2 + noSplit).
  Seeds 2-3 of the DFX flow not run.
- Partition safety by construction: arcs with a containment region or a partition pin, pre-routed arcs and clock
  nets are never re-routed; every hop passes router2's own hop_allowed_for_arc.

## Coordinator's additions
### Output-pin choice (direct vs xMUX) - code finding and experiment
- Not fixed by packing. A 6LUT's O6 reaches both exits through site pips in the routing graph: `xLUT_O6 -> x`
  (direct pin) and `xLUT_O6 -> xMUX` (site pip xOUTMUX.O6). The legality check in xilinx_place.cc (OUTMUX budget)
  counts only O5, carry O / CO and 5FF Q as claimants; O6 through the xMUX claims nothing, the router can use it
  whenever the pin is free. router2 chooses per ARC by cost (cal2: 166 ps for the xMUX exit), which is how split
  nets arise (two arcs of one net pick different exits).
- Experiment `outmuxMain=1` (main routing also charges the extra 40 ps): a new route draw, so its pairs carry the
  ~2.4 % per-pair router noise (docs/wip/full-import.md) and need ~20 pairs; only nextpnr-side numbers (seed 1),
  NOT Vivado-timed: own timer rv_soc +4.1 %, bram -0.7, rv_big +0.8, rv_mul +0.3, hft_tick -2.0 (rrb_mo); with the
  pass on top (rrb_mx) +14.6 / -0.7 / +0.9 / -0.1 / +4.0 (the pass alone: +13.0 / +8.4 / +1.4 / +0.9 / +4.7).
  Split nets after the main route: rv_soc 9 -> 12, bram 1 -> 1, rv_big 19 -> 11, rv_mul 23 -> 16, hft_tick 49 -> 45.
  Not adopted, not recommended on this evidence; the pass with noSplit is the form that does not add splits.
### bram: does our timer misprice block-RAM output nets? No.
`python3 build/rrb/bram_out.py bram_p5_cb2_cdi_s2_fimp1` (faithful import with per-sink delays; nextpnr replay of
the same routes, build/tmr/replay): ours - Vivado per sink on RAMB output nets, cal2 timing:
| driver | fanout | n | mean ours - Vivado | sd |
|---|---|---|---|---|
| RAMB DO | 1 | 32 | +38 ps | 48 |
| RAMB DO | 2-3 | 42 | 0 | 47 |
| RAMB DO | 4-7 | 1166 | -9 | 52 |
| other drivers | 1 / 2-3 / 4-7 / 8-15 / 16+ | 488 / 1341 / 140 / 94 / 806 | +36 / +53 / +61 / +66 / -54 | 56-189 |
Seed 1 the same (-8 ps at fanout 4-7, n 1166). The release timing (rel) was +227 ps on them (uniformly, like every
other net). So cal2 prices block-RAM outputs correctly (the timer agent found -6 to -16 ps independently); relative
to other nets they are ~50 ps cheaper (other nets carry the +15 ps guard per arc). The fanout-16+ class is the one
with a wide spread (sd 189-463 ps).

### bram: what our router does on block-RAM output connections
`python3 build/rrb/bram_detour.py bram_p5_cb2_cdi_s1_fimp1 bram_p5_cb2_cdi_s1_exact`: per sink, our route (faithful
import, Vivado timer) against Vivado's own route of the same placement (exact import with route dump, the only one
with a dump; cb2_cdi = carry-DI chipdb, same router), 1240 RAMB output sinks:
- On average equal: ours - Vivado mean +16 ps, median 0, sd 175. 753 sinks within +-100 ps, 206 faster than Vivado.
- The loss is a tail: 206 sinks +100..300 ps, 75 sinks (6 %) +300..+728 ps. Wires per sink in that tail (approximate
  classification by wire name): ours 2.3 doubles + 1.9 singles + 0.5 hex + 0.7 bounce, Vivado's 1.0 + 1.2 + 0.2 +
  0.1; i.e. detours of two to five extra short hops and bounces to reach the same pin (worst: DOBDO17 fo 5, 1612 ps
  with six doubles against Vivado's 884 ps with one double + one single). Long lines play no role.
- The tail sinks sit on the worst paths (bram's critical paths start at the RAMB outputs; the router note found 6 of
  60 connections carrying 91 % of the path loss there).
- Not congestion-forced and not the fixed output pins (same RAMB pin and placement as Vivado's route), as far as
  the pass shows: it routes only over free wires and finds the faster route. bram s1, final pass (dump
  `build/rrb/dump/bram_fin_s1/moves.tsv`, `python3 build/rrb/moves_by_driver.py`): 79 RAMB output connections
  searched, 38 moved, mean -168 ps (our timer); also 25 other connections moved, among them RAMB ADDR inputs
  (fanout 33-42 address nets) whose first route was 5.2-5.6 ns and becomes 0.7-1.0 ns - a router2 pathology on the
  RAMB36 U/L address pin pairs worth its own look. Before the old-route box, a 2-tile margin found none of the bram
  gain (0.0 %); the RAMB column needs the wider box. Vivado result of the pass on bram: +9.2 / +5.9 / +10.1 %
  (seeds 1-3, all certified).
- Per-sink Vivado delays of RAMB output connections, base vs final (bram s1, imports with delays, tag rrbfimpd1;
  `python3 build/rrb/ramb_pair.py bram_p5_rrb_noopc_s1_rrbfimpd1 bram_p5_rrb_fin_s1_rrbfimpd1
  build/qor/oxc7/rrb_fin/bram_p5/s1/qor_bram_routed.json`), sinks whose Vivado delay changed: RAMB inputs 50
  (4 much faster, mean of those -5.1 ns: the ADDR nets; 46 slower by +17 ps mean, max +27: load of the changed trees),
  cells fed by a RAMB output 148 (56 faster by -188 ps mean, up to -1116 ps; 92 slower by +9 ps mean, max +15),
  other 29 (mean -18 ps). So the pass recovers the RAMB-output tail where it matters, and its side effect on
  untouched sinks of the same nets is +9..+27 ps (Vivado charges tree load; our timer does not see it).
- Likely mechanism (from docs/wip/router-reroute.md, not re-measured here): route_arc() seeds the search with every
  wire of the net's tree near the sink at zero cost, so a fanout-4/5 RAMB output net branches its later sinks off an
  earlier sink's route instead of from the source. A fix in router2 itself (source-rooted cost for critical arcs)
  changes every route and needs the "route again" control; the pass fixes the critical ones after the fact.

## Resume commands
```bash
cd ~/open-dfx-xc7
pgrep -af "rrb/(qw|fin_job|chain|func|dfx)"          # what is running
cat build/rrb/queue.txt; tail build/rrb/fq.log         # import queue (two workers: build/rrb/qw.sh 1|2, line "STOP" ends them)
# restart a worker:  setsid nohup bash build/rrb/qw.sh 1 > build/rrb/qw1.out 2>&1 < /dev/null & sleep 5
python3 build/rrb/cmp.py rrb_fin                       # certified pairs vs sk_crp (single import, else rrbfimp1 + rrbfimpa1 merge)
python3 build/rrb/nptab.py 1 rrb_fin                   # nextpnr side: own timer, steps, seconds, split nets
python3 flow/rrb_bench.py --designs rv_soc --variants rrb_fin --seeds 1 --run   # a run (rv_mul: rrb_fin_dq)
bash build/rrb/func.sh rrb_fin 1                       # rv_soc firmware bench
bash build/rrb/dfx.sh 1                                # DFX anchor flow + native_check (binary build/rrb/bin/nextpnr-rrbF)
python3 build/rrb/bram_out.py bram_p5_cb2_cdi_s2_fimp1 # RAMB output nets, ours vs Vivado
```
Adoption (coordinator): add the patch as 0047 (after 0046; or 0046 if that is dropped) behind the release regression, then `--router2-opt critReroute=3` as an
ofx default; the measured runs are on the cal2 chipdb + crp=8 (release default build).
