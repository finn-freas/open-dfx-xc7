# WIP: why our global placement of hft_tick is tall strips (placement-shape agent, 2026-11-11)

## VERDICT
- **Cause found (measured): the static placer's electrostatic density field is anisotropic.** `placer_static.cc`
  solves Poisson on a square m x m bin grid (m = 256) laid over the 45 x 154 placer grid of the xc7a50t die, so a
  bin is 0.18 x 0.60 tiles, but the wavenumbers (`wx = pi*x/m`, `wy = pi*y/m`) and the field used as the gradient
  treat the bins as square. In tile units the y component of the density gradient is therefore about 3.4x too
  strong (bin_h / bin_w), and cells are pushed apart in y far more than in x (the code's own TODO in `prepare_density_bins` asks whether m x m is right for non-square FPGAs). DREAMPlace
  scales `wv` by `bin_size_x / bin_size_y` "because the aspect ratio of a bin may not be 1"
  (dreamplace/ops/electric_potential/electric_potential.py, read on the web); our port does not.
- The shape is set in global placement, not later: hft_tick release default, sd y / sd x of all logic cells
  2.28-2.47 at the end of GP, 2.34-2.54 after legalisation, 2.33-2.58 final (Vivado placing the same netlist:
  1.41). Legalisation adds about 3 %, refinement nothing.
- **Fix (option, default off): `-o static-field-aspect=R`** solves the field in the placer-grid metric (a y tile
  = R x tiles; R = 1 is DREAMPlace's correction). With R = 1 on hft_tick: sd y / sd x 1.21-1.28 at GP end, 1.28-1.31
  final (Vivado 1.41), the design uses all 33 CLB columns and 50 rows instead of 25 columns x 61-71 rows (Vivado:
  30 columns x 43 rows), the LUT-RAM sits in 17 SLICEM columns (Vivado 16, release 12-13), and the mean load spread
  of the wide LUT-driven nets falls from 6.9-7.2 to 6.0-6.2 tiles (same definition on Vivado's placement: 4.6).
  With the option off the FASM is identical to the release default (5 designs, seed 1; below).
- **Second, smaller factor (measured): `--placer-static-anchor-init 20`** (star relaxation toward the fixed I/O
  before spreading). hft_tick's pins sit on the left and right edges at rows 1-2, 50-51, 76 and 111-121, so the
  start is stretched in y. Without it sd y / sd x is 1.84-1.94 (with it 2.28-2.47). The field is the larger part
  (the field fix keeps anchor-init and reaches 1.21-1.31).
- **Ruled out:** LUT-RAM / SLICEM column sparsity (b), legalisation stretching (f), "spreading to fill the device"
  (e, as stated). Partly: compactness (e): Vivado fills 97 % of the CLB tiles in its 2-98 % box, we 80-92 %
  (1100-1150 occupied tiles against 1003), about 10 % more area, with or without the fix.
- **Not a general cause of the CPU gap:** rv_soc and rv_mul are not tall against Vivado in the release default
  (rv_soc sd y / sd x 0.84-1.27 vs Vivado 1.20; rv_mul 1.68-2.19 vs 1.75). rv_big (1.32-2.71 vs 1.19) and bram
  (0.75-1.94 vs 1.01) are, on some seeds. The anisotropy matters for designs that must spread over a large area
  (hft_tick: 26 % of the device's LUT area); the CPUs' 14-18 % gap is something else.
- **Timing: the shape fix alone does not pay so far (Vivado timer, xf import both sides, INCOMPLETE).** At the
  wrap-up 4 of the 18 queued `ps_fa1` pairs were back: hft_tick s1 -0.42 %, s2 -1.39 %; rv_mul s1 +2.14 %, s2
  -4.05 % (mean -0.93 %, sd 2.56, n 4). Tick-to-trade (2 cycles) hft_tick s1 17.25 -> 17.33 ns, s2 17.22 -> 17.47 ns.
  The rest of the queue (hft_tick s3-6, rv_soc / bram / rv_big s1-3, rv_mul s3) keeps running; see section 4 for
  the table at commit time and the collection command. Not ready for a release; on this evidence a rounder region
  is not what Vivado's 0.7-0.9 ns per-path route advantage comes from by itself (inferred from n 4).
- **The fix is not uniformly "rounder" on small designs (measured):** rv_mul gets flatter (1.26-1.50 vs 1.68-2.19,
  Vivado 1.75), rv_big s2 flatter (1.04), but rv_soc s1 / s2 and bram s1 get taller (rv_soc 1.99 / 1.54 vs
  0.84-1.27; bram s1 7.2, a 7-column strip next to the RAM columns): where hard blocks (BRAM columns, ICAP) and a
  small cell count set the region, the weaker y push lets the cluster collapse onto a few columns.

## Data and units
- Units: x = CLB column (SLICE_X // 2), y = row (SLICE_Y); one CLB tile costs 0.023 ns in x and 0.028 ns in y
  (hft-fanout.md fit), so a round region in tile units is round in delay too.
- Ours: release default = sk_cr (cal2 chipdb, crp=8, crit-bel repair) on the BENCH netlists (hft_tick
  build/qor/synth/hft_tick/424678c5...). Stage positions from the draft binary (`-o static-shape-dump=PREFIX`:
  `gp` = solver positions at the end of global placement, `legal` = after strict legalisation, `refine` = after
  placer1 refinement, `sa` = after sa-refine; `final` = the routed JSON). ps_base = the draft binary with the
  release arguments + dumps: its FASM equals sk_cr (below), so its stages are the release default's.
- Vivado: `hft_tick_p4_vref_exact` etc. = Vivado placing and routing our exported netlist (cells.txt). The vref of
  hft_tick is the same netlist (md5 = the sk_cr exports, hft-fanout.md); the CPU vrefs are of older exports of the
  same bench designs (shape only, cell counts within 1 %).
- Tools (tracked copies): flow/ps_shape.py (shape per stage), flow/ps_ramstat.py (LUT-RAM packing); scratch in
  build/ps (tilemap/ = the device's placer-grid / tile / site maps that ps_shape.py reads).
- Columns: "box" = the 2-98 % quantile box of all logic cells; "fill" = occupied CLB tiles / CLB tiles in that box
  (GP rows use floored solver positions, so their fill is only indicative); per channel = sd x / sd y (cells);
  wide nets = LUT-driven nets with >= 90 users: mean Manhattan distance of the loads to their centroid / mean bbox.

## 1. hft_tick shape per stage (seeds 1-3; Vivado on the same netlist)
| run | cells | cols (2-98 %) | rows (2-98 %) | sd x / sd y | sdy/sdx | occupied CLB tiles | occupied / CLB tiles in the 2-98 % box | per-channel sd x / sd y (n) | wide LUT nets: mean load spread / mean bbox |
|---|---|---|---|---|---|---|---|---|---|
| ps_base.s1.gp | 14063 | 0-24 | 48-110 | 7.6 / 17.9 | 2.35 | 1240 | 1.01 | 3.4/10.8(2806) 3.6/9.8(1082) 4.4/14.1(1071) 3.7/7.4(1075) ; ff 7.8/17.4(4678) lut 7.6/17.1(5102) ram 8.4/18.5(1000) | 8.28 / 6.0x27.7 (19 nets) |
| ps_base.s1.legal | 14063 | 0-24 | 47-112 | 7.6 / 18.5 | 2.42 | 1130 | 0.87 | 3.2/11.8(2806) 3.6/10.0(1082) 4.7/14.3(1071) 3.3/7.6(1075) ; ff 7.7/18.3(4678) lut 7.6/17.5(5102) ram 8.5/19.3(1000) | 8.74 / 6.3x32.3 (19 nets) |
| ps_base.s1.final | 14063 | 0-24 | 47-111 | 7.6 / 18.4 | 2.43 | 1103 | 0.87 | 3.3/11.8(2806) 3.4/9.7(1082) 4.5/14.3(1071) 2.9/7.4(1075) ; ff 7.6/18.2(4678) lut 7.5/17.6(5102) ram 8.5/19.2(1000) | 7.18 / 6.4x29.8 (19 nets) |
| ps_base.s2.gp | 14063 | 0-24 | 53-113 | 7.8 / 17.7 | 2.28 | 1244 | 1.04 | 3.6/10.6(2806) 3.8/9.2(1082) 4.6/13.9(1071) 3.8/6.4(1075) ; ff 7.9/17.3(4678) lut 7.7/17.2(5102) ram 8.3/18.4(1000) | 8.68 / 7.6x26.8 (19 nets) |
| ps_base.s2.legal | 14063 | 0-25 | 52-114 | 7.8 / 18.2 | 2.34 | 1148 | 0.88 | 3.6/11.4(2806) 4.2/10.1(1082) 5.0/14.1(1071) 3.5/6.4(1075) ; ff 7.8/18.1(4678) lut 7.7/17.5(5102) ram 8.6/19.1(1000) | 9.14 / 7.5x32.0 (19 nets) |
| ps_base.s2.final | 14063 | 0-24 | 53-114 | 7.7 / 18.0 | 2.33 | 1123 | 0.92 | 3.7/11.1(2806) 4.0/9.7(1082) 4.9/14.0(1071) 3.3/6.0(1075) ; ff 7.8/17.8(4678) lut 7.7/17.4(5102) ram 8.6/18.9(1000) | 6.93 / 8.4x27.5 (19 nets) |
| ps_base.s3.gp | 14063 | 0-24 | 41-110 | 7.7 / 19.1 | 2.47 | 1239 | 0.91 | 3.9/16.6(2806) 4.2/9.8(1082) 5.4/7.0(1071) 4.5/6.3(1075) ; ff 7.8/20.2(4678) lut 7.6/18.9(5102) ram 8.1/20.4(1000) | 6.22 / 9.6x16.0 (19 nets) |
| ps_base.s3.legal | 14063 | 0-23 | 41-112 | 7.8 / 19.7 | 2.54 | 1137 | 0.85 | 3.7/17.4(2806) 4.4/10.2(1082) 5.9/7.7(1071) 4.7/6.9(1075) ; ff 7.8/20.9(4678) lut 7.7/19.4(5102) ram 8.1/20.7(1000) | 6.74 / 10.4x23.0 (19 nets) |
| ps_base.s3.final | 14063 | 0-23 | 42-112 | 7.7 / 19.8 | 2.58 | 1106 | 0.84 | 3.7/17.4(2806) 4.3/9.6(1082) 5.9/7.3(1071) 4.7/7.0(1075) ; ff 7.7/21.1(4678) lut 7.6/19.6(5102) ram 8.1/20.7(1000) | 5.15 / 10.0x18.8 (19 nets) |
| ps_fa1.s1.gp | 14063 | 0-32 | 51-98 | 10.6 / 13.2 | 1.25 | 1179 | 0.91 | 4.8/13.0(2806) 5.2/6.7(1082) 5.6/9.7(1071) 5.0/6.5(1075) ; ff 10.8/14.1(4678) lut 10.4/12.6(5102) ram 11.6/12.0(1000) | 6.10 / 7.2x18.3 (19 nets) |
| ps_fa1.s1.legal | 14063 | 0-32 | 51-100 | 10.6 / 13.7 | 1.30 | 1119 | 0.83 | 5.2/13.8(2806) 5.2/6.9(1082) 5.8/9.7(1071) 4.9/7.9(1075) ; ff 10.7/14.8(4678) lut 10.5/13.3(5102) ram 11.7/12.7(1000) | 6.96 / 7.9x23.9 (19 nets) |
| ps_fa1.s1.final | 14063 | 0-32 | 51-101 | 10.5 / 13.7 | 1.31 | 1100 | 0.80 | 5.3/13.7(2806) 5.1/6.6(1082) 5.6/9.5(1071) 5.2/7.8(1075) ; ff 10.7/14.8(4678) lut 10.4/13.4(5102) ram 11.7/12.8(1000) | 5.96 / 8.5x20.4 (19 nets) |
| ps_fa1.s2.gp | 14063 | 0-32 | 52-96 | 10.6 / 12.9 | 1.21 | 1155 | 0.95 | 5.0/11.6(2806) 5.2/6.7(1082) 5.6/10.1(1071) 5.2/7.0(1075) ; ff 10.9/13.6(4678) lut 10.4/12.4(5102) ram 11.4/12.1(1000) | 6.43 / 7.4x18.8 (19 nets) |
| ps_fa1.s2.legal | 14063 | 0-32 | 52-100 | 10.7 / 13.6 | 1.28 | 1142 | 0.86 | 5.2/12.6(2806) 5.3/7.0(1082) 5.7/10.4(1071) 5.1/8.8(1075) ; ff 10.8/14.5(4678) lut 10.6/13.1(5102) ram 11.4/13.6(1000) | 7.17 / 8.3x25.3 (19 nets) |
| ps_fa1.s2.final | 14063 | 0-32 | 52-101 | 10.6 / 13.6 | 1.28 | 1120 | 0.83 | 5.2/12.7(2806) 5.1/6.8(1082) 5.4/10.2(1071) 5.1/8.7(1075) ; ff 10.8/14.5(4678) lut 10.5/13.3(5102) ram 11.4/13.4(1000) | 6.21 / 9.3x22.5 (19 nets) |
| ps_anc0.s1.gp | 14063 | 0-28 | 48-106 | 8.7 / 15.9 | 1.84 | 1230 | 0.89 | 8.7/8.8(2806) 3.9/8.7(1082) 4.3/6.5(1071) 3.7/7.6(1075) ; ff 9.0/15.3(4678) lut 8.4/15.7(5102) ram 9.0/19.5(1000) | 5.77 / 7.6x17.3 (19 nets) |
| ps_anc0.s1.legal | 14063 | 0-27 | 48-106 | 8.7 / 16.3 | 1.86 | 1156 | 0.88 | 8.7/8.8(2806) 3.9/8.6(1082) 4.6/7.5(1071) 4.0/8.4(1075) ; ff 9.0/15.8(4678) lut 8.5/16.1(5102) ram 9.2/19.9(1000) | 6.26 / 7.3x22.3 (19 nets) |
| ps_anc0.s1.final | 14063 | 0-27 | 48-105 | 8.7 / 16.1 | 1.86 | 1107 | 0.86 | 8.4/7.8(2806) 3.6/7.7(1082) 4.6/6.6(1071) 4.0/8.0(1075) ; ff 9.0/15.8(4678) lut 8.4/15.9(5102) ram 9.3/19.5(1000) | 4.99 / 8.3x19.4 (19 nets) |
| ps_anc0.s2.gp | 14063 | 0-23 | 42-107 | 7.6 / 18.6 | 2.46 | 1236 | 1.02 | 3.5/13.5(2806) 4.0/14.4(1082) 3.7/11.2(1071) 2.8/10.3(1075) ; ff 7.7/18.5(4678) lut 7.4/18.1(5102) ram 8.8/18.4(1000) | 8.88 / 5.0x29.9 (19 nets) |
| ps_anc0.s2.legal | 14063 | 0-23 | 43-108 | 7.6 / 19.0 | 2.51 | 1134 | 0.93 | 3.5/14.5(2806) 4.0/14.3(1082) 3.7/11.0(1071) 2.3/10.5(1075) ; ff 7.7/19.1(4678) lut 7.3/18.4(5102) ram 9.1/18.7(1000) | 9.31 / 5.5x34.2 (19 nets) |
| ps_anc0.s3.gp | 14063 | 0-29 | 50-108 | 8.6 / 16.4 | 1.91 | 1263 | 0.88 | 3.9/11.7(2806) 4.2/10.1(1082) 3.8/8.9(1071) 3.4/8.7(1075) ; ff 8.9/16.0(4678) lut 8.3/15.9(5102) ram 9.0/17.5(1000) | 7.52 / 6.9x23.2 (19 nets) |
| ps_anc0.s3.legal | 14063 | 0-29 | 49-108 | 8.6 / 16.8 | 1.94 | 1169 | 0.80 | 4.1/12.5(2806) 4.3/9.9(1082) 3.8/9.1(1071) 3.6/9.0(1075) ; ff 9.0/16.7(4678) lut 8.3/16.4(5102) ram 9.2/17.9(1000) | 7.98 / 7.2x28.0 (19 nets) |
| ps_anc0.s3.final | 14063 | 0-28 | 50-108 | 8.5 / 16.8 | 1.96 | 1122 | 0.81 | 4.2/12.1(2806) 4.2/8.6(1082) 3.7/8.6(1071) 3.8/8.7(1075) ; ff 8.9/16.7(4678) lut 8.3/16.4(5102) ram 9.2/17.7(1000) | 5.75 / 7.5x23.6 (19 nets) |
| ps_fa2.s1.gp | 14063 | 0-32 | 50-97 | 9.7 / 13.7 | 1.41 | 1290 | 1.00 | 5.8/12.3(2806) 3.5/11.8(1082) 4.7/6.3(1071) 4.1/12.1(1075) ; ff 9.3/14.6(4678) lut 9.8/12.5(5102) ram 12.1/13.2(1000) | 7.19 / 8.1x21.5 (19 nets) |
| ps_fa03.s1.gp | 14063 | 0-32 | 56-97 | 11.1 / 11.9 | 1.07 | 1108 | 0.98 | 6.3/5.8(2806) 4.3/8.0(1082) 5.6/6.4(1071) 6.2/4.4(1075) ; ff 11.5/11.6(4678) lut 10.7/11.4(5102) ram 11.2/13.2(1000) | 6.45 / 12.4x13.2 (19 nets) |
| ps_fa03.s1.legal | 14063 | 0-32 | 55-99 | 11.0 / 12.6 | 1.14 | 1090 | 0.90 | 6.4/7.7(2806) 4.2/8.5(1082) 5.7/6.5(1071) 6.3/6.2(1075) ; ff 11.4/12.7(4678) lut 10.7/12.2(5102) ram 11.1/13.5(1000) | 7.17 / 12.2x19.9 (19 nets) |
| ps_fa03.s1.final | 14063 | 0-32 | 55-99 | 11.0 / 12.5 | 1.14 | 1087 | 0.89 | 6.6/7.3(2806) 3.8/7.9(1082) 5.5/6.3(1071) 6.3/5.8(1075) ; ff 11.3/12.5(4678) lut 10.6/12.0(5102) ram 11.1/13.2(1000) | 6.26 / 13.6x19.2 (19 nets) |
| vref | 14799 | 2-31 | 1-43 | 8.6 / 12.2 | 1.41 | 1003 | 0.97 | 6.9/11.4(3093) 2.5/6.0(1369) 4.1/5.9(1358) 5.6/5.8(1362) ; carry 8.2/10.6(479) ff 9.0/12.9(4678) lut 8.7/11.9(7906) ram 7.0/11.4(1736) | 4.59 / 8.9x14.8 (20 nets) |

Reading:
- Release: tall from the end of GP on (2.28-2.47), legalisation +0.03..+0.07, final = legal. Every cell class is
  stretched the same way (FF 7.8 / 17.4, LUT 7.6 / 17.1, LUT-RAM 8.4 / 18.5 at GP, seed 1): the strip is not a
  per-type effect.
- ps_fa1 (R = 1): 1.21-1.28 at GP, 1.28-1.31 final; full device width, ~50 rows. The occupied area does not change
  (1100-1160 tiles both ways); only its shape does.
- ps_anc0 (release without anchor-init): 1.84-1.94: the I/O-anchored start explains part of the elongation.
- Vivado: 1.41 on 30 columns x 43 rows, 97 % of its box filled. The device has 33 CLB columns, so ~1000 tiles at
  that fill cannot be narrower than ~30 x 33: Vivado's region is width-limited, and so is ours with the fix. A
  "target aspect ratio / starting rectangle" scheme (coordinator hint 1) would on this device produce the same
  region as the isotropic field; it was not built.

## 2. Hypotheses
| # | hypothesis | test | result |
|---|---|---|---|
| a | density / spreading anisotropic (bin shape vs tile aspect) | code reading + ps_fa1 (field in the placer metric), ps_fa03 (R = 0.3), ps_fa2 (R = 2, queued) | **CONFIRMED**: bins 0.18 x 0.60 tiles treated as square; R = 1 takes sd y / sd x from 2.3-2.5 to 1.2-1.3 at GP. Dose response: R = 0.3 gives 1.07-1.14. R = 0.3 is the legacy potential's own metric (bin_w / bin_h = 0.29) but with a consistent gradient; the legacy code additionally multiplies the y field by bin_h / bin_w = 3.4 (the bin-unit derivative used as a tile-unit gradient). So the dominant term is that y gradient factor, not the metric of the potential (derived from the code, confirmed by fa03) |
| a' | a tile's delay extent x vs y | hft-fanout fit 0.023 / 0.028 ns per tile | ruled out as a reason for strips (near isotropic). Aside: the GP delay estimate `static-delay=816,40,40,18,18` is applied in placer-grid units, i.e. 18 ps per column vs 40 per row (2.2x), not 23 / 28 (inferred: the fit was probably made in another grid unit; not tested) |
| b | SLICEM / carry columns sparse in x, cells spread along y within them | LUT-RAM sites (ps_ramstat.py), per-class sd | **ruled out**: both tools use 256 SLICEM sites for the LUT-RAM; Vivado 16 SLICEM columns x 37 rows (SLICEM fill of its box 0.47), release 12-13 columns x 61-65 rows (0.31-0.33), fix 17 columns x 46-48 rows (0.31-0.32). LUT-RAM is stretched exactly like LUTs / FFs: consequence, not cause. SLICEM fill stays lower than Vivado's with the fix (0.32 vs 0.47; inferred: no per-type LUT-RAM capacity map in GP, LUT-RAM shares the COMB field) |
| c | I/O / clock / fixed cells anchor the design vertically | ps_anc0 (no anchor-init) | **partly confirmed**: 1.84-1.94 without it vs 2.28-2.47 with it |
| d | initial placement / region | ps_anc0; code: initial Gaussian is width/250 x height/250 (0.18 x 0.6 tiles, negligible), region = whole device | the start matters only through anchor-init (c) |
| e | target density too low, design fills the device | spacer log, fill column | as stated **ruled out**: target util 1.0 with spacers, the design is 26 % of the device's LUT area and occupies ~1100-1150 of ~4950 CLB tiles. Compactness: ours 80-92 % of the box filled vs Vivado 97 %, 1100-1150 tiles vs 1003 (~10 % more area), unchanged by the fix |
| f | legalisation of carry / LUT-RAM macros stretches a compact solution | stage dumps | **ruled out**: already 2.28-2.47 at the end of GP; legalisation +0.03..+0.07 |

## 3. Other designs (final placement; Vivado = vref)
| run | cells | cols (2-98 %) | rows (2-98 %) | sd x / sd y | sdy/sdx | occupied CLB tiles | fill |
|---|---|---|---|---|---|---|---|
| rv_soc vref | 2627 | 5-25 | 14-36 | 4.7 / 5.7 | 1.20 | 251 | 0.73 |
| rv_soc rel.s1 | 2613 | 15-31 | 12-32 | 4.2 / 5.3 | 1.27 | 234 | 0.66 |
| rv_soc rel.s2 | 2613 | 5-31 | 26-45 | 5.5 / 4.6 | 0.84 | 228 | 0.54 |
| rv_soc rel.s3 | 2613 | 7-31 | 22-41 | 5.2 / 4.9 | 0.94 | 228 | 0.60 |
| rv_soc base.s1.gp | 2613 | 15-32 | 12-33 | 4.4 / 5.7 | 1.29 | 240 | 0.61 |
| rv_soc fa1.s1.gp | 2613 | 0-12 | 15-39 | 3.5 / 5.9 | 1.67 | 243 | 1.22 |
| rv_soc fa1.s1 | 2613 | 0-14 | 14-41 | 3.5 / 7.0 | 1.99 | 212 | 0.84 |
| rv_soc fa1.s2.gp | 2613 | 5-21 | 9-33 | 4.5 / 6.2 | 1.38 | 291 | 1.06 |
| rv_soc fa1.s2 | 2613 | 4-19 | 7-36 | 5.1 / 7.8 | 1.54 | 225 | 0.75 |
| rv_soc fa1.s3.gp | 2613 | 0-15 | 24-43 | 4.3 / 5.1 | 1.20 | 244 | 1.22 |
| rv_soc fa1.s3 | 2613 | 0-15 | 25-44 | 4.5 / 5.4 | 1.20 | 200 | 1.00 |
| rv_mul vref | 3657 | 5-26 | 17-45 | 4.4 / 7.6 | 1.75 | 319 | 0.69 |
| rv_mul rel.s1 | 3643 | 14-32 | 17-46 | 4.7 / 7.9 | 1.68 | 338 | 0.59 |
| rv_mul rel.s2 | 3643 | 7-32 | 8-41 | 4.9 / 9.7 | 1.97 | 335 | 0.49 |
| rv_mul rel.s3 | 3643 | 14-32 | 11-44 | 4.2 / 9.2 | 2.19 | 340 | 0.53 |
| rv_mul base.s1.gp | 3643 | 12-32 | 16-47 | 4.6 / 8.2 | 1.76 | 348 | 0.57 |
| rv_mul fa1.s1.gp | 3643 | 15-32 | 19-43 | 4.8 / 6.7 | 1.41 | 351 | 0.78 |
| rv_mul fa1.s1 | 3643 | 14-32 | 17-43 | 4.8 / 7.2 | 1.50 | 352 | 0.69 |
| rv_mul fa1.s2.gp | 3643 | 13-32 | 23-50 | 5.0 / 7.2 | 1.45 | 352 | 0.66 |
| rv_mul fa1.s2 | 3643 | 14-32 | 25-49 | 5.0 / 6.3 | 1.27 | 330 | 0.69 |
| rv_mul fa1.s3.gp | 3643 | 12-32 | 25-52 | 5.1 / 7.2 | 1.41 | 360 | 0.68 |
| rv_mul fa1.s3 | 3643 | 7-32 | 26-51 | 5.4 / 6.7 | 1.26 | 346 | 0.67 |
| rv_big vref | 3775 | 14-30 | 1-24 | 4.8 / 5.6 | 1.19 | 325 | 0.80 |
| rv_big rel.s1 | 3761 | 14-28 | 55-92 | 3.8 / 10.2 | 2.71 | 368 | 0.65 |
| rv_big rel.s2 | 3761 | 6-24 | 49-78 | 5.5 / 7.3 | 1.32 | 313 | 0.80 |
| rv_big rel.s3 | 3761 | 14-30 | 58-94 | 4.1 / 9.4 | 2.28 | 370 | 0.59 |
| rv_big base.s1.gp | 3761 | 12-29 | 55-91 | 3.9 / 9.9 | 2.54 | 399 | 0.67 |
| rv_big fa1.s1.gp | 3761 | 3-26 | 66-94 | 6.8 / 6.8 | 1.00 | 437 | 0.84 |
| rv_big fa1.s1 | 3761 | 3-26 | 63-94 | 7.1 / 7.4 | 1.04 | 356 | 0.62 |
| rv_big fa1.s2.gp | 3761 | 5-27 | 67-90 | 6.3 / 6.2 | 0.98 | 413 | 1.01 |
| rv_big fa1.s2 | 3761 | 5-27 | 64-91 | 6.6 / 6.8 | 1.04 | 342 | 0.72 |
| rv_big fa1.s3.gp | 3761 | 4-27 | 67-88 | 6.4 / 6.1 | 0.96 | 413 | 1.04 |
| rv_big fa1.s3 | 3761 | 4-27 | 65-89 | 6.6 / 6.4 | 0.98 | 352 | 0.78 |
| bram vref | 1962 | 4-29 | 34-56 | 5.6 / 5.7 | 1.01 | 190 | 0.41 |
| bram rel.s1 | 1962 | 3-24 | 83-141 | 9.0 / 17.5 | 1.94 | 210 | 0.19 |
| bram rel.s2 | 1962 | 3-24 | 68-122 | 8.7 / 14.2 | 1.63 | 203 | 0.21 |
| bram rel.s3 | 1962 | 2-24 | 79-108 | 9.2 / 6.9 | 0.75 | 189 | 0.35 |
| bram base.s1.gp | 1962 | 3-24 | 80-139 | 8.9 / 17.8 | 2.01 | 218 | 0.19 |
| bram fa1.s1.gp | 1962 | 13-26 | 35-96 | 3.1 / 16.6 | 5.30 | 214 | 0.27 |
| bram fa1.s1 | 1962 | 18-25 | 35-86 | 2.0 / 14.7 | 7.16 | 195 | 0.47 |
| bram fa1.s2.gp | 1962 | 2-26 | 70-109 | 9.0 / 10.9 | 1.22 | 221 | 0.28 |
| bram fa1.s2 | 1962 | 1-24 | 75-111 | 9.0 / 10.7 | 1.18 | 202 | 0.29 |
| bram fa1.s3.gp | 1962 | 2-25 | 60-110 | 8.9 / 16.0 | 1.79 | 208 | 0.22 |
| bram fa1.s3 | 1962 | 2-24 | 63-111 | 8.9 / 16.0 | 1.79 | 201 | 0.23 |

LUT-RAM packing on hft_tick (flow/ps_ramstat.py; Vivado counts RAMD/RAMS sub-cells, we count LUT bels):
| run | LUT-RAM bels | SLICEM sites used | per site | SLICEM columns used | rows (2-98 %) | SLICEM fill of the LUT-RAM box |
|---|---|---|---|---|---|---|
| vref | 1736 | 256 | 6.78 | 16 | 0-36 | 0.47 (245 of 518) |
| rel.s1 | 1000 | 256 | 3.91 | 12 | 53-114 | 0.33 (248 of 744) |
| rel.s2 | 1000 | 256 | 3.91 | 13 | 56-116 | 0.33 (245 of 732) |
| rel.s3 | 1000 | 256 | 3.91 | 13 | 41-106 | 0.31 (246 of 792) |
| fa1.s1 | 1000 | 256 | 3.91 | 17 | 54-99 | 0.32 (249 of 782) |
| fa1.s2 | 1000 | 256 | 3.91 | 17 | 52-100 | 0.31 (243 of 784) |

## 4. Variants and runs (all on the draft binary, release arguments + the option)
| variant | option | runs |
|---|---|---|
| ps_noop | none (no dumps) | hft_tick s1: FASM = sk_cr |
| ps_base | stage dumps only | FASM = sk_cr / sk_cr_dq: ps_noop hft_tick_p4 s1: IDENTICAL to sk_cr; ps_base hft_tick_p4 s1: IDENTICAL to sk_cr; ps_base hft_tick_p4 s2: IDENTICAL to sk_cr; ps_base hft_tick_p4 s3: IDENTICAL to sk_cr; ps_base rv_soc_p5 s1: IDENTICAL to sk_cr; ps_base rv_big_p5 s1: IDENTICAL to sk_cr; ps_base bram_p5 s1: IDENTICAL to sk_cr; ps_base_dq rv_mul_p5 s1: IDENTICAL to sk_cr_dq |
| ps_fa1 | `-o static-field-aspect=1` | hft_tick s1-6, rv_soc / bram / rv_big / rv_mul_dq s1-3 (nextpnr + xf export + Vivado queue in flight) |
| ps_anc0 | release without `--placer-static-anchor-init` | hft_tick s1-3 (shape only) |
| ps_fa03 | R = 0.3 (dose response) | hft_tick s1 (shape only): sd y / sd x 1.14 final |
| ps_fa2 | R = 2 (dose response) | hft_tick s1 queued (nextpnr slot), not in the tables |

nextpnr timer, screen only (MHz, release -> ps_fa1, same seed):
| design | seed | release (sk_cr) | ps_fa1 | % | ps_anc0 | ps_fa03 |
|---|---|---|---|---|---|---|
| hft_tick | 1 | 105.94 | 102.25 | -3.5 | 106.09 | 95.87 |
| hft_tick | 2 | 95.5 | 99.69 | +4.4 | - | - |
| hft_tick | 3 | 103.87 | - | - | 103.55 | - |
| hft_tick | 5 | - | 105.35 | - | - | - |
| hft_tick | 6 | - | 101.26 | - | - | - |
| rv_soc | 1 | 126.39 | 126.57 | +0.1 | - | - |
| rv_soc | 2 | 121.46 | 107.37 | -11.6 | - | - |
| rv_soc | 3 | 121.11 | 116.8 | -3.6 | - | - |
| bram | 1 | 145.73 | 147.02 | +0.9 | - | - |
| bram | 2 | 132.52 | 141.86 | +7.0 | - | - |
| bram | 3 | 141.54 | 142.31 | +0.5 | - | - |
| rv_big | 1 | 101.22 | 99.23 | -2.0 | - | - |
| rv_big | 2 | 100.86 | 104.19 | +3.3 | - | - |
| rv_big | 3 | 93.62 | 103.65 | +10.7 | - | - |
| rv_mul | 1 | 113.12 | 120.93 | +6.9 | - | - |
| rv_mul | 2 | 127.03 | 126.15 | -0.7 | - | - |
| rv_mul | 3 | 125.2 | 116.9 | -6.6 | - | - |

Vivado timer (xf exact import both sides, % vs release default on the same seed; `python3 build/ps/vtab.py ps_fa1`):
| design | seed | release default MHz | ps_fa1 MHz | % |
|---|---|---|---|---|
| hft_tick | 1 | 115.92 | 115.43 | -0.42 |
| hft_tick | 2 | 116.12 | 114.51 | -1.39 |
| hft_tick | mean | | | **-0.90** (n 2, sd 0.69, t -1.86) |
| rv_mul | 1 | 129.10 | 131.86 | +2.14 |
| rv_mul | 2 | 135.26 | 129.79 | -4.05 |
| rv_mul | mean | | | **-0.96** (n 2, sd 4.37, t -0.31) |
all: mean -0.93 %, sd 2.56, t -0.73, n 4; designs below on their seed mean: ['hft_tick', 'rv_mul']
(pairs not listed were still pending at commit time)

## 5. Draft
- Worktree build/src/nextpnr-ps, branch `ps` = rel46 c9a5b481 (patches 0001-0046, tree bf01e773) + commit c8cd3a44
  (tree 76829aca). Files: common/place/placer_static.{cc,h}, himbaechel/uarch/xilinx/xilinx.cc. Patch:
  docs/drafts/nextpnr-static-field-aspect.patch.
  - `-o static-field-aspect=R` (float, off by default): in `run_fft`, wavenumbers `wx = pi*u/m * g/bin_w`,
    `wy = pi*v/m * g/(bin_h*R)`, `ex = phi*wx`, `ey = phi*wy*R`, g = sqrt(bin_w*bin_h) (keeps the field's overall
    scale near the old one so the density-penalty schedule's absolute thresholds keep their meaning).
  - `-o static-shape-dump=PREFIX`: writes PREFIX.{gp,legal,refine}.txt (placer), PREFIX.sa.txt (after sa-refine),
    PREFIX.map.txt / PREFIX.tiles.txt (placer-grid -> bel-grid -> site maps). Diagnostics only.
- Binaries: build/ps/bin/nextpnr-ps2 (all measurement runs; the committed tree adds only the two map files of the
  dump), build/ps/bin/nextpnr-ps3 (= the committed tree), build/nextpnr-build/ps0 (build dir).
- No-op: with neither option the placement code path is the old one (separate branch, not a scaled copy).

## 6. Next steps (not started; wrap-up)
1. Collect the 18 ps_fa1 Vivado pairs (queue running) and apply the acceptance rule. First 4 pairs: -0.93 % mean,
   both hft_tick seeds slightly below, rv_mul +2.1 / -4.1. If the rest stays there, the shape fix is a correctness
   item (the field matches the published method) without an Fmax case, and the hft_tick route gap has to be looked
   for inside the region (wide-net loads: 6.0-6.2 tiles vs Vivado 4.6 even with a Vivado-like outline).
2. If hft_tick gains but a CPU loses: gate the option by utilisation (only when the design must spread over a large
   part of the die) or try R = 0.3 (flattest, ps_fa03 s1 only) / R = 2 (ps_fa2 queued).
3. Combine with no anchor-init (ps_anc0 alone is 1.84-1.94) only after 1.
4. Compactness (80-92 % vs 97 % fill) and SLICEM fill (0.32 vs 0.47) are the remaining shape differences; a
   per-type capacity map for LUT-RAM in GP would be the lever for the second (coordinator hint 2; not built).
5. hft_tick pairs must be re-timed on the complete LUT-RAM import when it exists (exact-import-fix.md).

## Incident (my mistake, repaired)
At 17:59 a glob copy `scratchpad/*.sh -> build/ps/` copied about 60 scripts of the coordinator's scratchpad into
build/ps (deleted again), one of them over my build/ps/vq.sh. That script (a build/wpr queue) ran from 18:00 to
18:03 with a bogus argument and rewrote build/wpr/LIST_all.txt and LIST_q.txt (derived lists, last used 04:34) as
empty; it launched nothing (empty list). Both lists were regenerated with that script's own rule from
build/wpr/npr_wpc.out + npr_wpce.out (10 / 4 names). The correct queue was restarted at 18:04.

## Resume commands
```bash
cd ~/open-dfx-xc7
# shape tables (this note): stages of every ps_* run, Vivado, other designs, LUT-RAM, nextpnr screen
bash build/ps/ps_tables.sh
bash build/ps/ps_noop.sh                    # FASM no-op proof
python3 build/ps/vtab.py ps_fa1             # Vivado table (control sk_cr s1-3, hf_base s4-6)
# state of the in-flight work
tail build/ps/logs/prod_1.out build/ps/logs/vq_1.log build/ps/logs/vq_2.log; cat build/ps/vq.names
touch build/ps/VQ_END                       # workers exit when the list is done (prod_1.out says PROD_DONE first)
# rebuild the draft
bash build/nextpnr-build/ps_build.sh ps0 && cp build/nextpnr-build/ps0/nextpnr-himbaechel build/ps/bin/nextpnr-ps3
# runs: "design period variant seed" lines (rv_mul: variant_dq), then export + Vivado queue
bash build/ps/par.sh build/ps/jobs3.txt
setsid nohup bash build/ps/prod.sh build/ps/jobsv.txt > build/ps/logs/prod_2.out 2>&1 < /dev/null &
rm -f build/ps/VQ_END; setsid nohup bash build/ps/vq.sh 2 > build/ps/logs/vq.out 2>&1 < /dev/null &
python3 flow/ps_shape.py --chan build/qor/synth/hft_tick/424678c52fa4ce8f/hft_tick.json \
  s1=dump:build/qor/oxc7/ps_fa1/hft_tick_p4/s1/shape:gp vref=viv:/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact/hft_tick_p4_vref_exact
```
