# WIP: bench netlists vs what `ofx build` delivers (bp agent, 2026-11-11)

VERDICT: bench and product were NOT the same netlists, for ONE reason in the flow and one by design (plus a minor
place-and-route one, item 3).
1. **Source naming (the whole flow-side difference).** `ofx build` gives yosys absolute source paths; every bench
   (qor_bench.synth, synth_depth / synth_gap recipes, hence sk_*, sg_*, cb_*) runs yosys in the source directory with
   bare file names. yosys names cells after the source path, ABC9 sees the same logic in another order and maps it
   differently: 2-540 cells of LUT / MUXF7/8 type or function differ, every FF / CARRY4 / RAMB / DSP is identical,
   and every cell-level count of every pass before `abc9` is identical. NOT the yosys version (one binary everywhere:
   0.70+186, git 3718f7f13, libexec sha f59c9e5c, repo = test prefix, unchanged since 2026-10-21; release-0046's
   "older yosys" reading was wrong) and NOT the script: ofx's generated script, run with the benches' naming,
   reproduces every bench netlist exactly, cell names included (5 designs x stock and depth recipe, dsp_pipeline
   both ways). The plugins (xilinx_asyncreg: 0 ASYNC_REG on all five; xilinx_dsp_init; clkbufmap_gapfix), the split
   `-run` form, ROM file (identical INIT), sources (sha-identical), defines, clock period (none passed on either side),
   `-flatten`, abc9 flags and memory inference contribute nothing on these designs.
2. **dsp_pipeline (by design, not a bug).** Every rv_mul bench row (sk_cr_dq, sk_full_dq) and rv_big's sk_full use
   `dsp_pipeline`; the shipped default has it off, and no bench ever measured rv_mul's stock netlist on the release
   stack. That is the -22 % on rv_mul below.
3. **Chipdb file (minor, P&R).** The sk_* benches run on build/tmr/chipdb-cal2, the product on the installed tuned
   chipdb (its timing-equal twin). Same netlist and binary: FASM identical on 11 of 12 points; on hft_tick s2 the
   placement is identical but a routing tie falls differently (proven: the installed binary with the cal2 chipdb
   reproduces sk_cr s2), and the Vivado timer reads 112.12 against 116.67 MHz.

What the naming costs: nothing on average, a lot per point. Product naming vs bench naming, Vivado timer, exact
import, release 0046 stack, paired on the seed: **+0.30 % for the bench naming (sd 5.65, t 0.21, n 15)**; per design
rv_soc +4.8, hft_tick +2.3 (bench naming better), rv_big -3.1, rv_mul -2.4 (product naming better), bram 0.0; single
points up to 15 % apart (rv_soc s1 124.2 vs 142.5: the release-0046 product check hit the worst point). A third
naming (`src/<file>`, project-relative) is the best of the three on both designs tried (rv_soc 140.4, hft_tick 119.0
MHz seed means; +2.3 % over the bench naming, t 2.5, n 6): source naming acts as a **synthesis seed** with a spread
of ~6 % on a 3-seed design mean. Inferred: no naming is better in general (signs flip by design); the bench netlists
were not lucky draws, the product's were not unlucky ones overall.

Fix (tested, half committed): `flow/build_openxc7.py --rtl-root DIR` (additive, committed: yosys runs in DIR and
reads the sources relative to it) + `docs/drafts/ofx-rtl-root.patch` (ofx/cli.py passes the deepest directory
holding every source; waits for the release agents). With it **`ofx build` gives the bench netlists exactly and the
bench FASM byte for byte on 11 of the 12 benched points** (rv_mul has no bench run of its stock netlist) (rv_soc / bram = sk_full s1-3, rv_big = sk_cr s1-3, hft_tick =
sk_cr s1 / s3); hft_tick s2 has the same placement but other routes (1674 nets) and imports 4 % lower (112.12 vs
116.67), see "hft_tick s2". The bench side gets the product path by construction through `flow/ofx_netlist.py`
(ofx's own script + synth_redo + the same build_openxc7 yosys stage; reproduces the bench netlists exactly).
Recommendation: apply the draft (product = measured netlists, and the netlist no longer depends on how the paths are
spelled); benches take netlists from `flow/ofx_netlist.py` and run the release stack on the installed tuned chipdb;
synthesis verdicts use >= 2 namings (draws) x 3 seeds.

## Honest baseline: what `ofx build` delivers today (HEAD e75a152 = release 0046 defaults, plain project, Arty A7-35T)
Vivado 2025.2 timer on the exact import (our placement, Vivado routes, `RTE_NET_DELAYS=0`), Fmax excluding ICAPE2,
MHz; rv_soc / bram / rv_big / rv_mul at 5 ns, hft_tick at 4 ns; brackets = refused placements of the import.
`python3 build/bp/tab.py product fixed projrel reported`

| design | product today s1 / s2 / s3 | mean | benches reported (same stack) | mean | product vs reported | with the fix (`--rtl-root`) | mean |
|---|---|---|---|---|---|---|---|
| rv_soc (auto: depth) | 124.21 / 143.29 / 130.02 (9,4,4) | 132.51 | sk_full 142.53 / 138.01 / 134.17 (6,4,2) | 138.24 | -4.1 % | = sk_full (FASM identical) | 138.24 |
| bram (auto: depth) | 152.56 / 152.42 / 150.38 (3,2,3) | 151.78 | sk_full 150.31 / 152.02 / 152.79 (4,5,0) | 151.71 | +0.0 % | = sk_full (FASM identical) | 151.71 |
| rv_big (auto: stock, DSP without dsp_pipeline) | 107.91 / 107.43 / 102.49 (6,2,24) | 105.94 | sk_cr 102.69 / 104.03 / 101.10 (20,1,17) | 102.61 | +3.2 % | = sk_cr (FASM identical) | 102.61 |
| rv_mul (auto: stock, DSP without dsp_pipeline) | 103.91 / 99.70 / 102.56 (24,3,21) | 102.06 | sk_cr_dq 129.40 / 135.19 / 130.34 (2,2,1) (dsp_pipeline netlist) | 131.64 | -22.5 % | 97.30 / 102.48 / 98.77 (15,3,7) (own runs) | 99.51 |
| hft_tick (auto: stock) | 112.47 / 117.66 / 109.25 (17,20,19) | 113.13 | sk_cr 116.04 / 116.67 / 118.61 (10,9,9) | 117.11 | -3.4 % | 116.04 / 112.12 / 118.61 (s2 own run) | 115.59 |

Product today vs reported, paired: -6.4 % mean of the 15 ratios (reported +6.86 % over product, sd 12.7, t 2.09);
without rv_mul (the dsp_pipeline rows) the design means are -4.1 / 0.0 / +3.2 / -3.4 %. So the gains the benches
report for the release stack are what a user gets on average on bram / rv_big / rv_soc / hft_tick, but any single
build is one draw of netlist x seed (here 124-143 MHz on rv_soc); on rv_mul the user gets the stock-DSP netlist,
~22 % below every rv_mul number the benches quote.
Validity: 7 of 15 product imports refuse more placements than their bench pair by > 5 (hft_tick 17-20 against 9-10,
rv_big s1 / s3, rv_mul s1 / s3); restricted to pairs within 5: bench naming +1.72 % (t 0.83, n 8), same reading.
Re-timed with the placement-complete import (xf mode of docs/wip/exact-import-fix.md, 9 runs, names xf_bp_* and
xf_hft_tick_*_r46_ofx_*): the refusals drop to 0-6 and the readings move by at most 2 % (product hft_tick 112.12 /
118.39 / 109.39 = 113.30 against 113.13, rv_big s1 / s3 107.91 / 104.48, rv_mul s1 / s3 104.98 / 102.56; bench-naming
rv_mul s1 / s3 97.30 / 98.77 unchanged): the table stands (`python3 build/bp/tab.py product product_xf fixed fixed_xf`).

## 1. Netlist comparison (bench netlist first; `bash build/bp/cmp_all.sh`)
Features from flow/synth_gap.py stats; "vs first": `==` cell types + parameters + names identical, `=` types +
parameters identical, else cells only in the first / only in this one. rel = bench naming (yosys in the source
directory, bare file names), abs = ofx naming (absolute paths), product = the `ofx build` JSON.

| design | netlist | LUT | LUT1/2/3/4/5/6 | FF | ctrl sets | CARRY4 (chains, cmp, short) | MUXF7/8 | RAMB / DSP | est. worst-50 ns | endpoints > 5 ns | vs first |
|---|---|---|---|---|---|---|---|---|---|---|---|
| rv_soc | bench sk_cr (stock) | 1057 | 0/294/104/141/387/131 | 764 | 61 | 92 (23, 4, 11) | 1/0 | 2 / 0 | 6.18 | 152 | - |
| rv_soc | ofx stock, abs | 1054 | 0/297/95/141/394/127 | 764 | 59 | 92 (23, 4, 11) | 2/1 | 2 / 0 | 6.18 | 163 | 143 / 142 |
| rv_soc | bench sk_full (syn2) | 1087 | 0/298/140/198/301/150 | 764 | 59 | 88 (22, 2, 11) | 0/0 | 2 / 0 | 5.89 | 77 | - |
| rv_soc | ofx depth, rel | 1087 | 0/298/140/198/301/150 | 764 | 59 | 88 (22, 2, 11) | 0/0 | 2 / 0 | 5.89 | 77 | == |
| rv_soc | ofx depth, abs = product (s1, s2) | 1089 | 0/307/119/200/293/170 | 764 | 58 | 90 (22, 4, 10) | 0/0 | 2 / 0 | 5.82 | 110 | 215 / 219 |
| rv_soc | ofx depth, `src/` names (3rd draw) | 1074 | 0/288/124/211/320/131 | 764 | 60 | 87 (21, 2, 10) | 0/0 | 2 / 0 | 5.80 | 115 | 349 / 334 |
| bram | bench sk_cr (stock) | 854 | 0/338/252/219/7/38 | 494 | 1 | 98 (17, 0, 2) | 0/0 | 24 / 0 | 6.20 | 238 | - |
| bram | ofx stock, abs | 854 | (same) | 494 | 1 | 98 | 0/0 | 24 / 0 | 6.20 | 238 | = |
| bram | bench sk_full (syn2) | 845 | 0/338/252/100/8/147 | 494 | 1 | 98 (17, 0, 2) | 0/0 | 24 / 0 | 5.75 | 224 | - |
| bram | ofx depth, rel | 845 | (same) | 494 | 1 | 98 | 0/0 | 24 / 0 | 5.75 | 224 | == |
| bram | ofx depth, abs = product | 847 | 0/340/252/102/6/147 | 494 | 1 | 98 (17, 0, 2) | 0/0 | 24 / 0 | 5.75 | 224 | 2 / 4 |
| rv_mul | bench sk_cr_dq (dsp_pipeline) | 1422 | 0/421/119/201/464/217 | 1011 | 68 | 148 (30, 8, 11) | 0/0 | 2 / 4 | 6.30 | 128 | - |
| rv_mul | qor_bench dq script, rel | 1422 | (same) | 1011 | 68 | 148 | 0/0 | 2 / 4 | 6.30 | 128 | == |
| rv_mul | ofx stock, rel (= fixed product) | 1397 | 0/379/172/146/492/208 | 1073 | 70 | 148 (30, 8, 11) | 0/0 | 2 / 4 | 8.63 | 210 | 454 / 491 |
| rv_mul | ofx stock, abs = product | 1402 | 0/380/172/157/491/202 | 1073 | 70 | 148 (30, 8, 11) | 0/0 | 2 / 4 | 8.63 | 211 | 389 / 431 |
| rv_mul | ofx dsp_pipeline, abs | 1428 | 0/427/122/200/461/218 | 1011 | 67 | 148 (30, 8, 11) | 0/0 | 2 / 4 | 6.21 | 98 | 176 / 182 |
| rv_mul | bench sk_full_dq (dq_syn2) / ofx dq + depth rel | 1425 | 0/389/167/207/415/247 | 1011 | 67 | 144 (29, 6, 11) | 0/0 | 2 / 4 | 5.81 | 71 | == |
| rv_mul | ofx dq + depth, abs | 1417 | 0/383/173/188/429/244 | 1011 | 67 | 144 (29, 6, 11) | 0/0 | 2 / 4 | 5.85 | 73 | 352 / 344 |
| rv_big | bench sk_cr (stock) / ofx stock rel | 1448 | 0/378/186/183/490/211 | 1108 | 70 | 148 (30, 8, 11) | 0/0 | 16 / 4 | 8.63 | 207 | == |
| rv_big | ofx stock, abs = product | 1454 | 0/378/193/186/489/208 | 1108 | 70 | 148 (30, 8, 11) | 0/0 | 16 / 4 | 8.64 | 182 | 197 / 203 |
| rv_big | bench sk_full_dq (dq_syn2) / ofx dq + depth rel | 1458 | 0/396/175/227/414/246 | 1046 | 67 | 143 (28, 6, 10) | 2/1 | 16 / 4 | 5.84 | 74 | == |
| rv_big | ofx dq + depth, abs | 1460 | 0/389/170/249/415/237 | 1046 | 69 | 143 (28, 6, 10) | 2/1 | 16 / 4 | 5.84 | 72 | 333 / 335 |
| hft_tick | bench sk_cr (stock) = sg_base = ofx stock rel | 5102 | 0/1040/981/524/1087/1470 | 4678 | 112 | 459 (115, 88, 26) | 0/0 | 0 / 0 | 5.73 | 1580 | == |
| hft_tick | ofx stock, abs = product (any absolute directory) | 5067 | 0/1014/1017/533/1032/1471 | 4678 | 111 | 459 (115, 88, 26) | 4/2 | 0 / 0 | 5.94 | 1580 | 536 / 507 |
| hft_tick | ofx stock, `src/` names (3rd draw) | 5016 | 0/1006/1006/529/1014/1461 | 4678 | 111 | 459 (115, 88, 26) | 2/0 | 0 / 0 | 5.73 | 1584 | 471 / 387 |

The placement-free depth model does not predict which draw wins (rv_soc: product 5.82 ns worst-50 is the
"shallowest" and the slowest under Vivado; hft_tick: product 5.94 is the deepest and the slowest).

## 2. Cause list (each item checked; effect measured where material)
| item | bench | product (`ofx build`) | same netlist? | Fmax effect |
|---|---|---|---|---|
| yosys binary | toolchain/oss-cad-suite 0.70+186 3718f7f13 | ~/ofx-test/prefix/opt/oss-cad-suite, same libexec binary (sha f59c9e5c) | yes | none |
| bench netlist age | synth/<d>/<key> made 2026-11-05 .. 11-10 by that binary | - | today's rerun of the bench command = bench netlist (== incl. names) on all 5 | none |
| script text | plain `synth_xilinx -flatten -abc9 -arch xc7 -top T` (stock); `x1_cal_syn2` script (depth); SYNTH_DSPQ_ON + xilinx_dsp_qor (dq) | ofx/defaults.synth_script: plugins, `-run begin:map_dsp`, xilinx_asyncreg -xdc, map_dsp with xilinx_dsp_init, `-run coarse:..`, clkbufmap_gapfix | yes, run with the same naming (`==`, all 5 designs x stock / depth / dq + depth) | none |
| xilinx_asyncreg / clkbufmap_gapfix / dsp_init / split `-run` | absent | present | yes (hft_tick each one switched off: `==`; 0 ASYNC_REG on all five) | none |
| depth-recipe files | build/qor/synx/lutlib/{flat200.v, abc_syn2_47cc...abc} | ofx/synth_depth/{lut_flat200.v, abc_depth.abc} | byte-identical files | none |
| **source path in read_verilog** | `read_verilog -sv a.v b.v` in the source dir | absolute paths, yosys run from the ofx root | **no** | draw: +0.30 % mean (t 0.21, n 15), per point up to 15 % |
| dsp_pipeline (rv_mul all rows, rv_big sk_full) | on (`_dq`) | off (shipped default) | no (by design) | rv_mul: product 102.06 vs bench 131.64 MHz (-22.5 %); stock with bench naming 99.51 |
| ROM / firmware (rv_soc, rv_mul, rv_big) | main.hex in the source dir (cwd) | yosys falls back to the source file's directory (no main.hex in the cwd needed: checked) | yes (RAMB INIT identical) | none |
| defines / parameters / clock period to synthesis | none | none | - | none |
| top / constraints | top from top.txt, XDC only to asyncreg (no effect) | the same | - | none |
| place and route: binary | stk binary (sk_*) | installed rel46 binary 8871b225 | FASM identical wherever the chipdb is the same (0046 proofs; hft_tick s2 below) | none |
| place and route: chipdb file | build/tmr/chipdb-cal2 (59914138) | installed tuned 795bcabe (timing-equal twin) | FASM identical on 11 / 12 benched points; hft_tick s2: same placement, other routes (chipdb proven the cause) | hft_tick s2: 112.12 vs 116.67 MHz (-3.9 %) |

### Where it starts (bisect of the naming effect, hft_tick)
Same yosys, same script, two namings: the normalized logs (paths, numeric suffixes and timings stripped;
`bash build/bp/bisect.sh LOG_REL LOG_ABS SRC_DIR`; rv_soc's depth recipe behaves the same) first differ at `3.11 OPT_CLEAN` in the number of unused WIRES removed
(4119 vs 4135, cells 74 = 74), then in which wire name survives a merge (e.g. `$auto$wreduce...` vs
`$hft_tick.v:50$add$..._Y`) and in the order of wreduce's messages. Every cell-level count before ABC9 (removed /
merged / mapped cells of every pass) is identical; the mapped netlists differ only in LUT / MUXF7/8 cells (FF,
CARRY4, control sets within 1). So the logic handed to ABC9 is the same, its object order follows the names, and
ABC's LUT mapping (cut enumeration / area recovery ties) is order-sensitive. No yosys option or pass change is
involved, so there is no "older yosys setting" to restore: the remedy is to make the naming a property of the
project, not of where it lives (`--rtl-root`), and to treat naming as a synthesis seed in measurements.
Absolute paths in two different directories (build/qor/src, ~/bpx/s) give the same cells (types + parameters), so
today's product is not location-dependent among absolute paths; it is the relative-vs-absolute switch that changes
the draw.

### hft_tick s2 (the one point where the fixed product is not the bench run)
Same netlist, same placement (0 of 14080 cells differ), 1674 of 15804 nets routed differently; the product's route
is deterministic (two builds FASM-identical). Chipdb test (`build/bp/hfts2.sh`: ofx's nextpnr command, installed
binary, bench netlist, seed 2): with the installed TUNED chipdb (795bcabe) the FASM = the product's; with the cal2
chipdb of every sk_* run (build/tmr/chipdb-cal2, the "pristine-meta twin" 59914138) the FASM = sk_cr s2. So the
benches and the product also differ in the chipdb FILE: timing-equal by construction (release 0045), but a routing
tie falls differently on this point (inferred: the metadata difference, e.g. the XADC site the product log lists and
the bench log does not). Fix on the bench side: release-stack benches should run on the installed tuned chipdb
($PREFIX/share/nextpnr/himbaechel/xilinx/tuned/chipdb-xc7a50t.bin), not on build/tmr/chipdb-cal2. Vivado on the product
placement: 112.12 MHz (refused 9) against 116.67 (refused 9) for the bench's: the exact import is not
placement-only (LUT pin assignment comes from our routes), so a route-only difference moved the Vivado timer by 3.9 %.
The 0046 FASM proof covered s1 of each design and rv_mul s2 only.

## 3. What this means for earlier verdicts
- Every acceptance number of the placement / routing stack (crp, crit-bel-repair, cal2, router re-route) was paired
  on one netlist draw per design. Their paired DIFFERENCES stay valid as measurements on that draw; whether they
  transfer to another draw was never tested. Product-vs-bench above says the absolute level transfers on average
  (+0.3 %) but not per point.
- Synthesis verdicts (syn2 / auto, sgrtn) compare two netlists = two draws: the recipe effect is confounded with a
  draw spread of ~6 % on a 3-seed design mean (rv_soc 132.5 / 138.2 / 140.4 MHz for three namings of the SAME
  recipe). Effects of that size (syn2 on hft_tick -2.0 %, sgrtn on bram -0.7 % / hft_tick +0.2 %, syn2 on bram +0.7 %)
  are not separable from the draw with one naming. The large ones (syn2 on rv_soc +16 %, dsp_pipeline +12-29 %)
  are well outside it.
- rv_mul: no bench measured what the product ships (stock DSP mapping): 99.5-102.1 MHz against 131.6 quoted.

## 4. The fix and how to land it
- Committed (additive, default unchanged): `flow/build_openxc7.py --rtl-root DIR` (yosys stage runs in DIR, sources
  passed relative to it); `flow/ofx_netlist.py` (bench-side netlist = ofx's script + synth_redo + that yosys stage,
  `--abs` reproduces today's product netlist; `NetlistSet` for place_bench netlist sets).
- Draft for ofx/ (release agents): `docs/drafts/ofx-rtl-root.patch` (ofx/cli.py: `rtl_root_args`, the deepest
  directory holding every source; 2 hunks, applies to HEAD and to today's working tree). Tested in a HEAD copy
  (`build/bp/ofxrel`, linked to ~/ofx-test/prefix): FASM = bench on 11 / 12 benched points, netlists `==` on all 15 builds.
  What a release must check: `install/release_regress.sh` (netlists of every design change once, so stages that
  compare against recorded builds of earlier releases will show differences; on/off pairs inside one run are
  unaffected); `ofx build --incremental` against a reference built before the change (cell names change); `ofx dfx`
  synthesizes elsewhere (not covered by the draft: same draw effect there); projects whose sources live in several
  directories get names relative to their common parent (still independent of the absolute location).
- Instructions: `cd ~/open-dfx-xc7 && git apply docs/drafts/ofx-rtl-root.patch`, then the regression; no install
  change (flow/build_openxc7.py already has the flag).
- Synthesis seed (idea, not measured): since naming is a free synthesis seed, `seeds = N` could also vary the
  naming (e.g. rtl-root vs project root) and keep the best Vivado-correlated result; a measurement would need >= 5
  designs x 3 namings x 3 seeds.

## Resume commands
```bash
cd ~/open-dfx-xc7
python3 build/bp/tab.py product fixed projrel reported          # the tables (Vivado slack.txt of the exact imports)
python3 build/bp/tab.py --pair product fixed                    # paired mean / t (all pairs; refusals within 5)
bash build/bp/cmp_all.sh                                        # netlist comparison tables (build/bp/syn/*)
python3 build/bp/synvar.py hft_tick plain ofx ofx-async_reg     # script variants, bench naming; ABS=1 TAG=_abs for ofx naming
python3 flow/ofx_netlist.py rv_soc --run                        # the product-path netlist (add --abs for today's ofx)
bash build/bp/product.sh build rv_soc:_x 1 2 3                  # ofx build in the HEAD copy (OFX_BP_RTL_ROOT=common|project|off)
python3 build/bp/ofx_exact.py rv_soc_x_s1 5 --run; echo bp_rv_soc_x_s1_p5_exact >> build/bp/vq.names
setsid nohup bash build/bp/vq.sh 2 > build/bp/logs/vq.out 2>&1 < /dev/null &   # Vivado queue (touch build/bp/logs/vq.stop to end)
bash build/bp/fasm_fx.sh                                        # fixed product FASM vs the bench runs
```
Scratch: build/bp/ (scripts, logs, ofxrel = HEAD copy with the draft applied and an experiment switch (derived JSON / FASM deleted
 for disk: rebuild with synvar.py / product.sh),
OFX_BP_RTL_ROOT, syn/ variant netlists). Vivado runs spent: 30 (21 bp_* exact imports, 9 xf re-timings; 2 workers).
