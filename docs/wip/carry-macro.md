# WIP: carry chains as macros with their input / output stage (carry-macro agent, 2026-11-10)

## State (2026-11-11 03:50): see "Part 2: the high-fanout operand flip-flops" at the end
The carry-macro idea itself (part 1, below) was stopped after its measurement step: no macro prototype was built.
Part 2 follows the lead it produced. Done: diagnosis (the rv_mul operand registers are lost in global placement);
`-o hifo-pull` (global placer, one- and two-sided) loses rv_mul in every form and is dropped; sa-refine key
`crp=8` (critical-cell re-placement) is +1.8 % over 3 seeds x 5 designs with no design below cb_all2 = the
candidate, not yet through the full import. (2026-11-11 collected: crp=8 is release patch 0044, docs/wip/crp-adopt.md;
the group mode of crp on rv_mul got seed 1 only and is NOT adopted, see "crp group mode" at the end.)
rv_mul itself is not solved by any of it.

## Part 1 (closed): STOPPED after the measurement step. No macro prototype built.
Candidate mechanism (from the published literature: AMF-Placer 2.0, Liang et al., TCAD 2024, macro handling): place
and legalise a carry chain as one rigid shape that also holds the logic feeding it (LUTs / flip-flops that drive
the chain's S / DI inputs exclusively or nearly so) and the logic it drives (flip-flops / LUTs on O / CO), in the
chain's own slices or the adjacent column.

The brief's first step was to check on existing placements whether ours and Vivado's differ on exactly those cells.
They do not: the cells such a macro could absorb already sit as close to the chain in ours as in Vivado's (often
closer), and the chain hops that cost us Fmax on rv_mul are driven by fanout-28+ operand flip-flops, which no chain
macro can own. So the worktree `build/src/nextpnr-cmac` was NOT created and `flow/cmac_bench.py` does not exist.

## Method
`python3 flow/cmac_stat.py DESIGN SEED [--top 50]` compares N (cb_all2 = variant ua_dxy, exact-import source
place.txt + macros.txt) with V (cells.txt of the vref run: Vivado's own placement of the same netlist.edf).
Distances are Manhattan in slice coordinates; "same" = same slice, "adj" = |dx| <= 1 and |dy| <= 1, "far" = the rest.
- direct: drivers of CARRY4 S / DI. feeder: drivers of the inputs of the LUTs that drive S / DI (one level before
  the carry LUTs; nextpnr's feed-through LUT1s are carry LUTs here). load: cells on O / CO (CO[3] -> CI left out).
  excl = every sink of the feeding net is a carry LUT / carry of the same chain.
- worst paths: paths_noicap.txt + net_delays.txt of the Vivado runs (locked import, lock-free import "pknfree", vref).
Scratch helpers (build/ is ignored): build/cmac/hopdetail.py (chain entry / exit hops of the worst paths by driver
kind and fanout), build/cmac/hifo.py (flip-flop -> carry-LUT arcs by fanout), outputs build/cmac/stat_*.txt.

## Result 1: the macro-able cells are placed alike (seed 1; share same / adj / far, mean distance)
| class (rv_mul) | n | N = cb_all2 | V = Vivado |
|---|---|---|---|
| direct S, LUT | 602 | 100 / 0 / 0 %, 0.00 | 94 / 3 / 3 %, 0.29 |
| direct DI, LUT | 592 | 100 / 0 / 0 % | 100 / 0 / 0 % |
| load O -> flip-flop (all fanout 1) | 81 | 94 / 4 / 2 %, 0.15 | 91 / 9 / 0 %, 0.09 |
| load O -> LUT, fanout 1 | 420 | 1 / 31 / 68 %, 3.4 | 0 / 34 / 66 %, 5.7 |
| feeder LUT, fanout <= 4 | 172 | 0 / 19 / 81 %, 3.4 | 0 / 31 / 69 %, 2.9 |
| feeder flip-flop, fanout <= 4 | 299 | 26 / 11 / 63 %, 3.8 | 30 / 24 / 45 %, 3.4 |
| feeder excl flip-flop | 24 | 29 / 4 / 67 %, 4.5 | 79 / 17 / 4 %, 0.3 |
| feeder excl LUT | 22 | 0 / 50 / 50 %, 3.1 | 0 / 32 / 68 %, 3.3 |
| feeder, fanout > 4 (not macro-able) | 325 | 3 / 11 / 86 %, **11.3** | 3 / 17 / 80 %, **6.7** |

Same picture on the other designs: direct S / DI drivers 100 % in the slice (V 92-94 %), O -> flip-flop 94-100 %
same slice in both, O -> LUT fanout 1 same + adj rv_soc 31 / 33 %, rv_big 53 / 28 % (N / V; ours closer),
exclusive LUT feeders on bram (238) adj 68 / 43 %, mean 2.0 / 2.2 (ours closer). The packer already keeps the
carry LUTs and the O flip-flops in the chain's slices; the next ring is as near as Vivado puts it.
Only class where Vivado is clearly tighter: flip-flops feeding ONE chain exclusively (rv_mul 24 cells, rv_soc 2,
rv_big 2, bram 1). None of them is on a worst path.

## Result 2: where the chain paths lose (worst 200 paths, Vivado timer, rv_mul seed 1)
Chain paths are our worst class on rv_mul: lock-free import worst slack -2.641 ns through a chain against -1.813 ns
for the worst path without one (locked: -3.012 / -2.732, seed 2 -3.780 / -2.602, seed 3 -3.722 / -3.493); in
Vivado's placement the two classes are level (-1.282 / -1.247). The hops by driver (build/cmac/hopdetail.py):
| hop | N lock-free: hops, routed net, distance | V: hops, routed net, distance |
|---|---|---|
| flip-flop fanout > 12 -> carry LUT | 32, **1779 ps, 21.2** | 3, **590 ps, 3.0** |
| flip-flop fanout 2-4 -> carry LUT | 17, 644 ps, 2.0 (all adj) | 1, 583 ps, 1.0 |
| LUT fanout 1-4 -> carry LUT | 6, 605 ps, 3.3 | 12, 884 ps, 5.0 |
| carry O -> LUT, fanout 1 | 34, 782 ps, 2.8 | 13, 649 ps, 3.5 |
| carry O -> LUT, fanout 2-4 | 22, 791 ps, 0.9 (17 in the same slice) | 4, 686 ps, 3.0 |
- The exit hop costs 650-800 ps whether the load is in the same slice, adjacent or 3-4 slices away (Vivado's own
  loads are further away than ours and faster). Pulling the output stage into the adjacent column buys nothing.
- The entry hops from low-fanout cells are already adjacent and cost what Vivado's cost.
- The loss is the high-fanout operand flip-flop (pcpi_rs1 / rs2, fanout 28): 1.6-2.3 ns at 18-22 slices on seeds 1
  and 3 (9 slices, 1.3 ns on seed 2), against 0.6 ns at 3 slices in Vivado. Over ALL flip-flop (fanout > 12) ->
  carry-LUT arcs of rv_mul (263; build/cmac/hifo.py): distance mean 13.4 / 11.2 / 13.8 (seeds 1-3) against 8.2 in
  V, routed 1622 against 1187 ps. On rv_big (6.7 against 8.2) and rv_soc (5.3 against 6.2) ours are closer than
  Vivado's: this is what is special about rv_mul.
Bound for the worst rv_mul path (lock-free, 7.64 ns): the three macro-able hops sum to 2176 ps against about
1950 ps at Vivado's hop costs, at most 0.2 ns = 3 %; the operand hop alone is 1.0 ns over Vivado's.
Other designs, worst 50 paths, lock-free: rv_soc entry / exit hops as in V (same-slice flip-flop -> carry LUT 857
against 961 ps, exit adj 700 against 696 ps); rv_big: one path with a fanout-35 flip-flop at 14 slices, the rest
RAM / DSP-driven entries (1078 against 824 ps, not slice cells) and same-slice O -> flip-flop exits; bram: the
fanout-1 LUT before the carry LUT is 5.8 slices away on the worst paths against 2.5 in V (778 against 596 ps,
0.18 ns of 6.3 ns): the one place where a rigid input stage could matter, at most about 3 % on bram.

## Verdict
Hypothesis killed for its target (rv_mul) at the measurement step: nothing to gain from a rigid input / output
stage, because that stage is already where Vivado has it. Not built.
What the numbers point at instead (not this agent's scope, not started):
1. rv_mul: the distance from the fanout-28 operand flip-flops to the carry LUTs of the chains they feed (ours 11-14
   slices on average, Vivado 8; on the worst paths 18-22 against 3). Vivado gets there without replication (same
   netlist), so it is a position matter: where the operand register bank sits relative to the chains. Earlier
   timing-weight and chain-aware variants did not move it; a per-sink criticality pull on high-fanout nets (weight
   the few critical sinks of a wide net, not the net) is the form not yet tried.
2. bram: timing-driven position of the single-fanout LUT before a carry LUT (2-3 %).

## Resume
- statistics: `python3 flow/cmac_stat.py rv_mul 1 --top 200` (designs rv_soc, bram, rv_big; seeds 1-3 for the locked
  import, the lock-free paths exist for seed 1 and rv_soc seed 2)
- if the prototype is wanted after all: worktree of 9c382b6e as `build/src/nextpnr-cmac`, build dir
  `build/nextpnr-build/cmac`, flags as build/nextpnr-build/pack_build.sh; the only class with a measurable
  difference is the single-fanout LUT feeding a carry LUT (bram) and the 24 exclusive flip-flops of rv_mul.

# Part 2: the high-fanout operand flip-flops of rv_mul (2026-11-10 night)

## (a) Diagnosis: where the distance is made
Tool: `python3 flow/cmac_hifo.py stages rv_mul 1 --list 12` (solver positions from the gp-dump of the packing
workstream, build/pk/gp/<design>_s1.txt; tilegrid units) and `python3 flow/cmac_hifo.py arcs rv_mul 1 2 3 V` (the
high-fanout arc table: flip-flop -> carry-LUT arcs by fanout class, slice distance and routed delay).
rv_mul seed 1, the 56 flip-flops with fanout >= 13 that feed carry LUTs (pcpi_rs1 / rs2 and neighbours), means:
| | S solver | L legalised | F after sa-refine | V Vivado |
|---|---|---|---|---|
| flip-flop -> its carry-LUT sinks, dx | 6.4 | 5.5 | 5.6 | 6.1 |
| flip-flop -> its carry-LUT sinks, dy | 16.8 | 17.2 | 9.7 | 4.1 |
| -> centroid of its carry-LUT sinks | 21.8 | 22.0 | 12.2 | 9.2 |
| -> centroid of all its sinks | 23.4 | 23.4 | 14.9 | 17.4 |
| width of the box around its carry-LUT sinks | 18.1 | 16.1 | 17.0 | 5.5 |
| height of that box | 15.5 | 15.5 | 15.3 | 14.2 |
| -> the LUT driving its D input | 0.6 | 0.0 | 0.0 | 0.0 |
| -> the drivers of that LUT (D cone), dx / dy | 2.9 / 4.1 | 3.2 / 5.0 | 2.8 / 6.2 | 7.1 / 2.8 |
- The loss is made in GLOBAL PLACEMENT: the flip-flops leave the solver 22 units from the centroid of the carry
  LUTs they feed. Legalisation changes nothing (22.0). sa-refine recovers about half (12.2); Vivado has 9.2.
- What holds them: every one is a LUT + flip-flop pair (D driven by a fanout-1 LUT4 / LUT5, same slice in all
  four columns). In ours the pair sits on the LUT input cone (7 units) and far from its loads; Vivado puts it
  between the two (10 from the cone, 9 from the carry sinks) and OFF the centroid of all its sinks (17.4) toward
  the carry sinks: a pull by criticality, not by wirelength.
- Second difference, not the flip-flops themselves: the carry LUTs fed by one operand bit span 17 columns in ours
  and 5.5 in Vivado (same height). The chains an operand feeds stand side by side in Vivado.
- rv_big for contrast (50 such flip-flops): centroid of carry sinks 13.9 / 13.2 / 8.6 / 7.3 (S / L / F / V): the
  same solver behaviour, sa-refine closes it there. rv_soc has 4 such flip-flops.

Forces at the end of global placement (`-o hifo-log`, variant cm_log, build/cmac/forces.py; L1 norm in units of
one unweighted net pin), rv_mul seed 1 / seed 2, the same 56 flip-flops:
- sinks with criticality >= 0.5 per net: 4.5 / 4.8 (>= 0.8: 0.7 / 0.8; max 0.80 / 0.84), so the estimate of the
  placer does see these arcs as critical;
- pull of the flip-flop output net on the flip-flop: 0.33 / 0.68; only 7 / 26 of 56 are a bounding-box extreme
  of their net (pull > 0.5). Net force of the LUT it is paired with: 1.16 / 1.48. Density 0.08 / 0.24.
- distance to the criticality^2-weighted centroid of its sinks: 18.9 / 14.9 placer units.

What the code does on these nets (common/place/placer_static.cc, cb_all2 settings):
1. Wirelength is the weighted-average model per net and axis: a pin gets a gradient only as far as it is a
   (soft) extreme, and the sum over all pins on one side of a net is bounded by 1 whatever the fanout. An inner
   driver gets nothing (the same effect as a bound-to-bound model).
2. The timing weight 1 + 5 crit^2 multiplies each PIN's wirelength gradient on its net. For a sink that is its
   own criticality; for a driver it is the worst sink criticality only below `driver_crit_fanout` = 5 users,
   else 1. So on a fanout-28 net the critical sinks do not pull the driver at all: a critical sink that is an
   extreme is pulled toward the interior of the net with its weight, an inner critical sink gets nothing, and
   the driver pin has weight 1. Nothing is divided by fanout explicitly; the cap is the per-net normalisation
   of (1). The preconditioner divides by the pin count of the cell (5 for these flip-flops), not by fanout.
   The 2-pin timing-arc term (`--placer-static-arc-ratio`) is off in cb_all2 (0 arcs in the log).
3. sa-refine already has a centroid move: with probability pcent = 0.6 a move is centred on the
   criticality-weighted centroid of the connections of the cell (nets up to 64 users), scored by bounding-box
   wirelength + sum of crit^8 x arc delay. That is what brings 22 -> 12; at the end it works in a window of 3
   tiles and moves a LUT + flip-flop pair only to a free position (no swap for clusters).
So: lost in global placement by the missing driver-side pull, half recovered by refinement.

## (b) Prototypes (worktree build/src/nextpnr-cmac = 9c382b6e, binary build/nextpnr-build/cmac; all opt-in)
Source edits: build/cmac/patch_hifo.py, build/cmac/patch_crp.py (idempotent). Variants: flow/cmac_bench.py.
No-op: cm_noop FASM identical to cb_all2 on rv_mul s1 and rv_soc s1.
- `-o hifo-pull=FANOUT[,WEIGHT[,MINCRIT[,EXP]]]` (global placer): every net with at least FANOUT users gets a
  2-pin term driver <-> sink for each sink with criticality >= MINCRIT, weight WEIGHT x crit^EXP in units of a
  net pin weight, tanh-smoothed |d| like the existing arc term but absolute (not rescaled to a share of the
  wirelength gradient, not divided by fanout). Variants cm_hp13 (13,5,0.5,2), cm_hp13w2, cm_hp13w10, cm_hp5.
- `--placer-static-driver-crit-fanout 1000` (existing option, variant cm_dcf): the driver pin takes the worst
  sink criticality at any fanout. Control: it can only act when the driver is a bounding-box extreme.
- sa-refine key `crp=ROUNDS` (+ crpn, crpwin, crpr, crpwl, crptry, crpgain, crptime): critical-cell re-placement
  after the annealing. Per round: the cells within crpwin ns (0.3) of the slack at the criticality quantile,
  worst first, at most crpn (200). For each: every legal target within crpr (2) tiles of its position, of the
  criticality-weighted centroid of its connections, of the centroid of its near-critical neighbours, and within 1
  tile of its three worst neighbours; as a single cell (free bel or swap), as its LUT + flip-flop cluster, or as
  its whole slice swapped with the target slice. Candidates are scored by a bound on the slack of the moved
  cells from the arc model (a path through input i and output o of a LUT had slack >= max(s_i, s_o)) and a cap
  on the wirelength increase (crpwl); the best crptry (3) are applied one at a time and kept only if a full
  timing analysis shows worst slack and 0.5 % slack no worse and the slack of the cell itself better. Rounds
  stop when nothing moves. Binary build/nextpnr-build/cmac2 until the cmac queue is idle.

## (c) Results (Vivado timer, exact import, % Fmax against cb_all2 on the same seed; "." = not finished, "-" = not run)
Table script: build/cmac/mknote.py (same numbers as `python3 flow/pk_cmp.py cm_crp ...`, plus hft_tick at 4 ns).
| variant | rv_soc s1 s2 s3 | bram | rv_big | rv_mul | hft_tick (4 ns) | mean (t, runs) | per design |
|---|---|---|---|---|---|---|---|
| cm_crp = sa-refine crp=8 | +2.9 +2.8 -1.4 | +0.1 +2.5 +6.0 | +7.2 +0.9 +0.0 | -4.3 +5.3 +3.6 | +1.8 +0.1 -0.6 | +1.8 (t 2.3, n 15) | rv_soc +1.4, bram +2.9, rv_big +2.7, rv_mul +1.5, hft_tick +0.4 |
| cm_hp13c8 = hifo-pull 13,5,0.8,2 | - | - | - | -17.7 -8.4 -1.7 | - | -9.3 (t -2.0, n 3) | rv_mul -9.3 |
| cm_hp13c8w2 = hifo-pull 13,2,0.8,2 | - | - | - | -15.3 . . | - | -15.3 (t 0.0, n 1) | rv_mul -15.3 |
| cm_hp13e8 = hifo-pull 13,5,0.7,8 | - | - | - | -11.6 . . | - | -11.6 (t 0.0, n 1) | rv_mul -11.6 |
| cm_hq1 = hifo-pull 13,5,0.8,2 + input cone 1 level | - | - | - | -18.0 . . | - | -18.0 (t 0.0, n 1) | rv_mul -18.0 |
| cm_dcf = driver-crit-fanout 1000 | - | - | - | -7.6 . . | - | -7.6 (t 0.0, n 1) | rv_mul -7.6 |
cm_hp13 (hifo-pull 13,5,0.5,2) was not timed: 1300 arcs on rv_mul, wirelength after global placement +29 %, the
operand arcs get longer (14.5). cm_hq2 / cm_hq1w2 / cm_hq1h were stopped with cm_hq1 (rule: stop when seed 1 is
below cb_all2).

### hifo-pull: it reproduces Vivado's output side and loses the input side
rv_mul seed 1, the 56 operand flip-flops, after sa-refine (tilegrid units; `flow/cmac_hifo.py stages rv_mul 1
--variant V`, column F), and the flip-flop -> carry-LUT arcs (`... arcs`, slice units / routed by Vivado):
| | -> centroid of its carry LUTs | -> its D-input cone (dx + dy) | width of the chain box of one operand bit | arcs: distance / routed | HPWL | rv_mul s1 |
|---|---|---|---|---|---|---|
| Vivado placement | 9.2 | 9.9 | 5.5 | 8.2 / 1187 ps | | |
| cb_all2 | 12.2 | 9.0 | 17.0 | 13.4 / 1622 ps | 26067 | 0 |
| cm_hp13c8 (window 0.8, 80-120 arcs) | 4.9 | 15.6 | 5.8 | 7.8 / 1264 ps | 25251 | -17.7 % |
| cm_hp13e8 (crit^8, 430-510 arcs) | 7.5 | 15.3 | 11.0 | 6.6 / 1258 ps | 24293 | -11.6 % |
| cm_hp13c8w2 (weight 2) | 13.0 | 11.7 | 7.8 | 9.7 | 23569 | see table |
| cm_dcf | 12.8 | 9.3 | 6.6 | 10.6 / 1415 ps | 25392 | -7.6 % |
| cm_hq1 (two-sided: + 52 cone arcs) | 13.8 | 10.1 | 10.1 | | 25592 | -18.0 % |
| cm_crp | 10.4 | 10.4 | 17.0 | 12.5 | 26640 | -4.3 % |
- The one-sided pull puts the operand registers where Vivado has them relative to the chains, even arranges the
  chains of one operand bit side by side (box 5.8 against 5.5), and routes those arcs at Vivado's delay, at a lower
  total wirelength. It pays on the input side: the D cone goes from 9 to 15 units, the worst path without a chain
  from -2.73 to -3.29 ns (cm_hp13e8 -3.47), and the old worst path keeps its other long hops (operand hop 16
  slices, second chain -> endpoint 26; build/cmac/pathgeo.py rv_mul 1 cm_hp13c8 0). Vivado holds both sides at 9-10
  and that whole path in a box of 4 x 7 slices. Seeds 1-3: -17.7 / -8.4 / -1.7 %.
- Two-sided form (cm_hq1: every driver that gets output-side terms also pulls the drivers of its LUT inputs with
  the largest output-side weight): the two pulls cancel - the cone stays (10.1) and the output side does not move
  (13.8) - and the placement is worse anyway: -18.0 % on seed 1. Stopped there.
- cm_dcf, the existing driver-side weight on the weighted-average net: -7.6 % on seed 1.
Reading: on rv_mul the operand registers are critical on both sides, and so are the chains behind them. A term
that shortens one hop of that cone moves the violation to the next one; the forms tested here and before (timing
weights, arc term, replication of the whole register, chain variants, this pull one- and two-sided) all end
there. What Vivado has is the whole cone compact at once.

### crp: critical-cell re-placement (the adoptable candidate)
Model slack (the arc model of sa-refine) worst before -> after the pass, moves kept; the pass takes 2-6 s:
rv_mul s1 -4.655 -> -4.387 ns (57 moves), s2 -4.869 -> -4.590 (11), s3 -4.801 -> -4.365 (31); rv_soc -4.631 ->
-4.210 (29), -4.806 -> -4.393, -4.645 -> -4.348; bram -1.676 -> -1.611 (17), -1.725 -> -1.725, -1.881 -> -1.630;
rv_big -6.171 -> -5.907 (20), -6.384 -> -6.047, -6.327 -> -5.858.
- Every run starts from the control's placement: the model worst slack before the pass equals the cb_all2 log's
  value after sa-refine on all 12 runs (rv_big's global placement is not reproducible run to run in general).
- Cost covers both sides of every moved cell: the slack bound takes the input and the output arcs of each moved
  cell (and of the cells it displaces), and a move is kept only if a full timing analysis shows the worst and
  the 0.5 % slack no worse.
- What it cannot do (crpdbg, rv_mul seed 1): the operand flip-flop of the worst Vivado path ($12011, model slack
  -4.39 ns, a LUT + flip-flop cluster) is tried in every round and finds no candidate in 28 tiles: every position
  trades one near-critical sink or input for another. Whole-chain shifts (`crpchain=1`) are tried 12 times and
  never score; the result is identical to crp without them. It is a local repair pass, not the rv_mul fix.
- Functional check (bitstream decode + firmware bench, flow/dpl_check.sh): rv_soc s1 cm_crp 11 / 11 vectors pass
  (build/cmac/check_cm_crp_rv_soc_s1.log).
- Verdict for cm_crp (15 runs): mean +1.8 % (t 2.3), per design rv_soc +1.4, bram +2.9, rv_big +2.7, rv_mul +1.5,
  hft_tick +0.4 %; no design below cb_all2 on its seed mean, 11 of 15 runs up. It passes the acceptance rule on
  the exact import. Before it goes into the patch stack: the full import (nextpnr's own routes, flow/pk_full.sh;
  lut-pin-sort passed the exact import and failed there), the functional check on more than one run, and a clean
  single-purpose tree (the pass alone is the crp_* part of sa_refine.cc in the draft patch).

### crp group mode (`crpg=DEPTH`)
A critical cell together with the cells on its near-critical arcs DEPTH levels in both directions (carry chains
left out: they bound the group), moved as the whole slices they sit in by one offset in slice-column / slice-row
steps; the slices newly covered hand their contents to the slices vacated. Offsets: within crpr steps, and toward
the centroid of the group's near-critical neighbours outside it (full step, 3/4, 1/2, 1/4, each +-1). Candidates
are ranked by the criticality-weighted delay change (the per-cell slack bound cannot credit a path whose inner
arcs do not change) under a wirelength cap (crpgwl 100); the gate is the same full timing analysis as for single
moves. At most crpgn (100) group attempts per round; a cell whose group move fails falls back to the single move.
- Three versions were needed: whole-slice shifts that may not overlap the group fit the grid for 2 of 50
  offsets; tile-x offsets land on interconnect columns; and with the slack bound as score no group ever
  qualified (0 of 585). Variants cm_crpi2 / cm_crpi3 / cm_crpi5 are the working version (window 0.5 ns).
- rv_mul, model numbers: depth 2: 7 of 437 / 0 of 268 / 20 of 671 group moves kept (seeds 1 / 2 / 3), model worst
  slack -4.655 -> -4.321, -4.869 -> -4.590, -4.801 -> -4.326 ns (plain crp: -4.387, -4.590, -4.365). Depth 3:
  2 / 0 / 2 kept. Depth 5 (up to 40 slices): 0 kept. On seed 1 7375 legal group shifts are scored, 122 lower the
  weighted delay within the wirelength cap, 104 are tried, 7 pass the timing analysis.
- The operand registers do not move with it either (seed 1: -> carry LUTs 10.5, D cone 10.4, as plain crp).
- The accept gate is sa-refine's own arc model. Gating with the calibrated post-route timer (another worktree and
  another chipdb) was NOT done: it needs that patch merged here and a second chipdb or a two-stage preplaced run.
- Vivado, rv_mul: cm_crpi2 (depth 2) seed 1 -2.3 % (plain crp on that seed -4.3 %); seeds 2-3, cm_crpi3 s1-3 and cm_crpw5 s1 (plain crp at the same 0.5 ns window, the control for the group moves) were still queued when this was written: `bash build/cmac/p2.sh cm_crpi2 cm_crpi3 cm_crpw5 cm_crp`.
- COLLECTED 2026-11-11 (bookkeeping after the 08:15 disk-full stop, no new runs). Vivado timer, exact import,
  rv_mul, % vs cb_all2 (ua_dxy) on the same seed, MHz in brackets (cb_all2 124.8 / 113.9 / 114.7):
  | variant | s1 | s2 | s3 | refused placements s1 (control 2) |
  |---|---|---|---|---|
  | cm_crpi2 (group mode, depth 2, window 0.5 ns) | -2.3 (122.0) | not run | not run | 2 |
  | cm_crpi3 (group mode, depth 3) | -5.9 (117.4) | not run | not run | 2 |
  | cm_crpw5 (plain crp, window 0.5 ns = control of the group moves) | -2.1 (122.2) | not run | not run | 2 |
  | cm_crp (plain crp=8, the release default) | -4.3 (119.4) | +5.3 (120.0) | +3.6 (118.8) | 2 |
  All seed-1 imports are complete (rc 0, slack, timing.rpt, exit line; written 03:20-03:51, before the stop). The
  seed 2-3 runs of the group variants were never started (exported sources exist for cm_crpi2 / cm_crpi3 s2-3,
  not for cm_crpw5 s2-3); their workers did not survive the WSL restart.
  **Verdict: NOT adopted, incomplete (n = 1 per variant, no 3-seed table).** On the only measured seed the group
  move does not beat plain crp at the same window: depth 2 is -0.2 % against its control cm_crpw5 (122.0 vs 122.2
  MHz), depth 3 -3.9 %. Moving the register together with the logic on its critical path shows no gain over
  moving the cell alone; plain `crp=8` stays the release default (patch 0044). A real verdict needs cm_crpi2 and
  cm_crpw5 on s2-3 (2 nextpnr exports + 4 exact imports); not worth queueing on this evidence (judgement, not
  measured).

## Resume (part 2)
- worktree build/src/nextpnr-cmac (9c382b6e + docs/drafts/nextpnr-carry-macro.patch; from scratch:
  `git -C upstream/openXC7_nextpnr worktree add --detach build/src/nextpnr-cmac 9c382b6e`, apply the patch,
  `bash build/nextpnr-build/cmac2_build.sh`). Binary cmac2 = everything; cmac = the first hifo-pull only.
- one run + export: `bash build/cmac/np.sh VARIANT "designs" "seeds" export` = `python3 flow/cmac_bench.py
  --designs D --variants V --seeds S --run` + `python3 flow/cmac_bench.py exact D V S --run` (rv_mul: V_dq;
  hft_tick: `--periods 4` / `--period 4`).
- Vivado: `bash flow/pk_vq.sh <tag> <design>_p5_<variant>_s<seed>_exact ...` (rv_mul ..._<variant>_dq_s<seed>_exact,
  hft_tick_p4_...), results build/pk/vq_<tag>.res; table `python3 build/cmac/mknote.py cm_crp ...`.
- diagnostics: `python3 flow/cmac_hifo.py arcs rv_mul 1 2 3 V [--variant cm_crp]`, `python3 flow/cmac_hifo.py
  stages rv_mul 1 --list 12 [--variant V]` (columns S / L are always cb_all2's gp-dump), build/cmac/forces.py,
  build/cmac/pathgeo.py DESIGN SEED VARIANT [K] (K-th worst Vivado path in ours and in Vivado's placement).
- OPEN: (1) Vivado numbers of the group variants (above). (2) crp for adoption: full import, more functional
  checks, clean tree. (3) the calibrated-timer gate. (4) rv_mul itself is not solved by any of this: the operand
  registers stay 10-12 units from their chains.
