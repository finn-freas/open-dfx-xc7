# WIP: synthesis round 3 (syn3 agent, 2026-11-15)

VERDICT (2026-11-15): with the timing mapping (`synth_depth = "timing"`) our netlists are at or below the depth of
Vivado's netlist on the worst 50 paths of all five designs; none of the listed candidates (compares / equality on
carry, mux trees, share) is on a critical path any more, and the extra LUT after a carry (`reg_next_pc`) is never the
worst path (what-if 0.00 %). What IS on the critical paths: logic ending on a flip-flop's S / R / CE pin
(`mem_do_rinst/S` is the worst path of rv_soc and rv_mul in 3 of 3 product seeds; Vivado's netlist ends it on D).
Prototype `ctl2d` (that set / reset / enable folded back into D, per register, by a pin-aware model; opt-in, script
space, docs/drafts/synth-ctl2d.md) passes the speed rule: Vivado timer, xr imports both sides, 2 namings x 3 seeds,
five designs: mean +2.74 % (sd 4.49, t 3.34, n 30), no design below its baseline (rv_soc +3.5, rv_big dq +5.8,
rv_mul dq +3.2, hft_tick +1.1, bram 0: the rule leaves 15 of the 30 netlists unchanged); on the 15 changed pairs
+5.47 % (t 4.17). Function: every changed netlist proven by register correspondence (strict checker, normalized
gold), firmware lockstep PASS on all CPU variants. Recommendation: adopt as an opt-in on top of the timing mapping
(needs ofx wiring: a second / third yosys run, draft only); NOT a default yet (base is the opt-in timing mapping,
rv_big / rv_mul measured with dsp_pipeline, no breadth designs, not run through `ofx build` itself). The "forced"
form (no keep / accept steps): not adopted (not Vivado-timed; nextpnr screen neutral).

## State (keep current)
- 2026-11-15 ~05:00: DONE. No job of this agent running. Vivado runs: 30 xr imports (xr_syn3_*) + 2 plain imports
  (syn3_rv_{soc,big}_base_s1_exact, a cross-check: identical WNS to their xr_ twins; not used in tables) = 32.
  nextpnr runs: 42 (build/syn3/pnr, routed.json / FASM deleted after export).
- Binaries (recorded at start and checked again at the end, unchanged): yosys libexec f59c9e5c (oss-cad-suite 0.70+186, 3718f7f13; the same
  file in toolchain/ and in the ~/ofx-test/prefix install), yosys-abc d7e07e2d, nextpnr-himbaechel (install) 3f7cea47,
  tuned chipdb 795bcabe. No yosys C++ change in this round: the worktree build/src/yosys-syn3 (branch syn3 from the
  release tree yosys-rel01, e73e0c5b0) exists but is unmodified and not built.
- Scratch: build/syn3/ (not committed). Run names syn3_*.

## 1. Measurement: our netlist against Vivado's netlist of the same RTL

Netlists: ours = `sgrtnw7` (= `[build] synth_depth = "timing"`, the best mapping we have; rv_big with dsp_pipeline:
`dq_sgrtnw7`; rv_mul gets dsp_pipeline automatically as in round 2) and today's `auto` choice for reference (syn2 on
rv_soc / rv_mul, dq_syn2 on rv_big, stock on hft_tick); Vivado = synth_design + opt_design (build/qor/syndepth/vref/,
round 1). Same placement-free model as round 2 (flow/synth_depth.py, 0.5 ns per net), with the predecessor kept per
bit so that each path is traced cell by cell (build/syn3/s3trace.py, build/syn3/meas.py). Registers matched by name
(hft_tick: every public alias of the Q net is tried, which raises the matched count from 8 to 40-50 of 50).

### 1a. Worst 50 flip-flop endpoints, both directions (`python3 build/syn3/meas.py DESIGN RECIPE [--vivado-worst]`)

| design | ours (timing mapping): worst / worst-50 est. ns | Vivado, same registers | ours deeper than Vivado by > 0.3 ns | Vivado's worst 50: Vivado / ours | Vivado deeper than ours |
|---|---|---|---|---|---|
| rv_soc | 4.93 / 4.83 (LUT 3.04, CARRY4 1.48) | 4.75 (LUT 2.92, CARRY4 1.63) | 7 of 49: all "one LUT after the carry chain" on `reg_next_pc` (+0.62 ns) | 4.87 / 4.74 | 8 of 49, LUT after carry on Vivado's side (`reg_op1`, `alu_out_q`: FF>L>C8>L>L against our FF>L>C8>L) |
| rv_mul (dq) | 5.39 / 4.96 | 5.09 | 7 of 49: `reg_next_pc`, LUT after carry (+0.62) | 5.41 / 4.89 (26 matched) | 25 of 26: Vivado's multiplier-sum paths, LUT after carry (+0.65) |
| rv_big (dq) | 5.39 / 4.96 | 5.09 | 7 of 49: `reg_next_pc` (+0.62) | 5.41 / 4.89 | 25 of 26 (as rv_mul) |
| hft_tick | 5.34 / 4.86 | 4.97 (40 matched) | 0 | 4.95 / 4.86 | 0 |
| bram | 5.80 / 5.75 | 5.75 | 0 (identical structure) | 5.75 / 5.75 | 0 |
| rv_soc `auto` (syn2) | 6.07 / 5.89 | 4.56 | 49 of 49: RAM -> 5 LUT (Vivado 3) 41, compare in LUT where Vivado uses carry 2, other 6 | | |
| rv_mul `auto` (syn2) | 6.07 / 5.81 | 4.98 | 41 of 49 (RAM cones 24, LUTs where Vivado has carry 12, other 5) | | |
| hft_tick `auto` (stock) | 5.73 / 5.73 | 4.08 (3 matched) | `pos -> s_drops` CE: 6 LUT + 1 CARRY4 | | |

Reading: with the timing mapping (round 2's opt-in) the placement-free depth of our worst 50 paths is at or below
Vivado's netlist on all five designs. What round 2 listed as still different (compares on carry, the extra LUT after a
carry chain, mux structure) is not on our critical paths any more: the compares that Vivado puts on carry
(`latched_branch`, `decoder_trigger`, `mem_do_rinst`: Vivado FF>L>C4>L>L>L, 4.88) are on carry in ours too
(FF>L>C3>L>L>L, 4.77); hft_tick's `pos_lim -> ok_sell` is the same shape on both sides (FF>L>C8>L>C1, 5.34 / 5.31).
The only class where ours is deeper is `reg_next_pc` (two adders + mux after them, round 2's finding), 7 endpoints,
never the design's worst.

### 1b. What is critical after place and route (Vivado timer of our routed product builds)

Round 2's product builds with the timing mapping (`xf_sh_ofxn_*`, naming a, release-0047 stack, placement-complete
exact import, Vivado routes; paths_noicap.txt) classified against our netlists (`python3 build/syn3/routed.py RUNS
--json NETLIST`): worst 50 distinct endpoints per run, 3 seeds.

| design | worst endpoint per seed | route / logic on the worst-50 (ns) | `reg_next_pc` in the worst 50 | pins of the worst 50 |
|---|---|---|---|---|
| rv_soc | `reg_op1 -> mem_do_rinst/S` in 3 of 3 seeds (4 LUT, route 4.5-4.8 ns, logic 1.1-2.1) | 3.36 / 2.59 | 25 of 150 rows, never in the worst 5 | D 46-49, S 1, CE 0-3 |
| rv_mul (dq) | `pcpi_rs1/rs2 -> mem_do_rinst/S` in 3 of 3 | 3.45 / 2.36 | 6 | D 20-39, CE 10-29, S 1 |
| rv_big (dq) | RAM -> 3 LUT -> `reg_out` (2 seeds), `mem_do_rinst/S` (1) | 3.79 / 2.36 | 7 | CE 9-36, D 14-40, S 0-1 |
| hft_tick | compare -> 2-3 LUT -> CE / R / LUT-RAM WE (n_orders, osh, thb_ram) | 5.77 / 2.01 | - | CE 4-36, R 2-20, S 0-10, WE 8-12 |
| bram | RAM -> 2 LUT -> 8-9 CARRY4 -> `bsum` (= Vivado's own structure) | 2.17 / 4.16 | - | D 50 |

Vivado's reports of these runs give the setup of each flip-flop pin: `Setup_fdre_C_D` +0.03..+0.12, `Setup_fdre_C_CE`
-0.205, `Setup_fdse_C_S` -0.429 ns, so a path that ends on CE costs ~0.31 ns and one on S / R ~0.54 ns more than the
same logic into D (yosys's cells_sim.v specify blocks have the same order: D 0, CE 109, S 404 ps).
Vivado's own netlist ends `mem_do_rinst` on D (CE = 1, R = 0) with the same 4 LUT + 4 CARRY4 logic; ours puts that
logic on the S pin of an FDSE (opt_dff's synchronous-set inference before mapping). Vivado's netlist does use deep
S / R and CE cones elsewhere (rv_soc: 65 S/R pins with 3-4 LUT levels, 39 CE pins with 5), so "never on a control
pin" is not what its netlist shows; the choice is per register.

### 1c. Ranking by expected Fmax gain on the critical paths

What-if on the routed runs above (`python3 build/syn3/routed.py ... --whatif REGEX NS`, and the pin what-if in this
note's resume block): the endpoints of a class get the stated slack back, everything else unchanged, new worst
slack -> Fmax. An upper bound: it assumes the change costs nothing elsewhere.

| candidate | measured difference to Vivado's netlist on our critical paths | what-if Fmax (timing mapping, routed) | rank |
|---|---|---|---|
| F (new): late set / reset / enable back into D where the control pin is the binding late pin | `mem_do_rinst/S` is the worst path of rv_soc and rv_mul in 3 of 3 seeds; Vivado ends it on D | S/R -> D (+0.54): rv_soc +5.8 % (naming a) / +2.7 % (naming b), rv_mul dq +3.1 %, rv_big dq +2.0 %, hft_tick +1.4 / +1.5 %; with CE too (+0.31): hft_tick +2.8 / +3.8 % | 1 (passes the 2 %-on-two-designs bar as an upper bound) |
| d: LUT after a carry chain (`reg_next_pc`) | 7 of 50 model endpoints, +0.62 ns est.; in the routed worst 50 but never the worst 5 | +0.8 ns on every `reg_next_pc` endpoint: 0.00 % on rv_soc / rv_mul / rv_big (all 9 runs) | 2 (no gain until F's paths are gone) |
| a / b: compares and range checks on carry, equality on carry | no deeper path in ours on any of the five designs (the 204 vs 88 / 136 carry-only CARRY4 counts are off the critical paths) | 0 (no endpoint to improve) | - |
| c: mux trees sharing a select | no deeper path attributable to it | 0 | - |
| e: share / alumacc merging on critical paths | `reg_next_pc` is the opposite case (Vivado shares the two adders, we do not); round 2's `share -aggressive` put ALU ops on critical paths | 0 | - |

On the default (`auto`) netlists the same pin what-if gives rv_soc +0.1 / +5.0 % (naming a / b), rv_mul dq +0.9 %,
hft_tick +0.8 / +3.1 %, others 0: there the RAM cones (fixed by the timing mapping) are still the worst paths.
The coordinator's carry-arc figures agree with the model in use (S/DI -> CO 0.50, CI -> CO 0.114, CI -> O 0.33, LUT
0.124 ns); the route per net on these runs is 0.58-0.88 ns on the worst 50 (1b), so one LUT level is worth ~0.7-1.0 ns
after routing, more than any pin setup difference; F only pays where it adds no level.

## 2. Prototype `ctl2d` (opt-in, script space only)

Rule fixed before any speed run (build/syn3/proto.py, s3.py, sel.py):
1. Pass 1 = the timing mapping. Pin-aware model: model arrival + 0 (D), +0.31 (CE), +0.54 (S / R).
2. Select every flip-flop whose binding pin is CE / S / R and lies within 1.0 ns of the design's pin-aware worst
   endpoint (margin chosen from the selection sizes at 0.6 / 0.8 / 1.0 / 1.2 ns, stable from 0.8 on).
3. Pass 2: before synth_xilinx's map_ffs, `dffunmap -srst-only` / `-ce-only` on those flip-flops (selected by Q wire
   name), with `setattr init` = the power-up value the mapped primitive had (an FDSE without INIT comes up 1; without
   this the FDRE would come up 0 and the netlist would differ from power-up). abc9 then maps the set / reset / enable
   into the D cone.
4. Per wire keep check: keep a wire only if its pin-aware figure drops by > 0.05 ns (pass 3 with the kept wires).
5. Accept only if the pin-aware worst does not rise and the worst-50 mean rises by <= 0.05 ns; else keep pass 1.

Result of the rule (`python3 build/syn3/proto.py DESIGN RECIPE`):

| design | selected | kept | accepted netlist | pin-aware worst / worst-50 (ns) |
|---|---|---|---|---|
| rv_soc | `mem_do_rinst` (S) | yes (5.31 -> 4.77) | `sgrtnw7+rv_soc_c10p2` | 5.31 / 4.84 -> 4.93 / 4.83 |
| rv_big dq | `mem_do_rinst` (S) | yes | `dq_sgrtnw7+rv_big_c10p2` | 5.39 / 4.97 -> 5.39 / 5.00 |
| rv_mul dq | `mem_do_rinst` (S) | no (4.69 -> 4.77: its S cone is one LUT shallower than rv_soc's, the D cone gets a level) | base | unchanged |
| hft_tick | 16 S/R + 24 CE wires (osh, ocnt, n_orders, ...) | 28 wires; pass 3 worst 5.93 | base (gate fails: pass 2 5.39 / 5.39, pass 3 5.93 / 5.74 against 5.34 / 5.31) | unchanged |
| bram | nothing | | base | |

Naming b (the same recipe with the RTL read by absolute paths: another ABC draw, as round 2's naming b), rule applied
afresh: rv_soc nothing kept (its `mem_do_rinst` S cone is one LUT shallower in this draw) -> base; rv_big dq kept
(worst-50 4.97 -> 4.95); rv_mul dq kept (`mem_do_rinst`, worst-50 4.97 -> 4.97); hft_tick kept (base pin-aware worst
5.93 / worst-50 5.74 with R / CE pins -> 5.39 / 5.39); bram nothing. So the rule changes the netlist on rv_soc, rv_big
(naming a) and rv_big, rv_mul, hft_tick (naming b); the other five design-namings keep the base netlist (same file).

The "forced" form (pass 2 everywhere something is selected, no keep / accept steps) is screened as a second variant
(`f10`): rv_mul and hft_tick, naming a.

Function (strict checker, flow/synth_timing_equiv.py check_regcorr, HEAD 718a6cd): the flip-flop set and names are
unchanged; the moved flip-flops change type (FDSE -> FDRE with INIT = 1), so the gold side is first normalized
(build/syn3/equiv.py: each such gold FDSE / FDRE becomes an FDRE with R = 0, CE = 1 and a LUT4 = its UNISIM
next-state function S ? 1 : CE ? D : Q in front of D; no pin inversions present).

| pair | result |
|---|---|
| rv_soc c10 vs sgrtnw7 | PROVEN, unbounded (764 registers, 1 normalized; 14 x bits tied 0, the same cells on both sides) |
| rv_soc negative control (normalization without the S term) | not proven (mismatch), as required |
| rv_big dq c10 vs dq_sgrtnw7 | PROVEN (1046 registers, 1 normalized) |
| rv_mul f10 vs sgrtnw7 | PROVEN (1011 registers, 2 normalized) |
| hft_tick f10 vs sgrtnw7 | PROVEN (4678 registers, 520 normalized) |
| rv_big dq bc10, rv_mul bc10, hft_tick bc10 (naming b) vs their naming-b base | PROVEN (1046 / 1011 / 4678 registers; 2 / 1 / 516 normalized) |
| firmware lockstep (flow/retime_check.py sim: 157836 cycles, 11 vectors, every cycle from cycle 1) | rv_soc c10, rv_big c10, rv_mul f10, rv_big bc10, rv_mul bc10: PASS, 0 mismatches |

## 3. Speed

Place and route = today's product: nextpnr with exactly the arguments `ofx build` takes in the release-0047 install
(build/syn3/pnr.py calls ofx.defaults.plan / decide with toolchain = ~/ofx-test/prefix: static placer + placer_tuning,
tuned chipdb, crit_bel_repair, critReroute=3, hardblock-timing, dsp-cascade-place) on the given netlist, through
ofx/npwait.sh, 2 at a time. Sanity: rv_soc base s1 and rv_big dq base s1 reproduce round 2's product numbers exactly
(Vivado WNS -1.434 / 138.20 MHz, same netlist and arguments).

### 3a. Cheap screen: nextpnr's own timer (report.json, tuned chipdb), 3 seeds
| design | pair | MHz per seed | % per seed | mean |
|---|---|---|---|---|
| rv_soc | base -> c10 | 133.53 -> 127.32 ; 129.55 -> 129.13 ; 129.13 -> 129.13 | -4.6 / -0.3 / 0.0 | -1.66 (blind: every run's critical path is `icap_rdwrb -> u_icap/RDWRB`) |
| rv_big dq | base -> c10 | 139.43 -> 143.60 ; 133.99 -> 138.50 ; 138.16 -> 143.00 | +3.0 / +3.4 / +3.5 | +3.29 (base critical endpoint = `mem_do_rinst` SR in 2 of 3) |
| rv_mul dq | base -> f10 (forced) | 133.53 -> 135.78 ; 133.53 -> 135.78 ; 133.53 -> 133.53 | +1.7 / +1.7 / 0.0 | +1.12 (blind: ICAP path) |
| hft_tick | base -> f10 (forced) | 112.73 -> 109.00 ; 109.00 -> 112.32 ; 111.51 -> 113.56 | -3.3 / +3.0 / +1.8 | +0.53 |
| rv_big dq, naming b | bbase -> bc10 | 136.43 -> 140.75 ; 133.80 -> 141.36 ; 128.07 -> 140.92 | +3.2 / +5.7 / +10.0 | +6.29 |
| rv_mul dq, naming b | bbase -> bc10 | 126.97 -> 133.53 ; 126.95 -> 127.32 ; 127.32 -> 129.33 | +5.2 / +0.3 / +1.6 | +2.35 |
| hft_tick, naming b | bbase -> bc10 | 109.13 -> 113.47 ; 112.64 -> 109.78 ; 111.97 -> 111.67 | +4.0 / -2.5 / -0.3 | +0.39 |

nextpnr's report gives only the single worst path, and on rv_soc / rv_mul that is the ICAP path in every run (the
Vivado tables exclude it, `wns_noicap`): the cheap screen cannot see the change there. It was positive where it can
see it (rv_big), so the Vivado check was run for the gated prototype; the forced form stopped here.

### 3b. Vivado timer: exact import, explicit xr on both sides (`flow/exact_lr.py --run`, fresh `xr_syn3_*` names)
`python3 build/syn3/vtab.py base c10 rv_soc base c10 rv_big bbase bc10 rv_big bbase bc10 rv_mul bbase bc10 hft_tick`;
wns_noicap, 5 ns (hft_tick 4 ns).

| design | naming | MHz per seed (base -> ctl2d) | % per seed | mean |
|---|---|---|---|---|
| rv_soc | a | 155.42 -> 150.49 ; 136.78 -> 159.13 ; 142.88 -> 154.15 | -3.2 / +16.3 / +7.9 | +7.02 |
| rv_soc | b | rule keeps the base netlist | 0 / 0 / 0 | 0 |
| rv_big dq | a | 138.20 -> 148.81 ; 141.42 -> 149.86 ; 145.20 -> 151.13 | +7.7 / +6.0 / +4.1 | +5.91 |
| rv_big dq | b | 145.58 -> 142.80 ; 136.80 -> 149.14 ; 132.96 -> 146.54 | -1.9 / +9.0 / +10.2 | +5.77 |
| rv_mul dq | a | rule keeps the base netlist | 0 | 0 |
| rv_mul dq | b | 143.25 -> 151.47 ; 141.30 -> 156.23 ; 141.88 -> 145.96 | +5.7 / +10.6 / +2.9 | +6.39 |
| hft_tick | a | rule keeps the base netlist | 0 | 0 |
| hft_tick | b | 115.14 -> 117.79 ; 113.64 -> 115.02 ; 116.51 -> 120.31 | +2.3 / +1.2 / +3.3 | +2.26 |
| bram | a, b | rule selects nothing | 0 | 0 |
| per design (6 points) | | | | rv_soc +3.51, rv_big +5.84, rv_mul +3.20, hft_tick +1.13, bram 0 |
| all 30 points | | | | **+2.74 % (sd 4.49, t 3.34)**; the 15 changed pairs +5.47 % (sd 5.08, t 4.17) |

Rule check: positive mean, no design below its baseline on its seed mean -> PASS. hft_tick's +1.1 % and rv_mul's
+3.2 % are about the naming spread; rv_big's +5.8 % (5 of 6 seeds up) and rv_soc's +7.0 % on the naming that changes
are larger. With ctl2d the worst routed path of rv_soc / rv_big becomes RAM -> 3 LUT -> `reg_out` (Vivado's own
structure; route 3.4-3.7 ns) in 5 of 6 runs.

Import validity (the coordinator's checks): every xr_syn3 import has `placed N failed 0`, `lr_failed 0`,
verify_place `moved 0`; verify_all `moved 0 unlisted 0 missing 0` on rv_soc and hft_tick (all 6 hft_tick imports:
lr_placed 1000, lr_failed 0, verify_all clean). The 12 rv_big imports show `unlisted 4 missing 4` in verify_all: the
four DSP48E1 cells of the multiplier, printed with `\\` in the UNLISTED lines and `\` in the MISSING lines (a name
escaping gap in the check, since fixed on master); their sites equal place.txt. Those rows were accepted on that manual
check (build/syn3/vcheck.py matches the pairs and compares the sites). None of the 14 netlists has a MUXF7 / MUXF8, so
the F7/F8 import change (commit 10ca76c, made while this queue ran) does not touch these imports.

### What a default (or the ofx option) would still need
1. Wiring: ofx runs yosys, then the pin-aware selection on the netlist, then one or two more yosys runs (as
   `synth_redo`); draft only (docs/drafts/synth-ctl2d.md).
2. The configurations not measured: rv_big / rv_mul without dsp_pipeline (on naming a the rule selects nothing there:
   the DSP paths dominate), the breadth designs (aes, axi_xbar, serv, sha512), the product path through `ofx build`.
3. The keep / accept steps decide with the placement-free model, which disagrees with routing on rv_mul naming a (the
   model says folding `mem_do_rinst` into D adds a level and keeps S, yet that S path is the routed worst in 3 of 3
   product seeds). A routed-delay-aware selection is the obvious next step; not tried.

## Resume
```bash
cd ~/open-dfx-xc7
python3 build/syn3/synth.py sgrtnw7 rv_soc rv_big hft_tick rv_mul bram     # baselines into build/syn3/synth
python3 build/syn3/meas.py rv_soc sgrtnw7 [-v] [--vivado-worst]            # 1a
python3 build/syn3/routed.py /mnt/c/Users/finnf/open-dfx-xc7-vivado/build/exact/xf_sh_ofxn_rv_soc_na_s{1,2,3}_p5_exact \
    --json NETLIST -n 50 [--whatif "reg_next_pc/D" 0.8]                    # 1b / 1c
python3 build/syn3/sel.py summary rv_soc sgrtnw7                           # pin-aware model
python3 build/syn3/proto.py rv_soc sgrtnw7                                 # ctl2d, writes build/syn3/sel/*.txt
python3 build/syn3/equiv.py GOLD.json GATE.json build/syn3/eq/NAME [--negctl]
python3 build/syn3/proto.py rv_big "dq_sgrtnw7@b"                         # naming b (recipes R@b, absolute RTL paths)
bash build/syn3/runjobs.sh build/syn3/jobs1.txt                            # nextpnr screen (2 workers, npwait; jobs2.txt = naming b)
python3 build/syn3/tab.py base c10 rv_soc rv_big; python3 build/syn3/tab.py bbase bc10 rv_big rv_mul hft_tick
bash build/syn3/export.sh syn3_rv_soc_c10_s1                               # exact_src --mode xr --from the run dir
RTE_ANY_SLOT=1 python3 flow/exact_lr.py --run syn3_rv_soc_c10_s1_exact     # explicit xr import -> xr_syn3_..._exact
python3 build/syn3/vcheck.py xr_syn3_rv_soc_c10_s1_exact                   # failed 0, lr_failed 0, verify_all
python3 build/syn3/vtab.py base c10 rv_soc bbase bc10 rv_mul               # Vivado table
```
Netlists of every table row: build/syn3/netlists.txt. Lockstep results: build/syn3/lock/result*.json; proofs:
build/syn3/eq/*/result.json.
