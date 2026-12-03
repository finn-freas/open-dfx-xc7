# WIP: synthesis area (LUT / FF / carry gap to Vivado synth)

Goal: close the area gap between our yosys synthesis and Vivado's synth_design on the benchmark designs without losing
Fmax. Driver: `flow/synth_area.py` (variants in `VARIANTS`, results cached by hash in `build/qor/synarea/synth/<design>/
<variant>_<key>/meta.json`). Tool: `tools/mt_lut/mt_lut.cpp` (mockturtle LUT mapper, binary `build/mt_lut/mt_lut`).

## Reconstruction of the first session (2026-11-10 10:32-11:12, killed mid-work, no notes)

Everything below is read back from disk (meta.json files, logs in `build/qor/synarea/logs/`, Vivado output in
`C:\Users\finnf\open-dfx-xc7-vivado\build\synarea\`).

What ran:
- 10:32-11:12 yosys: `synth_area.py synth --run` of 34 variants; `base` on 16 designs (rv_soc rv_mul rv_big bram fir
  aes sha256 sha512 serv axi_xbar or1200 vtr_sha mkpktmerge vexriscv blob_merge arty_ddr3), the first-round variants
  (syn2, c_unit, c_flat2, c_l6, c_l6b, a_mfse, a_fa, a_R10, a_area, s_share) on 15 of them (not vexriscv), the
  second-round ones (cu_*, c_unit8, c_u6w, a_rep, a_synch2, m_lr*, s_cmw*) on 5-8 designs. The run was cut while it
  was on serv / sha512.
- No-op checks: `noop` (custom map_luts path with the default settings) and `noop_abc` (default ABC script passed
  explicitly) give the base cell counts on rv_soc (1107 LUT).
- 10:42-10:43 abc9 dumps (`abc9 -nocleanup -showtmp`) of rv_soc, sha256, aes into `build/qor/synarea/mt/`
  (`<d>.xaig`, `<d>.box`, `<d>.lut`, `<d>.plain.aig`, the ABC script). `mt_lut` was built at 10:51; no mt_lut result
  was recorded anywhere.
- Vivado (`vivado/slot_run.sh synarea build_synx.tcl build/qor/synarea/src ...`, Default directive, full P&R):
  `rv_soc_viv` and `rv_soc_base` finished (rc 0); `rv_soc_hl1` was killed during the run (no status.txt). Sources were
  prepared for `<d>_viv` and `<d>_base` of 15 designs and for rv_soc hl1 / hl2 / c_unit / cu_hl1; none of those ran.
- Equivalence (`synth_area.py equiv`): bram c_unit sequential miter PROVEN (ABC dprove; equiv_struct leaves 1 of 1103
  cells unproven, lfsr[59], same as in docs/wip/synthesis.md); aes c_unit miter and the rv_soc c_unit lockstep sim
  were cut by the kill (119 cycles, no verdict): not evidence.

Results of that session, Vivado P&R of rv_soc (Default, Vivado timer; `build/qor/synarea/report.json`):

| netlist | LUT sites post-route | LUTRAM sites | FF | CARRY4 | slices | LUTs using O5+O6 | Fmax MHz | levels |
|---|---|---|---|---|---|---|---|---|
| Vivado synth_design (`viv`) | 1041 | 50 | 771 | 63 | 377 | 115 | 171.00 | 3 |
| yosys default (`base`) | 1122 | 56 | 768 | 92 | 398 | 41 | 157.63 | 6 |

Results of that session, yosys cell counts (LUT = LUT1-6 + INV cells of the yosys netlist, before any LUT pairing):
see "Area table" below (regenerated from the cache with `synth_area.py table`).

Variant families (definitions in `flow/synth_area.py`):
- `syn2`: the x1_cal_syn2 preset of docs/wip/synthesis.md (abc9.xaiger=1, flat 200 ps LUT model, -W 450, `&syn2`).
- `c_*`: abc9 LUT area costs. Yosys default: LUT1 1, LUT2 2, LUT3-5 3, LUT6 5, LUT7 10, LUT8 20. `c_unit` = 1 per
  LUT1-6, LUT7 2, LUT8 4 (the mapper then minimises LUT count); `c_l6` only LUT6 5 -> 4; `c_unit8` all 1 (MUXF7 flood).
- `a_*`: ABC script changes on the default cost model (`&mfs -e`, `&if` flow/area iterations, second `&dch; &if`
  round, `&synch2`, `&if -R`, `&if -a`).
- `cu_*`: c_unit combined with an ABC script change, abc9.xaiger=1, the calibrated model, or `abc9 -dff`.
- `hl*` / `cu_hl*`: SOFT_HLUTNM LUT-pair hints for Vivado P&R only (netlist logic unchanged, yosys counts unchanged).
- `m_lr*`: LUTRAM cost scale in memory_libmap. `s_cmw*`: narrow adders to LUTs instead of CARRY4. `s_share`:
  `share -aggressive`. `s_nowide`, `s_dff`: defined, never run.

## Area table: yosys recipes against Vivado synth_design (resumed session, 2026-11-10 11:40-12:05)

`python3 flow/synth_area.py compare --designs <all 16> --variants base syn2 c_unit cu_fa cu_rep --exclude fir
mkpktmerge vexriscv` (output kept in `build/qor/synarea/compare.md` / `compare.json`). No new Vivado run: the Vivado
column is Vivado's own synth_design of the same RTL from existing runs (`qor_synx/<d>_viv/synth_util.rpt` = after
synth, else `qor_suite/<d>__free/run0/util.rpt` = after route). LUT = LUT cells: LUT1-6 (+ INV) cells of the yosys
netlist, LUT1-6 rows of Vivado's Primitives table; both before LUT6_2 pairing, so not "Slice LUTs" (sites).
rv_mul, vexriscv (the Vivado run is of an "untied" wrapper) and arty_ddr3 have no usable Vivado reference here.

| design | Vivado LUT (stage) | base | syn2 (x1_cal_syn2) | c_unit | cu_fa | cu_rep | FF V / ours | CARRY4 V / base / syn2 | MUXF7 V / base / syn2 / c_unit / cu_fa / cu_rep |
|---|---|---|---|---|---|---|---|---|---|
| rv_soc | 1104 (synth) | 1107 (+0.3%) | 1141 (+3.4%) | 1070 (-3.1%) | 1075 (-2.6%) | 1060 (-4.0%) | 767 / 764 | 63 / 92 / 88 | 0 / 1 / 0 / 17 / 17 / 15 |
| rv_mul | - | 1575 | 1581 | 1529 | 1510 | 1512 | - / 1073 | - / 148 / 143 | - / 0 / 0 / 19 / 15 / 27 |
| rv_big | 1678 (synth) | 1626 (-3.1%) | 1607 (-4.2%) | 1583 (-5.7%) | 1564 (-6.8%) | 1556 (-7.3%) | 1094 / 1108 | 123 / 148 / 146 | 0 / 0 / 2 / 22 / 16 / 25 |
| bram | 945 (route) | 869 (-8.0%) | 860 (-9.0%) | 868 (-8.1%) | 868 (-8.1%) | 868 (-8.1%) | 509 / 494 | 80 / 98 / 98 | 0 / 0 / 0 / 0 / 0 / 0 |
| fir | 18 (route) | 23 | 15 | 23 | 22 | 23 | 598 / 1589 | 0 / 0 / 0 | 0 |
| aes | 3766 (route) | 3957 (+5.1%) | 5105 (+35.6%) | 3736 (-0.8%) | 3450 (-8.4%) | 3525 (-6.4%) | 2661 / 2665 | 0 / 5 / 5 | 16 / 106 / 47 / 367 / 298 / 257 |
| sha256 | 3961 (route) | 4797 (+21.1%) | 4663 (+17.7%) | 4498 (+13.6%) | 4437 (+12.0%) | 4352 (+9.9%) | 2729 / 2676 | 208 / 198 / 198 | 128 / 0 / 0 / 115 / 47 / 76 |
| sha512 | 4319 (route) | 5001 (+15.8%) | 4898 (+13.4%) | 4712 (+9.1%) | 4628 (+7.2%) | 4468 (+3.4%) | 2711 / 2705 | 220 / 209 / 209 | 187 / 0 / 22 / 271 / 179 / 154 |
| serv | 3890 (route) | 4206 (+8.1%) | 4091 (+5.2%) | 3987 (+2.5%) | 3926 (+0.9%) | 3923 (+0.8%) | 4539 / 4535 | 0 / 98 / 98 | 272 / 48 / 124 / 172 / 125 / 115 |
| axi_xbar | 3305 (route) | 3519 (+6.5%) | 3459 (+4.7%) | 3091 (-6.5%) | 3071 (-7.1%) | 3137 (-5.1%) | 2989 / 3021 (syn2 2997) | 0 / 82 / 82 | 4 / 4 / 17 / 165 / 176 / 164 |
| or1200 | 2472 (route) | 2534 (+2.5%) | 2500 (+1.1%) | 2387 (-3.4%) | 2358 (-4.6%) | 2340 (-5.3%) | 1106 / 1170 | 133 / 134 / 126 | 7 / 0 / 0 / 125 / 126 / 129 |
| vtr_sha | 5626 (route) | 5376 (-4.4%) | 5406 (-3.9%) | 5327 (-5.3%) | 5276 (-6.2%) | 5305 (-5.7%) | 3781 / 3759 | 224 / 206 / 206 | 0 / 40 / 80 / 19 / 8 / 88 |
| mkpktmerge | 484 (route) | 2083 | 2008 | 2046 | 1965 | 2039 | 342 / 5329 | 0 / 74 / 74 | 0 / 0 / 0 / 4 / 2 / 2 |
| vexriscv | - | 2320 | 2285 | 2179 | 2175 | 2178 | - / 1388 | - / 130 / 131 | - / 2 / 5 / 78 / 73 / 69 |
| blob_merge | 6117 (route) | 4158 (-32.0%) | 4176 (-31.7%) | 4041 (-33.9%) | 3994 (-34.7%) | 4038 (-34.0%) | 674 / 674 | 1053 / 1008 / 1008 | 0 / 0 / 0 / 93 / 59 / 74 |
| arty_ddr3 | - | 5454 | 5465 | 5063 | 5044 | 5157 | - / 3741 | - / 255 / 255 | - / 2 / 20 / 136 / 94 / 107 |

LUT cells against Vivado, geometric mean over the 11 designs with a reference and the same memories/DSPs (aes
axi_xbar blob_merge bram or1200 rv_big rv_soc serv sha256 sha512 vtr_sha): base +0.1 %, syn2 +1.6 %, c_unit -4.6 %,
cu_fa -6.1 %, cu_rep -6.3 %. Without blob_merge (Vivado 47 % more LUTs there): base +4.0 %, syn2 +5.7 %,
c_unit -1.0 %, cu_fa -2.6 %, cu_rep -2.9 % (10 designs).
FF and CARRY4 are the same in every c_* / a_* / cu_* recipe as in base (only syn2 and the s_cmw / cu_dff recipes
change them), so the columns show base (and syn2 for CARRY4).

What the table says about the gap:
- LUT cells: on the mean we are level with Vivado already; the gap is per design (sha256 +21 %, sha512 +16 %, serv
  +8 %, axi_xbar +6.5 %, aes +5 %) and is where Vivado uses MUXF7 (sha256 128, sha512 187, serv 272) and we use none:
  yosys prices a LUT7 (2 LUT6 + MUXF7) at 10 against 5 for a LUT6. The unit-cost recipes remove most of it.
- CARRY4: +19 to +46 % on the CPUs (rv_soc 92 vs 63, rv_big 148 vs 123), 98 vs 0 on serv, 82 vs 0 on axi_xbar:
  Vivado maps short adders/comparators to LUTs. `s_cmw5` / `s_cmw8` (adders < 5 / < 8 bits to LUTs) cut CARRY4
  92 -> 88 / 76 on rv_soc but cost LUTs (+0.4 / +2.9 %): mean over 7 designs +0.6 % / -0.2 % LUT. Not pursued.
- FF: within 1 % everywhere except fir (1589 vs 598: Vivado's DSP48 registers / SRLs, the DSP pipeline topic of
  docs/wip/synthesis.md) and mkpktmerge (5329 FF + 1920 LUTRAM sites vs 342 FF + 40 block RAMs: Vivado infers block
  RAM for the FIFOs; `m_lr8`, LUTRAM cost x8, gives 1657 FF / 0 LUTRAM / block RAM on mkpktmerge but +11.9 % LUT and
  +1408 FF on arty_ddr3, and `m_lr4` +6 % LUT on rv_soc: no single scale works, not adopted).
- LUT sites after packing are a separate gap: on rv_soc Vivado's P&R packs 115 LUT pairs (O5+O6) on its own netlist
  and 41 on ours (1041 vs 1122 sites). The `hl*` SOFT_HLUTNM hints test that; the first session's Vivado run
  (rv_soc_hl1) was killed, rerun in "Timing screen 2" below (1037 sites with the hints).

All recipes, LUT cells against base (`synth_area.py table --summary`, full table `build/qor/synarea/table_all.txt`):

| recipe | what | designs | mean | median | best | worst |
|---|---|---|---|---|---|---|
| syn2 | x1_cal_syn2 preset | 16 | -1.2 % | -1.3 % | -34.8 % (fir, 23 -> 15) | +29.0 % (aes) |
| c_unit | unit LUT cost | 16 | -4.3 % | -4.3 % | -12.2 % (axi_xbar) | +0.0 % |
| cu_fa | c_unit + `&if -F 3 -A 4 -C 16` | 16 | -5.9 % | -6.0 % | -12.8 % (aes) | -0.1 % |
| cu_rep | c_unit + second `&dch; &if; &mfs` round | 16 | -5.4 % | -4.9 % | -10.9 % (aes) | +0.0 % |
| cu_x1 | c_unit + abc9.xaiger=1 | 8 | -4.5 % | -4.5 % | -9.8 % | +2.2 % (rv_soc) |
| cu_dff | c_unit + `abc9 -dff` (changes FFs) | 7 | -6.0 % | -5.4 % | -9.9 % | -0.9 % |
| cu_syn2 | c_unit + the syn2 settings | 7 | -2.1 % | -4.4 % | -6.8 % | +11.2 % (aes) |
| cu_cal | c_unit + xaiger + flat 200 ps model | 8 | -2.5 % | -3.2 % | -6.8 % | +5.4 % (rv_soc) |
| cu_plain | c_unit, no `&dc2; &dch` | 10 | -5.4 % | -5.1 % | -15.7 % (aes) | +4.0 % (rv_soc) |
| a_plain | no `&dc2; &dch` | 10 | -0.7 % | -0.5 % | -11.8 % (aes) | +8.0 % (rv_soc) |
| c_l6 | LUT6 cost 5 -> 4 | 15 | -1.1 % | -1.0 % | -4.0 % | +0.3 % |
| a_fa | `&if -F 3 -A 4 -C 16` | 15 | -1.4 % | -1.0 % | -5.6 % | +0.1 % |
| a_area | `&if -a` | 15 | -0.3 % | -1.0 % | -8.7 % | +23.8 % |
| a_R10 | `&if -R 10` | 15 | -0.1 % | 0.0 % | -4.3 % | +9.5 % |
| a_mfse | `&mfs -e` | 15 | 0.0 % | 0.0 % | 0.0 % | 0.0 % |
| a_rep | second mapping round, default costs | 7 | +1.5 % | -0.2 % | -1.2 % | +12.9 % (bram) |
| a_synch2 | `&synch2` instead of `&dc2; &dch` | 6 | +0.6 % | +2.5 % | -12.0 % (aes) | +11.9 % (bram) |
| c_flat2 / c_l6b | other cost tables | 15 | +0.7 % / +1.3 % | | | |
| c_unit8 | all costs 1 (LUT7/8 too) | 6 | +8.4 % | | | +16.0 % |
| c_u6w | unit, LUT7 3, LUT8 6 | 7 | -2.8 % | -3.1 % | -4.2 % | -0.1 % |
| s_share | `share -aggressive` | 15 | +2.1 % | +0.4 % | -5.0 % | +23.3 % |
| s_cmw5 / s_cmw8 | short adders to LUTs | 7 | +0.6 % / -0.2 % | | | |
| hl1-3, cu_hl1-2 | LUT pair hints only | 16 | 0 (logic unchanged) | | | |

## mt_lut (mockturtle `lut_map`) against ABC on the same AIGs

`bash tools/mt_lut/compare.sh` (build: `bash tools/mt_lut/build.sh`, 46 s; log of the run reported here
`build/qor/synarea/logs/mt1.log`): the abc9 input of rv_soc, sha256, aes as a plain combinational AIG
(`build/qor/synarea/mt/<d>.plain.aig` = ABC `&r <d>.xaig; &w`: boxes and flip-flops cut, so no carry-chain or
arrival timing), 6-LUTs, unit cost and unit delay on both sides. LUTs / depth:

| mapper | rv_soc | sha256 | aes |
|---|---|---|---|
| ABC `&if -K 6` | 1132 / 5 | 4241 / 5 | 3593 / 8 |
| ABC `&dc2; &dch -f -r; &if -K 6; &mfs` (the abc9 default flow) | 1034 / 4 | 4387 / 5 | 3995 / 8 |
| ABC the same with `&if -a` | 1014 / 9 | 4372 / 8 | 3886 / 13 |
| ABC `&syn2; &dc2; &dch; &if; &mfs` | 1022 / 4 | 4307 / 5 | 4418 / 8 |
| mt_lut delay mode (no AIG optimisation) | 1436 / 5 | 4499 / 5 | 4316 / 7 |
| mt_lut delay mode, best of fr / rw / resub / all | 1375 / 5 | 4499 / 5 | 4275 / 7 |
| mt_lut area mode (no AIG optimisation) | 1276 / 10 | 4183 / 7 | 3341 / 12 |
| mt_lut area mode, best of fr / rw / resub / all | 1242 / 9 | 4183 / 7 | 3316 / 11 |
| mt_lut delay mode, relax 20 %, 16 cuts | 1391 / 7 | 4381 / 7 | 4174 / 11 |

Runtime under 9 s for every run on both sides. In delay mode mockturtle needs more LUTs than ABC's default flow on
all three (+33 % on rv_soc at depth 5 vs 4, +2.6 % on sha256 at the same depth, +7 % on aes at depth 7 vs 8); its
area mode has fewer LUTs than ABC `&if -a` on aes (-14 %, depth 11-12 vs 13) and sha256 (-4 %, depth 7 vs 8), both
deeper than the delay-mode mappings (5 and 8), and 22 % more on rv_soc.
**Verdict: not adopted.** It would also need box (CARRY4, LUTRAM, DSP) and arrival-time support plus a path back into
yosys (abc9 reads the mapping back through its own XAIGER flow); nothing in the numbers pays for that work.
Side result: the plain `&if` beating `&dc2; &dch` on sha256 / aes led to the `a_plain` / `cu_plain` recipes above,
which do not hold up through the full abc9 flow (rv_soc +8.0 % / +4.0 %).

## Why the default mapping needs more LUT cells: the abc9 cost table avoids LUT6

LUT cells by size (`build/qor/synarea/compare.json`):

| design | netlist | LUT2 | LUT3 | LUT4 | LUT5 | LUT6 | MUXF7 |
|---|---|---|---|---|---|---|---|
| sha256 | Vivado | 594 | 332 | 146 | 460 | 2421 | 128 |
| sha256 | base | 895 | 206 | 536 | 2705 | 451 | 0 |
| sha256 | c_unit | 689 | 178 | 548 | 898 | 2181 | 115 |
| axi_xbar | Vivado | 104 | 181 | 388 | 596 | 2011 | 4 |
| axi_xbar | base | 522 | 354 | 740 | 955 | 887 | 4 |
| axi_xbar | c_unit | 350 | 252 | 428 | 398 | 1601 | 165 |
| aes | Vivado | 334 | 511 | 372 | 524 | 2024 | 16 |
| aes | base | 827 | 381 | 631 | 1075 | 1037 | 106 |
| aes | c_unit | 485 | 314 | 748 | 607 | 1568 | 367 |
| rv_soc | Vivado | 156 | 129 | 215 | 213 | 353 | 0 |
| rv_soc | base | 294 | 104 | 141 | 387 | 131 | 1 |
| rv_soc | c_unit | 234 | 121 | 113 | 294 | 258 | 17 |

Yosys prices a LUT6 at 5 and a LUT5 at 3 (two LUT5s can share a LUT6_2 site), so area recovery prefers several small
LUTs over one LUT6; Vivado's netlists are LUT6-heavy. With unit costs the size mix moves most of the way to Vivado's.

The cost table's reason is packing, so the cell count alone could mislead. Estimated sites after pairing
(`python3 flow/synth_area.py pairs --designs <14> --variants hl1 cu_hl1`: greedy LUT6_2 pairs with >= 1 shared input
and <= 5 distinct inputs, sites = cells - pairs; an estimate, nextpnr's and Vivado's packers decide the real number):

| design | base cells / pairs / est. sites | c_unit cells / pairs / est. sites | est. sites c_unit vs base |
|---|---|---|---|
| rv_soc | 1107 / 210 / 897 | 1070 / 202 / 868 | -3.2 % |
| rv_mul | 1575 / 347 / 1228 | 1529 / 338 / 1191 | -3.0 % |
| rv_big | 1626 / 358 / 1268 | 1583 / 345 / 1238 | -2.4 % |
| bram | 869 / 351 / 518 | 868 / 351 / 517 | -0.2 % |
| aes | 3957 / 632 / 3325 | 3736 / 565 / 3171 | -4.6 % |
| sha256 | 4797 / 772 / 4025 | 4498 / 581 / 3917 | -2.7 % |
| sha512 | 5001 / 662 / 4339 | 4712 / 366 / 4346 | +0.2 % |
| serv | 4206 / 868 / 3338 | 3987 / 759 / 3228 | -3.3 % |
| axi_xbar | 3519 / 618 / 2901 | 3091 / 371 / 2720 | -6.2 % |
| or1200 | 2534 / 569 / 1965 | 2387 / 467 / 1920 | -2.3 % |
| vtr_sha | 5376 / 967 / 4409 | 5327 / 1365 / 3962 | -10.1 % |
| mkpktmerge | 2083 / 120 / 1963 | 2046 / 81 / 1965 | +0.1 % |
| blob_merge | 4158 / 1266 / 2892 | 4041 / 1198 / 2843 | -1.7 % |
| arty_ddr3 | 5454 / 1261 / 4193 | 5063 / 972 / 4091 | -2.4 % |

Geometric mean -3.0 % (14 designs, -10.1 % to +0.2 %): about a third of the cell saving is lost to fewer pairs, the
rest stays.

## Timing screen 1: ABC's own mapped delay (yosys only, a model number, not an Fmax)

`python3 flow/synth_area.py delay --designs <15> --variants base c_unit cu_fa cu_rep` reads the cached yosys logs: Del of the last `&if` pass (ps in the
abc9 delay model: yosys LUT and box delays, `-W 300`) / LUT levels of the final mapping.

| design | base | c_unit | cu_fa | cu_rep |
|---|---|---|---|---|
| rv_soc | 3137 / 7 | 2954 / 6 | 2954 / 6 | 2954 / 6 |
| rv_mul | 4663 / 9 | 4663 / 9 | 4663 / 9 | 4663 / 8 |
| rv_big | 4663 / 9 | 4663 / 7 | 4663 / 9 | 4663 / 8 |
| bram | 2602 / 4 | 2602 / 5 | 2602 / 4 | 2602 / 5 |
| aes | 7508 / 12 | 7506 / 11 | 7080 / 11 | 7175 / 10 |
| sha256 | 8818 / 11 | 8818 / 10 | 8765 / 11 | 9217 / 11 |
| sha512 | 9677 / 10 | 9677 / 8 | 9677 / 9 | 10139 / 9 |
| serv | 3660 / 8 | 3652 / 8 | 3549 / 7 | 3696 / 8 |
| axi_xbar | 4494 / 10 | 4215 / 9 | 4375 / 8 | 4008 / 8 |
| or1200 | 8452 / 17 | 8452 / 16 | 8452 / 15 | 8452 / 16 |
| vtr_sha | 6068 / 9 | 6040 / 7 | 5926 / 7 | 5909 / 7 |
| mkpktmerge | 1848 / 4 | 1848 / 3 | 1907 / 3 | 1848 / 3 |
| vexriscv | 4157 / 9 | 4108 / 8 | 4086 / 8 | 4108 / 8 |
| blob_merge | 10086 / 9 | 10086 / 8 | 10086 / 8 | 10086 / 8 |
| arty_ddr3 | 5071 / 11 | 4888 / 10 | 4843 / 10 | 4439 / 9 |

Del against base, geometric mean over 15 designs: c_unit -1.2 % (worst +0.0 %, best -6.2 %), cu_fa -1.6 % (worst +3.2 %
mkpktmerge), cu_rep -1.9 % (worst +4.8 % sha512, +4.5 % sha256; best -12.5 % arty_ddr3). c_unit is the only recipe
that is never slower in ABC's model on any design: `&if` still maps for delay first, the cost table only changes
what area recovery prefers off the critical path. syn2 and cu_x1 / cu_cal use another delay model (arrival times,
flat 200 ps LUT, `-W 450`) and are not comparable in this table.

## Functional checks of the candidate recipes (against the default netlist of the same design)

`python3 flow/synth_area.py equiv --run --designs <d> --variants <v> [--checks seq]`, logs
`build/qor/synarea/logs/eq2.log eq3.log eq5.log`, per-run files `build/qor/synarea/equiv/<d>/<v>_<key>/`.
- Firmware lockstep simulation (flow/qor_area_sim.sh: default netlist and recipe netlist side by side under the
  rv_soc testbench, UART and LEDs compared every cycle; about 13 minutes per run):
  rv_soc, rv_mul, rv_big x c_unit, cu_rep: 6 of 6 PASS (each 157836 cycles, 0 mismatches, 132 tx edges, 11
  vectors, fails=0).
- Sequential miter, ABC dprove ("Networks are equivalent"): bram c_unit PROVEN (first session), bram cu_rep PROVEN,
  aes c_unit PROVEN, sha256 c_unit PROVEN. No verdict: serv and sha512 c_unit (dprove not finished in 1500 s),
  axi_xbar (the checker stops at a `$print` cell), or1200 (DSP48E1 not cut by the checker), vtr_sha (not run).
- The stale result of the killed first session (rv_soc c_unit, 119 cycles) was deleted and rerun.
- This yosys build's abc9 ends its ABC script with `&verify` (combinational check of the mapped network against
  ABC's input): "Networks are equivalent" in 16 of 16 yosys logs each for base, c_unit, cu_fa and cu_rep
  (last lines of `synth_area.py delay`). That covers the suite designs, which have no testbench in the repo; it is
  ABC checking ABC, so weaker evidence than the two checks above.

## Timing screen 2: Vivado's own P&R of the netlists (rv_soc, Default directive, one run each, Vivado timer)

`bash flow/synth_area_vivado.sh rv_soc_c_unit rv_soc_cu_rep` (Vivado slot 1 only), then
`python3 flow/synth_area.py report --designs rv_soc --variants viv base c_unit cu_rep`:

| netlist | LUT sites | LUTRAM sites | FF | CARRY4 | slices | Fmax MHz | levels on the worst path |
|---|---|---|---|---|---|---|---|
| Vivado synth_design | 1041 | 50 | 771 | 63 | 377 | 171.00 | 3 |
| yosys base | 1122 | 56 | 768 | 92 | 398 | 157.63 | 6 |
| yosys c_unit | 1107 | 56 | 768 | 92 | 410 | 166.33 | 5 |
| yosys cu_rep | 1090 | 56 | 768 | 92 | 392 | 164.91 | 8 |

| yosys base + `hl1` pair hints | 1037 | 56 | 768 | 92 | 403 | 154.97 | 8 |

Under Vivado's packer and placer the unit-cost netlists are smaller in LUT sites (-1.3 % / -2.9 %) and not slower
(+5.5 % / +4.6 %, single runs: within what one Vivado run can move). Slices: 410 / 392 against 398.
LUT pairs Vivado packed (logic LUTs "using O5 and O6"): its own netlist 115, base 41, c_unit 19, base + hl1 126.
`hl1` (210 SOFT_HLUTNM pairs on the unchanged base netlist, `bash flow/synth_area_vivado.sh rv_soc_hl1`) takes the
LUT sites from 1122 to 1037 (-7.6 %, below Vivado's own 1041) at 154.97 vs 157.63 MHz (-1.7 %, one run): on rv_soc
the whole LUT-site gap of our netlist in Vivado's P&R is pairing Vivado does not do unasked on an imported netlist.
This only concerns netlists handed to Vivado; nextpnr does not read the hints.

## Timing screen 3: the open flow, nextpnr timer (first screen only, not the Vivado-timer yardstick)

`flow/qor_suite.py open --quick --seeds 1 2 3 --variant sa_<recipe> --synth "<script>"` (plain flow of the suite:
toolchain nextpnr, no release tuning; script from `synth_area.py script`; `sa_base` is the default script run the same
way), summary `python3 flow/synth_area.py suite --designs rv_big serv aes sha256 bram axi_xbar --variants base c_unit
cu_rep`. LUT BELs = nextpnr's SLICE_LUTX; Fmax per seed 1 / 2 / 3 (mean), MHz, nextpnr's timer:

| design | base LUT BELs | base Fmax | c_unit LUT BELs | c_unit Fmax | cu_rep LUT BELs | cu_rep Fmax |
|---|---|---|---|---|---|---|
| rv_big | 2500 | 149.16 137.97 135.96 (141.03) | 2455 | 131.06 139.22 107.71 (126.00) | 2426 | 133.19 116.93 130.26 (126.79) |
| serv | 5412 | 137.32 143.97 141.68 (140.99) | 5200 | 136.39 128.57 140.21 (135.06) | 5133 | 148.35 138.14 139.35 (141.95) |
| aes | 4009 | 90.27 98.36 97.03 (95.22) | 3793 | 92.49 97.22 90.49 (93.40) | 3571 | 94.95 94.57 97.59 (95.70) |
| sha256 | 5581 | 75.05 74.13 75.35 (74.84) | 5293 | 75.38 74.63 74.91 (74.97) | 5147 | 72.21 77.32 76.04 (75.19) |
| bram | 1370 | 231.64 213.86 229.99 (225.16) | 1369 | 234.08 201.21 241.37 (225.55) | 1369 | 239.69 237.76 238.15 (238.53) |
| axi_xbar | 4028 | 124.29 130.41 131.27 (128.66) | 3724 | 124.95 120.29 120.38 (121.87) | 3769 | 135.98 119.22 130.55 (128.58) |

Geometric mean against base over the 6 designs: c_unit LUT BELs -4.0 % (-7.5 to -0.1 %), Fmax -3.7 % (rv_big -10.7 %,
axi_xbar -5.3 %, serv -4.2 %, aes -1.9 %, sha256 +0.2 %, bram +0.2 %); cu_rep LUT BELs -5.6 % (-10.9 to -0.1 %),
Fmax -0.5 % (rv_big -10.1 %, axi_xbar -0.1 %, serv +0.7 %, aes +0.5 %, sha256 +0.5 %, bram +5.9 %).
yosys time (seed 1 runs, shared machine): base 10.6-39.5 s, c_unit 10.1-41.3 s, cu_rep 14.8-58.5 s.
Reading: the three seeds of one design spread by up to 26 % (rv_big c_unit), so single cells mean little, but c_unit is at or below base on every
design and both recipes lose about 10 % on rv_big. ABC's model and Vivado's own P&R do not show a slower netlist,
so the loss, if real, is in how nextpnr packs/places the LUT6- and MUXF7-heavier netlist; not diagnosed.
nextpnr's timer is a weak predictor of Vivado's (docs/wip/gap-analysis.md: Spearman 0.17-0.54), so this is a warning,
not a result. The deciding measurement is Vivado's timer on the exact import of these same placements: queued,
not run (see Unfinished).

## Verdicts (2026-11-10 13:45)

| recipe | area (LUT cells vs base, 16 designs) | function | Fmax evidence | verdict |
|---|---|---|---|---|
| c_unit (unit abc9 LUT costs) | -4.3 % mean, never worse; -4.6 % vs Vivado on 11 designs; est. sites -3.0 %; nextpnr LUT BELs -4.0 % | 3 lockstep sims PASS, 3 sequential proofs (bram, aes, sha256) | ABC model never slower; Vivado P&R of rv_soc +5.5 % (1 run); nextpnr timer -3.7 % (6 designs x 3 seeds) | **not adopted yet**: the only open-flow Fmax screen is negative and the Vivado-timer check has not run. Wiring kept as a draft, `docs/drafts/ofx-synth-area.patch` (`[build] synth_area = true`, default false) |
| cu_rep (c_unit + second `&dch; &if; &mfs`) | -5.4 % mean, never worse; -6.3 % vs Vivado; nextpnr LUT BELs -5.6 % | 3 lockstep sims PASS, bram proof | ABC model up to +4.8 % slower (sha512); Vivado P&R of rv_soc +4.6 %; nextpnr timer -0.5 % (rv_big -10.1 %) | **not adopted yet**, same reason; the better of the two on the nextpnr screen; yosys time up to 48 % over base (aes 58.5 vs 39.5 s) |
| cu_fa (c_unit + `&if -F 3 -A 4 -C 16`) | -5.9 % mean, never worse; -6.1 % vs Vivado | only ABC's `&verify` | ABC model up to +3.2 % | not adopted: no P&R run, no advantage over cu_rep shown |
| syn2 = x1_cal_syn2 (the Fmax preset of docs/wip/synthesis.md) | -1.2 % mean but aes +29 %; +1.6 % vs Vivado | verified earlier (synthesis.md) | its Vivado-timer gains are in synthesis.md | stays an Fmax experiment, not an area recipe (it does not reduce area) |
| cu_dff (`abc9 -dff`) | -6.0 % on 7 designs, FF -19 to -21 on the CPUs | not checked (sequential change) | none | not adopted: needs sequential verification first |
| cu_x1, cu_cal, cu_syn2 (unit costs + arrival times / calibrated model / syn2) | -4.5 % / -2.5 % / -2.1 %, each worse than base on one design (+2.2 / +5.4 / +11.2 %) | - | none | not adopted: less area gain than c_unit and not monotone |
| cu_plain, a_plain (no `&dc2; &dch`) | -5.4 % / -0.7 %, rv_soc +4.0 % / +8.0 % | - | none | not adopted |
| c_l6, c_u6w, a_fa, a_area, a_R10, a_mfse, a_rep, a_synch2, c_flat2, c_l6b, c_unit8, s_share | see the recipe table | - | none | not adopted: under 3 % gain or a loss on some design |
| s_cmw5 / s_cmw8 (short adders to LUTs) | CARRY4 down, LUT +0.6 % / -0.2 % | - | none | not adopted |
| m_lr4 / m_lr8 (LUTRAM cost) | fixes mkpktmerge's FF count, +6 to +12 % LUT on rv_soc / arty_ddr3 | - | none | not adopted; needs a per-memory rule (as flow/synth_blockrule.py does for FIFOs) |
| hl1-3, cu_hl1-2 (SOFT_HLUTNM hints) | rv_soc in Vivado P&R: LUT sites -7.6 % (hl1) | logic unchanged | Vivado P&R of rv_soc -1.7 % (1 run) | not a flow preset (Vivado-only property); useful when our netlist is compared under Vivado's P&R. hl2, cu_hl1 not run |
| mt_lut (mockturtle mapper) | worse than ABC at equal depth | - | - | not adopted (section above) |

The `synth_area` wiring itself is checked: with the patch applied, `python3 flow/synth_area.py ofx-check --designs
rv_soc rv_mul rv_big bram fir` gave ALL PASS (option off: cells identical to the default netlist with the release
plugins of `~/ofx-test/prefix-cb2`; option on: cells identical to `c_unit`). It needs no file: `setattr -mod -set
abc9_lut` on `=LUT1..=LUT6`, `=$__ABC9_LUT7`, `=$__ABC9_LUT8` before synth_xilinx's own `map_luts` step.

## Unfinished, with resume commands

Nothing of this workstream is left running. All under the Vivado rules (the two scripts take slot 1 only).
1. Vivado timer on the exact import of the nextpnr-screen placements (the deciding Fmax check; when stopped it was
   still yielding to the placement queue `build/qor/place/gp/vq/names.txt`, no run started):
   `nohup python3 -u flow/synth_area_exact.py --designs rv_big axi_xbar serv --variants base c_unit cu_rep --run >
   build/qor/synarea/logs/vx1.log 2>&1 &` then `python3 flow/synth_area.py suite --designs rv_big serv aes sha256
   bram axi_xbar --variants base c_unit cu_rep` (the Vivado column fills in). If c_unit or cu_rep is not slower:
   `git apply docs/drafts/ofx-synth-area.patch`, `python3 flow/synth_area.py ofx-check --designs rv_soc rv_mul rv_big
   bram fir`, add the row to the option
   table of docs/ofx.md, commit.
2. If the Vivado timer confirms the rv_big loss: compare nextpnr's packing of base and c_unit on rv_big seed 3
   (107.71 MHz; `build/qor_suite/rv_big/open/sa_{base,c_unit}/p8_s3/impl/nextpnr.log`: MUXF7 count, slices, the
   critical path's cells) before touching the recipe; a cost of LUT7 > 2 with unit LUT1-6 (`c_u6w`: LUT7 3, LUT8 6,
   0 MUXF7 on rv_soc and rv_mul, -2.8 % LUT cells over 7 designs) is the first variant to screen.
3. The release flow (static placer, tuned chipdb) instead of the suite's plain flow: `flow/qor_suite.py open --quick
   --release ~/ofx-test/prefix-cb2 --variant sa_rel_<recipe> --synth "<script>"` (the --synth given last wins).
4. More Vivado P&R runs with LUT pair hints (hl1 on rv_soc is done): `bash flow/synth_area_vivado.sh rv_soc_hl2
   rv_soc_cu_hl1` (sources
   prepared in build/qor/synarea/src; add names with `synth_area.py vivado-prep --run --designs D --variants V`).
5. Vivado's own netlists for rv_mul, vexriscv (tied wrapper) and arty_ddr3 as area references:
   `python3 flow/synth_area.py vivado-prep --run --designs rv_mul vexriscv --variants viv`, then
   `bash flow/synth_area_vivado.sh rv_mul_viv vexriscv_viv` and add the path to `VREF_SRC`.
6. Sequential proofs that gave no verdict: serv, sha512 (dprove needs more than 1500 s), axi_xbar (`$print` cells),
   or1200 (DSP48E1), vtr_sha: `python3 flow/synth_area.py equiv --run --designs D --variants c_unit --checks seq`.
7. Levers not started: CARRY4 use on short adders done per chain rather than by width (Vivado: 0 CARRY4 on serv and
   axi_xbar); multi-operand adders (sha256 / sha512 are still +10 to +14 % LUT cells over Vivado with unit costs);
   block-RAM inference for FIFO memories (mkpktmerge).
