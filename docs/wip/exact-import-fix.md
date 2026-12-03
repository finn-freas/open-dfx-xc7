# WIP: placement-complete exact import (exact-import-fix agent, 2026-11-11)

## VERDICT
- **Fixed.** The refused placements of the exact import came from the order of the `place_cell` calls, not from the
  hardware and not from missing site pips. `place_cell` routes the site at every call. In the old order (LUT-RAM cells,
  letter-D LUTs, other 6LUTs, flip-flops, then the nextpnr-made CARRY4s and 5LUTs) a cell was often placed while a
  driver or a sink in its own slice was still unplaced. That intermediate state needs an extra entry or exit pin, and
  sometimes no free pin was left. New mode (`xf`): place LUTs, then F7/F8 muxes, then CARRY4s, then everything else;
  retry refused cells until there is no progress; LUT-RAM step only where a flip-flop is still refused (below).
  **30 / 30 imports (sk_crp and sk_cr, 5 designs x seeds 1-3): 0 refused, 0 moved (every cell and LUT-RAM
  sub-cell on our site and bel after place_design), rc 0, 0 routing errors.** The old import of the same exports
  refused 0-20 cells.
- **The yardstick hardly moves.** New vs old Fmax on the same export: mean +0.03 % (sd 0.62, n 30). rv_big +0.08 %
  even with 17-20 refused cells (the cascaded chain is never on the worst path: same start/end point, same logic
  delay). bram 0.00 % (all 6 identical). Per design the largest single changes are rv_mul sk_cr s3 +2.5 % and
  hft_tick sk_crp s1 -1.4 %. In both, the worst path is the same path with the same logic delay, and only its net
  delay changed by 0.13-0.19 ns. That is Vivado's router responding to a slightly different placement (route noise
  of about 1-2 % per draw, full-import.md), not a refused cell on the path (checked: none of the refused cells is on
  the old 20 worst paths).
- **No verdict changes sign.** sk_cr vs sk_crp: old import +2.32 % (t 3.4, n 15), new import **+2.72 % (sd 2.97,
  t 3.5, n 15)**. rv_big +0.6 / +0.0 / +0.7 on the new import (old +0.6 / -0.0 / +0.8). Its two "doubtful" pairs
  (s1, s3) were valid all along within route noise.
- **Recommendation: make xf the default exact import.** It is placement-faithful by construction and checked per
  cell, it changes Fmax by noise only, and rv_big becomes usable without pair-dropping rules. Old numbers stay
  comparable: no re-measurement is needed for any adopted / rejected verdict (the 30-pair calibration shows no
  systematic shift: mean +0.03 %, every design mean within +-0.4 %). Recommended: a new comparison that needs better
  than ~0.5 % per pair should use xf on both sides, never mix one old and one xf side. Switch-over: change the
  default in vivado/build_rte.tcl (`xf_on` returns 1) when no agent is mid-measurement, and note the date in RESUME.
  Not done here because three agents were measuring on the old import.

## Trace (rv_big sk_crp s1 = release default, 20 refused; probe build/xf/lib.tcl, server build/xf/srv_run.sh)
First refusal in place.txt order, with the site state at that moment (`get_site_pips -filter IS_USED`, site-pin nets):
1. `SLICE_X52Y83/D5FF` "DFFMUX is not routable". DFF of that slice had been placed with its D = CARRY4 O[3], but the
   CARRY4 (xr_861) was not placed yet. So the site router brought the sum net in from outside through DX
   (`DFFMUX:DX`, pin DX = the sum net). The D5FF needs DX for its own net (`D5FFMUX:IN_B` in nextpnr's FASM):
   two nets, one pin. (The CFF of the same slice even got `CFFMUX:O6` through a LUT route-through.)
2. `xr_821` (CARRY4, SLICE_X52Y91) -> the whole chain macro, error on xr_827 (SLICE_X52Y89) "contention at COUTMUX".
   At that moment A5FF / C5FF sat on AX / CX (`x5FFMUX:IN_B`, `xOUTMUX:x5Q`), and the C/A/B 5LUTs feeding the carry
   DI were not placed yet. So DI had to enter from outside through xX (taken) or leave through xOUTMUX (taken).
   The chain was refused; then every 5LUT whose only sink is that CARRY4 was refused too, because its O5 needs an
   exit (AOUTMUX/BOUTMUX/COUTMUX) that the x5FF holds. That gives 18 cells.
3. `SLICE_X38Y56/DFF` "DFFMUX is not routable": a different class (LUT-RAM, below).
With the order LUTs -> CARRY4 -> rest the chain slices route as in nextpnr's FASM (`xCY0:O5`, `xFFMUX:XOR`,
`x5FFMUX:IN_B`, `xOUTMUX:x5Q`). 20 -> 4 refused in the first pass. 3 x5FFs (contention at A/COUTMUX) are placed on
the retry once every other cell is in place. That leaves 1 (LUT-RAM).

hft_tick (8-11 refused per import) is **the same class**. Two forms (sk_crp s1 traced):
- `xr_3013 SLICE_X4Y77/B5LUT` "contention at BOUTMUX": the B5FF (BX -> BOUTMUX:B5Q) was placed first, and the 5LUT's
  sink CARRY4 was unplaced, so its O5 needed BOUTMUX.
- 8x `C5LUT` "C6LUT is not routable as there are 6 input pins and A6 cannot be used because of C5LUT usage": the
  CARRY4 had been placed before its C LUTs, so S[2] was routed through the empty C6LUT bel as a route-through on pin
  C6 (A6) and DI[2] came in on CX (`CCY0:CX`). A6 was then taken and no 5LUT could join.
The new order fixes both: hft_tick 0 refused in the first pass on all 6 imports.

## LUT-RAM class (separate, small: 1-2 cells per import of rv_soc / rv_big / rv_mul)
A flip-flop on xFF / x5FF of a SLICEM whose RAM32M port of the same letter is never read (DO<L> without loads) and has
constant data inputs (DI<L> = GND). Vivado ties the constant data pin to GND through DX / BX. nextpnr gives that pin
to the flip-flop (rv_big s1: DFF D = rx_data[3] on DX; rv_soc s1: BFF D = rx_data[6] on BX, RAM rxf.0.1 ports A/B
unused). Disconnecting the RAM pin is not enough, because place_design ties it to GND again ("We cannot route the
nets within the site ... DFFMUX", rc 1; seen in the trial imports). Fix (`xf_ram_tie`, only for a flip-flop still
refused after the retries): the unread port's constant data pins are connected to that flip-flop's D net, which is
the net nextpnr's bitstream has on the pin. The port is never read, so the logic is unchanged. Those RAM data pins
are `set_false_path -to`, so no new endpoint is timed. 36 pins in 12 of the 30 imports (rv_big s1/s2, rv_mul s1/s2,
rv_soc s1/s3, both variants).

## What is the same as the old exact import (and what is not)
Same: the export (no change to flow/exact_src.py / flow/xroute.py; flow/exact_xf.sh copies the files byte for byte;
a cmp of all 30 copies against their sources is in "Checks"), LOCK_PINS (so the LUT input pins are ours, as before),
macros, constraints, `place_design` for anything left over (nothing now), empty routes.txt with
`route_design -preserve` (Vivado routes every net and chooses everything it chose before), the timing reports.
Different: (1) the order and retries of place_cell. Site routing chosen at placement can differ from the old
import also in slices that were never refused, because the old order created artefacts there, e.g. a flip-flop D
through a LUT route-through or through xX while its CARRY4 driver was unplaced. (2) xf_ram_tie on refused LUT-RAM
flip-flops (netlist edit + false path, above). (3) verify_place.txt.

## Calibration (Vivado timer, `python3 flow/exact_xf_cal.py`; old = build/exact/<name>, new = build/exact/xf_<name>)
| run | old MHz [refused] | new MHz [refused/moved] | new vs old |
|---|---|---|---|
| rv_soc sk_crp s1 | 121.1 [2] | 120.8 [0/0] | -0.2 % |
| rv_soc sk_crp s2 | 126.6 [2] | 126.4 [0/0] | -0.1 % |
| rv_soc sk_crp s3 | 129.1 [2] | 129.1 [0/0] | +0.0 % |
| bram sk_crp s1 | 152.0 [0] | 152.0 [0/0] | +0.0 % |
| bram sk_crp s2 | 151.5 [2] | 151.5 [0/0] | +0.0 % |
| bram sk_crp s3 | 150.6 [2] | 150.6 [0/0] | +0.0 % |
| rv_big sk_crp s1 | 102.1 [20] | 102.1 [0/0] | +0.0 % |
| rv_big sk_crp s2 | 104.0 [1] | 104.1 [0/0] | +0.1 % |
| rv_big sk_crp s3 | 100.3 [17] | 100.5 [0/0] | +0.2 % |
| rv_mul sk_crp s1 | 127.8 [2] | 127.6 [0/0] | -0.1 % |
| rv_mul sk_crp s2 | 130.3 [2] | 130.3 [0/0] | +0.0 % |
| rv_mul sk_crp s3 | 125.7 [1] | 125.5 [0/0] | -0.2 % |
| hft_tick sk_crp s1 | 114.3 [10] | 112.6 [0/0] | -1.4 % |
| hft_tick sk_crp s2 | 110.4 [9] | 110.7 [0/0] | +0.3 % |
| hft_tick sk_crp s3 | 112.8 [9] | 111.9 [0/0] | -0.8 % |
| rv_soc sk_cr s1 | 132.0 [2] | 132.0 [0/0] | +0.0 % |
| rv_soc sk_cr s2 | 126.0 [2] | 126.0 [0/0] | +0.0 % |
| rv_soc sk_cr s3 | 131.2 [2] | 131.4 [0/0] | +0.1 % |
| bram sk_cr s1 | 153.7 [0] | 153.7 [0/0] | +0.0 % |
| bram sk_cr s2 | 151.5 [2] | 151.5 [0/0] | +0.0 % |
| bram sk_cr s3 | 152.2 [2] | 152.2 [0/0] | +0.0 % |
| rv_big sk_cr s1 | 102.7 [20] | 102.7 [0/0] | +0.0 % |
| rv_big sk_cr s2 | 104.0 [1] | 104.1 [0/0] | +0.1 % |
| rv_big sk_cr s3 | 101.1 [17] | 101.2 [0/0] | +0.1 % |
| rv_mul sk_cr s1 | 129.4 [2] | 129.1 [0/0] | -0.2 % |
| rv_mul sk_cr s2 | 135.2 [2] | 135.3 [0/0] | +0.1 % |
| rv_mul sk_cr s3 | 130.3 [1] | 133.6 [0/0] | +2.5 % |
| hft_tick sk_cr s1 | 116.0 [10] | 115.9 [0/0] | -0.1 % |
| hft_tick sk_cr s2 | 116.7 [9] | 116.1 [0/0] | -0.5 % |
| hft_tick sk_cr s3 | 118.6 [9] | 120.0 [0/0] | +1.2 % |

New vs old per design: rv_soc -0.03 % (sd 0.13), bram 0.00 % (all identical), rv_big +0.08 % (sd 0.07),
rv_mul +0.34 % (sd 1.07), hft_tick -0.22 % (sd 0.91); all +0.03 % (sd 0.62, t 0.3, n 30).
Distortion by the refused cells: on rv_big none measurable (<= 0.2 %, worst path elsewhere); on hft_tick / rv_mul up to
1-2.5 % per run, from changed routing, not from a refused cell on the path (inferred from the unchanged path and
logic delay; the router's response to a different placement cannot be separated from that).

sk_cr vs sk_crp on the same seed (% Fmax, s1 s2 s3):
| import | rv_soc | bram | rv_big | rv_mul | hft_tick | mean |
|---|---|---|---|---|---|---|
| old | +9.0 -0.4 +1.7 | +1.1 +0.0 +1.0 | +0.6 -0.0 +0.8 | +1.3 +3.8 +3.7 | +1.5 +5.7 +5.1 | +2.32 % (sd 2.64, t 3.4, n 15) |
| xf | +9.3 -0.3 +1.8 | +1.1 +0.0 +1.0 | +0.6 +0.0 +0.7 | +1.2 +3.8 +6.4 | +2.9 +4.9 +7.3 | +2.72 % (sd 2.97, t 3.5, n 15) |
Same sign, no design below on its mean; the adoption of sk_cr stands. Other recent verdicts that dropped rv_big pairs
(el_ilrkb, pk_* s2) are not re-run here. Given rv_big's +-0.2 % between old and xf, their dropped pairs were very
likely usable as measured (inferred, not re-imported).

## Checks
- Default path unchanged: the edited build_rte.tcl without the switch, run on rv_soc_p5_sk_crp_s1_exact
  (private name xf_def_..., build/xf/exact): slack.txt, place_log.txt, paths_noicap.txt (200 paths), route_log.txt,
  status.txt byte-identical to the original import. The diff of vivado/build_rte.tcl is additive except one line
  (`foreach line [read_lines ...]` -> `foreach line [if {$xf} { list } else { read_lines ... }]`).
- Export copies: cmp of the 9 files Vivado reads, all 30 xf_ sources vs their exports: 0 differ.
- Agents mid-measurement: 20+ default-path imports of other agents finished after the edited Tcl reached
  build/exact/build_rte.tcl (sg_*, r46_ofx, sh_bram_*): rc 0, old place_log format, no verify_place.txt.
- Placement-only probe (all 30 exports, old Tcl state + xf order): 0 failed, 0 moved each (build/xf/srv out t12).
- `python3 flow/place_check.py exact`: no xf_ import listed (all "ok 0").
- flow/pk_t3.py now skips runs whose status.txt is not `rc 0` (rv_mul pk_pin s2, rc 1 disk full, dropped: pk_pin
  -1.8 % n 15 -> -1.0 % n 14). `PK_XF=1` reads the xf_ names on both sides.

## How to switch / resume
- Run the fixed import on an existing exact export: `bash flow/exact_xf.sh --run NAME...` (NAME = designs/exact/<name>,
  e.g. rv_big_p5_sk_crp_s1_exact). It copies the source to designs/exact/xf_NAME with `xf.flag` and imports it into
  build/exact/xf_NAME. `--prep` only creates the sources, so any existing queue (build/ek/vq.sh style, names xf_...)
  can take them: the flag selects the mode, no environment needed. `RTE_XF=1` in the environment (with WSLENV)
  selects it for any name.
- Tables: `python3 flow/exact_xf_cal.py [A B]` (old vs xf per run, B vs A on both imports); `PK_XF=1 python3 flow/pk_t3.py
  exact VARIANT` (needs xf_ imports of the cb_all2 / ua_dxy bases too).
- Queue used: build/xf/vq2.sh (names build/xf/names.txt; waits for a launcher that returned early while Vivado still
  runs). Probe: `bash build/xf/srv_run.sh TAG`, Tcl into ...\build\xf\srv\in\NNN.tcl, library build/xf/lib.tcl.
- To make it the default: in vivado/build_rte.tcl let `xf_on` return 1 (or invert to an opt-out), keep exact_xf.sh
  for re-imports of old names.

# LUT-RAM complete import (xr, exact-import-fix agent 2, 2026-11-11 evening)

## VERDICT
- **Fixed for every LUT-RAM / SRL form our designs have.** flow/xroute.py placed only RAM32M among the LUT-RAM
  macros; hft_tick's 648 RAM64X1S + 88 RAM64M (= 1000 Vivado leaf cells, 7 % of the design) were left to Vivado's own
  place_design in every hft_tick import, xf included. New opt-in mode **xr** (`flow/exact_lr.py`, names `xr_<exact
  name>`) = xf + placement of RAM64M / RAM64X1S / RAM256X1S + a check of EVERY leaf cell (verify_all.txt).
  **hft_tick, 15 complete imports (0046 default s1-6, sk_crp s1-3, hf_wp s1-6): 14071 leaf cells checked, 0 refused, 0 moved,
  0 left to Vivado, 0 missing, 1000 / 1000 LUT-RAM sub-cells on our bels, rc 0, 0 routing errors, every one.**
  rv_soc, bram (s1, sk_cr): 2624 / 1994 checked, 0 / 0 / 0 (RAM32M and SRLC32E were already complete, WNS = xf's).
- **hft_tick's Fmax was hardly Vivado's RAM placement.** Complete vs xf on the same export: 0046 default
  **-0.08 % (sd 1.17, n 6)**, sk_crp-style +1.14 % (sd 1.03, n 3), hf_wp -1.03 % (n 6); all 15 -0.22 %; per run
  -3.2 .. +2.2 % (route noise size, slightly larger than xf vs old, 0.62 sd). The worst path is unchanged where it did not end at a RAM (s1); where it did (s2: pos_ram SP/I), our
  RAM position is 1.8 % worse than Vivado's. LUT-RAM endpoints among the 200 worst stay many (30-90 of 200): the
  RAMs are on the critical cone in both imports.
- **Slice repair keeps its sign; the wide-net pull's hft_tick row flips (inside noise).** sk_cr vs sk_crp on
  hft_tick s1-3: xf +2.9 / +4.9 / +7.3 (+5.02 %, t 4.0), complete **+0.7 / +2.8 / +7.5 (+3.67 %, sd 3.49, t 1.8,
  n 3)**: same sign, smaller and noisier; the 15-pair adoption of sk_cr (+2.72 % on xf) stands (its other four
  designs have no LUT-RAM beyond RAM32M, their xf numbers are already complete). hf_wp vs base on hft_tick s1-6:
  xf +0.44 % (t 0.25) -> complete **-0.52 % (sd 4.83, t -0.26)**, tick-to-trade 17.13 -> 17.24 ns: no hft_tick gain.
- **hft_tick vs Vivado (2-cycle tick-to-trade, 0046 default seed means):** complete import **17.13 ns** (116.8 MHz;
  xf said 17.11 ns, 116.9 MHz). Vivado placing and routing our netlist 15.15 ns (+13 % ours), Vivado's own flow
  14.06 ns (+22 % ours). The gap is ours (placement of the hot cone, docs/wip/hft-fanout.md), not the yardstick's.
- **Recommendation: make xr the default exact import** (it is xf plus LUT-RAMs plus the full check; on designs
  without RAM64/RAM256 it is xf exactly, and no Fmax shifts beyond noise were seen). Switch when no agent is
  mid-measurement: exact_src.py would then call the export with `lutram_full` and write `lr.flag` + `xf.flag`. Until
  then: compare xr with xr only; xf / old numbers of hft_tick stay usable as pairs (both sides had Vivado's RAMs).

## Inventory (flow/exact_inventory.py; nextpnr cell types and where the export puts them)
| design | LUT-RAM / SRL in yosys | Vivado leaf cells left to Vivado: before / xr |
|---|---|---|
| rv_soc, rv_big, rv_mul | RAM32M 14 (112 sub-cells, macros.txt) | 0 / 0 |
| bram | SRLC32E 1 (place.txt, a plain cell) | 0 / 0 |
| hft_tick | RAM64X1S 648, RAM64M 88 | **1000** / 0 |
| eth (breadth) | RAM32M 147, RAM64M 8, SRL16E 16 | 32 / 0 |
| ddr (breadth) | RAM32M 36, RAM256X1S 44 | 308 (176 RAMS64E + 132 MUXF7/8) / 0 |
Everything else (LUT1-6, FD*, CARRY4, MUXF7/8, BUFGCTRL, RAMB, DSP, IDELAY/ISERDES/OSERDES/PLL) was in place.txt
already; IO buffers are placed by the XDC (io_lr.txt now lists their sites for the check). SRL16E / SRLC32E are
placed as plain cells (their address pins are fixed by the hardware, no LOCK_PINS). Not mapped, because no design
emits them (the check would count them as left to Vivado): RAM64X1D, RAM32X1S/D, RAM128X1S/D, RAM256X1D.

## How the mapping works (measured in a Vivado probe, build/xr/p00[1-4].tcl)
- RAM64M -> RAMD64E RAMA..RAMD on A..D6LUT; RAM256X1S -> RAMS64E_A..D, F7.A, F7.B, F8 (both whole-slice RPMs: LOC on
  the macro, bels follow; IS_LOC_FIXED only, IS_BEL_FIXED on an RPM sub-cell is refused). Pins: RADRi -> Ai,
  WADRi -> WA(i+1), I -> DI1, WE, CLK: the same as nextpnr's fixed RADRi -> A(i+1); no LOCK_PINS needed.
- RAM64X1S -> one RAMS64E "SP". **place_cell ignores the requested 6LUT for a RAMS64E**: it takes the first free
  6LUT of the SLICEM in the order D, A, B, C (probe: A,B,C,D requests -> D,A,B,C). The exact bel is reached by placing
  a site's cells in that order of their target bels (D first). Works for every hft_tick slice (nextpnr fills RAM64X1S
  from D: RRRR or one RAM at D); a site with RAMs at D and C but A free would come out D, A (verify_all reports it).
- Breadth: eth LUT-RAMs all on our bels (32 RAMD64E, 0 LUT-RAM moves); its import still has 6 refused logic
  MUXF7/F8 (a LUT6 placed before its F7 "shape": xf orders LUTs first) and 4 DSP48E1 + 2 IOBUF halves counted
  unlisted / missing by name (a backslash in the Vivado name, IOBUF sub-cells not in io_lr.txt): verify_all artefacts,
  open. ddr: 308 / 308 LUT-RAM sub-cells placed, but place_design stops on DRC BIVRU-1 (the nextpnr XDC has no
  INTERNAL_VREF for the SSTL135 bank): the exact import of ddr needs the Vivado XDC lines; open, not a LUT-RAM issue.

## Calibration (Vivado timer, `python3 flow/exact_lr_cal.py`; xf = xf_NAME, complete = xr_NAME, same export)
| run | xf MHz (LUT-RAM endpoints of 200) | complete MHz (of 200) | complete vs xf |
|---|---|---|---|
| sk_cr s1 | 115.9 (50) | 115.9 (36) | +0.0 % |
| sk_cr s2 | 116.1 (44) | 114.0 (62) | -1.8 % |
| sk_cr s3 | 120.0 (107) | 121.6 (90) | +1.3 % |
| hf_base s4 (0046 binary) | 118.8 (51) | 117.9 (86) | -0.8 % |
| hf_base s5 | 118.5 (61) | 118.2 (78) | -0.2 % |
| hf_base s6 | 112.1 (63) | 113.4 (55) | +1.1 % |
| sk_crp s1 | 112.6 (46) | 115.1 (30) | +2.2 % |
| sk_crp s2 | 110.7 (54) | 110.9 (47) | +0.2 % |
| sk_crp s3 | 111.9 (71) | 113.1 (84) | +1.0 % |
| hf_wp s1 | 120.2 (65) | 117.3 (65) | -2.4 % |
| hf_wp s2 | 117.8 (51) | 117.2 (56) | -0.5 % |
| hf_wp s3 | 114.7 (98) | 111.0 (73) | -3.2 % |
| hf_wp s4 | 113.7 (34) | 113.8 (42) | +0.1 % |
| hf_wp s5 | 118.6 (104) | 118.7 (100) | +0.1 % |
| hf_wp s6 | 119.1 (54) | 118.7 (45) | -0.3 % |
All 15: 14071 checked, 0 moved, 0 left to Vivado, 0 missing, 0 refused. Complete vs xf: 0046 default -0.08 % (sd 1.17,
n 6), sk_crp +1.14 % (sd 1.03, n 3), hf_wp -1.03 % (n 6), all -0.22 % (n 15).

Verdict rows recomputed on the complete import (paired on the seed, % Fmax; 2-cycle tick-to-trade = seed means):
| verdict | xf (as reported) | complete |
|---|---|---|
| sk_cr vs sk_crp, hft_tick s1-3 | +2.9 +4.9 +7.3 = +5.02 % (t 4.0); 17.90 -> 17.05 ns | +0.7 +2.8 +7.5 = **+3.67 %** (sd 3.49, t 1.8); 17.70 -> 17.08 ns |
| hf_wp vs base (wide-net pull), s1-6 | +3.7 +1.4 -4.4 -4.3 +0.1 +6.2 = +0.44 % (t 0.25); 17.11 -> 17.05 ns | +1.2 +2.8 -8.7 -3.5 +0.4 +4.7 = **-0.52 %** (sd 4.83, t -0.26); 17.13 -> 17.24 ns |
The wide-net pull flips sign (+0.44 -> -0.52 %), both far inside noise (t +-0.3): on the complete yardstick it has no
hft_tick gain at all; its loss seed s3 (worst path at a position-RAM write enable) loses more (-4.4 -> -8.7 %). Its
"meets the rule as written" in docs/wip/hft-fanout.md does not hold for hft_tick on the complete import.
hf_g32 (gather) not re-timed (sources written; open).
sk_crp's routed.json had been pruned: rerun with the release 0046 binary without crit-bel-repair
(build/qor/oxc7/xr_crp/hft_tick_p4/s1-6, build/xr/np_crp.sh): FASM identical to sk_crp on s1-3, and the re-export is
byte-identical to the original export (exact_lr.py's cmp), so xr_hft_tick_p4_sk_crp_s* time the measured runs.

## Checks
- Default export byte-identical (build/xr/t_ident.py: re-export with the new xroute.py, cmp against
  build/exact/src/NAME, all 12 files incl. netlist.json / routes.txt / export.json): rv_soc, bram, rv_big sk_cr s1,
  rv_mul sk_cr_dq s1, hft_tick sk_cr s1: 0 differ with lutram_full off, and 0 differ with it on (only the 4 new
  files appear). exact_lr.py repeats that cmp for every xr source it writes (30 written: 24 hft_tick, 6 others; all equal).
- build_rte.tcl: +92 lines, 0 changed; the new code runs only with lr.flag / RTE_LR=1 (verify_all also with
  RTE_VALL=1). Default and xf paths unchanged in Vivado: rv_soc_p5_sk_crp_s1_exact and xf_rv_soc_p5_sk_crp_s1_exact
  re-imported with the new Tcl under private outputs (build/xr/t3): slack, place_log, paths_noicap, route_log,
  status (and verify_place) byte-identical to the originals.
- place_check.py: verify_all.txt, when present, decides (moved + unlisted + missing).

## Open (not started, wrap-up)
- Calibration not run: sk_crp s4-6 (sources xr_ / xrf_xrb_hft_tick_p4_xr_crp_s{4,5,6}_exact are written), hf_g32 s1-6
  (xr_ sources written), rv_big / rv_mul xr s1 (written), xrf ddr / eth.
- Full import (flow/full_import.sh) of hft_tick: not tried. fimp_src.py maps every site pip of hft_tick's LUT-RAM
  slices (0 unmapped, measured) and every route has an identified pin (0 "-" in routes.txt); what remains is to place
  macros_lr.txt in full_import.tcl (lr_place_macros, D-A-B-C order), copy it in fimp_src.py, and ram_free.txt's pin
  names for RAM64M (DIA, not DIA[1]). Prepared, not run: build/xr/fimp_prep.sh (private Tcl build/xr/full_import_lr.tcl).
- verify_all: Vivado names with a backslash and IOBUF sub-cells are reported unlisted / missing (eth: 6 + 4).
- Logic MUXF7/F8 trees refused under xf on eth / ddr (LUT before its F7 shape): place each F7 with its LUT pair.

## How to run / resume
- Complete import of an existing export: `python3 flow/exact_lr.py [--run] NAME...` -> designs/exact/xr_NAME (+
  `--xf-only`: xrf_NAME, the xf pair partner under this prefix; `--from RUN_DIR` when the export's routed.json was
  pruned; `--base DESIGN VARIANT SEED [--period P]`: export a run without an exact export first, xrb_ names).
  Without --run any queue can take the xr_ names (lr.flag + xf.flag select the mode). Queue used: build/xr/vq.sh
  (names build/xr/vq.names, stop file build/xr/VQ_END).
- Tables: `python3 flow/exact_lr_cal.py` (hft_tick runs and verdicts, tick-to-trade) or `--pair A1,A2=B1,B2`;
  inventory: `python3 flow/exact_inventory.py <run>/<top>_routed.json`; check: `python3 flow/place_check.py exact`.
- Probe server: `bash build/xr/srv_run.sh a` (Tcl into ...\build\xr\srv\in\NNN.tcl), dev Tcl build/xr/build_rte_dev.tcl.

# xr as the default (2026-11-15)

## VERDICT
- **New exact exports are xr by default.** `flow/exact_src.py` (and every bench that calls it: stk_bench, cmac_bench,
  crp_bench, cal2_bench, hf_bench, ..., `sa_xqueue.sh`) now exports with `lutram_full` and writes `xf.flag` +
  `lr.flag` into the plain source `designs/exact/<design>_p<ns>_<variant>_s<seed>_exact`; any launcher
  (rte_dump_vivado.sh, pk_vq.sh, place_vivado.sh, sa_xqueue.sh) then imports it in xr mode. The switch is in the
  export, not in vivado/build_rte.tcl (unchanged): a source keeps the mode it was written with, so re-importing an
  existing plain name still gives its old mode, and the other users of the Tcl "fixed" mode (viv_own_exact, pk_mix
  loc sources, dfx_exact_src) are untouched.
- **Old behaviour, explicitly:** `--mode old` (no flag, byte-identical to the export before today) or `--mode xf`
  (xf.flag only), or `EXACT_MODE=old|xf` in the environment for benches / queues. Explicit callers are unchanged:
  `flow/exact_xf.sh` (xf_ names, copies a file list + xf.flag), `flow/exact_lr.py` (xr_ / xrf_ / xrb_ names),
  `RTE_XF=1`, `RTE_LR=1`, the flags. Both helpers also work on a new (xr-flagged) plain export: they copy their own
  file lists and write their own flags, and the re-export cmp of exact_lr.py still holds (lutram_full only adds files).
  New options of exact_src.py: `--name NAME` (source name), `--from DIR` (nextpnr run dir, e.g. a rerun).
- **Equality checks (default path vs the xf_ / xr_ imports of 2026-11-11): all pass.** The three s1 runs of the
  release default sk_cr were rerun with the same nextpnr binary and arguments (their routed.json had been pruned;
  FASM byte-identical to the measured runs), exported with the new default under private names, and imported with
  the default launcher (no mode in the environment).

| run | default import (xrdef_, 2026-11-15) | xf_ (imported 2026-11-11) | xr_ (imported 2026-11-11) | equal |
|---|---|---|---|---|
| rv_soc sk_cr s1 | 131.98 MHz (wns_noicap -2.577), placed 2617 failed 0, lr_placed 0, moved 0, verify_all checked 2624 moved 0 unlisted 0 missing 0 | 131.98, placed 2617 failed 0, moved 0 | 131.98 | slack, paths_noicap (200 paths), route_log, status, verify_place byte-identical to xf_; every file byte-identical to xr_; place_log = xf_ plus the line `lr_placed 0 lr_failed 0` |
| bram sk_cr s1 | 153.66 MHz (-1.508), placed 1987 failed 0, lr_placed 0, moved 0, verify_all 1994 / 0 / 0 / 0 | 153.66, placed 1987 failed 0, moved 0 | 153.66 | as rv_soc |
| hft_tick sk_cr s1 | 115.92 MHz (-4.627), lr_placed 1000 lr_failed 0, placed 14064 failed 0, verify_all checked 14071 moved 0 unlisted 0 missing 0 | (xf leaves the 1000 LUT-RAM cells to Vivado) | 115.92 | slack, place_log, paths_noicap, route_log, route_status, status, verify_place, verify_all byte-identical to xr_ |

  The exports: every file the import reads (netlist.edf, top, xdc, place, lockpins, macros, pinmap, names, mode,
  routes, const_routes) byte-identical to the measured export `designs/exact/<name>`, and macros_lr / io_lr /
  pinmap_lr / export_lr byte-identical to the measured `xr_<name>` source, for all three.
- **Mixing now fails loudly.** `flow/exact_mode.py` reads the mode of a result from its place_log.txt (`xf_round`
  lines = xf, `lr_placed N` = lr, both = xr, neither = old; no place_log = not an import of our placement, e.g. vref,
  ignored; `_full_exact` / `_tmrf_exact` full imports ignored). `exact_mode.seen(dir)` in a table's reader exits with
  code 3 and names both runs as soon as one process reads two incompatible results. Compatible: the same mode, or xf
  with an xr that placed 0 LUT-RAM macro cells (identical results, shown above). So old vs xf / xr always fails, and
  hft_tick xf vs xr fails. Wired into: pk_t3, pk_cmp, pk_cmpfull, tableB, cal2_cmp, retime_table, dq_tab,
  dpf_summary, depth_summary, sa_summary, place_summary, vpr_report, synth_depth (exact_fmax), rrt_cmp, rrt_loss,
  dtab/corr, dtab/dt_table. The two calibrations that compare modes on purpose check each side instead:
  exact_xf_cal.py (plain = old, xf_ = xf) and exact_lr_cal.py (xr_ = xr, xf_ / xrf_ = xf). The ones run here
  (pk_t3, pk_cmp, pk_cmpfull, tableB, dq_tab, retime_table, dt_table, depth_summary, dpf_summary, rrt_cmp, cal2_cmp,
  exact_xf_cal, exact_lr_cal) print their existing tables unchanged (all historical inputs are single-mode); a
  synthetic old + xf pair and an xf + xr(1000) pair exit 3. Not wired (do not feed them new plain-name results):
  the full-import / timer-accuracy tables (fimp_cmp, fimp_timer, tmr_base, tmr_lib), dfx_exact_table (own sources,
  old mode), viv_strategy, route_xtime, and per-agent tables under build/ (build/sgsh/ptab.py, build/ps/vtab.py, ...).
- **pk_t3.py:** `PK_MODE=xr` reads xr_ names on both sides, `PK_MODE=xf` (or `PK_XF=1`, unchanged) xf_ names;
  default the plain names, guarded. Its bases (cb_all2 / ua_dxy plain imports) are old: a variant imported under the
  new default stops the plain table; re-import the bases with `python3 flow/exact_lr.py --run NAME...` and use
  `PK_MODE=xr` (the variant then needs its xr_ name too, or read both plain once the bases are re-exported).

## Which tables were made with which mode (never compare across these)
- **old** (plain names imported before 2026-11-15: refused cells possible, LUT-RAM beyond RAM32M left to Vivado):
  every exact-import table before the xf fix and most after it: the release / default adoptions (cal2-release and
  tableB sk_cr vs sk_crp, crp-adopt, carry-macro, lut-pairing, pcr-adopt, pcr-selective, packing-decomposition with
  pk_t3 / pk_cmp, placement-sa with sa_summary, dpf_summary, retiming with retime_table, replication,
  synth-depth-adopt, synthesis-depth, dtab, elfplace-audit, gap-analysis, the release-0046 / 0047 notes),
  bench-vs-product first pass (bp_*), synth-gap round 1 bench rows and its suite (breadth) rows, and the old column
  of the calibration in this note.
- **xf** (xf_ / xrf_ names): the calibration of this note (new column), bench-vs-product re-timings (xf_bp_*,
  xf_hft_tick_*_r46_ofx_*), synth-gap round 2 product table (xf_sh_ofx*, build/sgsh/ptab.py) and its "xf both sides"
  rows, hft-fanout (hf_* tables), dsp-pipeline-default (xf_dq_*, dq_tab.py), placement-shape (ps_fa1). On designs
  without RAM64M / RAM64X1S / RAM256X1S (rv_soc, rv_big, rv_mul, bram, fir, the breadth suite except eth / ddr) xf =
  xr exactly; on hft_tick they differ (Vivado placed the 1000 LUT-RAM cells under xf).
- **xr** (xr_ names; from 2026-11-15 also plain names exported by exact_src.py): the "LUT-RAM complete" section
  above (exact_lr_cal.py tables, the recomputed sk_cr / hf_wp verdicts), and everything new.
- Full imports (`_full_exact`, build/rrt*, build/fimp) have their own placement code (full_import.tcl) and are not
  affected by the switch.

## Still open (not started here)
- Unmapped LUT-RAM types (RAM64X1D, RAM32X1S/D, RAM128X1S/D, RAM256X1D): no design emits them; verify_all would
  count them as unlisted.
- eth / ddr breadth imports: eth 6 refused logic MUXF7/F8 (LUT before its F7) + verify_all name artefacts
  (backslash names, IOBUF halves); ddr stops on DRC BIVRU-1 (INTERNAL_VREF missing from the nextpnr XDC).
- The full (routed) import of LUT-RAM designs (build/xr/fimp_prep.sh prepared, not run).
- Calibration rows listed under "Open" above (sk_crp s4-6, hf_g32, rv_big / rv_mul xr s1).
- RESUME.md not edited here.

## Commands
```
# default (xr) export + import of a place_bench run
python3 flow/exact_src.py DESIGN VARIANT SEED [--period P] --run       # -> designs/exact/NAME with xf.flag, lr.flag
SRC=/mnt/c/Users/finnf/open-dfx-xc7-vivado/designs/exact RTE_OUT=/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact \
  RTE_ROUTE_DUMP=0 bash flow/rte_dump_vivado.sh --run NAME
# old behaviour explicitly
python3 flow/exact_src.py DESIGN VARIANT SEED --run --mode old        # or EXACT_MODE=old for benches / queues
# mode of any result
python3 flow/exact_mode.py /mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact/NAME ...
# the equality check above (scratch build/xrdef, Windows build/xrdef; bulk deleted afterwards)
bash build/xrdef/np.sh rv_soc_p5 bram_p5 hft_tick_p4                  # nextpnr reruns + FASM cmp vs the measured runs
python3 flow/exact_src.py rv_soc sk_cr 1 --run --name xrdef_rv_soc_p5_sk_cr_s1_exact --from build/xrdef/np/rv_soc_p5/s1
python3 flow/exact_src.py bram sk_cr 1 --run --name xrdef_bram_p5_sk_cr_s1_exact --from build/xrdef/np/bram_p5/s1
python3 flow/stk_bench.py exact hft_tick sk_cr 1 --period 4 --run --name xrdef_hft_tick_p4_sk_cr_s1_exact \
  --from build/xrdef/np/hft_tick_p4/s1
bash build/xrdef/imp.sh xrdef_rv_soc_p5_sk_cr_s1_exact                # rte_dump_vivado.sh with RTE_OUT .../build/xrdef
```

## Review fixes (2026-11-15, after commit 055a6e9; tests in build/xrdef: guard_test.py, src_test.sh, survey.py)
- **F1 stale export cache (HIGH).** xroute.export returns a cached build/exact/src/NAME whatever mode made it; 055a6e9
  then wrote lr.flag into a source without macros_lr.txt / io_lr.txt, the import logged `lr_placed 0` and looked xr
  (reviewer, hft_tick with Vivado: verify_all unlisted 1007). Now: in xr mode a cache without export_lr.json is not
  used, the export goes to the mode-keyed cache build/exact/xr/src/NAME; lr.flag is never written unless all four
  _lr files are in the export (else exit 1); an existing source with lr.flag but without them is refused (exit 1);
  old / xf sources never get _lr files (ignored from an xr cache). Test (src_test.sh T1, rv_soc sk_cr s1 rerun, old
  cache, default export): before "lr.flag without the _lr files", after lr.flag + all _lr files and every file the
  import reads byte-identical to the measured xr_ source. T5 (existing broken source): before rc 0, after rc 1.
  T4 (old export from an xr cache): before 4 _lr files in the old source, after 0. No source under designs/exact has
  lr.flag without its _lr files today (checked).
- **F2 validity (HIGH).** exact_mode.py now requires: xf = `xf_round` lines and `placed N failed 0`; xr = also exactly
  one `lr_placed N lr_failed 0` and verify_all.txt `moved 0 unlisted 0 missing 0`. Anything else with xf / lr lines is
  `incomplete`: seen() stops at once (code 3). Old stays old whatever its refused count (that is the old mode).
- **F3 unfinished / truncated logs (MEDIUM).** No slack.txt or status.txt not `rc 0`: not finished, skipped (no exit).
  slack.txt with a place_log.txt that lacks the final `placed N failed M lockpins K` line, or slack.txt without
  place_log.txt (source mode.txt not vref, or no cells.txt when the source is gone): incomplete, stops. Markers are
  matched with leading blanks; a UTF-16 log is decoded.
  Guard tests (guard_test.py = the reviewer's cases + 5, each in a fresh process; exit before -> after):
  d1 old + xr without place_log 0 -> 3; d2' old + empty log 0 -> 3; d4 old + log cut mid line 0 -> 3; d5 xf + xf
  without the placed line 0 -> 3; e2 two lr lines 0 -> 3; e3 indented markers 0 -> 3; e4 UTF-16 log 0 -> 3; f1 xr
  with all LUT-RAM failed 0 -> 3; f2 xr with 600 failed 0 -> 3; f4 xf with 500 refused 0 -> 3; x4 stale-cache xr
  (lr_placed 0, unlisted 1007) 0 -> 3; f3 xr + an import that failed (rc 1, no slack) 3 -> 0 (skipped); x2 + an
  import still running 3 -> 0; unchanged: a, a', b, b', c', c'', c3, d2, d3, d3', e1 = 3, c, x1, x3, x5 = 0;
  e1' (reordered xr without verify_all) 0 -> 3 by the F2 rule (with a clean verify_all, x1, it passes).
- **F4 unguarded readers (MEDIUM).** flow/hft_bench.py `vivado()` (its `table`) now calls exact_mode.seen: reading
  hft_tick_p4_sk_cr_s1_exact (old) and xr_hft_tick_p4_sk_cr_s1_exact in one process: before rc 0 (116.04 / 115.92
  MHz), after rc 3. Documented, not changed: `flow/dq_bench.py exact` writes OLD-mode dq_ sources (its numbers come
  from exact_xf.sh xf_dq_ imports), and `flow/qor_suite.py exact_export` + vivado/qor_suite.tcl place in the old
  order (no xf, no LUT-RAM macros beyond RAM32M): suite numbers are old-mode, not comparable with xf / xr.
- **F5 explicit mode on an existing source (LOW).** `--mode` / `EXACT_MODE` given and different from the existing
  source's mode: exit 1 (src_test.sh T2: --mode old / EXACT_MODE=old on an xr source before rc 0 / 0, after 1 / 1;
  default and --mode xr stay 0). Without an explicit mode an existing source of any mode is still accepted (rc 0),
  as the queues rely on.
- **F6 kill between copy and flags (LOW).** The source is written as NAME.part (files + flags) and renamed. T3
  (KeyboardInterrupt at xf.flag): before a flagless, valid-looking NAME was left; after only NAME.part, and the next
  run replaces it and completes (flags + _lr files).
- **What now classifies differently (survey.py over build/exact and build/exact_sa, 055a6e9 vs now):** 1338 + 32 old
  stay old, 171 xf stay xf, 18 xr stay xr. Changed: 15 xf -> incomplete, all with refused cells: xf_dq_rv_big_p5_{on,
  ona}_s1-3 (3 refused each; so `flow/dq_tab.py` now stops at its rv_big ON rows, published in
  dsp-pipeline-default.md as "m3"), xf_hft_tick{,_s2,_s3}_p4_r46_ofx_s1 and xf_sh_ofxo_hft_tick_ob_s1-3 (6 each),
  xf_sh_ofxo_rv_big_oqa_s1-3 (3 each); 2 xr -> incomplete: syn3_rv_big_base_s1_exact (plain name, verify_all
  unlisted 4 missing 4) and xr_xrb_eth_p10_r47_cro_s1_exact (6 refused); not finished now (skipped, were old / xr):
  rv_mul_p5_pk_pin_dq_s2_exact (rc 1), rv_soc_p5_sd_syn2rb_s1_exact, two `.trunc` dirs, xr_xrb_ddr (DRC stop).
  Every other table run here prints what it printed before (pk_t3, tableB, dt_table, retime_table, pk_cmp,
  pk_cmpfull, depth_summary, rrt_cmp, cal2_cmp, exact_xf_cal).

## Review round 2 fixes (2026-11-15; tests: build/xrdef/guard_test2.py, r56_test.sh, survey2.py; Vivado runs: 4, private
## Tcl copy build/xrdef/tree, outputs .../build/xrdef/r2, sources designs/exact/xrdef_* deleted afterwards)
- **R8, refused F7 / F8 muxes (the real gap): fixed.** Every refused cell of the 15 xf imports and of the eth xr
  import is a MUXF8 or MUXF7 of a LUT8 tree (F8 + F7A + F7B + the A-D 6LUTs in one slice), and the error is always
  "Shape is trying to block loc SLICE_...A6LUT, however cell <the tree's own LUT, or nextpnr's constant LUT1
  xr_728> is already placed at this location". Vivado treats the muxes and their LUTs as one shape: a mux placed
  after its LUTs is refused, whoever the LUT is. The xf order places all LUTs before the muxes, so every LUT8 tree
  failed; the xf calibration (sk_crp / sk_cr, 5 designs) had no MUXF7 / MUXF8 at all, which is why it showed 0. The
  trees come from the newer mappings (dsp_pipeline / depth mapping on rv_big, the product hft_tick netlist, VexRiscv
  in eth). Fix (vivado/build_rte.tcl, xf_mux_members / xf_place_group): a slice's muxes and the 6LUTs they cover
  (A-D for an F8, A/B for F7A, C/D for F7B) are one group, placed at the mux step with one place_cell call; if Vivado
  refused the group, muxes first then the LUTs (never needed). Slices without a mux are placed as before.
  Proof, same sources re-imported with the new Tcl:
  | import | before (2026-11-11/14) | after |
  |---|---|---|
  | xf_dq_rv_big_p5_on_s1 | 3 refused (F8 + 2 F7, SLICE_X0Y75), 125.28 MHz | `xf_group SLICE_X0Y75 7 together`, failed 0, verify_place moved 0, 125.28 MHz (wns_noicap -2.982 both) |
  | xf_hft_tick_p4_r46_ofx_s1 | 6 refused (2 trees, SLICE_X5Y62, SLICE_X1Y53), 112.12 MHz | both groups together, failed 0, moved 0, 112.32 MHz (+0.18 %, route-noise size) |
  The published dsp_pipeline rv_big ON rows stand on this seed: Vivado's place_design had put the 3 muxes where
  nextpnr had them (same WNS). The other 13 incomplete xf imports and eth were not re-imported (budget): they need
  a re-import with the current Tcl (delete build/exact/<name> and run its queue again, or a new name).
- **R1, verify_all name artefact: fixed.** lr_verify_all keyed its table by the name string; a DSP48E1 whose
  Vivado NAME carries an escaped backslash (`$flatten\\u_cpu.\\pcpi_mul...`) was counted UNLISTED and MISSING.
  Now each listed name is resolved with get_cells and keyed by the cell's NAME (as xf_verify_place does). Vivado:
  xr_syn3_rv_big_base_s1 re-imported: verify_all `checked 3729 ... unlisted 4 missing 4` -> `checked 3733 moved 0
  unlisted 0 missing 0`; slack, paths_noicap, route_log, status, verify_place, place_log byte-identical to the
  syn3 agent's import. Regression: xr_hft_tick_p4_sk_cr_s1 re-imported: every file (slack, paths_noicap, route_log,
  route_status, status, place_log, verify_place, verify_all) byte-identical to the 2026-11-11 import.
  Results made with the old Tcl are re-derived from files by flow/exact_mode.py (`_escape_artefact`): when every
  UNLISTED cell is a MISSING name up to the doubled backslash and sits on the site / bel the source's place.txt or
  macros give, the result is xr. That turns 7 results from incomplete to xr: syn3_rv_big_base_s1 and
  xr_syn3_rv_big_{base,c10}_s{1,2,3}. Without the source next to the result nothing is re-derived (stays incomplete).
  eth (xr_xrb_eth_p10_r47_cro_s1): its 4 DSP rows are the same artefact; it also has 6 refused muxes (R8, needs a
  re-import) and 2 UNLISTED IOBUF halves (IOBUF/IBUF, IOBUF/OBUFT): the export's io_lr.txt does not list IOBUF
  sub-cells (a separate, open gap of the check, not a placement fault: the XDC places them).
- **R2:** with slack.txt, status.txt not `rc 0` stops (was: skipped, while 7 tables read slack.txt without status);
  slack.txt without status.txt: skipped for 2 hours after slack.txt was written (the import is still dumping),
  then incomplete. Tests: n1 / n1' 0 -> 3, y1 (3 h old, no status) 3 -> 3; n5 (fresh copy, no status) 3 -> 0
  (taken for a running import). On disk: rv_mul_p5_pk_pin_dq_s2_exact (rc 1, disk full) and two `.trunc` dirs
  now stop a table that reads them: `python3 flow/pk_t3.py exact pk_pin` stops at rv_mul s2 (it used to drop it).
- **R3:** xf / xr also need verify_place `SUMMARY moved 0`, no macro_fail / macro_bel / missing / lr_fail /
  lr_missing lines, one placed line; route_error.txt makes any result incomplete. n2, n3, n6, n7, y5, y6: 0 -> 3.
- **R4:** build_rte.tcl writes import_mode.txt (`mode <mode.txt> xf <0|1> lr <0|1>`) into every result from now
  on; a result without place_log.txt is vref only by import_mode.txt or the source's mode.txt, otherwise
  incomplete (cells.txt proves nothing). n4 0 -> 3, y3 (import_mode vref) 3 -> 0, y4 (import_mode fixed) 3 -> 3.
- **R5:** flow/sa_xqueue.sh skips a name when exact_src.py exits non-zero (r56_test.sh: before the import started
  over an existing source; after "exact_src.py failed rc 1", skipped).
- **R6:** hft_bench.vivado returns None without slack.txt (the guard skips such a result): a result with rc 0 +
  timing.rpt and no slack.txt read as 115.92 MHz before, None after.
- **R7:** full imports are their own class `full` (name *_full_exact / *_tmrf_exact, or the full_import.tcl lines
  `unplaced_before_place_design` / `placed_after_sitepips`), skipped by seen(): 122 build/fimp results go from
  incomplete to full; y2 (xr + a fimp result) 3 -> 0.
- **Class changes on disk (c288584 -> now, build/exact, exact_sa, fimp, rrt2):** 7 incomplete -> xr (R1, above);
  3 skipped -> incomplete (R2: rv_mul_p5_pk_pin_dq_s2_exact, hft_tick_p4_sk_crp_s1_exact.trunc,
  rv_soc_p5_sk_lr_s2_exact.trunc); 122 fimp incomplete -> full, 56 + 14 full imports skipped -> full (same
  behaviour in seen()). Unchanged: 1338 + 32 old, 171 xf, 24 xr, 16 incomplete (the 15 xf with refused muxes and
  eth: they need a re-import with the current Tcl).

## Review round 3 fixes (2026-11-15)
- **Results still writing their reports are now classified (commit 5d84990).** exact_mode no longer skips a
  result that has slack.txt but no status.txt for 2 h. place_log, verify_place and verify_all are written before
  slack.txt, so such a result is classified from its files right away. slack.txt without status.txt for more than
  4 h counts as a killed import (incomplete). The measured gap between slack.txt and status.txt over 1642 results
  is median 93 s, max 8896 s. Tests (build/xrdef/guard_test2.py, exit code 10ca76c -> now):
  - n5, old + xr writing: 0 -> 3
  - y11, xf + xr(1000) writing: 0 -> 3
  - y12, old + xr with slack 1 h old: 0 -> 3
  - y10, xr + xr writing: 0 -> 0
  - y1, slack 5 h old: 3 -> 3
  - all other cases unchanged
- **IOBUF halves are now listed for the check (commit 240f1ef).** nextpnr splits an IOBUF into
  IOBUF$subcell$IBUF and IOBUF$subcell$OBUFT. The export skipped both, so verify_all counted Vivado's leaves
  IOBUF/IBUF and IOBUF/OBUFT as unlisted. flow/xroute.py now lists them in io_lr.txt, in xr exports only.
  - Exports re-made from FASM-identical nextpnr reruns (build/xrdef/xexport.py, xroute.py of HEAD~ vs now):
    - rv_soc xr, rv_soc plain, eth plain: byte-identical in every file. Only the scratch path in export.json differs.
    - eth xr: io_lr.txt +2 lines, export_lr.json io 26 -> 28.
    - The eth xr source equals the measured xr_xrb_eth source in every other file the import reads.
  - Vivado, eth xr import with the current Tcl:
    - lr_placed 32 lr_failed 0, placed 16700 failed 0
    - three mux groups placed in one call each (two F8 trees, one F7 pair)
    - verify_place moved 0
    - verify_all `checked 16728 moved 0 unlisted 0 missing 0` (was `unlisted 2`)
    - wns_noicap -6.150, the same as the earlier eth import
    - exact_mode: xr
