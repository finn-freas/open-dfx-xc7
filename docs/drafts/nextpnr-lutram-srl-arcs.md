# nextpnr-lutram-srl-arcs (draft, not posted, not in the release)

Base: release tree 33a16c2a (patches 0001-0042, TREE b146bc93). Worktree build/src/nextpnr-lram (branch lram, commit
af6533a2), build build/nextpnr-build/lram (`bash build/nextpnr-build/lram_build.sh`). Patch:
docs/drafts/nextpnr-lutram-srl-arcs.patch (+160 in himbaechel/uarch/xilinx/{gen/xilinx_gen.py, xilinx.cc, xilinx.h};
applies to 33a16c2a, and on top of docs/drafts/nextpnr-timer-cal2.patch). Generator input and tools:
docs/drafts/nextpnr-lutram-srl-arcs/ (lutram-timing-xc7a50t.json, vivado-arcs.tsv = every Vivado arc per specimen cell
with the library / routed values, the net shift and the value taken; gen.sh). Agent note: docs/wip/lutram-arcs.md.
Nothing installed; build/chipdb*, build/tmr/*, install/ untouched. New chipdb: build/lram/chipdb-lram (release inputs
+ this JSON, sha256 fb83151b...).

## Problem
LUT-RAM and shift-register LUTs are packed to SLICE_LUTX cells, and every SLICE_LUTX cell used the plain LUT timing
variant: address pins -> O6 / O5 as a LUT, plus generic setup / hold guesses on WA1-WA8 (100/500 ps), WE (100/600)
and DI1 (100/100) that were never measured. Inventory (`-o lutram-timing-dump` on the release-timing chipdb
build/chipdb-rcal-a6pd-cdi, specimens and benchmarks; generator source):

| configuration (nextpnr port) | before | Vivado |
|---|---|---|
| every LUT-RAM / SRL output O6 / O5 | combinational from the address pins only; no clock-to-out | `Prop_ramd32_CLK_O`, `Prop_ramd64e_CLK_O` 1.31-1.35 ns, `Prop_srl16e_CLK_Q`, `Prop_srlc32e_CLK_Q` 1.61-1.63 ns |
| SRLC32E Q31 (MC31) | class IGNORE: no arrival, cascades untimed | `Prop_srlc32e_CLK_Q31` 1.13 ns |
| SRL16E D (packed to DI2) | no arc: untimed endpoint | `Setup_srl16e_CLK_D` |
| RAMD32 on a 6LUT (RAM32M / RAM32X1D data, DI2) | no arc: untimed endpoint | `Setup_ramd32_CLK_I` |
| WA8 (RAM256X1S) | no arc | `Setup_ramd64e_CLK_WADR7` |
| DI1 (SRLC32E D, RAMD64E I, RAMD32 on a 5LUT), WA1-WA7, WE / CE | generic 100 / 500 / 600 ps, any position | per LUT position, -0.16..+0.53 ns (below) |
| falling write clock (IS_WCLK_INVERTED, SRL IS_CLK_INVERTED) | checks on the rising edge | falling edge |

So paths from the write clock through the RAM (write then read), every SRL output with a constant address (the
usual case), SRL cascades, SRL16 data inputs and the 6LUT half of every RAM32 pair were neither checked nor optimised.
Also found: RAM32X1S does not pack in nextpnr ("no BELs remaining ... 'RAM32X1S'", pack_dram.cc has no branch for it;
yosys does not emit it, so only instantiations fail); yosys turns a shift register into SRLs although it carries
`shreg_extract = "no"` (Vivado honours it).

## Change
Generator (xilinx_gen.py), new option `--lutram-timing FILE` (JSON): one cell timing variant per configuration, LUT
position and write-clock edge, `SLICE_LUTX_<kind>_<pos>[_N]`: kind SRL16 / SRL32 / RAM32 / RAM64, pos A-D or X (the
worst of the four, for a cell whose position is not known yet), `_N` = falling edge (40 variants). The file gives
the clock-to-out, setup and hold arcs; the read arcs (A1-A6 -> O6, A1-A5 -> O5) are the LUT values of the generator's
cell-timing input: Vivado's library value of a LUT-RAM / SRL read arc is the LUT's (0.124 ns slow max in context, with
the same 0.175 ns net bookkeeping as a LUT), so whatever convention the cell-timing input uses for LUTs (release 200,
cal2 124 ps) applies to them too. Without the option the output is byte-identical.

uarch (xilinx.cc):
- `assign_lutram_timing()`: a LUT-RAM / SRL cell takes the variant of the primitive it was packed from (X_ORIG_TYPE
  SRL16E, SRLC32E, RAMD32, RAMD64E), its LUT position and IS_WCLK_INVERTED, when the chipdb has it. Before placement
  the position is the packer's cluster slot (LUT-RAM macros have absolute slots) or X; `preRoute` assigns it again
  from the BEL, so routing and the final report use the exact position. Names are looked up in the chipdb's own
  variant list (creating IdStrings for missing names reorders hashed containers later on: equivalent but different
  results on an old chipdb).
- `-o lutram-timing-dump=FILE` (diagnostic): every connected port of every LUT-RAM / SRL cell with its variant,
  timing class and arcs, before routing (FILE) and after it (FILE.routed, with the worst setup slack through the
  port, taken before fixup_routing).

## Vivado values
`flow/lram_timing_specimen.py` writes 13 specimens on xc7a35tcsg324-1 (100 MHz): SRL16E x4 and SRLC32E x4 with LOC /
BEL on A6LUT..D6LUT, an SRLC32E cascade D->C->B->A, RAM32M, RAM64M, RAM32X1D, RAM64X1D, RAM128X1D, RAM32X1S, RAM64X1S,
RAM128X1S, RAM256X1S, and a RAM64X1D + SRL16E with inverted clocks; every pin driven from or captured by a flip-flop of
its own (Vivado disables the arcs of constant pins). `vivado/build_lram_timing.tcl` synthesizes, places and routes
each and dumps every timing arc of every LUT-RAM / SRL leaf cell before placement (library) and after routing, the
cell-pin -> BEL-pin map, report_timing from / to / through the cells and get_net_delays into / out of every pin.
Vivado invocations: 2 (the first, 9 of 13 specimens, showed the bookkeeping below; the second, all 13 with net
delays; the 9 common designs gave identical arcs). Tcl dry-run with stubs (build/lram/lram_stub*.tcl) before each.

Net bookkeeping: Vivado moves a fixed amount between an input pin's arc and the net into it depending on the route.
On the routed design the same arc of the same BEL is either its library value (and the report's net into the pin is
then 0.171-0.175 ns shorter than get_net_delays) or 0.171 ns less (and the report's net equals get_net_delays); hold
moves the other way (+0.138 fast / +0.171 slow). Examples: RAMD32 C6LUT `Setup_ramd32_CLK_I` 0.420 library / 0.249
routed, WADR0 0.111 / -0.060, WE 0.699 / 0.533; SRLC32E D6LUT DI1 0.016 / -0.159; the LUT read arc 0.299 / 0.124 (the
timer agent's 0.30 / 0.124, docs/wip/timer-accuracy.md). nextpnr adds the full routed net delay to the arc, so the
JSON takes `routed arc + (report net into the pin) - (get_net_delays into the pin)` (`flow/lram_mktiming.py --values
fullnet`): measured on 534 setup / hold cell arcs; for 48 arcs of single-port RAM address pins outside the D LUT (ADRn
sits on An and WAn, different site pins there) library value - 171 ps, the median of (taken - library) over the
measured setups (196 of 212 at -170/-171). Result: every setup value = Vivado's library value - 0.17 ns.
Clock-to-out arcs are taken as routed (= library; they do not move); the shift seen at an output (~0.105 ns) is an
intra-site net (RAM / SRL output into a flip-flop of its own slice) that the report shows as 0.000 and get_net_delays
as ~0.1, where nextpnr's site route is ~0 as well.

Values in the JSON (slow max, ps; setup in the full-net convention; library value in parentheses):

| kind | position | clock-to-out | setup |
|---|---|---|---|
| RAM32 (RAMD32 / RAMS32) | A / B / C / D | O6 1309 / 1317 / 1314 / 1319, O5 1344 / 1343 / 1336 / 1346 | DI2 258 / 229 / 250 / 209, DI1 162 / 186 / 176 / 12, WA1-WA5 -60, -57, 21, 82, 119, WE 529 (699) |
| RAM64 (RAMD64E / RAMS64E) | A / B / C / D | O6 1309 / 1317 / 1320 / 1325 | DI1 328 / 336 / 332 / 185, WA1-WA8 -60, -57, 21, 83, 119, 236, 490, 507, WE 529 |
| SRL16 | A / B / C / D | O6 1634 / 1614 / 1606 / 1612 | DI2 47 / 52 / 19 / 40 (222 / 215), CE (WE) 512-513 (683-687) |
| SRL32 | A / B / C / D | O6 1628 / 1614 / 1606 / 1612, MC31 - / 1135 / 1128 / 1134 | DI1 44 / 31 / 19 / -158, CE 513 |

## Evidence
All runs: build/lram/run/<tag>/<design> (specimens), build/lram/replay/<tag>/<name> (same-route replays),
build/lram/full/<tag>/<design>_s<seed> (full builds); summary commands in the note.

No-op:
- generator without `--lutram-timing`: release inputs -> b0e4dc65... = build/chipdb-rcal-a6pd-cdi (byte-identical);
  with the cal2 patch + cal2 inputs -> 59914138... = build/tmr/chipdb-cal2 (byte-identical).
- patched binary on the release chipdb: FASM identical to the release binary (33a16c2a) apart from the version
  comment line (sp_lram_ram32x1d checked; the binary differs from the release one only in that line's text).
- blinky (no LUT-RAM / SRL), release binary + release chipdb against patched binary + new chipdb, nextpnr defaults
  and the release defaults: FASM 625 / 639 lines, 0 differ; timing report lines 0 differ (`flow/lram_noop.sh`).

Specimens (nextpnr place + route, binary build/lram/bin/nextpnr-lram5; before = release-timing chipdb, after =
build/lram/chipdb-lram; `python3 build/lram/summ.py`): every LUT-RAM / SRL data / write input has a setup check and
every output a clock-to-out arc after; every arc nextpnr uses equals the generator input of its configuration and
position (`flow/lram_compare.py --json`: 480 of 480). The CLK -> O / Q paths are now timed and become the critical
path of most specimens (1.61-1.63 ns clock-to-out of an SRL / RAMD64E into its flip-flop):

| specimen | Fmax before | Fmax after | untimed data inputs / with setup / outputs w/o clk-to-out: before | after | arcs vs generator input | critical path source after |
|---|---|---|---|---|---|---|
| sp_lram_neg | 315.96 | 193.27 | 3/21/11 | 0/24/0 | 35 eq, 0 diff | O6 1.61 |
| sp_lram_ram128x1d | 298.51 | 317.26 | 2/40/12 | 0/42/0 | 54 eq, 0 diff | Q 0.46 |
| sp_lram_ram128x1s | 301.02 | 237.59 | 1/23/11 | 0/24/0 | 35 eq, 0 diff | Q 0.46 |
| sp_lram_ram256x1s | 287.52 | 301.84 | 1/45/13 | 0/46/0 | 59 eq, 0 diff | O6 1.63 |
| sp_lram_ram32m | 357.78 | 316.56 | 6/56/16 | 0/62/0 | 78 eq, 0 diff | Q 0.46 |
| sp_lram_ram32x1d | 441.11 | 337.61 | 1/19/11 | 0/20/0 | 31 eq, 0 diff | O6 1.63 |
| sp_lram_ram64m | 424.09 | 332.01 | 2/36/12 | 0/38/0 | 50 eq, 0 diff | O6 1.63 |
| sp_lram_ram64x1d | 446.63 | 301.84 | 1/21/11 | 0/22/0 | 33 eq, 0 diff | O6 1.63 |
| sp_lram_ram64x1s | 373.55 | 334.56 | 1/13/10 | 0/14/0 | 24 eq, 0 diff | O6 1.63 |
| sp_lram_srl16 | 405.51 | 334.22 | 6/8/12 | 0/14/0 | 26 eq, 0 diff | O6 1.61 |
| sp_lram_srl32 | 430.85 | 317.86 | 2/12/12 | 0/14/0 | 26 eq, 0 diff | O6 1.61 |
| sp_lram_srlcas | 404.04 | 316.06 | 2/12/15 | 0/14/0 | 29 eq, 0 diff | O6 1.61 |

(RAM32X1S does not pack in nextpnr, see above.) The inverted-clock specimen is timed negedge -> posedge
(critical path `u_srl.O6` clock-to-out 1.61 ns + 0.97 ns into a rising-edge flip-flop in half the period: 193.27 MHz).

Benchmarks, same placement and routing (`flow/lram_replay.py`, replay of the existing builds, place / route
identical, 0 differing nets), release-timing chipdb -> new chipdb:

| design | LUT-RAM / SRL cells | outputs without clock-to-out | data inputs without setup check | Fmax (nextpnr timer) | worst slack through write / data inputs | through outputs |
|---|---|---|---|---|---|---|
| hft_tick cb_all2 s1 (4 ns) | 1000 RAMD64E | 912 -> 0 | 0 -> 0 (7904 with) | 83.58 -> 83.58 MHz | -7.765 -> -7.694 ns (WE of a position RAM) | -0.735 -> -0.735 |
| rv_soc ua_dxy s1 (5 ns) | 112 RAMD32 | 84 -> 0 | 36 -> 0 (DI2) | 97.73 -> 97.73 MHz | -2.859 -> -2.788 ns (WE) | -0.354 -> -0.354 |
| bram ua_dxy s1 | 1 SRLC32E | 1 -> 0 | 0 | 120.06 -> 120.06 MHz | 2.636 -> 2.692 | - -> 2.350 |

The newly timed paths are not critical on these builds: the worst path through the RAM outputs is still the read
(address -> O6) path, and the write-enable paths got 0.07 ns shorter (WE setup 600 generic -> 529). hft_tick's
critical path in this build ends at a flip-flop CE (11.97 ns), its WE paths are 0.27 ns behind.

Full builds (timing-driven placement and routing see the arcs; `flow/lram_fullbuild.py`, the builds' own options,
seeds 1-3, same binary build/lram/bin/nextpnr-lram4, release-timing chipdb -> new chipdb):

| design | seed | release chipdb: Fmax, critical path | new chipdb: Fmax, critical path |
|---|---|---|---|
| hft_tick_p4 | 1 | 85.77 MHz, Q -> WE (LUT-RAM) | 80.68 MHz, Q -> CE |
| hft_tick_p4 | 2 | 88.08 MHz, Q -> DI1 (LUT-RAM) | 82.35 MHz, Q -> SR |
| hft_tick_p4 | 3 | 88.27 MHz, Q -> WE (LUT-RAM) | 86.69 MHz, Q -> WE (LUT-RAM) |
| rv_soc_p5 | 1 | 94.20 MHz, DOADO15 -> D | 97.45 MHz, DOADO15 -> D |
| rv_soc_p5 | 2 | 95.47 MHz, DOADO15 -> D | 98.80 MHz, Q -> CE |
| rv_soc_p5 | 3 | 92.82 MHz, DOADO15 -> D | 100.25 MHz, Q -> CE |
| bram_p5 | 1 | 122.43 MHz, DOBDO16 -> D | 127.71 MHz, DOBDO17 -> D |
| bram_p5 | 2 | 123.78 MHz, DOBDO0 -> D | 121.23 MHz, DOBDO2 -> D |
| bram_p5 | 3 | 126.84 MHz, DOBDO0 -> D | 125.16 MHz, DOBDO17 -> D |
| hft_tick_p4 | mean | 87.37 | 83.24 (-4.7 %) |
| rv_soc_p5 | mean | 94.16 | 98.83 (+5.0 %) |
| bram_p5 | mean | 124.35 | 124.70 (+0.3 %) |

nextpnr's own timer, one binary, 3 seeds: hft_tick -4.7 %, rv_soc +5.0 %, bram +0.3 % (means). With a paired sd of
~5 % per run (docs/RESUME.md, "single-seed screens do not decide anything") that is not a measured effect in either
direction, and these are nextpnr-timer numbers, not Vivado's (no Vivado invocation was left for exact imports).
What changed visibly: on the release chipdb two of three hft_tick builds end their critical path at a LUT-RAM write
pin (WE / DI1, generic 600 / 100 ps setup); with the new arcs (WE 529, DI1 per position) the critical paths of those
seeds end at flip-flop CE / SR instead. On hft_tick the CLK -> O paths now also compete for the placer's timing
weight (912 outputs that had no arrival before).

## Composition with the cal2 timer draft (docs/drafts/nextpnr-timer-cal2.*)
They do not conflict. The patches apply together on 33a16c2a (cal2 first, then this one: `git apply --check`); the
combined generator reproduces cal2's chipdb without `--lutram-timing` (59914138..., byte-identical) and with this JSON
gives build/lram/chipdb-cal2-lram (b6bd0979...), on which the specimens use cal2's LUT values for the read arcs
(O6 124, O5 150 ps) and this JSON's sequential arcs (104 of 104 arcs equal). Conventions: cal2's route and cell
inputs are in "net = Vivado's full per-sink net delay"; this JSON's setup / hold values are in the same convention
(arc moved by report net - get_net_delays), so the pair is consistent. On the release inputs the LUT read arcs keep
the release's 200 / 228 ps (mean of Vivado's two report values), and the release net model is the one the cal2 note
found ~0.2 ns per arc slow; this JSON does not change that. If both are adopted, one chipdb change: cal2 inputs +
`--lutram-timing lutram-timing-xc7a50t.json`.

## Not done / open
- One die / speed grade / corner (xc7a35t = xc7a50t fabric, -1, slow); other dies' chipdbs unchanged (the option is
  off); values per LUT position, not per site (Vivado's arcs differ by a few ps between slices of one column? not
  checked: one slice per specimen).
- Hold values are in the JSON but nextpnr's hold analysis was not compared with Vivado's.
- MC31 of the A LUT (SRL32 A) has no value: Vivado's cascade ends there and nextpnr only cascades D -> A inside a
  slice.
- RAM32X1S packing in nextpnr (above): not fixed here.
- Same-placement comparison against Vivado's timer (exact import of a LUT-RAM-heavy build) not run: no Vivado
  invocation left.
