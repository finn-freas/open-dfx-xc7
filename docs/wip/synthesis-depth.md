# WIP: synthesis for Fmax (logic depth, retiming, register absorption, fanout)

Question: can the synthesis side raise Fmax under Vivado's timer on the exact import of the cb_all2 placement? The
earlier synthesis work optimised LUT count (docs/wip/synthesis-area.md) and found one depth preset, `x1_cal_syn2`
(docs/wip/synthesis.md), measured on cb_all2 as `cb2_syn2`: rv_soc +16.3 %, rv_mul +9.0 %, bram +0.7 %, rv_big -4.7 %
(not adopted because of rv_big).

## Follow-up (2026-11-11): adopted
The `syn2` preset is now `[build] synth_depth`, default `"auto"` (kept on netlists with block RAM; with DSP48E1 only
together with `dsp_pipeline`), commit 93b1d8f. hft_tick 3 seeds (-2.0 %), rv_big `dq_syn2` seed 2 (117.95 MHz), the
QoR-suite breadth table, the functional checks and the comparison with Vivado's own flow: docs/wip/synth-depth-adopt.md.

## State (2026-11-11 02:26) - first report written; one Vivado run (rv_big `dq_syn2` s2) still queued; see "Results", "Verdicts", "Unfinished"
- Tools (committed): `flow/synth_depth.py` (recipes, placement-free depth / carry table, Vivado netlist reference,
  register absorption count, fanout pass, sequential equivalence, result table, ofx draft files / check),
  `flow/sd_bench.py` (cb_all2 on a recipe netlist, variants `sd_<recipe>`), `vivado/build_synref.tcl` (Vivado
  synth_design + opt_design only: netlist + register attributes).
  Scratch, not committed: `build/qor/syndepth/` (`chain.sh`, `synref.sh`, `verify.sh`, `levels.py`, `rampaths.py`,
  `ramcmp.py`, `lib/`, `ofx_draft/`, logs).
- Facts A (depth, carry) and C (register absorption): done, tables below.
- Draft option: `docs/drafts/ofx-synth-depth.{patch,md}`: `[build] synth_depth` = the `syn2` preset (wiring checked
  through the ofx script on rv_soc, bram, and rv_big with `dsp_pipeline`), not applied. The block RAM arrival
  recipes are not part of it: all three delay figures failed the seed-1 screen.
- Vivado runs used: 1 reference synthesis session + 16 exact imports (one stopped after 80 s in DRC, the `syn2rb`
  netlist), 1 more queued.

## Resume commands
```bash
cd ~/open-dfx-xc7
# Vivado's own netlists (one Vivado session; skips names whose status.txt exists) - DONE for the five designs
bash build/qor/syndepth/synref.sh rv_soc rv_mul rv_big bram hft_tick        # log build/qor/syndepth/logs/synref.log
# yosys recipes (cached by script hash in build/qor/synx/synth; one yosys at a time)
python3 flow/synth_depth.py synth --designs rv_soc bram rv_big rv_mul hft_tick --recipes base syn2 --run
python3 flow/synth_depth.py synth --designs rv_big --recipes dq dq_syn2 dq_syn2rc dq_syn2rc13 --run
python3 flow/synth_depth.py synth --designs rv_soc rv_mul bram --recipes syn2rc syn2rc13 syn2cm6 syn2rt --run
python3 flow/synth_depth.py fanout --designs rv_mul --recipes base --min-fanout 12 --name fo12
# placement (cb_all2 stack) + exact export + Vivado timer; restartable, "design recipe seed" triples.
# A name with a status.txt "rc skipped / step deferred-by-synthesis-depth-agent" in
# C:\Users\finnf\open-dfx-xc7-vivado\build\exact\<name>\ is skipped: delete that file first.
bash build/qor/syndepth/chain.sh rv_big dq 1 rv_big dq 2 rv_big dq 3 rv_big dq_syn2 1
SD_FLOCK=viv2.flock bash build/qor/syndepth/chain.sh rv_soc syn2rc 1 rv_mul syn2rc 1 rv_big dq_syn2rc 1 bram syn2rc 1
# function: firmware lockstep simulation against the plain default netlist (13 min each), sequential miter for bram
bash build/qor/syndepth/verify.sh rv_soc syn2rc rv_mul syn2rc rv_big dq_syn2rc
python3 flow/synth_depth.py equiv --designs bram --recipes syn2rc syn2rt
# tables
python3 flow/synth_depth.py depth --designs rv_soc bram rv_big rv_mul hft_tick --recipes base syn2 dq dq_syn2 --vivado
python3 flow/synth_depth.py absorb --designs rv_soc bram rv_big rv_mul hft_tick
python3 flow/synth_depth.py table --designs rv_soc rv_mul rv_big bram --recipes dq dq_syn2 syn2cm6 syn2rc dq_syn2rc fo12 syn2rt
python3 build/qor/syndepth/rampaths.py rv_soc vivado base syn2 syn2rc
```
Traps:
- `flow/xroute.py` caches exports in `build/exact/src/<name>`; a recipe whose netlist changes needs a new recipe name
  (names here: `<design>_p5_sd_<recipe>_s<seed>_exact`). Burnt names: `syn2rdn` / `dq_syn2rdn` (first delay-box
  wrapper: 16 extra block RAM parameters, never timed) and `syn2rb` / `dq_syn2rb` / `syn2rb13` (second wrapper: four
  unused RAMB inputs on undriven nets; `rv_soc_p5_sd_syn2rb_s1_exact` stopped in Vivado with DRC NDRV-1, rc 1, the
  others were taken out of the queue). The valid recipe is `syn2rc` (0 undriven nets, `build/qor/syndepth/undriven.py`).
- A killed Vivado run leaves `build/exact/claims/<name>`; `chain.sh` removes it before queueing.
- `rte_dump_vivado.sh` with `RTE_ANY_SLOT=1` (what `chain.sh` uses) polls every 10 s and mostly gets slot 2 only when
  Windows has 3.5 GB free; on the evening of 2026-11-10 one run waited up to 50 minutes.

## Recipes (flow/synth_depth.py RECIPES; all opt-in, the default flow is untouched)
| recipe | what |
|---|---|
| `base` | `synth_xilinx -flatten -abc9` (rv_mul: with the DSP pipeline draft, as its cb_all2_dq benches) = current recipe |
| `dq` | `base` + the DSP pipeline draft (`ofx` option `dsp_pipeline`, docs/drafts/yosys-xilinx-dsp-pipeline.md) |
| `syn2` | the `x1_cal_syn2` preset: `abc9.xaiger 1`, flat 200 ps LUT model, `-W 450`, ABC `&syn2` before `&dc2; &dch; &if; &mfs`; byte-identical to the netlists of the `cb2_syn2` benches |
| `dq_syn2` | both |
| `syn2rc` / `dq_syn2rc` | `syn2` without `&scorr; &sweep` + a 2150 ps delay box on the block RAM outputs during abc9 (see "ABC never sees the block RAM clock-to-out") |
| `syn2rc13` / `dq_syn2rc13` | the same with 1300 ps (two LUT levels of ABC's 650 ps per level) |
| `syn2rc07` / `dq_syn2rc07` | the same with 700 ps (does not raise ABC's overall delay) |
| `syn2rc07n` | `syn2rc07` with `abc9 -maxlut 6` (no MUXF7 / MUXF8), screened offline only |
| `syn2ns` | `syn2` without `&scorr; &sweep` (control for the script change alone) |
| `syn2cm6` / `syn2cm10` | `syn2` + `$alu` cells under 6 / 10 bits to LUTs instead of CARRY4 (generic techmap before `fine`) |
| `syn2dff`, `syn2rcdff` | `abc9 -dff` on `syn2` / `syn2rc` |
| `syn2rt` | `syn2` + ABC `dretime` on plain DFFs before mapping (synth_timing.py `retime: full`) |
| `fo12` / `fo16` | `base` + fanout pass: flip-flops with >= 12 / 16 loads get one copy per carry chain they feed |
| `syn2x2`, `syn2c16`, `syn2nomfs`, `syn2b`, `sopb`, `blut`, `syn2rep`, `syn2w300`, `syn2w700`, `syn2nocarry`, `syn2ra` | ABC script / wire-delay / library variants of `syn2`, screened offline only |

## A. Depth and carry use against Vivado's own synthesis

Vivado reference: one Vivado session, `synth_design` + `opt_design` of the same RTL and XDC (no placement),
`C:\Users\finnf\open-dfx-xc7-vivado\build\syndepth\<design>\` (netlist.v / .edf, opt_paths.txt, opt_lld.rpt,
hard_regs.txt). Logic levels on the worst paths (ICAP paths excluded):

| design | Vivado netlist, Vivado estimate after opt_design: worst path / mean of worst 50 | our netlist under Vivado's timer, cb_all2 s1 exact import: worst path / mean of the 16-20 reported paths | our netlist placed by Vivado (vref): worst path |
|---|---|---|---|
| rv_soc | 3 (3 LUT) block RAM -> is_alu_reg_imm/R; 3.9 (3.9 LUT, 0 CARRY4) | 9 (5 LUT, 4 CARRY4); 6.9 (5.7 LUT, 1.2 CARRY4) | 7 (6 LUT, 1 CARRY4) |
| rv_mul | 3 (3 LUT) block RAM path; 4.7 (3.8 LUT, 0.9 CARRY4) | 9 (5 LUT, 4 CARRY4); 6.6 (5.6 LUT, 1.0 CARRY4) | 9 (5 LUT, 4 CARRY4) |
| rv_big | 3 (3 LUT); 4.7 (3.8 LUT, 0.9 CARRY4); post-route worst 8 (4 LUT, 4 CARRY4) | 11 (7 LUT, 4 CARRY4); 9.0 (4.5 LUT, 3.7 CARRY4) | 11 (1 LUT, 8 CARRY4, 2 DSP48E1), 7.69 ns of logic: the multiplier without pipeline registers |
| bram | 10 (1 LUT, 9 CARRY4); 9.6 | 11 (2 LUT, 9 CARRY4); 10.6 | 11 (2 LUT, 9 CARRY4) |
| hft_tick (4 ns) | 7 (4 LUT, 3 CARRY4); 7.0 | 8 (5 LUT, 3 CARRY4); 7.9 | 8 (5 LUT, 3 CARRY4) |

With `syn2` the worst cb_all2 s1 path of rv_soc and rv_mul becomes block RAM -> 5 LUT -> flip-flop (3.3 ns logic,
4.3 ns route) and the carry paths drop out of the worst 20 (mean 4.5 LUT, 0 CARRY4 on rv_soc).

LUT levels behind a block RAM output (`build/qor/syndepth/rampaths.py`: endpoints whose latest start is a block RAM,
by the number of LUTs on the path):

| netlist | rv_soc | rv_mul |
|---|---|---|
| Vivado | 109 endpoints: 1 LUT 67, 2 LUT 4, 3 LUT 38 | 92: 67 / 4 / 21 |
| base | 86: 1 LUT 32, 2 LUT 13, 4 LUT 10, 5 LUT 14, 6 LUT 17 | 108: 32 / 25 / 10 (3) / 5 (4) / 12 (5) / 24 (6) |
| syn2 | 108: 32 / 25 / 12 (3) / 5 (4) / 34 (5) | 108: 32 / 25 / 11 / 13 / 27 (5) |
| syn2rc13 | | 95: 32 / 25 / 21 (3) / 17 (4) |
| syn2rc | 108: 32 / 26 / 50 (3; 24 of them + a MUXF7) | 76: 32 / 25 / 19 (3) |

Placement-free comparison of the netlists (`synth_depth.py depth --vivado`; one delay figure per cell arc and
0.5 ns per net, block RAM clock-to-out 2.454 ns, carry CO -> CI free; a model for ranking netlists, not an Fmax):

| netlist | LUT cells | FF | CARRY4 | MUXF7/8 | worst endpoint est. ns | mean est. ns of the worst 50 endpoints (LUT / CARRY4 per path) | endpoints over 4 / 5 / 6 ns |
|---|---|---|---|---|---|---|---|
| rv_soc Vivado | 1106 | 771 | 63 in 11 chains | 0 | 5.56 | 4.87 (3.1 / 2.1) | 202 / 2 / 0 |
| rv_soc base | 1107 | 764 | 92 in 23 chains | 1 | 6.70 | 6.18 (5.5 / 0.7) | 479 / 152 / 36 |
| rv_soc syn2 | 1141 | 764 | 88 in 22 | 0 | 6.07 | 5.89 (4.8 / 0.5) | 425 / 77 / 39 |
| rv_soc syn2ns | 1122 | 764 | 87 in 21 | 0 | 6.07 | 5.65 | 349 / 41 / 24 |
| rv_soc syn2rc13 | 1130 | 764 | 87 in 21 | 5 | 5.08 | 5.01 | 360 / 32 / 0 |
| rv_soc syn2rc | 1128 | 764 | 87 in 21 | 5 | 5.56 | 5.19 (3.6 / 2.7) | 385 / 48 / 0 |
| bram Vivado | 945 | 509 | 80 in 10 | 0 | 5.80 | 5.75 (1.0 / 8.6) | 288 / 224 / 0 |
| bram base | 869 | 494 | 98 in 17 | 0 | 6.25 | 6.20 (2.0 / 7.6) | 273 / 238 / 84 |
| bram syn2, syn2rc | 860 | 494 | 98 in 17 | 0 | 5.80 | 5.75 (1.0 / 8.6) | 273 / 224 / 0 |
| rv_big Vivado | 1694 | 1098 | 123 in 18 | 0 | 5.98 | 5.41 (2.9 / 8.1) | 417 / 42 / 0 |
| rv_big base | 1626 | 1108 | 148 in 30 | 0 | 9.51 | 8.63 (1.5 / 3.6) | 745 / 207 / 89 |
| rv_big syn2 | 1607 | 1108 | 146 in 29 | 3 | 9.51 | 8.58 | 731 / 156 / 87 |
| rv_big dq | 1641 | 1046 | 148 in 30 | 0 | 6.70 | 6.24 (5.2 / 0.8) | 641 / 131 / 40 |
| rv_big dq_syn2 | 1639 | 1046 | 143 in 28 | 3 | 6.07 | 5.84 (4.7 / 0.5) | 620 / 74 / 34 |
| rv_big dq_syn2rc | 1705 | 1046 | 143 in 28 | 70 | 5.71 | 5.32 (3.9 / 5.4) | 647 / 54 / 0 |
| rv_mul Vivado | 1597 | 1018 | 123 in 18 | 0 | 5.98 | 5.41 | 417 / 42 / 0 |
| rv_mul base (with dq) | 1600 | 1011 | 148 in 30 | 0 | 6.70 | 6.30 (5.6 / 0.6) | 625 / 128 / 41 |
| rv_mul syn2 | 1606 | 1011 | 144 in 29 | 0 | 6.07 | 5.81 (4.6 / 0.5) | 626 / 71 / 32 |
| rv_mul syn2rc13 | 1594 | 1011 | 143 in 28 | 8 | 5.45 | 5.31 | 599 / 61 / 0 |
| rv_mul syn2rc | 1670 | 1011 | 143 in 28 | 74 | 5.71 | 5.32 (3.9 / 5.5) | 630 / 54 / 0 |
| hft_tick Vivado | 5702 | 4670 | 492 in 100 | 0 | 5.31 | 4.95 (3.7 / 4.8) | 2380 / 8 / 0 |
| hft_tick base | 5180 | 4678 | 459 in 115 | 0 | 5.73 | 5.73 (6.0 / 1.0) | 2704 / 1580 / 0 |
| hft_tick syn2 | 4985 | 4678 | 459 in 115 | 12 | 5.41 | 5.18 (4.5 / 2.1) | 2770 / 1530 / 0 |

Full table: `build/qor/syndepth/depth_table.md`.

Carry chains (CARRY4 cells; "carry-only" = no sum output used: compare / overflow):

| design | Vivado: CARRY4, chains, carry-only, chains of <= 2 CARRY4 | ours (base) |
|---|---|---|
| rv_soc | 63, 11, 11, 0 | 92, 23, 4, 11 |
| rv_mul / rv_big | 123, 18, 19, 0 | 148, 30, 8, 11 |
| bram | 80, 10, 0, 0 | 98, 17, 0, 2 |
| hft_tick | 492, 100, 204, 4 | 459, 115, 88, 26 |

Reading:
- What our default recipe optimises: abc9's `&if` maps for depth under yosys's built-in LUT delays and then recovers
  area; every source (flip-flop, block RAM, LUT RAM) counts as arriving at time 0 (next section). So the cone behind
  a block RAM, which starts 2.1 ns late, is mapped like any other and ends 2-3 LUT levels deeper than Vivado's
  (6 / 5 LUT against 3 on rv_soc, rv_mul, rv_big).
- Vivado keeps short adders in LUTs (no chain of 1-2 CARRY4; we have 11 on the CPUs, 26 on hft_tick) and puts wide
  compares on carry chains (hft_tick: 204 carry-only CARRY4 against our 88; rv_soc 11 against 4).
- rv_big's default netlist is capped by the multiplier: FF -> DSP48E1 -> DSP48E1 -> 8 CARRY4 with 7.7 ns of logic
  (105.6 MHz at best under any placement; Vivado's own placement of it reaches 110.9). That is register absorption (C).

### ABC never sees the block RAM clock-to-out
- yosys's `RAMB18E1` / `RAMB36E1` specify blocks carry the 2454 ps clock-to-out arc under `if (&DOA_REG)` and the
  882 ps one under `if (|DOA_REG)` (docs/qor-vivado.md Finding 14). `abc9.xaiger 1` (write_xaiger, which has the
  arrival-time code) was taken as the fix. It is not: ABC's mapped delay on bram is 2310 ps with and without it, less
  than the 2454 ps of the RAM alone. It stays 2310 with the two modules overridden so that the arc is unconditional
  (`!DOx_REG`, recipe `syn2ra`: netlists unchanged on rv_soc and bram), with `opt_clean` before abc9, and with `keep`
  on the RAM output wires (`build/qor/syndepth/lib/arr_test.sh`). Cause not found; candidates in this build's source
  are backends/aiger/xaiger.cc (the arrival is stored under the cell's port bit, `arrival_times[rhs[offset]]`, and
  looked up under the sigmap'ed bit) and ABC's use of the `i` extension once a box library is loaded. Needs a debug
  build of yosys; yosys is not rebuilt here.
- Workaround without a yosys change (recipe `syn2rc`): for the time of the abc9 run every block RAM data output
  gets a 1-bit delay box `SD_RAMDLY` (`abc9_box`, `(A => Y) = 2150` ps = 2454 minus a flip-flop's 303), inserted by
  a techmap wrapper around the RAMB cell and removed by a techmap right after abc9; a generated script then takes
  the parameters the wrapper had to forward off the RAMB cells again (`synth_depth.py ramdly_files`, from
  cells_sim.v). Checked: RAMB parameter sets identical to the `syn2` netlists on the four designs
  (`build/qor/syndepth/ramcmp.py`); ten unused RAMB ports (CASCADE*, ECC) stay on the cells: the six outputs
  unconnected, the four inputs set to x by the same script (`setundef -undriven -undef` on the RAMB input wires;
  left on undriven nets they stop Vivado's place_design with DRC NDRV-1).
- ABC's `&sweep` deletes such boxes (their function is a buffer), so the script drops `&scorr; &sweep`: with them
  the boxes are gone before mapping (box count 3298 -> 2978 on bram: no effect); without them ABC's delay on bram is
  4460 = 2310 + 2150 and the RAM cones are mapped first (tables above).
- Cost of `syn2rc`: rv_mul / rv_big LUT cells +4 % over `syn2` and 70 MUXF7/8 (ABC uses LUT7 / LUT8 to save a level
  behind the RAM); rv_soc -1 %, bram 0. `syn2rc13` (1300 ps) keeps 4 LUT levels behind the RAM, has fewer LUT cells
  than `syn2` on rv_mul (1594 against 1606) and 8 MUXF7.

## C. Register absorption into block RAM and DSP48E1

`synth_depth.py absorb` (ours: netlist parameters; Vivado: hard_regs.txt of the reference synthesis):

| design | ours, current recipe | ours with `dq` | Vivado synth_design |
|---|---|---|---|
| rv_soc | 2 RAMB36E1, DOA_REG = DOB_REG = 0 | same | 2 RAMB36E1, DOA_REG = DOB_REG = 0 |
| bram | 24 RAMB36E1, no output register | same | 24 RAMB36E1, no output register |
| rv_big | 16 RAMB36E1 no output register; 4 DSP48E1: AREG on 2, BREG on 2, MREG 0, PREG 0 | 4 DSP48E1: AREG = BREG = 1 on 4, PREG on 2, MREG 0 | 16 RAMB36E1 no output register; 4 DSP48E1: MREG on 3, PREG on 2, AREG / BREG on 1 |
| rv_mul | (= `dq`) | 4 DSP48E1: AREG = BREG = 1 on 4, PREG on 2 | as rv_big |
| hft_tick | no block RAM, no DSP | | none |

- Block RAM output register: Vivado absorbed a register on 0 of 44 block RAMs of the bench designs, and so did we:
  none of the RTL has a register that only the RAM output feeds (bram's `bq <= q` shares `q` with the adder).
  The capability is missing all the same: `q1 <= mem[ra]; q2 <= q1;` gives DOA_REG = 0 plus 32 FDRE in our flow
  (`build/qor/syndepth/absorb/t_absorb.v`, modules t_ram2 / t_ram2en). yosys's block RAM mapping has no output
  register option; it would be a yosys change (memory_libmap rule or a post-pass), not measurable on this bench.
- DSP48E1: a single-DSP multiplier with registers before and after gets AREG / BREG / MREG / PREG in the stock flow
  (t_mul3, t_mac). The 33x33 multiplier of rv_mul / rv_big (4 DSP48E1) does not: stock yosys leaves all 4 without M
  or P register (Vivado: 5 M / P stage registers over the 4); the DSP pipeline draft gets PREG on 2 and input
  registers on all 4. Count on the bench: 4 DSP48E1 (rv_big, current recipe) where Vivado has an internal pipeline
  register and we have none; with `dq`, 3 MREG that we still do not use.

## Offline screen of the other recipes (placement-free model, rv_soc / bram / rv_mul)
`build/qor/syndepth/logs/synth2.log`; mean est. ns of the worst 50 endpoints, endpoints over 5 ns, LUT cells, FF:

| recipe | rv_soc | bram | rv_mul | note |
|---|---|---|---|---|
| syn2 | 5.89, 77, 1141, 764 | 5.75, 224, 860, 494 | 5.81, 71, 1606, 1011 | reference |
| syn2x2 / syn2c16 / syn2nomfs / syn2rep | 5.88-5.94, 99-148 | = syn2 | | no gain |
| syn2b / sopb / blut (`&b`, `&sopb`, `&blut` after `&syn2`) | 5.75 / 5.68 / 5.78, 109-126 | = syn2 | | under 4 %, more endpoints over 5 ns |
| syn2w300 / syn2w700 | 5.78, 81 / 5.43, 85 | 5.85 / 5.75 | | W 700 puts carries on the worst paths; mixed |
| syn2dff (`abc9 -dff`) | 5.76, 95, 1087, 735 | 5.75, 224, 924, 491 | 5.76, 46, 1579, 982 | yosys time on rv_mul 952 s against 11 s (ABC `&scorr` with flop boxes) |
| syn2rcdff (`abc9 -dff` on syn2rc, no `&scorr`) | 5.19, 37, 1222, 764 | 5.75, 224, 938, 518 | | 45 s; same depth as syn2rc, LUT +8 % |
| syn2rt (ABC `dretime`) | 5.71, 56, 1204, 712 | **6.96**, 237, 1022, 399 | 6.08, 112, 1732, 949 | worse on bram (registers moved into the adder chains) and rv_mul; LUT +5.5 / +19 / +8 % |
| syn2cm6 | 5.76, 46, 1134 | = syn2 | 5.84, 54, 1613 | CARRY4 88 -> 77 / 144 -> 133 |
| syn2cm10 | 5.84, 44, 1176 | 5.75, 224, 892 | 5.78, 71, 1644 | more LUTs, no gain over cm6 |
| syn2nocarry | 6.88, 240, 1404 | 8.34, 244, 1645 | | no carry chains at all: much worse |
| syn2rc13 | 5.01, 32, 1130 | 5.75, 224, 860 | 5.31, 61, 1594 | block RAM arrival 1300 ps |
| syn2rc | 5.19, 48, 1128 | 5.75, 224, 860 | 5.32, 54, 1670 | block RAM arrival 2150 ps; with rb13 the only recipes without an endpoint over 6 ns |

Delay target (`abc9.D`) and a second `&dch` round were already shown to change nothing (docs/qor-vivado.md Finding 14).

## Results: Vivado timer on the exact import (cb_all2 placement, 5 ns, Fmax excl. ICAPE2, MHz)
`python3 flow/synth_depth.py table --designs rv_soc rv_mul rv_big bram --recipes syn2 dq syn2cm6 syn2rt syn2rc syn2rc13
dq_syn2rc13 fo12 dq_syn2`. Control = the current recipe on the same seed (`ua_dxy` = cb_all2 arguments; rv_mul
`ua_dxy_dq`). Every run: rc 0, 0 errors / critical warnings, place_cell failures 4-8 cells (control 3-5).

| recipe | design | control s1 / s2 / s3 | recipe s1 / s2 / s3 | % per seed | mean % |
|---|---|---|---|---|---|
| syn2 (earlier runs, `cb2_syn2`) | rv_soc | 115.25 / 109.43 / 112.17 | 130.82 / 134.19 / 126.58 | +13.5 / +22.6 / +12.8 | +16.3 |
| syn2 | rv_mul | 124.81 / 113.90 / 114.65 | 130.53 / 127.71 / 126.29 | +4.6 / +12.1 / +10.2 | +9.0 |
| syn2 | rv_big (no `dq`) | 88.90 / 98.38 / 105.56 | 105.56 / 84.84 / 85.54 | +18.7 / -13.8 / -19.0 | -4.7 |
| syn2 | bram | 149.10 / 150.33 / 142.19 | 148.63 / 148.21 / 147.82 | -0.3 / -1.4 / +4.0 | +0.7 |
| syn2 | all | | | n = 12, t = 1.5 | +5.3, worst design -4.7 |
| dq | rv_big | 88.90 / 98.38 / 105.56 | 99.41 / 115.96 / 114.08 | +11.8 / +17.9 / +8.1 | **+12.6** (t 4.4, n 3) |
| dq_syn2 | rv_big | 88.90 / 98.38 / 105.56 | 115.74 / - / 119.69 | +30.2 / - / +13.4; against `dq`: +16.4 / - / +4.9 | **+21.8**; against `dq` +10.7 (2 of 3 seeds) |
| syn2cm6 | rv_soc | 115.25 | 128.70 | +11.7 (syn2 s1: +13.5) | |
| syn2cm6 | rv_mul | 124.81 | 128.80 | +3.2 (syn2 s1: +4.6) | |
| syn2rt | bram | 149.10 | 113.71 | **-23.7** | |
| syn2rc | rv_soc | 115.25 | 112.84 | **-2.1** (syn2 s1: +13.5) | |
| syn2rc13 | rv_mul | 124.81 | 121.39 | **-2.7** (syn2 s1: +4.6) | |
| syn2rc07 | rv_mul | 124.81 | 113.68 | **-8.9** (syn2 s1: +4.6) | |
| syn2rc07 | rv_soc | 115.25 | 127.11 | +10.3 (syn2 s1: +13.5) | |
| fo12 | rv_mul | 124.81 | 109.21 | **-12.5** | |

Reading:
- `dq` on rv_big: all three seeds up, +12.6 %. Seeds 2 and 3 (115.96, 114.08) are above the 105.56 MHz cap of the
  unpipelined multiplier; the worst path is then a flip-flop -> 5 LUT + 4 CARRY4 path with 5-6 ns of route, i.e.
  placement again. LUT cells +0.9 %, FF -5.6 % (1108 -> 1046), nextpnr LUT bels 2494 -> 2515.
- `syn2` loses on rv_big only through that multiplier: its s1 result is exactly the 105.56 cap, s2 / s3 are the
  multiplier path placed worse (7.8 ns logic + 3.6 ns route). With the multiplier pipelined (`dq_syn2`) rv_big
  gains like rv_soc and rv_mul: +16.4 / - / +4.9 % against `dq` on the same seed (2 of 3 seeds timed), worst path
  block RAM -> 5 LUT as on the other two CPUs.
- `syn2cm6` (short adders to LUTs): below `syn2` on both designs at seed 1 (-1.6 %, -1.3 %): no gain from taking
  short chains off CARRY4.
- `syn2rt` (ABC dretime): -23.7 % on bram, as the placement-free model said (+21 % estimated delay): the registers
  it moves into the 36-bit adder chains lengthen them.
- `fo12` (one copy of each operand flip-flop per carry chain it feeds): -12.5 % on rv_mul. The worst path starts
  at a copy and still has 5.30 ns of route (control 4.36) over 5 LUT + 4 CARRY4: the copies are not placed at their
  chains, and 256 extra flip-flops crowd the slices around them. Vivado's place_design, which in the control import
  replicates 12 of the pcpi_rs2 nets itself (13 "Replicated" log lines; the caveat of docs/wip/replication.md),
  does so once here: part of the loss is the control's own help from Vivado.
- `syn2rc` (block RAM arrival, 2150 ps): the block RAM paths leave the worst 20 as intended, but the result is
  -2.1 % against the current recipe and -13.7 % against `syn2` at seed 1. The worst path is now flip-flop -> 6 LUT
  + 2 CARRY4 (2.40 ns logic, 5.57 ns route), the next ones flip-flop -> 6 LUT (1.90 + 5.50): ABC spent the 2150 ps
  it was told the RAM cones need on every other cone (required time 4492 ps = 6.9 levels of its 650 ps), and under
  our placement a level costs about 0.97 ns (0.124 LUT + 0.85-0.92 route), not 0.65. In those units the RAM's
  2.0 ns head start is 2 levels = 1300 ps of ABC's model: recipe `syn2rc13` (4 LUT levels behind the RAM).
- `syn2rc13` (1300 ps): rv_mul s1 -2.7 % against the current recipe, -7 % against `syn2`. Same mechanism: ABC's
  delay goes from 3496 to 3907 ps, the flip-flop cones may now have 6 levels, and the 15 worst paths are flip-flop
  -> 6 LUT with 1.76 ns logic and 5.87 ns route (`syn2`: block RAM -> 5 LUT, 3.30 + 4.27). Under this placer a
  logic level costs about 1 ns, so trading one level off the RAM cone for one more on the flip-flop cones loses.
- What is left of the idea is the box delay that does not move ABC's overall delay: 246 ps < d <= 896 ps makes
  5 levels behind a RAM too slow (d + 5 * 650 > 3496) and leaves everything else at 5 levels. Recipe `syn2rc07`
  (700 ps): rv_soc ABC delay 3496 as `syn2`, block RAM cones 5 -> 4 LUT levels (38 endpoints at 4, none at 5), LUT
  cells 1124 against 1141, no MUXF7; rv_mul ABC delay 3692, RAM cones 4 LUT (23 of them + a MUXF7), LUT cells 1632
  against 1606.
- `syn2rc07` on rv_mul s1: -8.9 %. The worst paths are block RAM -> 3 LUT + 3 MUXF7/8 (3.68 ns logic, 4.66 ns
  route; `syn2`: 5 LUT, 3.30 + 4.27): on rv_mul ABC reaches 4 levels behind the RAM only through LUT7 / LUT8, and
  a LUT6 -> MUXF7 -> MUXF8 stage costs more logic delay than abc9's library says and no less route. With
  `abc9 -maxlut 6` (`syn2rc07n`) the RAM cones are back at 5 LUT levels and ABC's delay rises to 3950: on rv_mul
  there is no 4-level LUT6 mapping of these cones in ABC's structure (Vivado's 3 levels come from other logic).
  rv_soc is the one design where `syn2rc07` gets 4 levels without MUXF and without touching the other cones:
  127.11 MHz at seed 1 (+10.3 %; `syn2` 130.82, i.e. -2.8 % against `syn2`). The RAM paths are gone from the worst
  20, and a flip-flop -> carry path (7 levels, 2.30 ns logic + 4.68 ns route) sits where they were: no gain left.

## Function checks
- Firmware lockstep simulation against the plain default netlist (157836 cycles, 0 mismatches, 11 vectors, fails = 0;
  `build/qor/syndepth/sim/<recipe>/<design>/sim.log`): rv_big `dq`, rv_big `dq_syn2`, rv_mul `fo16`, rv_mul `fo12`,
  rv_soc and rv_mul `syn2rc07`,
  rv_soc `syn2cm6`, rv_mul `syn2cm6`; the block RAM recipe as `syn2rb` (same logic, before the x on the unused RAMB
  inputs): rv_soc, rv_mul, rv_big (`dq_syn2rb`); as `syn2rc`: rv_soc, rv_mul, rv_big (`dq_syn2rc`); as `syn2rc13`:
  rv_soc, rv_mul, rv_big (`dq_syn2rc13`).
- bram: sequential miter against the default netlist, ABC dprove "Networks are equivalent": `syn2rc`, `syn2rc13`
  (unused RAMB ports dropped on the recipe side before the miter, `build/qor/syndepth/equiv/bram/<recipe>_norm/seq.log`)
  and `syn2rt`.
- `syn2` netlists are byte-identical to the `x1_cal_syn2` netlists verified in docs/wip/synthesis.md (lockstep on
  rv_soc / rv_big / rv_mul, sequential proof on bram).
- The gate-level block RAM model of the testbench stops on RAMB parameters it does not know: that is how the first
  delay-box wrapper (16 parameters forwarded as 0) was caught (`sim/syn2rdn`: "GLSIM-UNSUPPORTED", 0 cycles = no run).

## Verdicts
| candidate | evidence | verdict |
|---|---|---|
| C. DSP pipeline registers (`dq` = ofx `dsp_pipeline`, existing opt-in) | rv_big +11.8 / +17.9 / +8.1 %, mean +12.6 % (t 4.4, 3 runs); rv_mul already uses it; rv_soc / bram / hft_tick have no DSP (netlist unchanged). LUT +0.9 %, FF -5.6 %. Lockstep PASS | **passes** on the one design it changes. Already an `ofx` option (`[build] dsp_pipeline = true`); making it the default is a release decision (needs the release regression; the FIR was slower with it under Vivado's own P&R, docs/drafts/yosys-xilinx-dsp-pipeline.md) |
| C. block RAM output register | 0 of 44 block RAMs on the bench use it in Vivado's netlists | nothing to gain on this bench; capability gap noted (yosys change) |
| A. `syn2` depth preset together with `dsp_pipeline` | +16.3 / +9.0 / +0.7 % on rv_soc / rv_mul / bram (3 seeds each); rv_big +10.7 % against `dq`, +21.8 % against the current recipe (2 of 3 seeds); without `dsp_pipeline` rv_big -4.7 %. LUT cells +3.1 / +0.4 / -0.1 / -1.0 % (rv_soc / rv_mul / rv_big / bram); FF unchanged | **passes so far**: mean gain, no design below the current recipe on its seed mean. Draft opt-in option `docs/drafts/ofx-synth-depth.patch` (`[build] synth_depth`), not a default (aes +29 % LUT cells, suite designs unverified, hft_tick not timed) |
| A. block RAM arrival, 2150 ps (`syn2rc`) | rv_soc s1 -2.1 % (syn2: +13.5 %) | **rejected** at the seed-1 screen (design below -2 %); the delay figure over-relaxes every other cone |
| A. block RAM arrival, 1300 ps (`syn2rc13`) | rv_mul s1 -2.7 % (syn2: +4.6 %) | **rejected** at the seed-1 screen: flip-flop cones go to 6 LUT levels |
| A. block RAM arrival, 700 ps (`syn2rc07`) | rv_mul s1 -8.9 % (RAM cones through MUXF7 / MUXF8); rv_soc s1 +10.3 % | **rejected** at the seed-1 screen |
| A. short carries to LUTs (`syn2cm6`) | rv_soc -1.6 %, rv_mul -1.3 % against `syn2` at seed 1 | not adopted (no gain); bram / rv_big not run |
| A. other ABC scripts, wire delay, `-nocarry`, `abc9.D` | offline model only: within 4 % of `syn2` or worse | not timed |
| B. retiming, ABC `dretime` (`syn2rt`) | bram -23.7 % (s1); LUT +5.5 / +19 / +8 %, FF -7 / -19 / -6 % | **rejected** |
| B. `abc9 -dff` (`syn2dff`, `syn2rcdff`) | offline: no depth gain over `syn2` / `syn2rc`; with `&scorr` rv_mul synthesis takes 952 s against 11 s; LUT +8 % without it | not timed under cb_all2 (earlier single Vivado-P&R runs: +3 to +8 %, docs/qor-vivado.md Finding 14) |
| D. fanout pass (`fo12`: 66 flip-flops, +256 copies, FF +25 %) | rv_mul s1 109.21 against 124.81 MHz, **-12.5 %**; lockstep PASS | **rejected** |

What retiming / register moves would have to leave alone if a better retimer is tried (from the two forms here):
- `syn2rt` legalises every flip-flop without `keep` / `ASYNC_REG` / `DONT_TOUCH` to a plain DFF first, so clock
  enables and synchronous resets become LUT logic (control sets change; that is where the LUTs go) and init values
  go through ABC (bram: sequential equivalence still proven). Flip-flops of block RAM / DSP / LUT RAM / SRL and I/O
  registers are not `$_DFF_` cells at that point and stay.
- `abc9 -dff` keeps the flip-flop type (boxes) and only merges / sweeps: FF 764 -> 735 on rv_soc. It needs `keep`
  on synchroniser chains (ofx `async_reg` sets it from the XDC) or `&scorr` may merge them.

## Unfinished (all exported; one Vivado run each)
```bash
cd ~/open-dfx-xc7; W=/mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact
# a deferred name has $W/<name>/status.txt = "rc skipped ... deferred-by-synthesis-depth-agent": delete it, then
undefer() { for n in "$@"; do grep -q deferred-by-synthesis-depth-agent $W/$n/status.txt 2>/dev/null && rm $W/$n/status.txt; done; }
# 2. syn2 + dq on rv_big: seeds 1-3 queued (02:08); rerun to pick up anything that did not finish
bash build/qor/syndepth/chain.sh rv_big dq_syn2 1 rv_big dq_syn2 2 rv_big dq_syn2 3
python3 flow/synth_depth.py table --designs rv_big --recipes dq dq_syn2 --control sd_dq    # dq_syn2 against dq
# 3. hft_tick screen
undefer hft_tick_p4_sd_syn2_s1_exact
bash build/qor/syndepth/chain.sh hft_tick syn2 1
# 4. the rest of the syn2rc / syn2rc13 seed-1 screens, only if wanted (each already has a design below -2 %)
undefer rv_mul_p5_sd_syn2rc_s1_exact rv_big_p5_sd_dq_syn2rc_s1_exact bram_p5_sd_syn2rc_s1_exact \
  rv_soc_p5_sd_syn2rc13_s1_exact rv_big_p5_sd_dq_syn2rc13_s1_exact bram_p5_sd_syn2rc13_s1_exact
python3 flow/synth_depth.py table --designs rv_soc rv_mul rv_big bram hft_tick --recipes syn2rc07 dq_syn2rc07 dq_syn2 fo12 syn2 syn2rc syn2rc13
```
- Seeds 2-3 of any recipe that has no design below -2 % at seed 1 (`chain.sh <design> <recipe> 2 ...`).
- hft_tick `syn2`: the sequential miter did not finish (ABC dprove, 3600 s limit, `equiv/hft_tick/syn2/seq.log`):
  that netlist is unverified; the design's own testbench is RTL only.
- Why ABC ignores the block RAM arrival (debug build of yosys: print `arrival_times` in write_xaiger, check the `i`
  extension of input.xaig); a yosys fix would replace the delay boxes.
- Comparators on carry chains (Vivado: 204 carry-only CARRY4 on hft_tick against our 88): a techmap rule for wide
  `$eq` / `$ne`, not started.
- Block RAM output register absorption (DOA_REG / DOB_REG): yosys change, not started.
