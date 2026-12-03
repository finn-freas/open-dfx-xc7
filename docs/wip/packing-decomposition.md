# WIP: where the placement gap sits - positions, packing, legalisation, BEL / LUT pins (packing agent, 2026-11-10)

Question: how much of the remaining Fmax gap to Vivado (cb_all2 at 75-90 % of Vivado's own placement) is
(1) global positions, (2) packing (which cells share a slice), (3) legalisation displacement, (4) BEL / LUT-pin
choice inside the slice. Every number below is Vivado's timer on the exact import (flow/exact_src.py sources,
vivado/build_rte.tcl "fixed" mode, Fmax excl. ICAPE2 = 1000 / (5 - wns_noicap)). No placed-mode numbers.

Split with the other agents: replication (nextpnr-afo) and the calibrated delay table (nextpnr-dtab) are theirs, the
global-placement mechanisms belong to the elfPlace audit (docs/wip/elfplace-audit.md). This file owns legalisation,
packing, detailed placement (sa-refine), BEL choice and LUT pins.

## Method
The vref runs (Vivado places the SAME netlist.edf the exact import uses, incl. nextpnr's feed-through LUTs and split
carries; md5 identical over seeds and vref) give V = site + bel of every cell. Our run gives N = place.txt +
macros.txt + lockpins.txt. `flow/pk_mix.py DESIGN SEED --tags ...` writes hybrid sources
`designs/exact/<design>_p5_pk<tag>_s<seed>_exact`:

| tag | sites | slice contents + bels | LUT pins | legal? |
|---|---|---|---|---|
| vown (s0) | V | V | Vivado router | control = vref |
| nfree | N | N | Vivado router | yes |
| nloc | N | N contents, bels by Vivado (LOC only, `loc.txt`) | Vivado router | see results (Vivado may refuse LOCs) |
| vpins | V | V | ours where legal on V's bels | partly: locks dropped where two LUTs share a letter differently or A6 on a 5LUT (counted in pk_info.json) |
| vpNg | N (slice = mean of its cells' N positions, nearest free slice) | V | Vivado router | yes, with displacement (pk_info.json) |
| vpSg | as vpNg, from our solver positions BEFORE legalisation (`-o gp-dump`) | V | Vivado router | yes |
| npVg | V (same rule) | N | ours | yes, with displacement |
| npN2g | our next seed (control for the crossover itself) | N | ours | yes |

"Vivado everything but our BELs" has no legal form: the slices hold different cells, so our bel letters do not
transfer; nloc (our slices, Vivado's bels) is the legal mirror image. Carry chains move as one column piece; block
RAM / DSP sites follow the position source. `vivado/build_rte.tcl` got an optional `loc.txt` (site-only LOC).

Runner: `python3 flow/pk_mix.py DESIGN SEED --tags <tags>` then `bash flow/pk_vq.sh <logtag> <names...>`
(one worker per call, at most two; each run takes its slot through vivado_acquire). Table: `python3 flow/pk_cmp.py nfree vpNg npVg`.
The build/pk scripts named below are scratch (build/ is ignored, they stay on this disk); the tracked tools are flow/pk_mix.py, pk_pins.py, pk_bench.py, pk_cmp.py, pk_cmpfull.py, pk_full.sh, pk_vq.sh, pk_np.sh.

## Results (Vivado timer, exact import, MHz excl. ICAPE2)
Seed 1 (`python3 flow/pk_cmp.py nfree vpNg npVg`):
| design | N = cb_all2 | nfree | vpNg | npVg | V (vref) | vown control |
|---|---|---|---|---|---|---|
| rv_soc | 115.2 | **133.3** | 123.3 | 112.4 | 148.8 | 149.0 |
| bram | 149.1 | **157.7** | 144.3 | 146.0 | 164.1 | - |
| rv_mul | 124.8 | **130.9** | - | - | 159.2 | - |
| rv_big | 88.9 | **100.8** | - | - | 110.9 | - |
rv_soc seed 2: N 109.4, nfree 121.5 (+11.0 %).

Share of the gap N -> V (seed 1, MHz; what could be measured with legal hybrids):
| component | rv_soc | bram | rv_mul | rv_big | how measured |
|---|---|---|---|---|---|
| whole gap | 33.6 | 15.0 | 34.4 | 22.0 | vref - cb_all2 |
| (4) LUT pin choice | 18.1 = 54 % | 8.6 = 57 % | 6.1 = 18 % | 11.9 = 54 % | nfree - cb_all2 |
| (1) + (2) + (3) + BEL choice: sites and bels | 15.5 = 46 % | 6.4 = 43 % | 28.3 = 82 % | 10.1 = 46 % | vref - nfree |
| ... of which positions alone / packing alone | not separable: both crossovers lose the whole of it (rv_soc -10.0 / -2.8, bram -13.4 / -3.1 MHz against their references) | | | | vpNg - nfree, npVg - cb_all2 |
| ... of which BEL choice | not measurable by a hybrid (nloc invalid); xMUX-driven hops on the worst paths suggest about 1 % | | | | structure only |
| ... of which legalisation displacement | not separable: vpSg (Vivado slices at our pre-legalisation positions) 132.6 vs vpNg 123.3 MHz, one run (Collected 2026-11-11) | | | | vpSg - vpNg |

### 1. Half of the measured gap is the pin locks, not the placement
The same sites and bels with the LUT pin locks removed (Vivado's router assigns the LUT inputs, as it does in vref)
gain +15.7 % (rv_soc), +5.8 % (bram), +4.9 % (rv_mul), +13.4 % (rv_big) on seed 1, mean +9.9 % (t 3.7). Share of the
gap N -> V: rv_soc 54 %, bram 57 %, rv_big 54 %, rv_mul 18 %. Like for like (free pins on both sides) cb_all2's
placement is at 90 / 96 / 91 / 82 % of Vivado's, not 77 / 91 / 80 / 78 %.
What the locks do (rv_soc s1, same placement, same sinks, routed net delay by the physical pin nextpnr's router
chose; build/pk/pincmp.py): A1 1335 -> 1161 ps when free, A2 1296 -> 1122, A3 1187 -> 1110, A4 1099 -> 1111,
A5 824 -> 927, A6 841 -> 1015 over all sinks (mean 957 -> 947: no change); on the 50 worst paths A1 963 -> 647
(52 sinks), A2 874 -> 737 (58), A3 752 -> 667, A4 734 -> 650, A5 468 -> 441, A6 920 -> 923, in sum 5.10 -> 4.44 ns per path.
Vivado does NOT get this by putting critical inputs on fast pins: in the free run (lut_pins.txt of rv_soc nfree s2,
build/pk/vpinpolicy.py) the most critical input of a LUT sits on that LUT's fastest used pin in 35 % of the LUTs
(ours 36 %), and its pin histogram is flat (A1 792 .. A5 793, A6 518). The inputs with slack below -1 ns are on A1/A2
in 70 of 402 cases (ours 100). So the gain is the router's freedom to enter the LUT where the route arrives best,
used on the critical nets; a pin fixed by another router's solution takes that away.
Consequences:
- the exact import with pin locks measures placement + nextpnr's pin choice under Vivado's router. For PLACEMENT
  comparisons against vref the lock-free form (`pk_mix.py --tags nfree`) is the like-for-like yardstick; every
  earlier "share of Vivado" number of cb_all2 carries 5-16 % of pin-lock cost.
- the remaining placement gap (nfree -> V) is 10 % rv_soc, 4 % bram, 9 % rv_big, 18 % rv_mul (seed 1).

### 2. Positions against packing: the crossovers do not separate them
Our slices at Vivado's positions are no better than our own placement (rv_soc 112.4, bram 146.0 against 115.2 /
149.1). Vivado's slices at our positions (free pins, so the reference is nfree): rv_soc 123.3 against 133.3 (-7.5 %),
bram 144.3 against 157.7 (-8.5 %). Either way a crossover loses about as much as the whole placement gap: a slice of
one placement has its cells spread over 7-12 grid units (bounding-box half perimeter, median 5-8) in the other, so
the hybrid is neither placement. Slice membership and position cannot be exchanged independently at slice
granularity; what can be said is that neither Vivado's grouping alone nor Vivado's positions alone carries the gain.
(Controls npN2g and vpSg measured 2026-11-11: the crossover onto another seed of our own loses as much or more; see "Collected 2026-11-11".)

### 3. BEL choice
- nloc (our sites, Vivado picks the bels through LOC-only constraints) is NOT a valid hybrid: Vivado refuses many of
  the LOCs (bram: 386 of 1864) and assigns the rest first-fit; rv_soc 122.2, bram 123.7 MHz. Not used.
- Structure of N against V on the same netlist (build/pk/nvstruct.py, seed 1): slices 433 / 456 (rv_soc), 290 / 295
  (bram), 592 / 574 (rv_mul), 638 / 600 (rv_big); flip-flops on x5FF bels 209 / 25, 38 / 12, 257 / 50, 267 / 46;
  LUTs on 5LUT bels 662 / 475, 556 / 522, 933 / 712, 959 / 720. Our wires are shorter on average (mean driver-sink
  distance rv_soc 6.7 against 9.0 grid units, bram 12.0 / 13.1, rv_mul 7.2 / 8.6, rv_big 7.2 / 8.4). 57-61 % of the
  cell pairs sharing a slice in V also share one in N on the CPUs, 84 % on bram. LUT -> flip-flop pairs (fanout 1)
  in one slice: 407 of 417 in N, 408 of 417 in V (rv_soc): the packer and Vivado keep the same pairs together.
- Nearly all of our x5FF flip-flops are alone on their letter (rv_soc s1: 199 lone, 10 next to an xFF): the
  packer's LUT + flip-flop pairs whose LUT landed on a 5LUT bel (the flip-flop follows at a fixed offset; lut6-first
  skips clustered cells). Their Q leaves through the xMUX pin. On the 50 worst paths that is 0.1-0.9 xMUX-driven
  hops per path (build/pk/xmux_paths.py), so the expected gain is about 1 %.
- Block-RAM outputs (build/pk/ramarcs.py, ramtab.py): our first LUT level sits closer to the RAM than Vivado's
  (rv_soc mean 2.0 against 7.2 grid columns) and is slower (932 against 699 ps). Pooled over vref + cb_all2 s1-6 of
  all four designs, a RAM-output arc costs about 1050-1200 ps at 1-5 columns and 930 at 6, flat over the RAM's own
  five rows, against 780-920 ps for a slice-driven arc: nothing is gained by standing next to the RAM. The global
  placer's and sa-refine's estimates reward exactly that (a delay-model matter; `ramflat` below is the sa-refine
  side only and does not move the cells, because the annealer starts from the global placer's positions).

### 4. Legalisation displacement
Solver position -> legal bel (gp-dump, rv_soc s1): mean 2.8, median 1.8, p90 6.3 grid units; 630 of 2503 cells are
still on their legalised tile after sa-refine. Its Fmax share is not measured yet (vpSg against vpNg pending).

## Prototypes (worktree build/src/nextpnr-pack = release tree 49a2d45e, binary build/nextpnr-build/pack)
All opt-in; without the options FASM is identical to cb_all2 on rv_soc, bram, rv_mul, rv_big seeds 1-3 (12 of 12,
pk_noop2, build/pk/np_noop.sh). Variants live in flow/pk_bench.py (cb_all2 + extra arguments on the pack binary).
The source edits are build/pk/patch_*.py (idempotent, in the order gpdump, xmux, ramflat, xavoid, xavoid2, xavoid3,
pincrit, pincrit2, slackdump, slackdump2, pinsort, pinsort2, pinsort3).

### `-o lut-pin-sort=ROUNDS[,MODE]` (pk_ps1m3 = 1,3): the candidate
After routing, a timing analysis gives the setup slack of every LUT input. For every letter position the inputs are
ordered by slack and take the physical pins fastest first (A6 where the A6 permutation is legal, then A5 .. A1);
MODE bit 0 includes single-input LUTs, bit 1 the 5LUT + 6LUT pairs (their shared inputs, A5 .. A1). The nets of the
reordered LUTs are ripped up and router2 runs again with the permutation pips of those LUTs restricted to the chosen
pin (is_pip_unavail). LUT RAM / SRL letters and LUTs with constant or dedicated inputs are left alone.
rv_soc s1: 1224 letters, 1117 reordered, 3449 inputs moved, 1391 nets rerouted, +17 s; the second route ends legal
(router1 check: 0 arcs). Bitstream check (decode + firmware bench, flow/dpl_check.sh): rv_soc s1, s2, s3 11/11 with 1,3 and s1 11/11 with 1,7. MODE bit 2 rips up every net for the second route (pk_ps1m7).
Clean single-purpose tree: build/src/nextpnr-pinsort, binary build/nextpnr-build/pinsort
(build/pk/mk_pinsort_tree.sh), patch docs/drafts/nextpnr-lut-pin-sort.patch (2 files, +165 lines). Without the option
FASM identical to cb_all2; with it FASM identical to the pack binary's pk_ps1m3 and pk_ps1m7 (rv_soc s1).
Vivado timer: see "Evaluation" below.
Offline forerunner (flow/pk_pins.py --policy sortn: reorder the lock file by nextpnr's slack dump, single LUTs only,
Vivado routes): rv_soc s1 115.2 -> 120.1 MHz (+4.3 %).

### Screened and dropped / parked
- `-o lut-pin-crit=PS[,EXP]` (pk_pc600, pk_pc1000, pk_pc600e4, pk_pc1000e4): router; a LUT permutation pip onto
  physical pin p costs PS * (1 - crit^2)^EXP * fast(p) more, so slack inputs take the slow pins. Vivado timer, exact
  import, seed 1: rv_soc -2.6 %, bram 0.0 %. The Vivado-critical sinks hardly move to faster pins (rv_soc A1+A2 13 -> 10
  of 39). Dropped.
- sa-refine key `xmux=PS` (pk_xm250): arcs driven from a 5LUT or x5FF bel cost PS more; lut6-first also runs before
  the annealer. rv_soc x5FF flip-flops 209 -> 124, 5LUT 662 -> 567. Not timed (queue).
- `-o xmux-avoid=MASK` (pk_xa5 = 1 + 4): validity rules, 1 = no x5FF next to a used xFF, 2 = no 5LUT with an external
  output next to a used 6LUT, 4 = no flip-flop alone on an x5FF. pk_xa5: x5FF 0 on all designs, rv_soc 5LUT 461 /
  6LUT 1287 / 447 slices (Vivado 475 / 1273 / 456). Not timed yet (queue); expected about 1 %.
- sa-refine keys `ramflat=R`, `ramc=PS` (pk_rf6): RAM-output arcs estimated as at least R columns away. Moves the
  first LUT level hardly at all (rv_soc mean RAM-output distance 3.66 -> 3.78). Not pursued.
- `-o gp-dump=FILE` (solver position + legal bel of every cell), `-o pin-slack-dump=FILE` (nextpnr's setup slack of
  every LUT input after routing): diagnostics for flow/pk_mix.py (vpSg) and flow/pk_pins.py.

## Evaluation of lut-pin-sort (Vivado timer)
Exact import (our placement + our pins, Vivado routes), % Fmax against cb_all2 on the same seed, seeds 1 2 3
(`python3 flow/pk_cmp.py nfree pk_ps1m3`):
| variant | rv_soc | bram | rv_big | rv_mul | mean (t, n) | share of Vivado |
|---|---|---|---|---|---|---|
| nfree (no pin locks; upper reference) | +15.7 +11.0 | +5.8 | +13.4 | +4.9 | +10.1 (4.8, 5) | 86/96/91/82 % |
| pk_ps1m3 = `-o lut-pin-sort=1,3` | +12.2 +8.0 +11.5 | -0.3 -0.9 +3.2 | +13.7 +4.8 -0.9 | +4.4 +8.7 +14.1 | **+6.5 (4.0, 12)** | 83/90/93/81 % |
Per design: rv_soc +10.6, bram +0.7, rv_big +5.9, rv_mul +9.1 %. 9 of 12 runs gain; the three that do not are within
1 % (bram s1 / s2, rv_big s3). cb_all2 itself is at 75 / 90 / 88 / 74 % of vref on these seeds.
`-o lut-pin-sort=1,7` (pk_ps1m7, full second route) produces the same pins as 1,3 on all 12 runs (lockpins.txt and
place.txt identical, build/pk/lockeq.sh), so its exact import IS the row above (run for rv_soc s1, bram s1, rv_mul s1:
129.3, 148.6, 130.3 MHz, the same numbers).

Full import (our placement, our pins AND nextpnr's own routes, Vivado only times them = the bitstream's real timing;
`bash flow/pk_full.sh <exact name>` then `python3 flow/pk_cmpfull.py pk_ps1m3 pk_ps1m7`), MHz:
| design seed | cb_all2 exact | cb_all2 full | 1,3 exact | 1,3 full | 1,7 full |
|---|---|---|---|---|---|
| rv_soc s1 | 115.2 | 114.8 | 129.3 (+12.2 %) | 121.2 (+5.5 %) | 123.8 (+7.8 %) |
| rv_soc s2 | 109.4 | 105.1 | 118.2 (+8.0 %) | - | 112.9 (+7.4 %) |
| bram s1 | 149.1 | 140.9 | 148.6 (-0.3 %) | 140.2 (-0.5 %) | 138.0 (-2.1 %) |
| bram s2 | 150.3 | 144.5 | 149.0 (-0.9 %) | - | 140.3 (-2.9 %) |
| rv_big s1 | 88.9 | 84.4 | 101.0 (+13.7 %) | - | 98.2 (+16.4 %) |
| rv_big s2 | 98.4 | 95.6 | 103.1 (+4.8 %) | - | 99.2 (+3.8 %) |
| rv_mul s1 | 124.8 | 120.0 | 130.3 (+4.4 %) | 119.5 (-0.4 %) | 123.1 (+2.5 %) |
| rv_mul s2 | 113.9 | 109.9 | 123.9 (+8.7 %) | - | 119.7 (+8.9 %) |
1,7 in the full import: mean +5.2 % (t 2.3, 8 runs); rv_soc +7.6, rv_big +10.1, rv_mul +5.7, **bram -2.5 %**.
Reading:
- nextpnr's own routing of cb_all2 is 0-6 % behind Vivado routing the same placement and pins (rv_soc 0.3 / 3.9 %,
  bram 5.5 / 3.9, rv_big 5.1 / 2.8, rv_mul 3.8 / 3.5).
- With the incremental second route (1,3) only part of the pin gain reaches the bitstream (rv_soc +5.5 %, rv_mul
  -0.4 %); ripping up every net for the second route (1,7) keeps more (rv_soc +7.8 %, rv_mul +2.5 %).
- bram loses 2-3 % in its real routing on both seeds: the pin order is worth nothing there (exact import +0.7 %;
  most of its LUTs are 5LUT + 6LUT pairs and its worst paths start at block RAM outputs) and the second route is
  worse than the first. nextpnr's own timer sees that loss on bram (-1.5 / -6.5 / -2.5 %) but also reports -5 to
  -8 % on rv_big where Vivado measures +4 to +16 %, so it cannot serve as a guard.

**Verdict: not adopted into the patch stack.** The exact import passes the rule on its own (+6.5 %, t 4.0, no design
below cb_all2 on its seed mean), but the bitstream's real timing loses on bram (-2.1, -2.9 %), and "no design
losing" is the rule. The option stays a draft, opt-in: docs/drafts/nextpnr-lut-pin-sort.{patch,md}; the patch
is a `git format-patch` file ready for the stack (tree e85eb04e after it; install/patches untouched).
Next step for it: restrict the reordering to LUTs with an input near the critical slack (so that bram is left
alone), re-measure with the full import on all 12 runs (seed 3 full pairs are prepared, not run).

## lut-pin-sort, second round (2026-11-10 evening)
Code: `lut_pin_sort` v2 in build/src/nextpnr-pack and, as a second commit (dc38fd0f, later amended by the guard
fixes of build/pk/pinsort_v2.cc), in build/src/nextpnr-pinsort. `-o lut-pin-sort=ROUNDS[,MODE[,MARGIN_PS]]`, MODE
bits: 0 single-input LUTs, 1 5LUT + 6LUT pairs, 2 full second route, 3 keep the second route only if our own worst
setup slack did not get worse (else the first route is restored exactly: FASM identical), 4 control (no pin forced,
second route only), 5 untimed inputs take the worst slack of the carry cells their LUT drives; MARGIN_PS: only
positions with an input within the margin of the worst slack.

Three findings changed the picture of the first round:
1. **A bug decided the first round's numbers.** 20-30 % of the LUT inputs have no setup slack in our timer (rv_soc
   1543 of 6691, bram 1067 of 3692, rv_mul 2073 of 8728; build/pk/sentinel.py): LUTs that only feed carry DI inputs,
   which have no timing arcs in the chipdb (the carry-DI patch adds them). Their slack is a sentinel that sorted
   FIRST, so these inputs got the fastest pins. That is what gained on the CPUs (their Vivado-critical paths run
   through carry DI) and what cost bram. With untimed inputs last (pk_ps7n = 1,7 on v2) the full import gives rv_soc
   +2.6 / +7.1, bram +1.6 / -6.6, rv_big +9.0, rv_mul +1.3 % (seeds 1 / 2).
2. **A second route is a new random draw.** router2 seeds its per-thread random streams and shuffles the route queue
   from the context's generator, so routing the same placement with the same pins again gives another result:
   control pk_ps23 (MODE 16, no pin forced): our own Fmax bram 120.1 -> 125.2 / 130.4 -> 125.5, rv_soc 98.0 -> 100.4 /
   98.5 -> 101.9 MHz; Vivado timer, full import, seed 1: bram +1.3 %, rv_soc -3.3 %. A single full-import run of any
   variant that routes again therefore carries about +-3 % (bram up to 6 %) of routing noise; the first round's
   "bram -2.5 %" is inside it, and so are single-seed gains of that size.
3. The carry stand-in (MODE 32, pk_ps39) reproduces the first round's order; bram s1 full import -6.1 %. Dropped.
   A margin with a full second route (pk_ps7b = 1,7,1000: 38-84 positions reordered) keeps the noise and loses the
   gain: rv_soc +0.9, bram -1.5 % (seed 1). Dropped.

Consequence for the design of the pass: no full second route, and no second route kept on faith. The pin-swap
form: only positions with an input near the worst slack, the nets of those positions rerouted incrementally, the
result kept only if our own worst setup slack did not get worse, a few rounds.
- pk_psx10 = `lut-pin-sort=3,11,500` (margin 10 % of the 5 ns period, 3 rounds) and pk_psx7 = `1,15` (everything,
  full second route, kept only if not worse) are in the Vivado queue (full import).
  rv_soc s1 with psx10: rounds 1 and 2 kept (worst slack -5.206 -> -5.076 -> -4.878 ns), round 3 dropped; own Fmax
  98.0 -> 101.2 MHz. When every round is dropped the FASM is identical to cb_all2 (rv_soc s1, 150 ps margin).
Full import, MHz (% against cb_all2's own routing on the same seed); 1,7 = untimed inputs last, full second route; psx10 = 3,11,500; psx7 = 1,15; ps23 = second route without pin change (`python3 flow/pk_cmpfull.py ...`):
| design seed | cb_all2 full | pk_ps7n full | pk_psx10 full | pk_psx7 full | pk_ps23 full |
|---|---|---|---|---|---|
| rv_soc s1 | 114.8 | 117.8 (+2.6 %) | 114.4 (-0.3 %) | - | 111.0 (-3.3 %) |
| rv_soc s2 | 105.1 | 112.6 (+7.1 %) | 105.1 (+0.0 %) | - | - |
| bram s1 | 140.9 | 143.1 (+1.6 %) | 148.7 (+5.5 %) | - | 142.7 (+1.3 %) |
| bram s2 | 144.5 | 134.9 (-6.6 %) | - | - | - |
| bram s3 | 137.9 | 131.7 (-4.5 %) | 146.3 (+6.1 %) | - | - |
| rv_big s1 | 84.4 | 92.0 (+9.0 %) | 83.4 (-1.1 %) | - | 91.2 (+8.1 %) |
| rv_big s2 | 95.6 | - | - | - | - |
| rv_mul s1 | 120.0 | 121.6 (+1.3 %) | 120.0 (+0.0 %) | - | 114.2 (-4.9 %) |
| rv_mul s2 | 109.9 | - | 112.1 (+2.0 %) | - | - |

Pairs: in our netlist a 5LUT + 6LUT pair shares one logical input index space (up to five nets, A6 is the O6 / O5
select and carries no signal), so "the input only the 6LUT uses goes to A6" has no counterpart here; MODE bit 1 sorts
the shared inputs over A5 .. A1, the same pin for both halves by construction.
Router-side alternative ("treat the inputs of one LUT as interchangeable sinks during routing, bind afterwards"):
this is what router2 already does on this architecture. The sink of an arc is the logical LUT input; the physical
pins reach it through LUT_PERMUTATION pseudo-pips whose delay is the per-pin delay of the tuned chipdb, and
fixup_routing turns the pips used into the pin binding. What limits it is the cost (congestion-negotiated first-come
entry, own-timer criticality), not the mechanism; `-o lut-pin-crit` tried to bias that cost and lost (above).

## Pin-swap form: verdict (2026-11-11, provisional)
**A whole second route is a new random draw, and that noise is larger than any pin effect.** Route-again control
(pk_ps23: every net ripped up and routed again, no pin forced), full import, seed 1, against the first route:
rv_soc -3.3 %, bram +1.3 %, rv_big +8.1 %, rv_mul -4.9 %. Full-import comparisons of anything that routes the
design again cannot decide at three seeds; this applies to every router-side experiment.

pk_psx10 = `-o lut-pin-sort=3,11,500`: positions with an input within 500 ps (10 % of the period) of the worst slack,
pairs included, the nets of those positions rerouted incrementally, up to three rounds, a round kept only if our own
worst setup slack did not get worse, else the previous route restored bit-exactly. Chipdb build/chipdb-rcal-a6pd
(no carry-DI arcs); every pair is on cb_all2's placement (place.txt + macros.txt identical, build/pk/placeeq.sh).
Full import, % against cb_all2's own routing, seeds 1 2 3 (`python3 flow/pk_t3.py full pk_psx10 pk_ps23`):
| design | cb_all2 full MHz | pk_psx10 | route-again control (seed 1) |
|---|---|---|---|
| rv_soc | 114.8 105.1 (=) | -0.3 +0.0 +0.0 | -3.3 |
| bram | 140.9 144.5 137.9 | +5.5 +0.0 +6.1 | +1.3 |
| rv_big | 84.4 95.6 (=) | -1.1 +0.0 +0.0 | +8.1 |
| rv_mul | 120.0 109.9 (=) | +0.0 +2.0 +0.0 | -4.9 |
| mean | | +1.0 % (t 1.5, n 12) | +0.3 % (n 4) |
"(=)": the guard dropped every round and the FASM is identical to cb_all2 (6 of the 12; build/pk/same.sh), so the
result is the base's by construction. Over the 15 runs (incl. hft_tick) 29 rounds were kept, 31 dropped.
hft_tick is not in the full-import rows: one full import holds a Vivado slot for 50 minutes (7896 routes to set).

**PROVISIONAL.** The full import used here (flow/pk_full.sh: nextpnr's routes handed to Vivado through
build_rte.tcl) was found by the router agent not to be faithful: Vivado rejects 8-15 % of the nets (nearly all of
them leave their slice through an xMUX pin) and re-routes them itself. A verified full import is being built
(docs/wip/full-import.md); pk_psx10 is to be re-measured on it, with the corrected timer as its guard. Every
full-import number in this file (this table, the first round's, the route-again controls) carries that caveat; the
exact-import numbers do not.

**Verdict (provisional): safe, no measurable gain; not adopted.** Per design -0.1 / +3.9 / -0.4 / +0.7 %; two designs are a hair
below cb_all2 (one run each, -0.3 and -1.1 %), so "no design below cb_all2" is not met, and only bram shows something
(two of three seeds +5.5 / +6.1 %). The exact import of pk_psx10 was not run. The code stays an opt-in draft:
docs/drafts/nextpnr-lut-pin-sort.patch (two commits on 49a2d45e; if it is ever taken up it would be release patch
0042, after the carry-DI chipdb gives the untimed inputs a slack).

## Cost-based legaliser and detailed-placement candidates (2026-11-11)
All opt-in in build/src/nextpnr-pack (docs/drafts/nextpnr-pack-experiments.patch); without the options FASM is
identical to cb_all2 (pk_noop4, 12 of 12). Exact import, Vivado timer, chipdb build/chipdb-rcal-a6pd, % against
cb_all2 on the same seed, seeds 1 2 3 (`python3 flow/pk_t3.py exact pk_lcs1 pk_sl6`). hft_tick (period 4 ns) is the
fifth design (flow/pk_hft.py).

A single seed cannot screen these: a change in the legaliser moves the annealer's start point, which is worth a new
seed (cb_all2's own seeds: rv_soc 109-115, rv_mul 114-125, rv_big 89-106 MHz). Only 3-seed rows are verdicts.

### `-o legal-cost=R[,DISP[,MODE[,K]]]` (static placer legaliser)
An unclustered LUT / flip-flop (about 600 per design; clusters keep the random nearest-first search) takes the
cheapest free legal bel within R tiles of its solver position.
- MODE 0 (pk_lc3 = `3`): cost = sum over its arcs of (1 + timing weight x crit^exp) x predicted delay (the cost of the
  block-RAM assignment legaliser). Seed 1: rv_soc +2.0, bram -0.5, rv_mul -5.9 %. Parked.
- MODE 1 (pk_lcs1 = `5,0,1,1`): cost = exact bounding-box wirelength change of the cell's nets + K x a term that
  charges negative slack only: per arc 0.01 per ps of worsening + b x violation, b eight times larger when the move
  worsens the slack and growing with (violation / 2 ns)^2; the slack after the move from the placer's own delay
  estimate. No critical-first ordering; no swap of placed cells (sa-refine follows anyway).
  | variant | rv_soc | bram | rv_big | rv_mul | hft_tick | mean |
  |---|---|---|---|---|---|---|
  | pk_lcs1 | +5.7 +1.5 +2.8 | -2.2 -0.6 +7.4 | +7.1 [-12.4] +0.2 | -5.0 -7.1 -3.4 | -3.6 -1.7 -3.2 | -0.2 % (14 valid runs) |
  rv_big s2 is not a valid exact import: Vivado refused 12 CARRY4 of one chain ("routing contention at BOUTMUX") and
  placed the chain itself (place_log.txt "failed 24"; normal is 0-5), so it is left out of the mean.
  **Verdict: not adopted.** Mean of the 14 valid runs -0.2 %. It is design-dependent, not noise: rv_soc gains on all
  three seeds (+3.3 %), rv_mul and hft_tick lose on all three (-5.2 %, -2.8 %). Both cost shapes lose rv_mul, the
  signature of every earlier timing-pull experiment (docs/wip/gap-analysis.md): the delay estimate on the high-fanout
  operand nets is the limit, not the search. K sweep (pk_lcs01, pk_lcs10) built and exported, not timed.

### sa-refine keys (detailed placement)
- `pslice=P` (pk_sl6 = 0.6; default 0.3): share of whole-slice swap moves (sa-refine already has them;
  this doubles their share).
  | variant | rv_soc | bram | rv_big | rv_mul | hft_tick | mean |
  |---|---|---|---|---|---|---|
  | pk_sl6 | +2.0 +7.1 +0.3 | -1.8 +0.5 +4.4 | +9.7 +3.4 -7.0 | +0.6 -9.8 -1.3 | -1.9 -3.6 -1.8 | +0.1 % (t 0.0, n 15) |
  All 15 imports valid (0-10 refused placements). **Verdict: not adopted.** Per design +3.1 / +1.0 / +2.0 / -3.5 /
  -2.4 %: no net effect, hft_tick below cb_all2 on all three seeds, rv_mul on two.
- `pincap=C:pinw=W` (pk_pin = 40, 0.2): pin-congestion term, demand of a tile = connected input pins x type weight
  (LUT 1, flip-flop 2, LUT RAM 2, carry 0), cost W x demand above C per movable cell. rv_soc s1: demand above 40
  falls from 3638 to 2095. 3 seeds x 5 designs timed (2026-11-11): **not adopted**, see "Collected 2026-11-11".
- `wlspan=N` (pk_ws = 40): nets with a bounding box above N tiles leave the wirelength cost (timing arcs stay).
  3 seeds x 5 designs timed: **not adopted**, see "Collected 2026-11-11".
- `wlpass=K` (pk_wp = 2): K greedy wirelength-only sweeps before the annealing (rv_soc s1: 16012 -> 15728).
  3 seeds x 5 designs timed: **not adopted**, see "Collected 2026-11-11".
- Occupancy-driven spreading before site assignment: this is what the electrostatic global placer does up to
  legalisation (density bins, target utilisation); no separate variant.
- Timing at 1/4 weight (cb2_lam25): measured earlier, +0.7 %, neutral.

## Collected 2026-11-11 (collection agent, after the 08:15 disk-full stop)
The late results were only in the Vivado result directories. Read from `C:\Users\finnf\open-dfx-xc7-vivado\build\
exact` (Vivado timer, exact import, % Fmax vs cb_all2 = ua_dxy (hft_tick: cb_all2) on the same seed). The nextpnr
run directories build/qor/oxc7/pk_* were deleted in the disk cleanup; the tables below need only the Vivado-side
files and the exported sources in designs/exact, which remain. Every run was checked for status `rc 0`, slack.txt,
timing.rpt, Vivado exit line and the refused-placement count ("failed N").

### Lock-free yardstick nfree, seeds 1-3 (`python3 build/pk/cmp.py nfree`) - confirmed from the files
| design | s1 | s2 | s3 | seed mean | share of Vivado (vref) |
|---|---|---|---|---|---|
| rv_soc | +15.7 | +11.0 | +13.8 | +13.5 | 86 % |
| bram | +5.8 | +5.3 | +10.4 | +7.2 | 96 % |
| rv_big | +13.4 | +6.1 | +1.5 | +7.0 | 94 % |
| rv_mul | +4.9 | +8.5 | +17.6 | +10.3 | 82 % |
Mean +9.5 % (sd 5.0, t 6.6, n 12); every run positive; refused placements 0-5 on every run (controls 0-5).
The seed-1 reading holds on three seeds: removing our LUT pin locks alone is worth 5-18 % under Vivado's router.

### Crossover controls (seed 1, single runs)
| hybrid | rv_soc MHz | bram MHz | reference |
|---|---|---|---|
| cb_all2 (N, pins locked) | 115.2 | 149.1 | - |
| npVg: our slices at Vivado's positions (earlier) | 112.4 (-2.4 %) | 146.0 (-2.1 %) | cb_all2 |
| npN2g: our slices at OUR seed-2 positions (control) | 112.3 (-2.5 %) | 135.3 (-9.3 %) | cb_all2 |
| nfree (N, pins free) | 133.3 | 157.7 | - |
| vpNg: Vivado's slices at our final positions (earlier) | 123.3 (-7.5 %) | 144.3 (-8.5 %) | nfree |
| vpSg: Vivado's slices at our solver positions before legalisation | 132.6 (-0.5 %) | not run | nfree |
Refused placements 1-3 on every hybrid. Reading (single runs, single-run sd about 5 %):
- Moving our slices to another placement of our own costs as much as moving them to Vivado's (rv_soc -2.5 vs
  -2.4 %) or more (bram -9.3 vs -2.1 %). So the crossover loss is a cost of the crossover itself, not evidence that
  Vivado's positions are worse for our slices; the decomposition into "positions" and "packing" stays not
  separable by crossovers (section 2 stands, now with its control).
- Vivado's slices sit better at our pre-legalisation solver positions (132.6) than at our final, legalised and
  annealed positions (123.3, +7.5 %), and there come within 0.5 % of our own lock-free result. Inferred, one run:
  our legaliser / sa-refine shape the final positions around OUR slice grouping; nothing here says legalisation
  displacement costs Fmax by itself. vpSg on bram (source not exported) and seeds 2-3 would be needed to say more.
- Not run: rv_mul vpNg / npVg s1 (sources exported, not part of this collection).

### sa-refine keys, 3 seeds x 5 designs (`python3 flow/pk_t3.py exact pk_pin pk_ws pk_wp`, invalid runs removed)
| variant | rv_soc | bram | rv_big | rv_mul | hft_tick | mean (sd, t, n) | seed mean per design |
|---|---|---|---|---|---|---|---|
| pk_wp `wlpass=2` | +1.8 +5.6 -1.9 | -0.6 -0.7 +5.0 | +16.0 [x] -0.7 | -6.6 +0.1 +3.4 | -8.4 -0.7 -1.5 | +0.8 % (5.8, 0.5, 14) | +1.8 / +1.2 / +7.7 / -1.1 / -3.5 |
| pk_pin `pincap=40:pinw=0.2` | +0.9 -3.0 +6.4 | -0.6 -0.7 +5.0 | +9.8 [x] -5.8 | -3.9 [broken] -1.4 | +1.8 -4.7 -6.3 | -0.2 % (4.9, -0.1, 13) | +1.4 / +1.2 / +2.0 / -2.7 / -3.0 |
| pk_ws `wlspan=40` | -1.5 -0.6 -3.4 | -0.8 -0.8 +4.4 | +12.2 [x] -6.4 | +1.2 -5.9 +1.4 | -1.8 -2.2 -4.9 | -0.6 % (4.7, -0.5, 14) | -1.8 / +0.9 / +2.9 / -1.1 / -3.0 |
[x] = rv_big s2 not an exact import: refused placements 20 (wlpass, +1.6 %), 21 (pincap, -11.8 %), 23 (wlspan,
-10.7 %) against the control's 4. With them included: wlpass +0.8 % (n 15), pincap -1.0 % (n 14), wlspan -1.3 %
(n 15); no verdict changes. [broken] = rv_mul pincap s2 ended with "no space left on device" in the route step
(status rc 1, no timing.rpt): its slack.txt holds a partial -5.091 that pk_t3.py still counts (-13.0 %), because
pk_t3.py does not check status.txt; left out here.
**Verdicts: none adopted.** wlpass=2: +0.8 % (t 0.5), rv_mul and hft_tick below cb_all2 on their seed means.
pincap/pinw: -0.2 %, rv_mul and hft_tick below. wlspan: -0.6 %, four of five designs below. hft_tick loses on its
seed mean with all three keys, as with pslice and legal-cost before them.
Runs: 11 wlpass, 7 pincap and 0 wlspan imports existed at the stop; this collection ran the missing 26 from the
exported sources (build/pk/vq.sh workers col1 / col2, 10:45-12:38, results build/pk/vq_col{1,2}.res). rv_soc
wlpass s1 shows an empty line in vq_col1.res: the WSL launcher returned early, Vivado itself finished at 10:47:42
(complete files, exit line), so the run is valid and counted.

## Candidate mechanisms (coordinator's list), mapped on the decomposition
| mechanism | what the decomposition says | status |
|---|---|---|
| clean-up after the moves that redoes pin choice | pin locks = 18-57 % of the measured gap | prototyped: lut-pin-sort (above) |
| BEL-in-site clean-up | 199-267 lone x5FF flip-flops per CPU design, 0.1-0.9 xMUX hops on the worst paths | prototyped: `xmux-avoid=5`, sa-refine `xmux=250`; Vivado timing not run (sources of pk_xa5 s1-3 rv_soc / bram / rv_mul s1 / rv_big s1 and pk_xm250 s1-3 are exported) |
| (a) cost-based collision resolution in the legaliser | 3 seeds x 5 designs measured | `legal-cost`: not adopted (-0.2 %; rv_mul, hft_tick lose on every seed) |
| (b) whole-slice swaps; (b2) pin congestion in the cost (pin weights LUT 1, FF 2, LUTRAM 2, carry 0) | pslice 3 seeds x 5 designs measured; pin term built | `pslice=0.6`: not adopted (+0.1 %); `pincap/pinw`: not adopted (-0.2 %, 2026-11-11) |
| (c) sa-refine timing weight at 1/4 of the global weight | measured earlier: cb2_lam25 (lambda 0.25 instead of 0.7) +0.7 %, neutral (docs/wip/gap-analysis.md) | done before, neutral |
| (d) long nets left out of the cost; (f) wirelength recovery pass | built (`wlspan`, `wlpass`; legal-cost skips nets above 64 sinks) | `wlspan=40` -0.6 %, `wlpass=2` +0.8 %: not adopted (2026-11-11) |
| LUT + flip-flop pairs as rigid shapes | the packer and Vivado keep the same pairs together (rv_soc 407 / 408 of 417 fanout-1 pairs in one slice); the pair then lands on 5LUT + x5FF in ours | covered by xmux-avoid bit 4 |
| flip-flops with no placed driver or load placed last | none exist in the four designs (flip-flops with neither a driving cell nor a load: 0; build/pk/orphans.py). In the static placer such a cell has no net force and is legalised from its random start position | nothing to gain here |

## Resume
State on disk: worktrees build/src/nextpnr-pack (all experiments, uncommitted; diff = docs/drafts/
nextpnr-pack-experiments.patch; rebuild with build/nextpnr-build/pack_build.sh) and build/src/nextpnr-pinsort
(lut-pin-sort only, two commits on 49a2d45e = docs/drafts/nextpnr-lut-pin-sort.patch); binaries
build/nextpnr-build/pack and build/nextpnr-build/pinsort; scratch scripts, logs and source edits in build/pk/
(ignored by git). Chipdb of every run in this file: build/chipdb-rcal-a6pd (no carry-DI arcs).
- variants: flow/pk_bench.py (place_bench.py command line; rv_mul: variant name + `_dq`), hft_tick: flow/pk_hft.py
- one variant end to end (nextpnr runs + exact export, five designs): `bash build/pk/runv.sh "pk_sl6" "rv_soc bram rv_mul rv_big hft_tick" "1 2 3"`
- hybrids: `python3 flow/pk_mix.py DESIGN SEED --tags nfree vpNg npVg vpSg npN2g`; full-import source of an exported
  run: `bash flow/pk_full.sh <name>_exact` (not faithful, see the pin-swap section)
- Vivado: `bash flow/pk_vq.sh <logtag> <names...>` (one worker, fair queue of vivado_slot.sh, no net-delay dump;
  at most two workers); check `failed N` in place_log.txt of every result (above ~10 the import is not exact)
- tables: `python3 flow/pk_t3.py exact pk_lcs1 pk_sl6`, `python3 flow/pk_t3.py full pk_psx10 pk_ps23`,
  `python3 flow/pk_cmp.py nfree pk_ps1m3` (four designs, older rows)
Built and exported, not timed (sources in designs/exact):
1. legal-cost K sweep: `*_pk_lcs01_s1_exact`, `*_pk_lcs10_s1_exact` (four designs), `rv_big_p5_pk_lc3_s1_exact`,
   `*_pk_lc6_s1_exact`
2. (DONE 2026-11-11) sa-refine keys pk_pin / pk_ws / pk_wp, 3 seeds x 5 designs timed; only rv_mul pk_pin s2 is
   broken (disk full) and the three rv_big s2 imports are not exact
3. (DONE 2026-11-11) nfree seeds 2-3: `{bram,rv_big}_p5_pknfree_s{2,3}_exact`, `rv_mul_p5_pknfree_s{2,3}_exact`, `rv_soc_p5_pknfree_s3_exact`
4. crossover controls: `rv_soc_p5_pknpN2g_s1_exact`, `bram_p5_pknpN2g_s1_exact`, `rv_soc_p5_pkvpSg_s1_exact` DONE
   2026-11-11; `rv_mul_p5_pk{vpNg,npVg}_s1_exact` still not timed
5. BEL variants (now with the LUT-pairing agent, docs/wip/lut-pairing.md): `*_pk_xa5_*`, `*_pk_xm250_*`
6. pin swap on the verified full import once it exists (docs/wip/full-import.md); route-again controls for seeds 2-3
   (`*_pk_ps23_s{2,3}_full_exact` sources exist)
