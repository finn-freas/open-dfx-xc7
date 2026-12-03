# WIP: which LUTs share a physical LUT, and how full slices are packed (LUT-pairing agent, 2026-11-10)

Question: does Fmax under Vivado's timer rise when timing decides which two LUT cells share one physical LUT (5LUT +
6LUT bel of one letter) and how full a slice may get. Yardstick as in docs/wip/packing-decomposition.md: Vivado's
timer on the exact import, Fmax excl. ICAPE2, variants on top of cb_all2.

RELEASED 2026-11-11 (docs/wip/release-0046.md): the repair part of this draft, cut down by the pcr agent
(docs/wip/pcr-adopt.md) to `-o crit-bel-repair`, is nextpnr release patch 0046 and on by default in `ofx` together
with crp (`[build] crit_bel_repair`). The release code is not this draft: it is a new file (crit_bel.cc) with only
the post-placement repair (pair_violation, pair_flags on the placement, pair_break); this draft's pre-placement rules
(PRE), relative threshold (MODE bit 3), repair after legalisation, `-o slice-fill` and sa-refine `xmux` stay
unreleased. `-o crit-bel-repair` (default 0,7,6) gives FASM identical to this draft's `-o lut-pair-crit=0,39` (pcr
proof (b) on 0044, and the cal2 sk_cr runs on 0045). docs/drafts/nextpnr-lut-pairing.patch stays as the prototype.

## State (2026-11-11 06:20, final)
- steps 1-4 done, no worker of mine is running ( `python3 build/pair/assemble.py` rewrites the result tables of this file from what is on disk).
- Outcome in one line: pairing (which LUTs share) and slice fill are no levers; keeping critical cells off the
  5LUT / x5FF bels, done as a repair after sa-refine (`-o lut-pair-crit=0,39`), is +2.5 % (t 3.5, n 12) in the exact
  import with no losing design and +2.3 % (n 8) in the full import with rv_mul losing on both seeds (-7.5, -1.8):
  **not adopted**, opt-in draft.
- WSL went down several times between 04:11 and 04:27 (kernel OOM under the old 12 GB cap, then idle teardowns;
  coordinator's notice). Checked afterwards: none of my Vivado runs was in flight (the two workers were waiting
  for a slot), every result of mine has status rc 0 and 0-5 refused placements as the cb_all2 runs do, except
  rv_big pk_xm250 seed 2 (21 refused, see step 2; that run is from 01:56, not from the outage). The queue was
  restarted with build/pair/restart.sh at 04:27.
- Vivado slots were the bottleneck all night (a run waited 20-70 min for a slot).

## Step 1: where LUTs come to share a physical LUT today
- The packer (pack.cc) fixes a 5LUT + 6LUT pair only for the two halves of a LUT6_2 (`constrain_lut6_2_pairs`),
  for carry DI feed-through LUTs (pack_carry.cc, 5LUT under the S LUT) and for LUT RAM. Every other shared LUT is
  made by the PLACER: a LUT cell is legal on either bel of a letter, and the static placer's legaliser and
  sa-refine put two cells on one letter whenever `xc7_logic_tile_valid()` (xilinx_place.cc) accepts it. That check
  is input compatibility only (6LUT cell with <= 5 inputs and one output, together at most 5 distinct inputs, no
  mix of memory and logic). Timing is not consulted anywhere in it.
- sa-refine's cost has no term for a shared LUT, a 5LUT bel or an x5FF (its arc model looks at slice / tile /
  distance only), so the annealer is indifferent to them too.
- A LUT and the flip-flop it alone drives are one cluster (flip-flop at a fixed offset from the LUT). When the LUT
  lands on the 5LUT bel the flip-flop sits on the x5FF. `-o lut6-first` (in cb_all2) moves a lone 5LUT cell to the
  6LUT after placement but skips clustered cells, which is why the lone 5LUT / x5FF counts below stay high.

Tools: `python3 flow/pair_stat.py [--top N] [--variant V] [--seed S] DESIGN...` (structure + worst paths),
`python3 flow/pair_arcs.py NAME... V:DESIGN...` (Vivado-routed delay of LUT-input arcs by bel class).

### Ours (cb_all2 seed 1) against Vivado's own placement of the same netlist (vref)
| design | placement | slices | LUT cells | physical LUTs | shared LUTs | lone 5LUT | x5FF (lone) |
|---|---|---|---|---|---|---|---|
| rv_soc | ours | 433 | 1748 | 1280 | 468 | 194 | 209 (199) |
| rv_soc | Vivado | 456 | 1748 | 1301 | 447 | 28 | 25 (3) |
| bram | ours | 290 | 1370 | 819 | 551 | 5 | 38 (5) |
| bram | Vivado | 295 | 1370 | 867 | 503 | 19 | 12 (0) |
| rv_big | ours | 638 | 2494 | 1781 | 713 | 246 | 267 (250) |
| rv_big | Vivado | 600 | 2494 | 1802 | 692 | 28 | 46 (1) |
| rv_mul | ours | 592 | 2474 | 1768 | 706 | 227 | 257 (234) |
| rv_mul | Vivado | 574 | 2474 | 1788 | 686 | 26 | 50 (3) |

The NUMBER of shared LUTs is the same within 3-10 % (ours slightly more). What differs is the lone 5LUT (ours
194-246, Vivado 19-28 on the CPUs) and with it the x5FF.

On the worst Vivado-timed paths (paths_noicap.txt of each one's own run; per path, and unique cells):
| design | placement | top | LUTs/path | shared/path | on a 5LUT bel/path | x5FF/path (as start point) | unique <= 5-input LUTs: shared | design-wide share of <= 5-input LUTs that are shared | unique x5FF |
|---|---|---|---|---|---|---|---|---|---|
| rv_soc | ours | 50 | 5.86 | 1.76 | 0.86 | 0.60 (0.10) | 5 of 37 | 55 % | 25 |
| rv_soc | Vivado | 50 | 5.64 | 1.06 | 0.10 | 0.00 | 5 of 32 | 52 % | 0 |
| bram | ours | 50 | 2.00 | 1.12 | 0.12 | 0.00 | 7 of 7 | 83 % | 0 |
| bram | Vivado | 50 | 2.00 | 1.00 | 0.00 | 0.00 | 7 of 7 | 76 % | 0 |
| rv_big | ours | 50 | 4.14 | 0.88 | 0.46 | 0.38 (0.10) | 9 of 53 | 61 % | 15 |
| rv_big | Vivado | 50 | 1.42 | 0.98 | 0.00 | 0.00 | 4 of 17 | 59 % | 0 |
| rv_mul | ours | 50 | 5.16 | 0.82 | 0.86 | 0.50 (0.16) | 12 of 71 | 61 % | 19 |
| rv_mul | Vivado | 50 | 5.40 | 0.04 | 0.02 | 0.00 | 2 of 57 | 59 % | 0 |
| rv_soc | ours | 200 | 4.55 | 1.82 | 0.91 | 0.48 (0.12) | 50 of 156 (32 %) | 55 % | 70 |
| rv_soc | Vivado | 200 | 4.53 | 1.19 | 0.28 | 0.04 | 15 of 95 (16 %) | 52 % | 7 |
| bram | ours | 200 | 1.95 | 1.11 | 0.15 | 0.01 | 14 of 17 | 83 % | 1 |
| bram | Vivado | 200 | 1.84 | 0.95 | 0.00 | 0.00 | 8 of 13 | 76 % | 0 |
| rv_big | ours | 200 | 3.81 | 1.58 | 0.52 | 0.41 (0.05) | 37 of 140 (26 %) | 61 % | 71 |
| rv_big | Vivado | 200 | 3.94 | 1.00 | 0.25 | 0.01 | 26 of 155 (17 %) | 59 % | 2 |
| rv_mul | ours | 200 | 4.18 | 0.93 | 0.77 | 0.39 (0.17) | 24 of 164 (15 %) | 61 % | 46 |
| rv_mul | Vivado | 200 | 2.50 | 0.18 | 0.07 | 0.00 | 18 of 109 (17 %) | 59 % | 0 |

Reading:
- Shared LUTs are under-represented on the worst paths in BOTH placements (15-32 % of the LUTs that could share,
  against 52-61 % design-wide; bram is the exception in both). Vivado's share is about half of ours on rv_soc and
  rv_big, equal on rv_mul. Part of this is not a rule at all: critical LUTs have many distinct inputs.
- The clear difference is the secondary bels: on the worst paths Vivado has 0.0-0.3 LUTs per path on a 5LUT bel
  and no x5FF; ours 0.5-0.9 and 0.4-0.6. A critical cell of Vivado's sits on the 6LUT / xFF also when its LUT
  is shared.

### What a shared LUT / a secondary bel costs in routed delay (Vivado's router and timer)
Arcs between slices into LUT inputs, residual against lone-6LUT sinks driven from a 6LUT or xFF at the same
Manhattan distance (pair_arcs.py, seed 1; ours = cb_all2 with our pin locks):
| class | rv_soc ours | bram ours | rv_big ours | rv_mul ours | rv_soc Vivado | bram Vivado | rv_big Vivado |
|---|---|---|---|---|---|---|---|
| sink on a shared 6LUT | -95 ps | +133 | -99 | -116 | -68 | -28 | -48 |
| sink on a shared 5LUT | -8 | +147 | -62 | -121 | -59 | -62 | +21 |
| sink on a lone 5LUT | +84 | (n 6) | +175 | +159 | (n 7) | (n 3) | (n 4) |
| driver on a 5LUT (O5, xMUX) | +193 | - | +319 | +198 | +77 | - | +182 |
| driver on an x5FF | +45 | +276 | +205 | +66 | (n 15) | (n 8) | +174 |
The input arcs of a shared LUT are not slower than those of a lone LUT (bram under our pin locks is: +133 /
+147 ps, the pin-lock effect of the packing agent's note). The cost is on the OUTPUT side: an arc driven through
the xMUX pin (5LUT cell or x5FF) is 50-320 ps slower at equal distance, in Vivado's own placement as well.

Consequence for mechanism A: "critical LUTs do not share" is the weaker half; "critical cells do not sit on the
5LUT / x5FF" is the stronger one, and it is the criticality-limited form of the packing agent's `xmux-avoid`.
Both are in the prototype as separate rule bits so that they can be screened apart.

## Step 2: the packing agent's untimed BEL variants (Vivado timer, exact import, % Fmax against cb_all2, same seed)
| variant | rv_soc | bram | rv_big | rv_mul | mean (t, n) | share of Vivado |
|---|---|---|---|---|---|---|
| pk_xa5 | -5.6 | +0.9 | +15.3 | -2.6 | +2.0 (0.4, 4) | 73/92/92/76 % |
| pk_xm250 | +7.5 +6.2 -0.2 | +1.3 +0.7 | +9.1 -11.1 | -1.6 -5.6 | +0.7 (0.3, 9) | 79/92/83/72 % |
- `-o xmux-avoid=5` (pk_xa5, a rule for every cell: no lone x5FF, no x5FF beside a used xFF): mean +2.0 % on seed 1
  (t 0.4), with rv_soc -5.6 and rv_mul -2.6 below the -2 % line and rv_big +15.3; not continued. The blanket rule
  pushes critical LUTs INTO shared / 5LUT positions (rv_soc worst 50 paths: shared 1.76 -> 2.30 per path, on a
  5LUT 0.86 -> 1.32).
- sa-refine `xmux=250` (pk_xm250, a cost that the annealer weighs by criticality): seed 1 +4.1 % with no design
  below -2 %, so seeds 2 and 3 were queued. With seed 2 and rv_soc's seed 3 it is +0.7 % (t 0.3, n 9): rv_soc
  +7.5 / +6.2 / -0.2, bram flat, rv_big +9.1 / -11.1, rv_mul -1.6 / -5.6. The rv_big seed-2 number is NOT a valid
  import: Vivado refused 21 of the placements (place_log.txt, "CFFMUX is not routable" on flip-flops; 3-4 is
  normal) and placed those cells itself. Without it the mean is +2.2 % (n 8), and rv_mul is still below cb_all2 on
  its seed mean (-3.6 %): **not adoptable**. The other three seed-3 runs were held back. The refused placements
  are a legality difference of that nextpnr placement worth a look by the packing agent (its variant).

## Step 3: prototype (worktree build/src/nextpnr-pair = 9c382b6e + edits, binary build/nextpnr-build/pair)
Patch: docs/drafts/nextpnr-lut-pairing.patch (6 files, new file himbaechel/uarch/xilinx/lut_pair.cc). All opt-in.
Without the options FASM is identical to cb_all2 on rv_soc and rv_mul seed 1 (pr_noop, pr_noop2, pr_noop3 after
each rebuild; `bash build/pair/noop.sh pr_noop "rv_soc rv_mul" 1`).

`-o lut-pair-crit=THR[,MODE[,PRE[,RADIUS]]]` (mechanism A). A LUT or flip-flop is critical when its worst setup slack
(inputs and the sinks of its output; for a flip-flop the sinks of Q) is below THR ps; MODE bit 3 makes THR relative
to the worst slack. Rules, checked as validity of a letter position, so that the legaliser, sa-refine and every later
move obey them (MODE bits):
- 1: a critical LUT shares its letter with no LUT of another cluster (LUT6_2 halves, carry DI feed-throughs stay);
- 2: a critical LUT whose output leaves the letter is not on the 5LUT bel;
- 4: a critical flip-flop is not on the x5FF bel.

Creation rule: before placement the slacks come from a timing analysis with every net arc at PRE ps (default 700;
unit-delay criticality as in T-VPack, there is no placement yet), which is what the legaliser sees. Break rule:
after legalisation and again after sa-refine the slacks are taken from the placement estimate and every position
that now breaks a rule is repaired: the cell moves to the free primary bel of its letter, swaps halves with the cell
there, or the less critical cell of a pair moves to the nearest bel that is legal for it (RADIUS tiles, default 6);
what cannot be repaired loses its mark (never happened in the runs). MODE bit 4 (16): no estimate before placement.
MODE bit 5 (32): nothing until sa-refine is done, then the repair alone, i.e. cb_all2's placement with local bel
changes; this is the controlled form of the experiment.

What the timer says (rv_soc seed 1): 897 of 1748 LUTs critical before placement at 700 ps per arc and a 5 ns clock,
304 after legalisation, 300 after sa-refine. With rules from the start no position breaks one after legalisation and
13 after sa-refine; in the post-only form 74 positions do (10 shared LUTs, 29 on a 5LUT, 35 x5FF), 64 moved to the
primary bel, 10 moved away. Post-only on the others: rv_mul 102 positions (22 / 40 / 40), rv_big 156 (32 / 44 / 80),
bram 92 (67 / 25 / 0). So with slack < 0 as the mark only 2-5 % of the shared LUTs on the CPUs hold a critical cell
(10 of 468, 22 of 706, 32 of 713) and 12 % on bram (67 of 551): sa-refine's timing cost already keeps critical LUTs
apart most of the time, and rule 1 has little to break up.

`-o slice-fill=L[,F]` (mechanism B): at most L LUT cells and F flip-flops per slice (of 8 each), as validity; slices
that hold only cluster-fixed cells (carry chain with its feed-through LUTs) stay legal.

sa-refine key `xmux=PS`: taken over unchanged from the packing agent's experiments so that it can be combined with
the rules (pr_xm250 FASM identical to pk_xm250 on rv_soc seed 1).

x5FF: in this flow a flip-flop on an x5FF is not the by-product of a shared LUT. It is the packer's LUT + flip-flop
cluster whose LUT stands alone on the 5LUT bel (199 of 209 on rv_soc). Fewer shared LUTs therefore do not bring the
x5FF count down; only rule 4 / `xmux` / a cluster-aware lut6-first do (rv_soc: cb_all2 209, xm250 124, post-only
repair 173, rules from the start 134, xa5 0; Vivado 25).

## Step 4: exact-import results (Vivado timer, % Fmax against cb_all2 on the same seed, seeds 1 2 3)
| variant | rv_soc | bram | rv_big | rv_mul | mean (t, n) | share of Vivado |
|---|---|---|---|---|---|---|
| pr_c0m7 | +6.9 | - | - | -4.8 | +1.0 (0.0, 2) | 83/-/-/75 % |
| pr_xc0m1 | +4.9 | - | - | - | +4.9 (0.0, 1) | 81/-/-/- % |
| pr_c0p7 | +3.6 +7.6 +3.1 | -0.1 +0.9 +1.7 | +2.8 +5.8 +0.0 | -0.6 +1.2 +3.9 | +2.5 (3.5, 12) | 79/90/90/75 % |
| pr_c0p6 | - | - | - | -0.3 | -0.3 (0.0, 1) | -/-/-/78 % |
| pr_xp7 | +2.9 | - | - | +0.0 | +1.5 (0.0, 2) | 80/-/-/78 % |
| pr_f6 | -2.6 | - | - | -4.3 | -3.4 (0.0, 2) | 75/-/-/75 % |
Variants: pr_c0m7 = `lut-pair-crit=0,7` (rules from before placement on); pr_xc0m1 = `xmux=250` + `lut-pair-crit=0,1`;
pr_c0p7 = `lut-pair-crit=0,39` (post-only repair, all rules); pr_c0p6 = `0,38` (post-only, rules 2 + 4);
pr_xp7 = `xmux=250` + `0,39`; pr_f6 = `slice-fill=6,6`. A dash is a run that was not made. The t value is printed as 0.0
where fewer than three runs exist.

Area (seed 1; slices / physical LUTs / shared LUTs / lone 5LUT / x5FF):
| variant | rv_soc | bram | rv_big | rv_mul |
|---|---|---|---|---|
| cb_all2 | 433 / 1280 / 468 / 194 / 209 | 290 / 819 / 551 / 5 / 38 | 638 / 1781 / 713 / 246 / 267 | 592 / 1768 / 706 / 227 / 257 |
| pk_xm250 | 445 / 1294 / 454 / 113 / 124 | 298 / 843 / 527 / 1 / 28 | 650 / 1792 / 702 / 120 / 142 | 604 / 1788 / 686 / 132 / 152 |
| pk_xa5 | 447 / 1287 / 461 / 0 / 0 | 288 / 827 / 543 / 0 / 0 | 643 / 1788 / 706 / 0 / 0 | 598 / 1763 / 711 / 0 / 0 |
| pr_c0m7 | 441 / 1296 / 452 / 123 / 134 | 310 / 870 / 500 / 4 / 36 | 641 / 1819 / 675 / 141 / 162 | 606 / 1794 / 680 / 180 / 192 |
| pr_c0p7 | 435 / 1287 / 461 / 162 / 173 | 299 / 858 / 512 / 5 / 38 | 639 / 1806 / 688 / 191 / 205 | 592 / 1788 / 686 / 193 / 221 |
| pr_xp7 | 445 / 1298 / 450 / 104 / 113 | 303 / 867 / 503 / 1 / 28 | 650 / 1808 / 686 / 110 / 128 | 605 / 1789 / 685 / 125 / 144 |
| Vivado (vref) | 456 / 1301 / 447 / 28 / 25 | 295 / 867 / 503 / 19 / 12 | 600 / 1802 / 692 / 28 / 46 | 574 / 1788 / 686 / 26 / 50 |

The area cost of every variant is small: 0 to +7 % slices (bram pr_c0m7 the largest), +0.5 to +6 % physical LUTs.

### What the controlled runs show
The post-only form changes nothing but the bels of the repaired cells, so its runs can be read path by path
(`python3 build/pair/mvdiff.py NAME_A NAME_B`):
- rv_soc seed 1: the worst path of cb_all2 starts at a flip-flop on an A5FF. Moved to the AFF, that path is no
  longer the worst; the new worst path has 167 ps less logic delay and 133 ps less route delay: +3.6 %.
- rv_mul seed 1: the start flip-flop of the worst path moves A5FF -> AFF as well. Logic delay falls by 133 ps
  (3.144 -> 3.011 ns) and Vivado's route of the same path grows by 185 ps (4.358 -> 4.543 ns): -0.6 %.
- bram seed 1: 67 shared LUTs with a critical cell broken up (the non-critical partner moved up to 3 tiles) and 25
  LUTs moved off a 5LUT, no cell of the five worst paths touched: -0.1 %.
- rv_big seed 1: four cells of the worst path repaired (two flip-flops x5FF -> xFF, two LUTs off a 5LUT to the
  6LUT of a neighbouring letter). Logic delay falls by 368 ps (3.560 -> 3.192 ns), Vivado's route of the path
  grows by 260 ps (6.999 -> 7.259 ns): +2.8 %.
- `xmux=250` with and without the repair, rv_soc seed 1 (32 cells differ, none on the five worst paths): the worst
  path's ROUTE delay goes from 4.596 to 4.956 ns and the next four each lose 225 ps. Vivado's router redistributes
  0.2-0.4 ns between paths when unrelated cells change bel. That is 3-4 % of Fmax per run, the noise floor of the
  yardstick for small edits, and the direct gain of taking one x5FF or 5LUT hop off the worst path (130-320 ps,
  step 1) is of the same size.

### Full import of the post-only repair (nextpnr's own routes, Vivado only times them; MHz)
| design seed | cb_all2 exact | cb_all2 full | pr_c0p7 exact | pr_c0p7 full |
|---|---|---|---|---|
| rv_soc s1 | 115.2 | 114.8 | 119.4 (+3.6 %) | 117.0 (+1.9 %) |
| rv_soc s2 | 109.4 | 105.1 | 117.7 (+7.6 %) | 115.2 (+9.6 %) |
| bram s1 | 149.1 | 140.9 | 148.9 (-0.1 %) | 144.1 (+2.3 %) |
| bram s2 | 150.3 | 144.5 | 151.7 (+0.9 %) | 144.5 (+0.0 %) |
| bram s3 | 142.2 | 137.9 | 144.6 (+1.7 %) | - |
| rv_big s1 | 88.9 | 84.4 | 91.4 (+2.8 %) | 90.0 (+6.7 %) |
| rv_big s2 | 98.4 | 95.6 | 104.1 (+5.8 %) | 102.5 (+7.2 %) |
| rv_mul s1 | 124.8 | 120.0 | 124.0 (-0.6 %) | 111.0 (-7.5 %) |
| rv_mul s2 | 113.9 | 109.9 | 115.3 (+1.2 %) | 108.0 (-1.8 %) |

Seed 3 was not run in the full import.

## Verdict
- A, the pairing itself (which LUTs share a physical LUT): **no lever.** Our shared-LUT count is Vivado's within
  3-10 %, shared LUTs are not slower on their inputs under Vivado's router (step 1), only 2-12 % of them hold a
  critical cell, and breaking those up moves nothing (bram, where rule 1 is three quarters of the repair: -0.1,
  +0.9 %).
- A, the secondary bels (a critical cell on a 5LUT or x5FF; the part of the hypothesis the data support): the
  delay is real, 130-370 ps of logic delay per worst path when its cells come off the xMUX exits, and Vivado keeps
  its own worst paths free of them. How it is applied decides the outcome:
  - as rules from before placement (pr_c0m7): rv_soc +6.9, rv_mul -4.8 %; stopped by the -2 % rule;
  - as a cost in the annealer (pk_xm250): +2.2 % over the 8 valid runs, rv_mul below cb_all2 on both seeds (-1.6,
    -5.6): not adoptable;
  - as a repair after sa-refine that leaves the placement alone (pr_c0p7 = `-o lut-pair-crit=0,39`): **passes the
    exact import**: mean +2.5 % (t and n: 3.5, 12); rv_soc +3.6 +7.6 +3.1, bram -0.1 +0.9 +1.7, rv_big +2.8 +5.8 +0.0, rv_mul -0.6 +1.2 +3.9 %; 10 of 12 runs gain, the worst is -0.6 %, no design is below cb_all2 on its seed mean,
    all 12 imports valid (0-5 refused placements, as cb_all2). Area cost 0 to +3 % slices, +0.5 to +5 % physical
    LUTs.
    **Not adopted: the full import fails on rv_mul** (nextpnr's own routes, which is what the bitstream gets;
    eight runs, seeds 1-2, table above): mean +2.3 % (t 1.1, n 8), rv_soc +1.9 / +9.6, bram +2.3 / +0.0, rv_big
    +6.7 / +7.2, rv_mul -7.5 / -1.8 %. Three designs gain, rv_mul is below cb_all2 on both seeds, and "no losing
    design" is the rule. nextpnr's own timer has the rv_mul seed-1 run at +3.2 % (105.4 against 102.1 MHz), so it
    cannot serve as a guard, as the packing agent found. Caveat on the instrument: in every full import Vivado
    takes 10-14 % of the nets as only partly routed and finishes them itself (rv_mul seed 1: 334 for cb_all2, 365
    for pr_c0p7), so two full runs differ in more than our routes. The option stays an opt-in draft; the same
    outcome as lut-pin-sort (exact import passed, full import lost on one design).
- B (slice fill): **no lever.** Slices are not filled to legality in this flow: 3.9-4.7 LUT cells and 1.7
  flip-flops per used slice, the same as in Vivado's placement (3.8-4.6 / 1.7-1.9); the slices with 8 LUT cells
  (23-40 %, Vivado 19-31 %) are the cluster-fixed ones, carry chains with their feed-through LUTs
  (`python3 build/pair/fill.py DESIGN`). cb_all2's final placement already keeps the cap of `-o slice-fill=6,6`
  almost everywhere (rv_soc: no slice with 7 LUT cells, the 98 with 8 are exempt; slice count 433 -> 438 with the
  option, rv_mul 592 -> 592), so the option only perturbs the legaliser and the annealer on the way. Seed 1:
  rv_soc -2.6, rv_mul -4.3 %, both below the -2 % line. Not continued.
- C (affinity score for which cells join a slice) was not built: its condition, A or B moving Fmax through the
  choice of which cells share a slice, is not met. What moved Fmax is the bel inside the letter, not the grouping.
- rv_mul, where most of the packing + legalisation gap sits, loses or stays flat in every variant that changes the
  placement on the way (-4.8 to +0.1 % on seed 1) and gains least from the repair (+1.5 % over three seeds, rv_soc
  +4.8 %). Its gap to Vivado is not in which LUTs share a letter, and only a small part of it is the bel inside
  the letter.
- Functional check (bitstream decode + rv_soc firmware bench, `bash build/pair/check.sh VARIANT SEED...`):
  11 / 11 vectors pass for pr_c0p7 seeds 1, 2, 3, pr_c0m7 seed 1, pr_xp7 seed 1, pr_f6 seed 1.
- Measurement caveat for whoever continues: the exact import has a noise floor of 3-4 % per run for small edits
  (Vivado's router moves 0.2-0.4 ns between paths when unrelated cells change bel) and of 5-10 % between placements
  (xa5 seed 1: rv_soc -5.6, rv_big +15.3 %). A seed-1 screen cannot see an effect below about 7 %; the -2 %
  stop rule on one seed throws away as many true gains as it stops losses.

## Unfinished, with resume commands
State on disk: worktree build/src/nextpnr-pair (uncommitted edits = docs/drafts/nextpnr-lut-pairing.patch, which
applies to a fresh 9c382b6e tree), binary build/nextpnr-build/pair (`bash build/nextpnr-build/pair_build.sh`),
variants in flow/pair_bench.py, scratch scripts and logs in build/pair/ (ignored by git, they stay on this disk).
1. Nothing is queued. What would settle pr_c0p7 on rv_mul: the full import of seed 3 (`bash flow/pk_full.sh
   <name>_exact` for the four seed-3 names, then `bash flow/pk_vq.sh p7f <names>_full_exact`), and a look at why
   Vivado takes a tenth of our nets as partly routed in the full import (route_log.txt of the two rv_mul seed-1
   full runs) before trusting a 2-7 % difference between two of them.
2. If rv_mul is cleared: the candidate needs only `pair_flags(true)` + `pair_break()` after sa-refine (MODE 39). Before a stack
   patch: rules 2 + 4 alone (`=0,38`, variant pr_c0p6; its 12 sources are being exported by build/pair/s6.sh,
   `bash flow/pk_vq.sh p6 <names>` times them), a THR sweep (`lut-pair-crit=-500,39`, `=500,39`), the full import on
   all 12 runs; then cut the patch down to that path and take it through `install/release_regress.sh`.
3. Not run (sources exported, seed 1, rv_soc and rv_mul unless noted): pr_c0m1, pr_r10m7 (rules from before
   placement, other rule sets / thresholds), pr_xc0m1 rv_mul, pr_c0p1 (post-only, rule 1 alone), pr_xp7 bram /
   rv_big, pk_xm250 seed 3 of rv_mul / bram / rv_big. They were held back to save Vivado runs once their family had
   failed the -2 % rule or sat inside the noise; `bash flow/pk_vq.sh <tag> <name>` times any of them.
4. New nextpnr runs: `bash build/pair/np.sh VARIANT "rv_soc bram rv_big rv_mul" "1 2 3" export` (npwait inside; one
   export per variant name, never re-export under an old name: flow/xroute.py caches by name).
