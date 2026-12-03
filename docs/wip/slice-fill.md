# WIP: slice fill, packing holes and hop locality, ours vs Vivado on the same netlist (fill agent, 2026-11-15)

Measurement only. No nextpnr / yosys / ofx / default change. Question: does our packing leave holes inside slices (so
the same logic needs more slices and spreads further), or is our packing as dense and the placement search worse?

## VERDICT
- **The data supports "placement search", not "packing holes".** Strength: clear on rv_soc and rv_big, mostly on
  hft_tick (where a smaller packing component is present too).
  1. Same logic in the letters: every run uses the same number of LUT letters (A-D positions) within 1.5 % of
     Vivado (hft_tick 6934-6990 vs 7044, rv_soc 1273-1280 vs 1301, rv_big 1796-1813 vs 1802) and the same pairing
     (5LUT + 6LUT letters 0.91-1.21 per slice vs 0.97-1.15). Relatedness of the cells sharing a slice is the same
     (share a data net 0.91-0.95 vs 0.88-0.98, internal nets 3.6-4.3 vs 3.3-4.6).
  2. Slice counts do not follow timing: rv_soc uses 5-7 % FEWER slices than Vivado on all three seeds and still
     reaches 11-15 % lower Fmax (6-13 % with free LUT pins, table J); rv_big s2 uses 3.5 % fewer
     slices than Vivado and its worst paths are as long as on s1 / s3 (+11 % slices). Only hft_tick uses more slices on every seed (+7.5 / +9.3 / +7.5 %), from part-filled logic
     slices (3.0 letters per logic slice vs 3.47) and twice as many flip-flop-only slices (88-92 vs 49).
     An area excess of 8-9 % accounts for about 4 % in linear distance (sqrt), against worst paths (our own 200) 3-91 % longer in hop sum (hft_tick +48..+89 %, rv_big +78..+91 %, rv_soc +3..+66 %).
  3. **The decisive table (E2): Vivado's 200 worst paths are about as compact in our placement as in Vivado's own
     (hop sum hft_tick 21.9-23.7 vs 20.6 tiles, rv_soc 13.7-18.0 vs 14.9), but OUR 200 worst paths are long in our
     placement (hft_tick 30.5-38.9, rv_soc 15.3-24.7) and short in Vivado's placement of the same cells (hft_tick
     19.1-21.6, rv_soc 11.8-16.6).** The paths that end up critical in our placement are the ones our placer
     stretched; Vivado keeps those same cells close. rv_big is longer everywhere in ours (24-30 vs 12-15).
  4. The stretched hops are long ones, not slice / tile neighbours: hops of 8+ tiles on the worst paths (with
     multiplicity) hft_tick 158-265 (summed Vivado net delay 194-336 ns) vs 49 (66 ns); unique 54-58 vs 7.
     rv_big 16+ tiles 85-121 (138-272 ns) vs 47 (67 ns). In-slice + in-tile hops are not clearly more frequent in
     Vivado's placement (hft_tick 256 vs 262-359; rv_big 576 vs 439-611); rv_soc is the exception (738 vs 575-613,
     from CARRY4 -> LUT, below).
- **Most specific targets for an algorithm change (measured differences):**
  1. **Long critical arcs (the tail).** Our worst paths contain 8+-tile hops that Vivado's placement of the same
     netlist does not have on its worst paths: hft_tick unique 8+-tile hops 54-58 (free pins 45-79) vs 7, mean
     1.2-1.6 ns each; rv_big path hops of 16+ tiles 85-121 vs 47, unique ones at 1.5-3.8 ns mean vs 1.9 ns. The
     same cells sit close in Vivado's placement (table E2), so these are connections our placer let stretch, not
     unavoidable ones. A cost on the longest critical connections (tail / max, not mean wirelength) in global
     placement and sa-refine is what these numbers point to. On rv_soc the per-net averages are already equal
     (worst-path nets fo >= 8: spread 3.5-3.8 vs 3.9 tiles); on hft_tick they are not (4.4-5.2 vs 3.5).
  2. **hft_tick slice fill around the critical cone.** In a +-2-tile window around our worst-path cells 89-96 % of
     the slice sites are used with 3.25-3.52 LUT letters per used slice, Vivado 98 % with 3.87; logic slices with
     4 letters 732-753 vs 914; flip-flop-only slices 88-92 vs 49 (hole causes: "no visible reason" 955-1064 LUT
     letters vs 441). Region box fill 0.73-0.82 vs 0.87. On the CPUs our fill is equal or higher, so this is a
     large-design / high-utilisation item (hft_tick fills 26 % of the device).
  3. **CARRY4 -> LUT placement (rv_soc, rv_big).** Vivado puts the LUT reading a CARRY4 sum into the OTHER slice
     of the same tile (rv_soc 159 of 183 worst-path hops, rv_big 112 of 121); ours puts it in the carry's own slice
     (rv_soc s1 / s3 126-149 of 145-156) or outside the tile (rv_big s2: 5 of 123 in the slice, 0 in the tile,
     134 ns summed vs Vivado 87 ns); rv_big s1 / s3 match Vivado (112 / 79 in the tile). The share of path delay is small (summed 37-134 ns of 650-960 ns); worth a look only after 1.
- Not supported: "control-set conflicts leave holes". Control sets need at most 128-617 slices against 425-2107
  used; our placements never leave a flip-flop outside the slice of the LUT that drives it (fanout-1 LUT -> FF D in
  one slice 1.000 in every run, Vivado 0.999-1.000), and the "control-set conflict" hole class is 17-26 empty FF
  bels in ours vs 98-328 in Vivado's placement.

- **Hop locality vs the step model (coordinator's item 7).** Same-slice + same-tile hops on the worst paths are
  not clearly more frequent in Vivado's placement except on rv_soc (CARRY4 -> LUT in the neighbouring slice). Per
  unique hop, Vivado's own net delays on its placement (free pins) grow with distance without a single step at the
  tile edge: hft_tick same slice + tile 374 ps, adjacent..7 tiles 865 ps, 8+ tiles 1061 ps; rv_soc 291 / 755 /
  1242; rv_big 170 / 649 / 1487 (dedicated LUT -> carry S / DI and LUT -> FF D hops are 21-108 ps and pull the
  in-slice mean down; generic LUT -> LUT inside a slice 327-367 ps). Fanout-1 nets: LUT -> FF D in one slice
  1.000 in every placement (Vivado 0.999-1.000); LUT -> LUT fanout-1 in one slice 0.08-0.24 in both; FF -> LUT
  fanout-1 in one slice: Vivado 0.07-0.26, ours 0.03-0.13 (hft_tick 0.264 vs 0.11-0.13); LUT -> carry S 0.90-0.94
  (Vivado) vs 1.000 (ours). The pair that accounts for Vivado's extra in-tile hops on rv_soc is CARRY4 -> LUT
  (same tile 159 of 183 vs ours 0-9). On hft_tick Vivado has more ADJACENT-tile hops (215 vs 54-158) and far fewer
  8+-tile hops; the pairs carrying our long hops are LUT -> LUT and LUT -> FF control (table H).
- Free LUT pins (fill_nf_: our placement, no LOCK_PINS) raise our Fmax by 0-11 % (table J; hft_tick +3.9..+10.6 %,
  rv_soc +2.6..+6.1 %, rv_big 0..+2.5 %) and lower our per-hop delays by up to ~100 ps in the middle classes, but
  leave the long tail in place (hft_tick unique 8+-tile hops 45-79 vs Vivado 7; rv_big 16+-tile path hops
  119-124 vs 47); the conclusions above hold on both. With free pins our placements reach 95-96 % of Vivado's
  Fmax on hft_tick, 87-94 % on rv_soc, 91-94 % on rv_big.

## State
- DONE (2026-11-15 ~04:00). Nothing of mine running. Region numbers use the Vivado xc7a35tcsg324-1 slice list
  (8150 SLICEL / SLICEM sites, identical to the prjxray xc7a50t tilegrid list).

## Data (identical netlist on both sides, checked by md5 of netlist.edf in every run)
| design | netlist md5 | ours (release default placement) | Vivado (places + routes the same netlist.edf) |
|---|---|---|---|
| hft_tick (4 ns) | 5b5c0cf81f64 | sk_cr s1-3, complete import `xr` (LUT-RAM included; verify_all "moved 0 unlisted 0 missing 0", lr_failed 0 on all three) | vref fill_hft_tick_p4_vref (cells.txt identical to build/exact/hft_tick_p4_vref_exact) |
| rv_soc (5 ns) | c1e6b766ea49 | sk_cr s1-3, import `xf` (= xr for RAM32M designs) | vref fill_rv_soc_p5_vref (same placement as rv_soc_p5_vrefpo_exact) |
| rv_big (5 ns) | 605f80cde5bb | sk_cr s1-3, import `xf` | vref fill_rv_big_p5_vref |
- Ours = place.txt / macros.txt / macros_lr.txt of the exact-import source (our placement in Vivado names; the
  imports report 0 refused / 0 moved). These are the BENCH netlists (bench naming, release-0046/0047 notes).
- Release head check: the installed nextpnr (sha256 3f7cea4747943b65, release 0047) with the release options
  (placer_tuning + crp=8 + crit-bel-repair + critReroute, cal2 chipdb) on the bench netlist reproduces the sk_cr
  placement: rv_soc s1 every used SLICE bel (LUT / FF / CARRY4 lines of the FASM) identical (2199 / 2199);
  hft_tick s1 identical except two LUT bels the bench run used as route-throughs (12342 vs 12344).
- Toolchain at start: nextpnr 3f7cea4747943b65, yosys (prefix libexec) f59c9e5cabb0591c. No synthesis was run;
  every netlist is an existing exported file, so a toolchain switch does not touch the comparison.
- Vivado placement is deterministic here: the fresh hft_tick vref gives a cells.txt identical (sorted) to the
  2026-11-10 run; rv_soc vref = the vrefpo placement.

## Method
- Tools (tracked): `flow/fill_stats.py` (fill histograms, minimum slices, holes, relatedness, hot nets, worst paths,
  region), `flow/fill_hops.py` (hop classes of the worst paths). Netlist facts come from the EDIF itself (cell
  types, nets, pin names through the library port renames, control set = clock, CE, SR net, sync / async).
- Vivado per-hop delays: private copy of vivado/build_rte.tcl (build/fill/build_rte_fill.tcl, made by
  build/fill/mk_tcl.py; nothing shared edited) that additionally writes hops.txt: for the same 200 worst setup
  paths as paths_noicap.txt, every input pin on the path, its net, the net's pin count, the routed net delay
  (get_net_delays SLOW_MAX, ps) and the driver pin. Our imports were re-run under fill_ names for this (WNS equal
  to the original imports, e.g. rv_soc s1 -2.577 ns).
- Units: x = CLB column (SLICE_X // 2), y = row (SLICE_Y), tile = (x, y); as flow/ps_shape.py and
  docs/wip/hft-fanout.md. Hot-net "spread" = mean Manhattan distance of a net's load pins to their centroid
  (ps_shape / hft-fanout definition; wide nets = LUT-driven nets with >= 90 loads). Computed here on the exported
  netlist (with nextpnr's feed-through LUT1s), so the values differ slightly from ps_shape's on the yosys JSON
  (Vivado hft_tick 4.59 in both).
- Slice classes: lutram (a LUT bel holds LUT-RAM / SRL), carry (CARRY4 used), logic (the rest). Letter = one of
  A-D LUT positions; used when its 6LUT or 5LUT bel is occupied; pair = both occupied.
- Minimum slices: LUT no pairing = ceil((LUT cells + LUT-RAM positions) / 4); pair bound = ceil((LUT6 + ceil(LUT<=5 /
  2) + LUT-RAM positions) / 4) (ignores the shared-input limit, so it is a lower bound); FF = ceil(FF / 8); control
  set = sum over control sets of ceil(n / 8); CARRY4 = one slice each.
- Hole causes (per used slice; first matching rule): LUT letters empty -> lutram slice / carry slice / FF-only slice /
  no visible reason; "unpaired (freeable letters)" = letters that two single <= 5-input LUTs of the slice could
  share (distinct inputs <= 5), counted separately. FF bels empty -> control-set conflict (a FF fed by a LUT /
  CARRY4 / MUX of this slice sits in another slice with a control set not present here) / lutram / carry / partner
  FF elsewhere with the same control set / FF-only slice / no FF fed from this slice (the slice's logic feeds no
  flip-flop D).
- Hop classes: driver cell -> sink cell of every net hop on the 200 worst paths: carry cascade (CO -> CI), same
  slice, same tile (other slice), adjacent tile (Manhattan 1), 2-3, 4-7, 8-15, 16+ tiles, non-slice (block RAM /
  IO at an end). "Path hops" count a hop once per path that contains it (sums over the 200 paths); "unique hops"
  once per driver pin -> sink pin.

## Tables
Labels: viv = Vivado placing the netlist (vref); s1-s3 = our release-default placement, seed 1-3 (exact import, LUT
pins locked to ours); f1-f3 = the same placements imported with free LUT pins (tables G-J only).

### A. Slices used vs minimum (same netlist)
| design | run | slices | vs Vivado | ff-only slices | CLB tiles (both slices used) | SLICEM | min by LUT: no pairing / pair bound | min by FF | min by control set | CARRY4 |
|---|---|---|---|---|---|---|---|---|---|---|
| hft_tick | viv | 1928 | +0.0 % | 49 | 1003 (925) | 623 | 2227 / 1422 | 585 | 617 | 479 |
| hft_tick | s1 | 2077 | +7.7 % | 92 | 1103 (974) | 678 | 2227 / 1422 | 585 | 617 | 479 |
| hft_tick | s2 | 2107 | +9.3 % | 88 | 1123 (984) | 657 | 2227 / 1422 | 585 | 617 | 479 |
| hft_tick | s3 | 2073 | +7.5 % | 90 | 1106 (967) | 685 | 2227 / 1422 | 585 | 617 | 479 |
| rv_soc | viv | 456 | +0.0 % | 35 | 251 (205) | 128 | 423 / 235 | 96 | 128 | 100 |
| rv_soc | s1 | 433 | -5.0 % | 33 | 234 (199) | 148 | 423 / 235 | 96 | 128 | 100 |
| rv_soc | s2 | 425 | -6.8 % | 36 | 228 (197) | 146 | 423 / 235 | 96 | 128 | 100 |
| rv_soc | s3 | 424 | -7.0 % | 41 | 228 (196) | 143 | 423 / 235 | 96 | 128 | 100 |
| rv_big | viv | 600 | +0.0 % | 47 | 325 (275) | 174 | 610 / 339 | 139 | 176 | 159 |
| rv_big | s1 | 667 | +11.2 % | 63 | 368 (299) | 226 | 610 / 339 | 139 | 176 | 159 |
| rv_big | s2 | 579 | -3.5 % | 37 | 313 (266) | 176 | 610 / 339 | 139 | 176 | 159 |
| rv_big | s3 | 667 | +11.2 % | 51 | 370 (297) | 221 | 610 / 339 | 139 | 176 | 159 |

### B. Fill histograms (count of slices)

logic slices: LUT letters used 0/1/2/3/4 (mean); letters holding a 5LUT+6LUT pair 0..4 (mean); flip-flops 0..8 (mean)
| design | run | n | letters 0/1/2/3/4 | pairs 0/1/2/3/4 | FFs 0/1/2/3/4/5/6/7/8 |
|---|---|---|---|---|---|
| hft_tick | viv | 1193 | 49/71/69/90/914 (3.47) | 1099/77/16/1/0 (0.09) | 283/269/204/153/199/27/24/20/14 (2.06) |
| hft_tick | s1 | 1342 | 92/150/158/189/753 (3.01) | 1270/43/21/5/3 (0.08) | 401/283/184/184/228/41/14/4/3 (1.83) |
| hft_tick | s2 | 1372 | 88/169/188/181/746 (2.97) | 1316/41/8/5/2 (0.06) | 402/303/202/196/214/38/10/6/1 (1.79) |
| hft_tick | s3 | 1339 | 90/152/149/216/732 (3.01) | 1251/56/21/7/4 (0.10) | 400/261/205/182/222/46/20/1/2 (1.85) |
| rv_soc | viv | 342 | 35/58/57/72/120 (2.54) | 301/36/3/2/0 (0.14) | 38/140/83/40/34/3/3/0/1 (1.76) |
| rv_soc | s1 | 319 | 33/58/41/49/138 (2.63) | 283/29/7/0/0 (0.13) | 20/112/89/57/36/3/1/1/0 (1.98) |
| rv_soc | s2 | 311 | 36/48/30/60/137 (2.69) | 271/35/3/2/0 (0.15) | 19/108/85/59/34/3/3/0/0 (2.01) |
| rv_soc | s3 | 310 | 41/36/41/54/138 (2.68) | 272/28/8/2/0 (0.16) | 14/112/78/63/38/1/2/2/0 (2.06) |
| rv_big | viv | 427 | 47/65/61/67/187 (2.66) | 376/36/13/0/2 (0.16) | 44/143/105/68/49/7/7/0/4 (2.02) |
| rv_big | s1 | 494 | 63/93/96/106/136 (2.32) | 467/23/2/2/0 (0.07) | 44/185/120/92/51/1/1/0/0 (1.85) |
| rv_big | s2 | 406 | 37/57/56/69/187 (2.77) | 369/27/7/3/0 (0.12) | 18/132/107/77/66/4/0/2/0 (2.16) |
| rv_big | s3 | 494 | 51/117/89/104/133 (2.31) | 464/22/6/2/0 (0.08) | 42/189/126/81/50/3/1/2/0 (1.86) |

carry slices: LUT letters used 0/1/2/3/4 (mean); letters holding a 5LUT+6LUT pair 0..4 (mean); flip-flops 0..8 (mean)
| design | run | n | letters 0/1/2/3/4 | pairs 0/1/2/3/4 | FFs 0/1/2/3/4/5/6/7/8 |
|---|---|---|---|---|---|
| hft_tick | viv | 479 | 0/1/4/20/454 (3.94) | 12/4/23/60/380 (3.65) | 91/53/22/48/255/8/1/1/0 (2.74) |
| hft_tick | s1 | 479 | 0/0/6/10/463 (3.95) | 0/2/37/0/440 (3.83) | 93/59/21/50/239/14/2/1/0 (2.71) |
| hft_tick | s2 | 479 | 0/0/2/13/464 (3.96) | 0/2/37/0/440 (3.83) | 84/60/27/58/237/11/1/1/0 (2.72) |
| hft_tick | s3 | 478 | 0/0/7/9/462 (3.95) | 0/2/36/0/440 (3.84) | 99/49/26/45/253/5/0/1/0 (2.68) |
| rv_soc | viv | 100 | 0/0/8/7/85 (3.77) | 2/4/16/5/73 (3.43) | 26/33/11/14/16/0/0/0/0 (1.61) |
| rv_soc | s1 | 100 | 0/0/3/9/88 (3.85) | 0/0/15/1/84 (3.69) | 43/22/11/13/11/0/0/0/0 (1.27) |
| rv_soc | s2 | 100 | 0/0/6/5/89 (3.83) | 0/0/15/0/85 (3.70) | 34/28/12/16/10/0/0/0/0 (1.40) |
| rv_soc | s3 | 100 | 0/0/5/5/90 (3.85) | 0/0/15/1/84 (3.69) | 42/23/16/9/10/0/0/0/0 (1.22) |
| rv_big | viv | 159 | 0/0/7/12/140 (3.84) | 3/4/20/6/126 (3.56) | 57/34/24/14/28/2/0/0/0 (1.55) |
| rv_big | s1 | 159 | 0/1/7/9/142 (3.84) | 1/0/20/0/138 (3.72) | 88/22/11/15/17/4/1/1/0 (1.19) |
| rv_big | s2 | 159 | 0/1/4/9/145 (3.87) | 1/0/20/0/138 (3.72) | 67/27/21/14/30/0/0/0/0 (1.45) |
| rv_big | s3 | 159 | 0/1/7/8/143 (3.84) | 1/0/20/0/138 (3.72) | 88/21/14/13/17/4/1/1/0 (1.19) |

lutram slices: LUT letters used 0/1/2/3/4 (mean); letters holding a 5LUT+6LUT pair 0..4 (mean); flip-flops 0..8 (mean)
| design | run | n | letters 0/1/2/3/4 | pairs 0/1/2/3/4 | FFs 0/1/2/3/4/5/6/7/8 |
|---|---|---|---|---|---|
| hft_tick | viv | 256 | 0/0/0/0/256 (4.00) | 256/0/0/0/0 (0.00) | 0/8/8/83/157/0/0/0/0 (3.52) |
| hft_tick | s1 | 256 | 0/1/1/1/253 (3.98) | 255/1/0/0/0 (0.00) | 0/5/7/73/168/2/1/0/0 (3.62) |
| hft_tick | s2 | 256 | 0/1/1/0/254 (3.98) | 256/0/0/0/0 (0.00) | 0/4/12/69/168/2/1/0/0 (3.61) |
| hft_tick | s3 | 256 | 0/1/0/2/253 (3.98) | 254/1/1/0/0 (0.01) | 0/6/6/74/170/0/0/0/0 (3.59) |
| rv_soc | viv | 14 | 0/0/0/0/14 (4.00) | 0/0/0/0/14 (4.00) | 14/0/0/0/0/0/0/0/0 (0.00) |
| rv_soc | s1 | 14 | 0/0/0/0/14 (4.00) | 0/0/0/0/14 (4.00) | 12/1/0/1/0/0/0/0/0 (0.29) |
| rv_soc | s2 | 14 | 0/0/0/0/14 (4.00) | 0/0/0/0/14 (4.00) | 14/0/0/0/0/0/0/0/0 (0.00) |
| rv_soc | s3 | 14 | 0/0/0/0/14 (4.00) | 0/0/0/0/14 (4.00) | 12/2/0/0/0/0/0/0/0 (0.14) |
| rv_big | viv | 14 | 0/0/0/0/14 (4.00) | 0/0/0/0/14 (4.00) | 14/0/0/0/0/0/0/0/0 (0.00) |
| rv_big | s1 | 14 | 0/0/0/0/14 (4.00) | 0/0/0/0/14 (4.00) | 12/2/0/0/0/0/0/0/0 (0.14) |
| rv_big | s2 | 14 | 0/0/0/0/14 (4.00) | 0/0/0/0/14 (4.00) | 12/2/0/0/0/0/0/0/0 (0.14) |
| rv_big | s3 | 14 | 0/0/0/0/14 (4.00) | 0/0/0/0/14 (4.00) | 14/0/0/0/0/0/0/0/0 (0.00) |

all slices: LUT letters used 0/1/2/3/4 (mean); letters holding a 5LUT+6LUT pair 0..4 (mean); flip-flops 0..8 (mean)
| design | run | n | letters 0/1/2/3/4 | pairs 0/1/2/3/4 | FFs 0/1/2/3/4/5/6/7/8 |
|---|---|---|---|---|---|
| hft_tick | viv | 1928 | 49/72/73/110/1624 (3.65) | 1367/81/39/61/380 (0.97) | 374/330/234/284/611/35/25/21/14 (2.43) |
| hft_tick | s1 | 2077 | 92/151/165/200/1469 (3.35) | 1525/46/58/5/443 (0.94) | 494/347/212/307/635/57/17/5/3 (2.25) |
| hft_tick | s2 | 2107 | 88/170/191/194/1464 (3.32) | 1572/43/45/5/442 (0.91) | 486/367/241/323/619/51/12/7/1 (2.22) |
| hft_tick | s3 | 2073 | 90/153/156/227/1447 (3.34) | 1505/59/58/7/444 (0.95) | 499/316/237/301/645/51/20/2/2 (2.26) |
| rv_soc | viv | 456 | 35/58/65/79/219 (2.85) | 303/40/19/7/87 (0.98) | 78/173/94/54/50/3/3/0/1 (1.68) |
| rv_soc | s1 | 433 | 33/58/44/58/240 (2.96) | 283/29/22/1/98 (1.08) | 75/135/100/71/47/3/1/1/0 (1.76) |
| rv_soc | s2 | 425 | 36/48/36/65/240 (3.00) | 271/35/18/2/99 (1.11) | 67/136/97/75/44/3/3/0/0 (1.80) |
| rv_soc | s3 | 424 | 41/36/46/59/242 (3.00) | 272/28/23/3/98 (1.12) | 68/137/94/72/48/1/2/2/0 (1.80) |
| rv_big | viv | 600 | 47/65/68/79/341 (3.00) | 379/40/33/6/142 (1.15) | 115/177/129/82/77/9/7/0/4 (1.85) |
| rv_big | s1 | 667 | 63/94/103/115/292 (2.72) | 468/23/22/2/152 (1.02) | 144/209/131/107/68/5/2/1/0 (1.66) |
| rv_big | s2 | 579 | 37/58/60/78/346 (3.10) | 370/27/27/3/152 (1.21) | 97/161/128/91/96/4/0/2/0 (1.91) |
| rv_big | s3 | 667 | 51/118/96/112/290 (2.71) | 465/22/26/2/152 (1.03) | 144/210/140/94/67/7/2/3/0 (1.66) |

### C. Holes by cause (empty LUT letters / empty FF bels in used slices)

hft_tick
| cause | viv | s1 | s2 | s3 |
|---|---|---|---|---|
| lut:no visible reason | 441 | 955 | 1064 | 970 |
| lut:ff-only slice | 196 | 368 | 352 | 360 |
| lut:carry | 31 | 22 | 17 | 23 |
| lut:lutram | 0 | 6 | 5 | 5 |
| lut:unpaired (freeable letters) | 405 | 320 | 335 | 303 |
| ff:control-set conflict | 98 | 23 | 26 | 26 |
| ff:partner FF elsewhere, same control set (no visible reason) | 219 | 0 | 0 | 0 |
| ff:ff-only slice, no visible reason | 185 | 543 | 504 | 513 |
| ff:no FF fed from this slice | 6592 | 7719 | 8008 | 7701 |
| ff:carry | 2505 | 2531 | 2515 | 2538 |
| ff:lutram | 1147 | 1122 | 1125 | 1128 |

rv_soc
| cause | viv | s1 | s2 | s3 |
|---|---|---|---|---|
| lut:no visible reason | 360 | 305 | 264 | 244 |
| lut:ff-only slice | 140 | 132 | 144 | 164 |
| lut:carry | 23 | 15 | 17 | 15 |
| lut:lutram | 0 | 0 | 0 | 0 |
| lut:unpaired (freeable letters) | 60 | 50 | 40 | 53 |
| ff:control-set conflict | 259 | 17 | 17 | 17 |
| ff:partner FF elsewhere, same control set (no visible reason) | 151 | 0 | 0 | 0 |
| ff:ff-only slice, no visible reason | 179 | 200 | 218 | 250 |
| ff:no FF fed from this slice | 1569 | 1719 | 1646 | 1590 |
| ff:carry | 614 | 656 | 643 | 661 |
| ff:lutram | 112 | 108 | 112 | 110 |

rv_big
| cause | viv | s1 | s2 | s3 |
|---|---|---|---|---|
| lut:no visible reason | 384 | 577 | 352 | 633 |
| lut:ff-only slice | 188 | 252 | 148 | 204 |
| lut:carry | 26 | 26 | 20 | 25 |
| lut:lutram | 0 | 0 | 0 | 0 |
| lut:unpaired (freeable letters) | 65 | 68 | 59 | 65 |
| ff:control-set conflict | 328 | 17 | 17 | 17 |
| ff:partner FF elsewhere, same control set (no visible reason) | 163 | 0 | 0 | 0 |
| ff:ff-only slice, no visible reason | 244 | 389 | 231 | 325 |
| ff:no FF fed from this slice | 1858 | 2647 | 2142 | 2708 |
| ff:carry | 987 | 1065 | 1024 | 1066 |
| ff:lutram | 112 | 110 | 110 | 112 |

### D. Relatedness of the cells sharing a slice
| design | run | slices with >= 2 cells | share a signal net | share a data net (no clock / CE / SR / WE) | distinct signal nets per slice | nets driven and loaded inside the slice |
|---|---|---|---|---|---|---|
| hft_tick | viv | 1898 | 0.984 | 0.975 | 19.11 | 4.56 |
| hft_tick | s1 | 1966 | 0.962 | 0.934 | 18.32 | 4.23 |
| hft_tick | s2 | 1982 | 0.957 | 0.922 | 18.24 | 4.18 |
| hft_tick | s3 | 1947 | 0.976 | 0.952 | 18.25 | 4.27 |
| rv_soc | viv | 421 | 0.967 | 0.884 | 16.20 | 3.30 |
| rv_soc | s1 | 395 | 0.990 | 0.927 | 16.75 | 3.70 |
| rv_soc | s2 | 384 | 0.987 | 0.922 | 17.08 | 3.76 |
| rv_soc | s3 | 384 | 0.977 | 0.927 | 16.98 | 3.79 |
| rv_big | viv | 542 | 0.980 | 0.923 | 16.82 | 3.90 |
| rv_big | s1 | 601 | 0.967 | 0.908 | 15.29 | 3.64 |
| rv_big | s2 | 535 | 0.987 | 0.931 | 17.58 | 4.17 |
| rv_big | s3 | 598 | 0.988 | 0.930 | 15.30 | 3.63 |

### E. Hot nets and worst paths (tiles)
| design | run | Vivado WNS ns (route / logic mean) | wide LUT nets >= 90 loads: n, load spread, bbox, driver->centroid | worst-path nets fo >= 8: n, spread (fo-weighted), driver->centroid | own 200 paths: cell->centroid, hop sum, HPWL | Vivado's 200 paths in this placement: same |
|---|---|---|---|---|---|---|
| hft_tick | viv | -3.576 (4.74 / 2.08) | 20, 4.59, 8.9x14.8, 5.03 | 50, 3.48 (3.30), 2.77 | 3.93, 20.6, 15.1 | 3.93, 20.6, 15.1 |
| hft_tick | s1 | -4.627 (5.54 / 2.04) | 20, 7.76, 7.0x31.2, 4.65 | 50, 5.01 (6.53), 2.69 | 7.04, 38.9, 26.8 | 3.65, 21.9, 15.0 |
| hft_tick | s2 | -4.771 (5.72 / 1.98) | 20, 7.56, 8.8x29.8, 3.68 | 50, 5.17 (6.71), 2.95 | 5.88, 33.1, 20.6 | 4.22, 23.7, 16.9 |
| hft_tick | s3 | -4.226 (5.34 / 2.02) | 20, 5.75, 10.4x21.0, 3.54 | 50, 4.40 (5.16), 3.28 | 5.97, 30.5, 21.6 | 3.99, 22.9, 15.5 |
| rv_soc | viv | -1.720 (3.56 / 1.97) | 1, 5.94, 20.0x18.0, 6.56 | 29, 3.91 (4.53), 4.88 | 4.66, 14.9, 12.6 | 4.66, 14.9, 12.6 |
| rv_soc | s1 | -2.577 (3.98 / 2.00) | 1, 6.64, 11.0x18.0, 12.59 | 29, 3.49 (4.26), 3.88 | 6.17, 24.7, 19.2 | 5.21, 18.0, 15.3 |
| rv_soc | s2 | -2.934 (4.34 / 1.89) | 1, 7.64, 11.0x19.0, 6.25 | 29, 3.66 (4.62), 3.78 | 3.96, 15.3, 12.5 | 3.28, 13.7, 10.8 |
| rv_soc | s3 | -2.610 (4.08 / 2.09) | 1, 7.72, 10.0x20.0, 12.41 | 29, 3.80 (4.79), 4.57 | 5.07, 18.3, 15.8 | 4.66, 15.4, 13.8 |
| rv_big | viv | -4.018 (3.34 / 3.27) | 4, 4.34, 10.0x13.2, 6.14 | 22, 4.10 (4.67), 5.46 | 4.05, 15.2, 13.4 | 4.05, 15.2, 13.4 |
| rv_big | s1 | -4.738 (4.19 / 3.26) | 4, 6.55, 6.2x26.0, 10.22 | 22, 4.33 (5.28), 5.82 | 8.97, 29.0, 22.8 | 7.84, 24.9, 20.3 |
| rv_big | s2 | -4.602 (4.13 / 3.37) | 4, 6.03, 8.0x19.2, 8.37 | 22, 4.98 (5.92), 7.18 | 6.38, 27.1, 20.2 | 6.30, 25.9, 18.2 |
| rv_big | s3 | -4.880 (4.23 / 3.28) | 4, 7.14, 6.8x26.0, 10.08 | 22, 4.54 (5.72), 6.62 | 7.41, 28.0, 21.4 | 8.77, 29.6, 22.8 |

### E2. Worst-path hop sum (tiles) of each path set in each placement: mean / p90 / max

hft_tick
| placement | paths of viv | paths of s1 | paths of s2 | paths of s3 |
|---|---|---|---|---|
| viv | 20.6 / 25 / 30 | 21.6 / 25 / 28 | 19.1 / 24 / 29 | 19.2 / 27 / 30 |
| s1 | 21.9 / 28 / 32 | 38.9 / 54 / 62 | 27.0 / 41 / 56 | 23.6 / 44 / 55 |
| s2 | 23.7 / 30 / 36 | 33.7 / 42 / 51 | 33.1 / 44 / 47 | 30.8 / 42 / 54 |
| s3 | 22.9 / 34 / 37 | 29.9 / 41 / 43 | 25.9 / 33 / 51 | 30.5 / 44 / 52 |

rv_soc
| placement | paths of viv | paths of s1 | paths of s2 | paths of s3 |
|---|---|---|---|---|
| viv | 14.9 / 25 / 29 | 11.8 / 20 / 27 | 16.6 / 28 / 36 | 13.9 / 25 / 29 |
| s1 | 18.0 / 23 / 29 | 24.7 / 33 / 44 | 16.6 / 24 / 39 | 20.9 / 33 / 44 |
| s2 | 13.7 / 22 / 31 | 18.9 / 31 / 35 | 15.3 / 22 / 32 | 15.8 / 24 / 31 |
| s3 | 15.4 / 23 / 30 | 19.4 / 29 / 30 | 14.9 / 23 / 32 | 18.3 / 27 / 29 |

rv_big
| placement | paths of viv | paths of s1 | paths of s2 | paths of s3 |
|---|---|---|---|---|
| viv | 15.2 / 24 / 31 | 11.8 / 21 / 27 | 12.5 / 22 / 29 | 12.3 / 21 / 23 |
| s1 | 24.9 / 49 / 55 | 29.0 / 49 / 55 | 23.7 / 49 / 55 | 23.7 / 49 / 55 |
| s2 | 25.9 / 54 / 60 | 28.7 / 54 / 60 | 27.1 / 54 / 60 | 23.9 / 54 / 60 |
| s3 | 29.6 / 63 / 71 | 33.3 / 63 / 71 | 27.0 / 63 / 71 | 28.0 / 63 / 71 |

### F. Region
| design | run | 2-98 % box (cols x rows) | slice sites in box | used | site fill | tile fill | sd x / sd y | +-2 tiles around own worst-path cells: used-slice share / LUT letters per used slice |
|---|---|---|---|---|---|---|---|---|
| hft_tick | viv | 2-31 x 1-43 | 2064 | 1798 | 0.871 | 0.896 | 8.7 / 12.2 | 0.980 / 3.87 |
| hft_tick | s1 | 0-24 x 47-111 | 2542 | 1996 | 0.785 | 0.826 | 7.6 / 18.4 | 0.892 / 3.25 |
| hft_tick | s2 | 0-24 x 53-114 | 2446 | 2006 | 0.820 | 0.866 | 7.7 / 18.0 | 0.962 / 3.36 |
| hft_tick | s3 | 0-23 x 42-112 | 2634 | 1929 | 0.732 | 0.777 | 7.7 / 19.8 | 0.929 / 3.52 |
| rv_soc | viv | 5-25 x 14-36 | 690 | 428 | 0.620 | 0.670 | 4.8 / 5.7 | 0.747 / 3.07 |
| rv_soc | s1 | 15-31 x 12-32 | 714 | 416 | 0.583 | 0.619 | 4.2 / 5.2 | 0.637 / 2.94 |
| rv_soc | s2 | 5-31 x 28-45 | 756 | 402 | 0.532 | 0.563 | 5.5 / 4.5 | 0.805 / 3.18 |
| rv_soc | s3 | 7-31 x 22-41 | 760 | 404 | 0.532 | 0.566 | 5.2 / 4.8 | 0.691 / 3.00 |
| rv_big | viv | 14-30 x 1-24 | 816 | 572 | 0.701 | 0.738 | 4.8 / 5.6 | 0.905 / 3.01 |
| rv_big | s1 | 14-28 x 55-92 | 1140 | 631 | 0.554 | 0.602 | 3.8 / 10.2 | 0.642 / 3.04 |
| rv_big | s2 | 6-24 x 50-78 | 754 | 544 | 0.721 | 0.761 | 5.5 / 7.0 | 0.582 / 3.41 |
| rv_big | s3 | 14-30 x 58-94 | 1258 | 627 | 0.498 | 0.548 | 4.1 / 9.3 | 0.718 / 2.93 |

### G. Hops of the 200 worst paths (path hops, with multiplicity): count / summed Vivado net delay ns

hft_tick
| class | viv | s1 | s2 | s3 | f1 | f2 | f3 |
|---|---|---|---|---|---|---|---|
| carry-cascade | 286 / 0.0 | 249 / 0.0 | 238 / 0.0 | 170 / 0.0 | 319 / 0.0 | 230 / 0.0 | 224 / 0.0 |
| same slice | 202 / 6.2 | 275 / 51.0 | 197 / 16.5 | 303 / 50.0 | 349 / 73.3 | 248 / 35.5 | 371 / 96.3 |
| same tile | 54 / 52.7 | 26 / 18.6 | 65 / 41.6 | 56 / 46.2 | 30 / 21.8 | 71 / 47.0 | 134 / 105.0 |
| adjacent tile | 215 / 155.6 | 54 / 41.9 | 158 / 126.0 | 110 / 88.3 | 79 / 52.0 | 237 / 184.5 | 100 / 79.9 |
| 2-3 tiles | 454 / 357.6 | 379 / 283.9 | 295 / 259.1 | 303 / 297.5 | 397 / 286.1 | 321 / 245.2 | 82 / 77.8 |
| 4-7 tiles | 352 / 315.0 | 339 / 421.4 | 326 / 366.8 | 368 / 361.5 | 231 / 216.7 | 246 / 230.4 | 448 / 373.9 |
| 8-15 tiles | 49 / 66.0 | 117 / 154.5 | 223 / 272.3 | 137 / 156.0 | 177 / 187.4 | 168 / 171.8 | 169 / 176.0 |
| 16+ tiles | 0 / 0.0 | 91 / 160.2 | 42 / 64.0 | 21 / 37.5 | 77 / 121.9 | 62 / 91.0 | 35 / 49.2 |
| non-slice | 0 / 0.0 | 0 / 0.0 | 0 / 0.0 | 0 / 0.0 | 0 / 0.0 | 0 / 0.0 | 0 / 0.0 |
| total | 1612 / 953.2 | 1530 / 1131.4 | 1544 / 1146.3 | 1468 / 1036.9 | 1659 / 959.2 | 1583 / 1005.3 | 1563 / 958.1 |
| unique hops: same slice+tile / adjacent..7 / 8+ tiles (mean ps) | 11 (374) / 174 (865) / 7 (1061) | 32 (558) / 130 (894) / 58 (1580) | 21 (514) / 137 (874) / 57 (1284) | 30 (483) / 95 (863) / 54 (1283) | 28 (441) / 87 (805) / 79 (1406) | 20 (392) / 129 (812) / 45 (1258) | 27 (498) / 78 (801) / 65 (1244) |

rv_soc
| class | viv | s1 | s2 | s3 | f1 | f2 | f3 |
|---|---|---|---|---|---|---|---|
| carry-cascade | 47 / 0.0 | 50 / 0.0 | 54 / 0.0 | 24 / 0.0 | 4 / 0.0 | 55 / 0.0 | 39 / 0.0 |
| same slice | 533 / 235.3 | 593 / 209.4 | 403 / 167.3 | 576 / 246.7 | 628 / 342.1 | 555 / 238.8 | 583 / 238.4 |
| same tile | 205 / 129.2 | 20 / 15.8 | 172 / 159.3 | 40 / 16.9 | 9 / 7.0 | 116 / 95.7 | 45 / 19.1 |
| adjacent tile | 114 / 58.8 | 73 / 60.9 | 170 / 124.8 | 25 / 20.0 | 40 / 30.5 | 112 / 60.3 | 32 / 22.6 |
| 2-3 tiles | 152 / 95.6 | 64 / 48.5 | 127 / 103.5 | 142 / 98.3 | 34 / 21.2 | 96 / 77.2 | 145 / 95.7 |
| 4-7 tiles | 105 / 86.9 | 90 / 90.9 | 282 / 285.8 | 239 / 220.9 | 72 / 64.2 | 244 / 240.1 | 268 / 252.1 |
| 8-15 tiles | 113 / 120.4 | 198 / 213.9 | 63 / 75.6 | 148 / 202.7 | 180 / 194.2 | 74 / 91.5 | 125 / 138.8 |
| 16+ tiles | 45 / 51.7 | 65 / 121.9 | 11 / 13.0 | 24 / 45.0 | 97 / 169.2 | 27 / 43.4 | 19 / 59.6 |
| non-slice | 21 / 12.4 | 37 / 38.0 | 35 / 32.6 | 34 / 32.0 | 20 / 19.1 | 30 / 27.7 | 31 / 29.2 |
| total | 1335 / 790.4 | 1190 / 799.3 | 1317 / 962.0 | 1252 / 882.4 | 1084 / 847.5 | 1309 / 874.7 | 1287 / 855.5 |
| unique hops: same slice+tile / adjacent..7 / 8+ tiles (mean ps) | 86 (291) / 164 (755) / 61 (1242) | 89 (255) / 100 (867) / 69 (1280) | 115 (366) / 190 (863) / 31 (1321) | 78 (299) / 136 (962) / 55 (1348) | 48 (319) / 54 (846) / 75 (1433) | 102 (340) / 154 (916) / 46 (1436) | 98 (312) / 141 (921) / 68 (1820) |

rv_big
| class | viv | s1 | s2 | s3 | f1 | f2 | f3 |
|---|---|---|---|---|---|---|---|
| carry-cascade | 162 / 0.0 | 140 / 0.0 | 305 / 0.0 | 239 / 0.0 | 176 / 0.0 | 217 / 0.0 | 267 / 0.0 |
| same slice | 404 / 140.5 | 478 / 136.4 | 422 / 84.7 | 397 / 86.0 | 473 / 123.2 | 424 / 86.5 | 402 / 81.9 |
| same tile | 172 / 106.1 | 133 / 91.6 | 17 / 10.5 | 111 / 72.8 | 128 / 90.3 | 13 / 7.9 | 105 / 59.5 |
| adjacent tile | 117 / 45.8 | 91 / 53.6 | 175 / 156.9 | 111 / 63.9 | 78 / 40.9 | 170 / 107.1 | 108 / 53.3 |
| 2-3 tiles | 109 / 58.1 | 82 / 64.4 | 99 / 73.3 | 120 / 87.6 | 92 / 71.9 | 104 / 68.2 | 127 / 90.5 |
| 4-7 tiles | 118 / 114.0 | 129 / 99.4 | 80 / 78.1 | 101 / 97.1 | 96 / 78.4 | 83 / 64.7 | 85 / 68.8 |
| 8-15 tiles | 75 / 98.9 | 58 / 60.2 | 127 / 165.7 | 53 / 72.5 | 46 / 44.9 | 103 / 117.5 | 84 / 102.3 |
| 16+ tiles | 47 / 67.0 | 117 / 255.4 | 85 / 138.1 | 121 / 272.3 | 120 / 302.5 | 124 / 255.5 | 119 / 236.5 |
| non-slice | 35 / 20.4 | 30 / 47.1 | 34 / 40.8 | 34 / 47.3 | 28 / 38.0 | 34 / 40.5 | 36 / 54.5 |
| total | 1239 / 650.7 | 1258 / 808.3 | 1344 / 748.1 | 1287 / 799.5 | 1237 / 790.1 | 1272 / 747.8 | 1333 / 747.3 |
| unique hops: same slice+tile / adjacent..7 / 8+ tiles (mean ps) | 141 (170) / 110 (649) / 80 (1487) | 152 (261) / 155 (783) / 33 (1489) | 140 (188) / 120 (756) / 38 (1367) | 170 (217) / 122 (809) / 67 (2778) | 162 (219) / 136 (715) / 51 (2814) | 141 (184) / 117 (680) / 82 (2162) | 181 (186) / 141 (762) / 53 (2208) |

### H. Pairs on the worst paths (path hops): n / same slice / same tile / summed ns

hft_tick
| pair | viv | s1 | s2 | s3 | f1 | f2 | f3 |
|---|---|---|---|---|---|---|---|
| lut->lut | 600 / 0 / 14 / 435.3 | 525 / 75 / 0 / 484.6 | 614 / 20 / 55 / 595.2 | 588 / 87 / 32 / 511.7 | 622 / 145 / 0 / 455.5 | 624 / 48 / 19 / 504.4 | 620 / 171 / 60 / 447.8 |
| ff->lut | 200 / 0 / 40 / 252.7 | 200 / 0 / 0 / 252.9 | 200 / 0 / 0 / 251.7 | 200 / 0 / 14 / 234.2 | 200 / 0 / 0 / 224.5 | 200 / 0 / 0 / 219.3 | 200 / 0 / 45 / 209.8 |
| carry->lut | 200 / 0 / 0 / 148.9 | 196 / 0 / 7 / 221.1 | 177 / 0 / 0 / 167.1 | 200 / 12 / 0 / 183.6 | 200 / 0 / 19 / 145.7 | 200 / 0 / 45 / 159.5 | 200 / 0 / 20 / 176.2 |
| lut->ff ctrl | 126 / 2 / 0 / 111.3 | 164 / 4 / 19 / 168.7 | 138 / 0 / 10 / 128.8 | 110 / 4 / 10 / 103.0 | 118 / 4 / 11 / 128.9 | 129 / 0 / 7 / 117.4 | 119 / 0 / 9 / 119.6 |
| lut->ff D | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 |
| lut->carry S | 69 / 69 / 0 / 1.5 | 189 / 189 / 0 / 4.0 | 177 / 177 / 0 / 3.5 | 141 / 141 / 0 / 3.0 | 97 / 97 / 0 / 2.0 | 127 / 127 / 0 / 2.8 | 136 / 136 / 0 / 3.0 |
| lut->carry DI | 131 / 131 / 0 / 3.5 | 7 / 7 / 0 / 0.2 | 0 / 0 / 0 / 0.0 | 59 / 59 / 0 / 1.5 | 103 / 103 / 0 / 2.7 | 73 / 73 / 0 / 1.9 | 64 / 64 / 0 / 1.7 |
| carry->carry CI | 286 / 0 / 0 / 0.0 | 249 / 0 / 0 / 0.0 | 238 / 0 / 0 / 0.0 | 170 / 0 / 0 / 0.0 | 319 / 0 / 0 / 0.0 | 230 / 0 / 0 / 0.0 | 224 / 0 / 0 / 0.0 |
| other->lut | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 | 0 / 0 / 0 / 0.0 |

rv_soc
| pair | viv | s1 | s2 | s3 | f1 | f2 | f3 |
|---|---|---|---|---|---|---|---|
| lut->lut | 522 / 129 / 40 / 325.8 | 513 / 142 / 3 / 434.6 | 763 / 215 / 47 / 600.4 | 540 / 75 / 32 / 489.4 | 444 / 131 / 1 / 370.2 | 659 / 212 / 44 / 485.0 | 540 / 80 / 41 / 408.4 |
| ff->lut | 179 / 168 / 0 / 171.6 | 163 / 126 / 2 / 107.3 | 167 / 40 / 112 / 151.2 | 166 / 144 / 5 / 91.1 | 180 / 157 / 1 / 212.7 | 170 / 90 / 62 / 119.2 | 169 / 141 / 0 / 91.6 |
| carry->lut | 183 / 0 / 159 / 125.7 | 145 / 126 / 9 / 113.0 | 50 / 35 / 2 / 36.9 | 156 / 149 / 0 / 112.9 | 161 / 157 / 1 / 118.7 | 106 / 90 / 2 / 84.3 | 154 / 145 / 1 / 111.2 |
| lut->ff ctrl | 153 / 7 / 6 / 144.9 | 82 / 1 / 6 / 97.3 | 139 / 4 / 11 / 134.8 | 133 / 9 / 3 / 150.3 | 90 / 0 / 6 / 120.0 | 130 / 4 / 8 / 151.5 | 148 / 11 / 3 / 207.6 |
| lut->ff D | 47 / 46 / 0 / 5.8 | 53 / 53 / 0 / 4.5 | 59 / 59 / 0 / 4.9 | 43 / 43 / 0 / 3.7 | 22 / 22 / 0 / 1.9 | 53 / 53 / 0 / 4.4 | 52 / 52 / 0 / 4.5 |
| lut->carry S | 179 / 179 / 0 / 4.1 | 141 / 141 / 0 / 3.2 | 48 / 48 / 0 / 1.1 | 151 / 151 / 0 / 2.9 | 159 / 159 / 0 / 3.7 | 102 / 102 / 0 / 2.3 | 150 / 150 / 0 / 2.9 |
| lut->carry DI | 4 / 4 / 0 / 0.1 | 4 / 4 / 0 / 0.1 | 2 / 2 / 0 / 0.1 | 5 / 5 / 0 / 0.1 | 2 / 2 / 0 / 0.1 | 4 / 4 / 0 / 0.1 | 4 / 4 / 0 / 0.1 |
| carry->carry CI | 47 / 0 / 0 / 0.0 | 50 / 0 / 0 / 0.0 | 54 / 0 / 0 / 0.0 | 24 / 0 / 0 / 0.0 | 4 / 0 / 0 / 0.0 | 55 / 0 / 0 / 0.0 | 39 / 0 / 0 / 0.0 |
| other->lut | 21 / 0 / 0 / 12.4 | 37 / 0 / 0 / 38.0 | 33 / 0 / 0 / 31.0 | 34 / 0 / 0 / 32.0 | 20 / 0 / 0 / 19.1 | 30 / 0 / 0 / 27.7 | 31 / 0 / 0 / 29.2 |

rv_big
| pair | viv | s1 | s2 | s3 | f1 | f2 | f3 |
|---|---|---|---|---|---|---|---|
| lut->lut | 452 / 17 / 60 / 303.9 | 474 / 98 / 11 / 489.0 | 431 / 46 / 12 / 429.4 | 423 / 48 / 6 / 375.0 | 417 / 84 / 11 / 421.6 | 404 / 48 / 9 / 346.7 | 431 / 32 / 10 / 400.7 |
| ff->lut | 118 / 109 / 0 / 122.7 | 123 / 113 / 2 / 83.4 | 119 / 102 / 0 / 74.1 | 119 / 80 / 18 / 105.5 | 125 / 106 / 5 / 93.3 | 119 / 101 / 0 / 76.8 | 117 / 83 / 5 / 100.8 |
| carry->lut | 121 / 0 / 112 / 86.7 | 124 / 0 / 112 / 86.7 | 123 / 5 / 0 / 134.0 | 109 / 0 / 79 / 83.1 | 124 / 0 / 105 / 99.5 | 122 / 5 / 0 / 89.5 | 115 / 0 / 82 / 79.4 |
| lut->ff ctrl | 78 / 6 / 0 / 103.0 | 106 / 6 / 8 / 90.8 | 58 / 2 / 5 / 51.6 | 86 / 2 / 8 / 164.3 | 90 / 6 / 7 / 124.6 | 100 / 4 / 4 / 174.0 | 72 / 1 / 8 / 88.5 |
| lut->ff D | 60 / 59 / 0 / 6.9 | 45 / 45 / 0 / 4.0 | 52 / 52 / 0 / 4.4 | 66 / 66 / 0 / 5.7 | 61 / 61 / 0 / 5.8 | 52 / 52 / 0 / 4.6 | 79 / 79 / 0 / 7.0 |
| lut->carry S | 164 / 164 / 0 / 3.6 | 165 / 165 / 0 / 3.6 | 164 / 164 / 0 / 3.3 | 150 / 150 / 0 / 3.3 | 158 / 158 / 0 / 3.3 | 163 / 163 / 0 / 3.3 | 156 / 156 / 0 / 3.3 |
| lut->carry DI | 3 / 3 / 0 / 0.1 | 5 / 5 / 0 / 0.1 | 5 / 5 / 0 / 0.1 | 5 / 5 / 0 / 0.1 | 12 / 12 / 0 / 0.3 | 5 / 5 / 0 / 0.1 | 5 / 5 / 0 / 0.1 |
| carry->carry CI | 162 / 0 / 0 / 0.0 | 140 / 0 / 0 / 0.0 | 312 / 0 / 0 / 6.8 | 249 / 0 / 0 / 11.6 | 176 / 0 / 0 / 0.0 | 227 / 0 / 0 / 8.9 | 276 / 0 / 0 / 9.5 |
| other->lut | 35 / 0 / 0 / 20.4 | 30 / 0 / 0 / 47.1 | 34 / 0 / 0 / 40.8 | 34 / 0 / 0 / 47.3 | 28 / 0 / 0 / 38.0 | 34 / 0 / 0 / 40.5 | 36 / 0 / 0 / 54.5 |

### I. Fanout-1 nets: share in one slice (whole design; on the worst paths n / same slice)
| design | run | LUT->FF D | LUT->LUT | FF->LUT | LUT->carry S | LUT->carry DI | worst paths LUT->LUT fo1 n / same slice |
|---|---|---|---|---|---|---|---|
| hft_tick | viv | 0.999 (n 1521) | 0.075 (n 1452) | 0.264 (n 758) | 0.941 (n 1797) | 1.000 (n 1836) | 8 / 0 |
| hft_tick | s1 | 1.000 (n 1521) | 0.083 (n 1452) | 0.129 (n 758) | 1.000 (n 1797) | 1.000 (n 1836) | 5 / 1 |
| hft_tick | s2 | 1.000 (n 1521) | 0.096 (n 1452) | 0.112 (n 758) | 1.000 (n 1797) | 1.000 (n 1836) | 7 / 0 |
| hft_tick | s3 | 1.000 (n 1521) | 0.096 (n 1452) | 0.111 (n 758) | 1.000 (n 1797) | 1.000 (n 1836) | 13 / 4 |
| hft_tick | f1 | 1.000 (n 1521) | 0.083 (n 1452) | 0.129 (n 758) | 1.000 (n 1797) | 1.000 (n 1836) | 10 / 3 |
| hft_tick | f2 | 1.000 (n 1521) | 0.096 (n 1452) | 0.112 (n 758) | 1.000 (n 1797) | 1.000 (n 1836) | 10 / 0 |
| hft_tick | f3 | 1.000 (n 1521) | 0.096 (n 1452) | 0.111 (n 758) | 1.000 (n 1797) | 1.000 (n 1836) | 7 / 2 |
| rv_soc | viv | 1.000 (n 403) | 0.191 (n 173) | 0.072 (n 167) | 0.904 (n 333) | 1.000 (n 368) | 6 / 1 |
| rv_soc | s1 | 1.000 (n 403) | 0.191 (n 173) | 0.048 (n 167) | 1.000 (n 333) | 1.000 (n 368) | 12 / 3 |
| rv_soc | s2 | 1.000 (n 403) | 0.243 (n 173) | 0.030 (n 167) | 1.000 (n 333) | 1.000 (n 368) | 14 / 5 |
| rv_soc | s3 | 1.000 (n 403) | 0.185 (n 173) | 0.060 (n 167) | 1.000 (n 333) | 1.000 (n 368) | 4 / 2 |
| rv_soc | f1 | 1.000 (n 403) | 0.191 (n 173) | 0.048 (n 167) | 1.000 (n 333) | 1.000 (n 368) | 4 / 3 |
| rv_soc | f2 | 1.000 (n 403) | 0.243 (n 173) | 0.030 (n 167) | 1.000 (n 333) | 1.000 (n 368) | 11 / 4 |
| rv_soc | f3 | 1.000 (n 403) | 0.185 (n 173) | 0.060 (n 167) | 1.000 (n 333) | 1.000 (n 368) | 4 / 1 |
| rv_big | viv | 1.000 (n 574) | 0.207 (n 290) | 0.101 (n 277) | 0.932 (n 516) | 1.000 (n 592) | 31 / 3 |
| rv_big | s1 | 1.000 (n 574) | 0.172 (n 290) | 0.072 (n 277) | 1.000 (n 516) | 1.000 (n 592) | 30 / 13 |
| rv_big | s2 | 1.000 (n 574) | 0.155 (n 290) | 0.054 (n 277) | 1.000 (n 516) | 1.000 (n 592) | 33 / 9 |
| rv_big | s3 | 1.000 (n 574) | 0.148 (n 290) | 0.079 (n 277) | 1.000 (n 516) | 1.000 (n 592) | 35 / 12 |
| rv_big | f1 | 1.000 (n 574) | 0.172 (n 290) | 0.072 (n 277) | 1.000 (n 516) | 1.000 (n 592) | 36 / 12 |
| rv_big | f2 | 1.000 (n 574) | 0.155 (n 290) | 0.054 (n 277) | 1.000 (n 516) | 1.000 (n 592) | 33 / 9 |
| rv_big | f3 | 1.000 (n 574) | 0.148 (n 290) | 0.079 (n 277) | 1.000 (n 516) | 1.000 (n 592) | 28 / 10 |

### J. Vivado WNS of our placements: LUT pins locked (exact import) vs free (fill_nf_, the Vivado router picks the LUT pins); Vivado vref
| design | period ns | vref WNS (MHz) | s1 locked / free | s2 locked / free | s3 locked / free |
|---|---|---|---|---|---|
| hft_tick | 4.0 | -3.576 (132.0) | -4.627 (115.9) / -4.012 (124.8) | -4.771 (114.0) / -3.929 (126.1) | -4.226 (121.6) / -3.915 (126.3) |
| rv_soc | 5.0 | -1.720 (148.8) | -2.577 (132.0) / -2.367 (135.7) | -2.934 (126.0) / -2.735 (129.3) | -2.610 (131.4) / -2.174 (139.4) |
| rv_big | 5.0 | -4.018 (110.9) | -4.738 (102.7) / -4.738 (102.7) | -4.602 (104.1) / -4.610 (104.1) | -4.880 (101.2) / -4.639 (103.7) |

## Vivado placer log (vref runs; only what the log states)
- Phases (all three designs): 1 Placer Initialization (1.1 Netlist Sorting, 1.2 IO Placement / Clock Placement /
  Build Placer Device, 1.3 Build Placer Netlist Model, 1.4 Constrain Clocks/Macros); 2 Global Placement (2.1
  Floorplanning, 2.2 Update Timing before SLR Path Opt, 2.3 Post-Processing in Floorplanning, 2.4 Global Place
  Phase1, 2.5 Global Place Phase2 with 2.5.1 UpdateTiming Before Physical Synthesis and 2.5.2 Physical Synthesis In
  Placer); 3 Detail Placement (3.1 Commit Multi Column Macros, 3.2 Commit Most Macros & LUTRAMs, 3.3 Area Swap
  Optimization, 3.4 Pipeline Register Optimization, 3.5 Fast Optimization, 3.6 Small Shape Detail Placement, 3.7
  Re-assign LUT pins, 3.8 Pipeline Register Optimization, 3.9 Fast Optimization); 4 Post Placement Optimization and
  Clean-Up (4.1 Post Commit Optimization with BUFG Insertion and Post Placement Timing Optimization, 4.2 Post
  Placement Cleanup, 4.3 Placer Reporting, 4.4 Final Placement Cleanup).
- The log prints no wirelength and no cluster / slice counts in any phase. It prints LUT combining in 2.5.2:
  hft_tick "168 LUT instances to create LUTNM shape", "combined 63 existing LUTs"; rv_soc 135 / 46; rv_big 167 / 69. High-fanout optimisation: "No nets found"; 0 cells added.
  Estimated WNS after placement: hft_tick -3.265, rv_soc -2.353, rv_big -4.090 ns ("Post Placement Timing Summary").

## Commands
```bash
cd ~/open-dfx-xc7
W=/mnt/c/Users/finnf/open-dfx-xc7-vivado
# sources: copies of designs/exact/{xr_hft_tick_p4,xf_rv_soc_p5,xf_rv_big_p5}_sk_cr_s{1,2,3}_exact as fill_<name>,
# fill_nf_<name> = the same without lockpins.txt, fill_<design>_vref = netlist.edf + constraints + mode vref
python3 build/fill/mk_tcl.py                       # private build_rte copy with the hops.txt dump
bash build/fill/vrun.sh out2 NAME...               # Vivado (vivado_slot gate), outputs $W/build/fill/out2/NAME
bash build/fill/np.sh rv_soc_p5 1                  # release-head nextpnr re-run of a bench point (placement check)
bash build/fill/run_all.sh [SITES]                 # fill_stats + fill_hops for the three designs -> build/fill/res
python3 build/fill/summ.py                         # the compact tables of this note
```
