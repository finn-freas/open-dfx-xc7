# WIP: what limits hft_tick (fan-out of the decision) and two placement levers (hf agent, 2026-11-11)

## VERDICT
- **Limit (measured):** distance, not fanout. hft_tick's worst paths (all three flows) run price register ->
  four 32-bit compares -> `fire` -> enables / resets of the order encoder and the position RAM write enable. Logic is
  2.0 ns everywhere; route is 5.4-5.6 ns ours, 4.7 Vivado placing our netlist, 4.4 Vivado's own flow. The route
  sits on three LUT-driven `fire` nets per channel (fanout 98 / 98 / 129, data pins of the osh mux LUTs and the
  CE / R / S / WE LUTs behind them). Their loads are spread over the channel (mean 5.4-7.4 tiles from their centroid,
  boxes up to 6x59) where Vivado keeps them within 3.7 tiles (boxes 3x12-8x20). Over 12266 routed hops the cost of
  fanout itself is 0.026 ns per doubling, of distance ~0.025 ns per tile. Our channels are tall strips (rows 36-121,
  sd y 2-3x sd x), Vivado's compact blocks (rows 0-46).
- **Vivado does not replicate here** (coordinator's hypothesis 1 confirmed on the actual netlists): 4670 FF after
  synthesis and after route, no `_rep` cell, opt_design 0 cells, placer physical synthesis "No nets found for
  high-fanout optimization", no phys_opt_design step; its P&R of our netlist made 0 copies too. The hot nets have
  34-153 loads. Vivado's advantage on them is placement (load clustering), not duplication. Lever (a) is rejected
  by evidence and was not built; (b) does not apply (drivers already at their load centroid in both); (c) has no
  7-series resource that helps.
- **Lever (d), two option-gated nextpnr drafts** on the release head (0001-0046, tree bf01e773;
  docs/drafts/nextpnr-wide-net.patch, both default off, FASM identical to the release without the options):
  - `-o static-wide-pull=32,0.2,0.8` (global placer: critical users of nets with >= 32 users pulled toward their
    own centroid). It does what the diagnosis asks for (fire-net load spread 7.4 / 7.2 / 5.4 -> 4.4 / 4.0 / 5.0
    tiles, Vivado 3.7) and leaves bram and rv_mul bit-identical. **Vivado timer, xf import both sides, paired on the
    seed: all designs +0.80 % (sd 2.79, t 1.21, n 18), no design below on its seed mean: hft_tick +0.44 % (n 6,
    sd 4.26, t 0.25), rv_soc +2.04 % (t 1.76), rv_big +1.88 % (t 1.02), bram 0, rv_mul 0 (FASM = release).**
    It meets the acceptance rule as written, but the hft_tick gain is not separable from noise (per-seed -4.4 ..
    +6.2 %). Tick-to-trade (2 cycles, unchanged) 17.11 -> 17.05 ns, seed means.
  - sa-refine `crpgfo=32` (crp gather: a critical load of a wide net may move next to its driver / the net's
    critical centre, timer-gated): hft_tick +0.24 % (n 6, t 0.19), all other designs FASM-identical (0 %): mean
    +0.08 % (t 0.20, n 18). It moves 32-44 cells per run and does not change the spread. Not useful.
- **Readiness:** neither is ready for a release on this evidence. wide-pull is the candidate worth more seeds (it is
  the only lever so far that compacts the hot cone, it does not touch bram / rv_mul, and the CPUs lean positive);
  before more hft_tick seeds, the yardstick needs the LUT-RAM fix below, because a wide-pull loss seed (s3) ends at
  a position-RAM write enable whose RAM Vivado placed itself.
- **Yardstick caveat found (affects every hft_tick Vivado number to date):** the exact export (flow/xroute.py,
  `lutram_macros` = RAM32M only) writes no placement for RAM64X1S / RAM64M. hft_tick's 736 LUT-RAM cells are absent
  from place.txt / macros.txt / pinmap.json, and place_design runs a full Vivado placement for them in every
  hft_tick import, xf included ("verify_place moved 0" covers place.txt only). 24-107 of the 200 worst endpoints
  are those RAMs. Pairs stay paired, but the hft_tick numbers are a hybrid. Fix belongs to the exporter (map the
  RAMD64E / RAMS64E sub-cells of RAM64X1S / RAM64M like RAM32M); not done here (shared file).
- Synthesis note for the next round (coordinator's hypothesis 2, recorded, not implemented): the hot cone's compares
  are signal-to-signal (price vs best ask / bid, vs the two thresholds; equality vs best ask / bid). The constant
  compares (`mcnt == 19`, header / type fields) are 1 LUT on registered inputs and never on a worst path. Vivado
  puts the four ordered compares on 4-CARRY4 chains behind one LUT and also the two EQUALITIES on carry chains
  (`ask_agg0`, `bid_agg0`); ours: ordered compares on 3 CARRY4 behind LUT6 + LUT1, equalities as LUT trees. Depth on
  the worst paths is equal (logic 1.9 ns Vivado, 2.0-2.2 ours). Vivado's `fire` is one net (fanout 153) feeding
  per-function LUTs; ABC splits ours into three nets that every osh mux LUT takes.
- Netlists: the BENCH netlist (older yosys, build/qor/synth/hft_tick/424678c5...) on both sides of every pair;
  today's `ofx build` netlist differs (release-0046.md); not measured here. Placement-only levers: the exported
  netlist.edf of every changed run is byte-identical to the release run's (checked on hft_tick s1 / s4, rv_soc s1,
  rv_big s1), so no equivalence proof or firmware lockstep is needed; no register is duplicated.

## State
- 17:30 DONE. Nothing of mine running (Vivado queue build/hf/vq.sh stopped by build/hf/VQ_END). Vivado runs: 3
  controls (hft_tick hf_base s4-6) + 6 gather (hft_tick) + 13 wide-pull (6 hft_tick, 3 rv_soc, 3 rv_big, +0 bram /
  rv_mul: FASM = release) = 22; 0 refused, rc 0 on all.
- Commits: this note, docs/drafts/nextpnr-wide-net.patch, flow/hf_bench.py. nextpnr branch `hf` in worktree
  build/src/nextpnr-hf (local commit on rel46). No install/patches, TREE, ofx or regression change.

## 1. Diagnosis (existing data only; measured unless marked "inferred")

Data: release default sk_cr (cal2 + crp=8 + crit-bel-repair) seeds 1-3, fixed exact import (`xf_hft_tick_p4_sk_cr_s{1,2,3}_exact`);
Vivado placing and routing the SAME netlist.edf (`hft_tick_p4_vref_exact`, md5 = the sk_cr exports, `cells.txt` = Vivado's
placement); Vivado's own flow on the RTL (`build/synadopt/hft_tick_viv`: synth_design + opt_design + place Default +
route, no phys_opt_design command; its synthesized netlist `build/syndepth/hft_tick/netlist.v`). Netlist = the BENCH
netlist (older yosys, build/qor/synth/hft_tick/424678c5...; release-0046.md: today's `ofx build` netlist differs in
LUT2-6 / MUXF counts). Scripts: build/hf/diag.py (200 worst paths, wide nets), hops.py (route delay per hop),
banks.py / shape.py (placement spread), netinfo.py (what a net drives), vcarry.py (Vivado carry chains).

### 1a. The 200 worst paths (Vivado timer, 4 ns)
| run | WNS ns | Fmax MHz | route mean ns | logic mean ns | levels | endpoints (count of 200) |
|---|---|---|---|---|---|---|
| ours s1 | -4.627 | 115.9 | 5.51 | 2.02 | 7.0 | FF CE 77, FF R 50, LUT-RAM WE 24, FF S 23, LUT-RAM data 18 |
| ours s2 | -4.612 | 116.1 | 5.62 | 2.11 | 7.3 | FF R 76, FF CE 55, LUT-RAM data 32, FF S 25, WE 12 |
| ours s3 | -4.331 | 120.0 | 5.39 | 2.00 | 6.6 | LUT-RAM WE 80, FF R 42, FF CE 40, LUT-RAM data 27, S 11 |
| Vivado P&R of our netlist (vref) | -3.576 | 132.0 | 4.74 | 2.08 | 7.4 | FF R 75, WE 57, CE 37, data 17, S 14 |
| Vivado own flow (own netlist) | -3.029 | 142.3 | 4.41 | 1.89 | 7.9 | osh CE 74, osh R 30, tx_data S/R 16, ocnt R 8, counters CE 16 |

Same path class in all three: price / d_r register (fanout 13-17) -> the four 32-bit compares (carry chains) ->
`fire` -> enables / resets / write enables of the order encoder (osh[119:0], tx_data, ocnt, seq, counters) and the
position RAM. Logic is equal (2.0 ns); the gap is route: ours 5.4-5.6 ns, vref 4.7, Vivado alone 4.4.

### 1b. Which nets carry the route delay
`fire` is not one net in our netlist: ABC split it into three LUT outputs per channel (e.g. ch3: a LUT5 of
ok_sell_n/a and three compare results, fanout 98; a LUT6, 98; a LUT6, 129), and each of the ~86 osh data-mux LUT5s
takes all three. Loads (ch3, fanout-98 net): 86 osh D-mux LUT5s (data pins), 1-2 LUTs each driving the R / S / CE
nets of osh and tx_data (fanout 32 / 96 control nets), the CE net of seq / s_orders (fanout 65) and the WE of the 32
RAM64X1S of pos_ram. So: the wide nets are DATA pins of LUTs (fanout 98-129, driven by LUTs, not registers); one
level later come control nets (CE / R / S / WE, fanout 32-96, LUT-driven). The only registers on these paths
are the price / d_r / thb_r registers at the start (fanout 2-17, data). No DSP, no block RAM; LUT-RAM as
endpoints only.

Wide nets on the 200 worst paths (`diag.py`; bbox in CLB tiles WxH, Manhattan tiles; "drv->c" = driver to the
centroid of its loads; "spread" = mean load distance to that centroid):
| run | net (fanout) | paths of 200 | bbox | drv->c | spread | route on that hop, worst path |
|---|---|---|---|---|---|---|
| ours s1 | ch2 fire part (129) | 9, incl. the worst | 6x59 | 3.0 | 10.6 | 2.05 ns, load 41 rows away |
| ours s1 | ch2 fire part (98) | 58 | 6x47 | 3.6 | 12.3 | |
| ours s1 | ch3 fire part (98) | 53 | 7x16 | 3.0 | 3.0 | 1.34 ns |
| ours s1 | ch0 fire part (98) | 43 | 4x29 | 3.9 | 6.2 | |
| ours s2 | ch3 fire part (129) | 129, incl. the worst | 12x13 | 2.0 | 5.7 | 1.06 ns (this seed loses on the fo-2 hop before it: 1.19 vs 0.59) |
| ours s2 | ch0 fire part (129) | 45 | 15x37 | 2.6 | 9.5 | |
| ours s2 | ch2 fire part (129) | 21 | 7x47 | 3.0 | 10.1 | |
| ours s3 | ch3 fire part (129) | 97 | 15x19 | 1.4 | 6.8 | |
| ours s3 | ch2 fire part (98) | 33 | 18x17 | 4.8 | 6.9 | |
| ours s3 | ch0 fire part (129) | 14, incl. the worst | 16x16 | 3.5 | 5.6 | 1.71 ns, load 24 columns away |
| vref | ch3 fire part (129) | 58, incl. the worst | 4x14 | 1.1 | 3.2 | 0.96 ns, 4 columns |
| vref | ch0 fire part (129) | 41 | 6x14 | 3.5 | 3.2 | |
| vref | ch3 fire part (98) | 33 | 3x12 | 5.4 | 3.2 | |
| vref | ch1 fire part (127) | 26 | 8x20 | 1.4 | 4.6 | |
| Vivado own flow | ch3 `fire` LUT (153) -> osh R LUT (40) | the worst | no placement dump | | | 1.01 + 0.73 ns |
Mean load spread over the 14 fire-part nets of fanout >= 98 (`build/hf/wide.py`): ours s1 / s2 / s3 7.4 / 7.2 / 5.4
tiles, Vivado's placement of the same netlist 3.7.

Route on fanout >= 16 nets, summed over the 20 detailed worst paths: s1 62.4 ns, s2 34.9, s3 36.7, vref 26.7
(fanout < 16: 49.5 / 81.0 / 74.2 / 71.4).

### 1c. Fanout itself is cheap; distance is not
Least squares over 12266 routed hops of 101 hft_tick Vivado runs (all imports + vrefs, 20 detailed paths each;
`hops.py`): delay = 0.752 + 0.023 x dx(CLB columns) + 0.028 x dy(rows) + 0.026 x log2(fanout) ns, rms 0.23. Going
from fanout 1 to 128 costs 0.18 ns; 10 tiles cost 0.25-0.28 ns. Fanout >= 65 hops by distance (0-3 / 4-8 / 9-16 /
17+ tiles): ours 421 / 1151 / 937 / 701, vref 77 / 33 / 0 / 0. Vivado's wide nets are short because their loads sit
together, not because of the fanout.

### 1d. What Vivado does with these nets
- Its own flow does NOT replicate (hypothesis 1 of the coordinator confirmed): 4670 flip-flops after synthesis and
  after routing (ours 4678), no `_rep` cell in the netlist, opt_design created 0 cells, the placer's physical
  synthesis reports "No nets found for high-fanout optimization", Very High Fanout 0 added cells, only LUT
  combining (61 LUTNM shapes broken, 7 new LUT-FF); no phys_opt_design step in the run. The hot nets have 34-153
  loads, far below any automatic fanout replication threshold, and carry no MAX_FANOUT. The vref run (Vivado P&R
  of our netlist) did not replicate either (high-fanout optimization: no nets; 63 LUTs combined).
- Synthesis: Vivado's `fire` is ONE net (fanout 153) that feeds per-function LUTs (fanout 40 to osh R); ours is
  three nets of 98-129. 
- Placement of our netlist (vref vs ours): driver to load centroid is similar (1-5 tiles in both), so the driver
  position is not the difference. The loads are: per channel the order-encoder bank osh (120 FF) sits in 4x13-8x16
  tiles with spread 2.6-3.2 (Vivado) against 4x29 / 6x29 / 6x36 / 7x38 / 18x17 with spread up to 13.5 (ours); the
  position RAM 3x7 against 9x25 / 10x31 (nextpnr's own LUT-RAM positions; see the import caveat).
- Shape: Vivado uses CLB columns 0-32, rows 0-46 (1003 occupied tiles); ours columns 0-26, rows 36-121 (1103-1123
  tiles); per channel sd x / sd y Vivado 4.7-6.1 / 6.3-8.2, ours 3.0-7.0 / 7.7-15.8. Our channels are tall strips;
  the decision logic and its loads end up 15-40 rows apart. This is the known global-placement shape gap
  (docs/vivado-placement-strategy.md, placement-global.md "tall footprint"), here on the hot cone.

### 1e. Carry chains (coordinator's hypothesis 2, recorded for the synthesis round; not implemented)
Hot-cone compares per channel: price < b_ask_p, price > b_bid_p, price <= thb_r, price >= ths_r (ordered),
price == b_ask_p / b_bid_p (equality). All are signal-to-signal; the constant compares of the hot cone
(`mcnt == 19`, header / type fields) are 1 LUT on registered inputs and never on a worst path. Ours: the four ordered
compares on 3 CARRY4 each (2 bits pre-combined per LUT6, then a LUT1 feed-through and the chain: LUT6 + LUT1 + 2-3
CARRY4 on the worst paths), the two equalities as LUT trees. Vivado: the same four ordered compares on 4-CARRY4
chains with one LUT in front (worst path: LUT + 4 CARRY4, 0 ns between stages), AND both equalities on carry chains
(`ask_agg0`, `bid_agg0`), plus the risk compares (ok_buy/sell, oq_* clamps; ours on carry too, 12 CARRY4 each). The
204 vs 88 "carry-only" count is mostly equalities and adders mapped to carry; depth of the hot cone is equal
(logic 1.9 ns Vivado, 2.0-2.2 ours).

### 1f. Import caveat found on the way (affects every hft_tick Vivado number)
The exact export (flow/xroute.py, `lutram_macros` = RAM32M only) writes no placement for RAM64X1S / RAM64M:
place.txt, macros.txt and pinmap.json of hft_tick have 0 LUT-RAM entries (736 cells: 648 RAM64X1S + 88 RAM64M), and
the import's place_design then runs a full Vivado placement for them (Phase 2 Global Placement in every xf hft_tick
log, place 134 s). So in all hft_tick "exact" imports, xf included, the LUT-RAMs are Vivado-placed around our fixed
cells; verify_place "moved 0" covers place.txt only. rv_soc / rv_big / rv_mul (RAM32M) are not affected. Both sides
of every pair have it, so pairs stay paired, but the LUT-RAM write-enable / data endpoints (24-107 of the 200 worst)
are partly Vivado's placement. Fix belongs to the exporter (map RAMD64E/RAMS64E sub-cells of RAM64X1S / RAM64M like
RAM32M); not done here.

### 1g. Reading
The limit is the distance between the decision logic and the 120-180 cells it enables per channel (the order
encoder and position RAM), which our global placement lays out as tall strips. Replication of the driver cannot
shorten that distance (a copy near far loads must be reached from the compare logic over the same distance; the
fanout term it removes is 0.026 ns per halving), and Vivado does not replicate here. Candidate (a) is therefore
rejected by evidence, (b) does not apply (driver already at the centroid), (c) 7-series has no low-skew data
resource that beats a 1-ns local net (a BUFG/BUFH costs more), (d) is the lever the data points to.

## 2. Lever chosen and why
Evidence (section 1): the route delay is distance from the decision logic to the 98-129 loads of the three
`fire` nets per channel and onward to their control nets; fanout as such costs 0.026 ns per doubling; the driver
sits at its loads' centroid already; Vivado does not replicate (own flow and its P&R of our netlist: 0 copies) and
wins by keeping the loads together (mean spread 3.7 tiles against our 5.4-7.4).
- (a) replication: rejected by evidence. A copy at a far cluster must still be reached from the compares over the
  same distance; the fanout term it removes is ~0.03 ns per halving. Earlier forms gave +0.3 / +1.1 % on the old
  timer and nothing in section 1 says the corrected timer changes that. Not built.
- (b) driver at the timing-weighted load centre: already so (1-5 tiles, ours and Vivado's alike). Not built.
- (c) a low-skew / low-delay resource: 7-series has none for data / CE / SR that beats a 1-ns local route (a
  BUFG / BUFHCE costs its insertion delay; the clock path IBUF -> BUFG -> FF is 3.6 ns here). Not built.
- (d) loads of a critical wide net together: what the data shows. Built in two forms, both option-gated:
  1. **crp gather (post-placement, timer-gated)**: in the critical-cell re-placement (release patch 0044) a
     critical cell whose critical input comes from a net with >= `crpgfo` users also gets targets around that
     net's driver and around the centre of the net's critical sinks (radius `crpgr`), and may lengthen the
     wirelength by up to `crpgwl` (crp's own cap is 30). crp's centroid skips nets above 64 users and its wirelength
     cap refused every long move, so before this it could not pull a far load in. Gate unchanged (full timing
     analysis; worst and 0.5 % slack no worse, the cell's slack better). sa-refine keys `crpgfo` (0 = off),
     `crpgr` (2), `crpgwl` (400). Variant hf_g32 = crpgfo=32.
  2. **wide-net load pull in the global placer**: `-o static-wide-pull=FANOUT[,RATIO[,MINCRIT]]`. For every net with
     >= FANOUT users, the users with criticality >= MINCRIT are pulled toward the centroid of those users (not
     toward the driver; tanh-smoothed |x_c - x|, weight crit^2), scaled to RATIO of the net wirelength gradient
     (ramped 0.05 per timing update), active from the same overlap as the arc term (0.3). This is what differs from
     hifo-pull (driver <-> sink terms; rv_mul -9 to -18 %, carry-macro.md): it compacts the load set and leaves the
     driver to its own net terms, and FANOUT 32 is above rv_mul's operand nets (28). Variant hf_wp = 32,0.2,0.8.
     hft_tick: 15-16 nets, 600-660 critical users per timing update.

Draft: `docs/drafts/nextpnr-wide-net.patch` (worktree build/src/nextpnr-hf, branch hf = rel46 c9a5b481, tree
bf01e773 + this diff; builds build/nextpnr-build/hf (gather only, copy build/hf/bin/nextpnr-hf) and
build/nextpnr-build/hf2 (both, copy build/hf/bin/nextpnr-hf2, sha256 acc92057...)). Both default off.
No-op: with neither option, FASM (without comment lines) identical to the release default sk_cr: draft binary hf on
hft_tick s1, rv_soc s1, rv_mul s1 (dq); binary hf2 on hft_tick s1.
Variants in flow/hf_bench.py (thin wrapper over stk_bench / place_bench; nothing shared edited): hf_base (release
binary copy build/r46/bin/nextpnr-rel46 + release arguments = the control of seeds 4-6), hf_noop / hf_noop2,
hf_g32, hf_g32w (gather radius 3, cap 1000), hf_wl (release binary, crpwl=1000 on every crp cell), hf_wp, hf_wp5.

## 3. Results (Vivado timer, fixed exact import `xf` on both sides, Fmax = 1000 / (period - wns_noicap))
Control = the release default: sk_cr (cal2 chipdb, crp=8, critical-bel repair) seeds 1-3 (existing xf imports),
hf_base (copy of the installed 0046 binary, same arguments) seeds 4-6 (new). `python3 build/hf/vtab.py VARIANT`.
"FASM = release" runs were not imported again; they take the control's number (identical bitstream content).

### nextpnr-side screen (nextpnr timer, hft_tick, MHz s1 / s2 / s3; release 105.94 / 95.50 / 103.87)
| variant | MHz | crp model worst slack after (release -6.89 / -6.37 / -6.70 ns) | note |
|---|---|---|---|
| hf_wl (crpwl=1000 on every crp cell) | 100.73 / 101.75 / 103.49 | -6.76 / -6.29 / -6.33 | cap alone: mixed; not imported |
| hf_g32 | 109.48 / 97.51 / 106.89 | -6.72 / -6.37 / -6.70 | 434-708 wide-net cells tried, 32-44 moves kept |
| hf_g32w (radius 3, cap 1000) | 106.07 / 101.91 / 108.15 | -6.89 / -6.37 / -6.70 | not imported |
| hf_wp | 104.49 / 106.39 / 105.88 | -5.90 / -6.14 / -6.09 | 15-16 nets, 600-660 users pulled |
The nextpnr timer over-predicted the gather (+2.1..+3.3 % here, +0.35 % mean under Vivado on the same s1-3).

### hf_wp = `-o static-wide-pull=32,0.2,0.8` (draft binary build/hf/bin/nextpnr-hf2)
| design | seed | release default MHz | hf_wp MHz | % |
|---|---|---|---|---|
| hft_tick | 1 | 115.92 | 120.18 | +3.68 |
| hft_tick | 2 | 116.12 | 117.77 | +1.43 |
| hft_tick | 3 | 120.03 | 114.74 | -4.41 |
| hft_tick | 4 | 118.85 | 113.69 | -4.34 |
| hft_tick | 5 | 118.47 | 118.57 | +0.08 |
| hft_tick | 6 | 112.13 | 119.06 | +6.18 |
| hft_tick | mean | | | **+0.44** (n 6, sd 4.26, t 0.25) |
| rv_soc | 1 | 131.98 | 133.03 | +0.80 |
| rv_soc | 2 | 126.04 | 131.53 | +4.35 |
| rv_soc | 3 | 131.41 | 132.66 | +0.96 |
| rv_soc | mean | | | **+2.04** (n 3, sd 2.01, t 1.76) |
| bram | 1 | 153.66 | 153.66 (FASM = control) | +0.00 |
| bram | 2 | 151.54 | 151.54 (FASM = control) | +0.00 |
| bram | 3 | 152.21 | 152.21 (FASM = control) | +0.00 |
| bram | mean | | | **+0.00** (n 3, sd 0.00, t nan) |
| rv_big | 1 | 102.69 | 108.37 | +5.53 |
| rv_big | 2 | 104.14 | 103.75 | -0.38 |
| rv_big | 3 | 101.21 | 101.71 | +0.49 |
| rv_big | mean | | | **+1.88** (n 3, sd 3.19, t 1.02) |
| rv_mul | 1 | 129.10 | 129.10 (FASM = control) | +0.00 |
| rv_mul | 2 | 135.26 | 135.26 (FASM = control) | +0.00 |
| rv_mul | 3 | 133.62 | 133.62 (FASM = control) | +0.00 |
| rv_mul | mean | | | **+0.00** (n 3, sd 0.00, t nan) |
all: mean +0.80 %, sd 2.79, t 1.21, n 18; designs below on their seed mean: []

### hf_g32 = sa-refine `crpgfo=32` (draft binary build/hf/bin/nextpnr-hf)
| design | seed | release default MHz | hf_g32 MHz | % |
|---|---|---|---|---|
| hft_tick | 1 | 115.92 | 118.78 | +2.47 |
| hft_tick | 2 | 116.12 | 114.55 | -1.35 |
| hft_tick | 3 | 120.03 | 119.93 | -0.08 |
| hft_tick | 4 | 118.85 | 115.81 | -2.56 |
| hft_tick | 5 | 118.47 | 115.73 | -2.31 |
| hft_tick | 6 | 112.13 | 118.06 | +5.29 |
| hft_tick | mean | | | **+0.24** (n 6, sd 3.08, t 0.19) |
| rv_soc | 1 | 131.98 | 131.98 (FASM = control) | +0.00 |
| rv_soc | 2 | 126.04 | 126.04 (FASM = control) | +0.00 |
| rv_soc | 3 | 131.41 | 131.41 (FASM = control) | +0.00 |
| rv_soc | mean | | | **+0.00** (n 3, sd 0.00, t nan) |
| bram | 1 | 153.66 | 153.66 (FASM = control) | +0.00 |
| bram | 2 | 151.54 | 151.54 (FASM = control) | +0.00 |
| bram | 3 | 152.21 | 152.21 (FASM = control) | +0.00 |
| bram | mean | | | **+0.00** (n 3, sd 0.00, t nan) |
| rv_big | 1 | 102.69 | 102.69 (FASM = control) | +0.00 |
| rv_big | 2 | 104.14 | 104.14 (FASM = control) | +0.00 |
| rv_big | 3 | 101.21 | 101.21 (FASM = control) | +0.00 |
| rv_big | mean | | | **+0.00** (n 3, sd 0.00, t nan) |
| rv_mul | 1 | 129.10 | 129.10 (FASM = control) | +0.00 |
| rv_mul | 2 | 135.26 | 135.26 (FASM = control) | +0.00 |
| rv_mul | 3 | 133.62 | 133.62 (FASM = control) | +0.00 |
| rv_mul | mean | | | **+0.00** (n 3, sd 0.00, t nan) |
all: mean +0.08 %, sd 1.68, t 0.20, n 18; designs below on their seed mean: []

### Tick-to-trade (2 cycles x the period Vivado's timer allows; latency in cycles unchanged: placement only, same netlist)
| build | Fmax, mean of 6 seeds | tick-to-trade, mean of 6 seeds | per seed s1..s6 ns |
|---|---|---|---|
| release default | 116.92 MHz | 17.11 ns | 17.25 17.22 16.66 16.83 16.88 17.84 |
| hf_wp | 117.33 MHz | 17.05 ns | 16.64 16.98 17.43 17.59 16.87 16.80 |
| hf_g32 | 117.14 MHz | 17.08 ns | 16.84 17.46 16.68 17.27 17.28 16.94 |
| Vivado P&R of the same netlist (one run) | 132.0 MHz | 15.15 ns | |
| Vivado's own flow (one run) | 142.3 MHz | 14.06 ns | |

### Why wide-pull is not a clear win on hft_tick (measured where stated)
- It compacts the fire-net loads (spread 4.0-5.0 against 5.4-7.4), and the worst paths of s1 / s2 / s6 gain
  (+1.4..+6.2 %). s3 / s4 lose 4.3-4.4 %: s3's worst path now ends at a position-RAM WE through the fanout-65
  seq / s_orders / WE net (1.09 ns to a RAM 8 rows away), and those RAMs are placed by Vivado in the import (caveat
  above), so part of the loss is the yardstick's hybrid (inferred). Route noise of one import is 1-2 % per draw
  (exact-import-fix.md); the per-seed spread here (sd 4.3 %) is larger.
- The nextpnr / sa-refine models see wide-pull better than Vivado does (model worst slack +0.3..+1.0 ns on all six).

## 4. What was tried (summary)
| lever | form | result |
|---|---|---|
| (a) driver replication | not built: rejected by section 1 (Vivado does not replicate; fanout costs 0.026 ns / doubling) | - |
| (b) driver to load centroid | not built: already there | - |
| (c) low-skew resource | not built: none applicable | - |
| (d) crp gather `crpgfo=32` | post-placement, timer-gated | hft_tick +0.24 % (t 0.19), others identical; dropped |
| (d) crp wirelength cap only `crpwl=1000` | screen | nextpnr -4.9 / +6.5 / -0.4 %; not imported |
| (d) global wide-net pull `static-wide-pull=32,0.2,0.8` | global placer | all +0.80 % (t 1.21, n 18), hft_tick +0.44 % (t 0.25); candidate for more seeds after the LUT-RAM export fix |

## 5. Next steps (not started)
1. Export RAM64X1S / RAM64M placement in flow/xroute.py (sub-cells RAMS64E / RAMD64E, as RAM32M), then re-import
   the hft_tick pairs; every hft_tick verdict so far includes Vivado's own LUT-RAM placement.
2. wide-pull: seeds 7-12 on hft_tick + the QoR breadth designs; try ratio 0.5 (variant hf_wp5 registered, not run)
   and fanout 16 (rv_mul's operand nets are 28: would be in, risk known from hifo-pull).
3. The tall-strip layout (sd y 2-3x sd x) is the root; docs/vivado-placement-strategy.md lists the global-placer
   items; hft_tick is a good probe for them (one clock, one hot cone per channel).
4. Synthesis: single `fire` net (Vivado style) instead of three ABC-split nets; equalities on carry chains.

## Resume commands
```bash
cd ~/open-dfx-xc7
# diagnosis on existing data (paths, wide nets, hop fit, banks, shape, what a net drives)
cd build/hf && python3 diag.py s1=xf_hft_tick_p4_sk_cr_s1_exact:hft_tick_p4_sk_cr_s1_exact vref=hft_tick_p4_vref_exact:cells
python3 hops.py $(cd /mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact; ls -d hft_tick_p4*_exact)   # route ns vs distance / fanout
python3 wide.py hft_tick_p4_sk_cr_s1_exact hft_tick_p4_hf_wp_s1_exact hft_tick_p4_vref_exact          # fire-net load spread
python3 banks.py 0,1,2,3 osh,pos_ram\(lutram\) vref=hft_tick_p4_vref_exact:cells s1=x:hft_tick_p4_sk_cr_s1_exact
python3 vcarry.py /mnt/c/Users/finnf/open-dfx-xc7-vivado/build/syndepth/hft_tick/netlist.v           # Vivado carry chains
cd ~/open-dfx-xc7
# draft build (worktree build/src/nextpnr-hf, branch hf)
bash build/nextpnr-build/hf_build.sh hf2 && cp build/nextpnr-build/hf2/nextpnr-himbaechel build/hf/bin/nextpnr-hf2
# runs: one process per line "design period variant seed" (rv_mul: variant_dq), then export + queue + Vivado
bash build/hf/par.sh build/hf/jobs_wp2.txt
setsid nohup bash build/hf/prod.sh build/hf/jobs_wp2v.txt > build/hf/logs/prod_x.out 2>&1 < /dev/null &
rm -f build/hf/VQ_END; setsid nohup bash build/hf/vq.sh 2 > build/hf/logs/vq.out 2>&1 < /dev/null &
python3 build/hf/vtab.py hf_wp; python3 build/hf/vtab.py hf_g32
bash build/hf/scr.sh sk_cr hf_wp hf_g32                     # nextpnr-side screen lines (D=rv_soc_p5 for other designs)
```
Scratch (not committed): build/hf/ (diag.py, hops.py, wide.py, banks.py, shape.py, netinfo.py, vcarry.py, vtab.py,
scr.sh, par.sh, prod.sh, vq.sh, patch_gather.py, patch_widepull.py, jobs_*.txt, logs/).
