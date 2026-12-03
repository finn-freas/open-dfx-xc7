# WIP: the remaining synthesis gap against Vivado's netlist (synth-gap agent, 2026-11-11)

ROUND 2 VERDICT (2026-11-11 evening, round-2 agent; section 7): `sgrtnw7` (sgrtn with 700 ps per net) is wired into
ofx as the OPT-IN value `[build] synth_depth = "timing"`; the default (`"auto"`) is UNCHANGED. On the bench (one
source naming, cal2 stack c2_all2, old exact import) sgrtnw7 gains on eight of nine designs (+8.2 %, t 5.0, n 30;
gated +10.3 %, t 5.7, n 24) and bram stays below at n = 6 (-0.31 %, sd 0.37, t -2.0; sgrtn -0.41 %, t -0.55). But
through `ofx build` itself on the release-0047 stack (placement-complete xf import, 2 source namings x 3 seeds, paired
against today's `auto`) the gain shrinks to rv_soc +9.9 % (t 2.3), rv_mul +5.3 % (t 3.6), hft_tick +0.5 %, and rv_big
is BELOW (-1.3 %, t -0.9), bram forced -0.2 %: the acceptance rule (no design below baseline on its seed mean) fails
on the product, and the depth-model gate built for bram (keep the old mapping unless the model's worst-50 arrival
drops by > 0.05 ns) does not catch rv_big (model -0.13 ns). With dsp_pipeline on: rv_mul +14.9 %, rv_big +10.0 %
(t 9 / 45, n 3). The release stack (crp + repair + re-route) absorbs most of what the timing mapping gave on hft_tick
and rv_big (bench naming on the 0046 stack: hft_tick -2.3 %, rv_big -0.0 %). Function: unbounded proofs against the
stock netlist (strict checker, register correspondence) on every product netlist the option makes for the five
designs and for aes / serv / sha512; axi_xbar simulated, not proven (it removes 24 of 3021 flip-flops, so register
correspondence does not apply; strict miter undecided, 20 cycles bounded + 102400 random 500-cycle sequences clean); firmware lockstep and the 438-register hft_tick bench PASS. What a default needs:
section 7, "What a default still needs".

VERDICT (round 1): the remaining synthesis gap on the CPUs was two things in ABC's use, both fixable in script space: (1) ABC
never sees the block RAM clock-to-out, so the cone behind the RAM is mapped 5 LUT deep where Vivado has 3; (2) `&if`
area recovery relaxes every cone up to the global critical delay. Recipe `sgrtn` (syn2 script without `&scorr;
&sweep`, `&if -t`, `abc9 -maxlut 6`, a 2150 ps delay box on every block RAM data output during abc9) closes the
placement-free depth gap to Vivado's netlist on all five designs and, under Vivado's own P&R, puts rv_soc ABOVE
Vivado's full flow (180.7 against 171.0 MHz, one run). Vivado timer, exact import of the cal2 stack, 3 seeds paired
against the current default recipe: rv_soc +8.1 %, rv_mul (dsp_pipeline) +11.7 %, rv_big +2.2 % (with
dsp_pipeline: +16.6 % over dq_syn2), hft_tick +0.2 %, bram -0.7 %: mean +4.29 % (sd 5.75, t 2.89, n 15) but bram
is below its baseline on the seed mean (+0.4 / -1.7 / -0.9, t -1.2), so it FAILS the acceptance rule as written and
is NOT wired into ofx (draft `docs/drafts/ofx-synth-timing.patch`, `synth_depth = "timing"`, applies to HEAD).
Breadth (QoR suite, stock mapping as control, Vivado timer, 3 seeds): aes +11.4 %, axi_xbar +26.0 %, serv +13.2 %,
sha512 +3.8 % (mean +13.6 %, t 4.9, n 12; syn2 had serv -6.2 % and sha512 -3.3 % there). Over all nine designs:
mean +8.43 %, sd 8.89, t 4.93, n 27, bram the only design below (-0.7 %).
Function: ABC `&verify` equivalent in every log, lockstep PASS on rv_soc / rv_mul / rv_big (both forms), bram
sequential proof PROVEN, hft_tick strengthened gate-level bench PASS on three stimuli. Why syn2 hurt hft_tick: not
packability (fewer LUTs, fewer slices, same control sets); on the cal2 stack it no longer hurts (+2.7 %, 3 seeds);
the loss was specific to the cb_all2 placer, and the relaxation wall (cause 2) is the measured difference, see "3".
Next candidate (not yet a full round): `sgrtnw7` (sgrtn with `-W 700`, 2-5 % fewer LUTs, same depth model):
hft_tick +6.6 % over stock (t 3.0, 3 seeds) against sgrtn's +0.2 %; bram's netlist = sgrtn's, so bram is expected
to behave as above (inferred).

## State (keep current)
- Round 2, 2026-11-11 ~20:10: DONE. The two proofs then in the heavy.lock queue finished the same evening (read
  2026-11-15): proofs4.sh (absolute-naming breadth: serv, aes PROVEN by register correspondence; axi_xbar naming b
  SIMULATED, NOT PROVEN) and proofs5.sh (axi_xbar rtl-root, strict miter, $print cells stripped: PROVEN).
  Committed: `synth_depth = "timing"` opt-in (ofx/defaults.py, ofx/synth_depth/{abc_timing.abc, ramdly_*}),
  docs/ofx.md row, flow/synth_gap.py recipe sgrtnw10, this note (the round-1 draft docs/drafts/ofx-synth-timing.patch,
  sgrtn at 450 ps, is superseded by the opt-in). The `auto` gate draft is
  docs/drafts/ofx-synth-timing-auto.patch (tested in build/sgsh/ofxn, not applied). No release regression run (default
  unchanged). Vivado runs this round: 24 bench exact (sgrtnw7 on rv_soc, rv_mul, rv_big x2, bram s1-6; syn2 and sgrtn bram s4-6), 12 breadth placedx, 6 W1000, 12 xf
  doubtful pairs, 15 release-stack bench (sh_cr_*), 72 product xf imports = 141.
- Round 1, 15:00 DONE. All measurements finished; no job of this agent running. ofx tree untouched by this agent (my
  uncommitted hunks of 11:30-14:10 in ofx/defaults.py were removed again by a targeted script, the crit_bel_repair
  agent's hunks kept; HEAD never had them). Vivado runs spent: 36 exact imports (sgrtn + controls), 5 column-5 runs,
  15 breadth placedx, 6 optional hft_tick (syn2, sgrtnw7) = 62.

## 1. Where the gap is (measured)

Netlists: Vivado = synth_design + opt_design of the same RTL (build/syndepth/<d>/netlist.v, existing); ours = the
`syn2` recipe (rv_mul / rv_big with the DSP pipeline, i.e. what `synth_depth = "auto"` builds with dsp_pipeline).
Depth figures are the placement-free model of flow/synth_depth.py (one figure per cell arc, 0.5 ns per net, block
RAM clock-to-out 2.454 ns): a ranking model, not an Fmax. "Worst 50" = our 50 worst endpoints by that model, each
matched by register name to the same register in Vivado's netlist (49-50 of 50 matched on every design except
hft_tick syn2, 18 of 50: counter names differ).

### Per design, on OUR worst endpoints (`python3 flow/synth_gap.py paths --recipe syn2`)

| design | ours (syn2): levels / LUT / CARRY4, est. ns | Vivado, same endpoints | what Vivado does differently | worst path under Vivado's P&R of our syn2 netlist (column D) |
|---|---|---|---|---|
| rv_soc | 5.33 / 4.80 / 0.53, 5.89 | 3.94 / 3.12 / 0.82, 4.60 | `reg_out[*]` behind the block RAM: 3 LUT against our 5 (38 of our 50 start at the RAM); FF cones may go deeper instead (Vivado's FF -> carry paths to reg_out: 3 LUT + 8 CARRY4, 4.93 est.); 9 of 50 endpoints on CE / R pins (ours 1) | FF -> 8 lv to an S pin (-1.12 ns), then RAM -> 4-5 LUT (logic 2.95-3.07 ns) |
| rv_mul | 5.16 / 4.65 / 0.51, 5.82 | 8.08 / 3.29 / 4.80, 5.00 | same `reg_out` cone: RAM -> 3 LUT against 5; Vivado's deepest are the multiplier sum (rd_reg -> 4 LUT + 11-12 CARRY4, 5.87-5.98 est.) | RAM -> 5 LUT on all of the 20 worst (logic 3.07 ns, route 3.4-3.6 ns) |
| rv_big (dq_syn2) | 5.16 / 4.67 / 0.49, 5.85 | 8.08 / 3.35 / 4.73, 5.05 | as rv_mul; plus Vivado's synthesis replicates `u_cpu.mem_addr` 56 times (the address fans out to 16 RAMB36) | RAM -> 5 LUT |
| bram | 9.64 / 1.00 / 8.64, 5.75 | identical | nothing on the worst paths: 1 LUT + 9 CARRY4 on both sides; D's worst-path logic 4.23 ns against Vivado alone 4.22 ns | route + clock skew (single runs: D/V 93.5 % is P&R) |
| hft_tick | 7.78 / 3.67 / 4.11, 5.24 (18 matched) | 9.00 / 3.22 / 5.78, 4.98 | compares on carry chains (204 carry-only CARRY4 against our 88); 1530 of our endpoints over 5 ns est. against Vivado's 8 | FF -> LUT RAM WE / FF R: logic 1.95 ns, route 4.6 ns (high-fanout nets; also the limit in our own P&R: 7.0-7.6 ns route on the worst exact-import paths) |

### Whole-netlist features (`python3 flow/synth_gap.py stats --recipes base syn2 sgrtn`)

| design | netlist | LUT | LUT1/2/3/4/5/6 | LUT<=5 in / greedy LUT6_2 pairs | FF | FF with CE / SR | control sets | CARRY4 (chains, carry-only, chains <= 2) | MUXF7/8 | fanout >= 16 / >= 64 / max | est. worst-50 ns | endpoints > 5 ns |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| rv_soc | Vivado | 1106 | 38/156/131/215/213/353 | 753 / 228 | 771 | 613 / 213 | 39 | 63 (11, 11, 0) | 0/0 | 92 / 9 / 142 | 4.87 | 2 |
| rv_soc | base | 1057 | 0/294/104/141/387/131 | 926 / 230 | 764 | 554 / 249 | 61 | 92 (23, 4, 11) | 1/0 | 65 / 8 / 128 | 6.18 | 152 |
| rv_soc | syn2 | 1087 | 0/298/140/198/301/150 | 937 / 263 | 764 | 566 / 225 | 59 | 88 (22, 2, 11) | 0/0 | 69 / 7 / 77 | 5.89 | 77 |
| rv_soc | sgrtn | 1108 | 0/271/92/232/321/192 | 916 / 279 | 764 | 618 / 256 | 65 | 89 (22, 3, 11) | 0/0 | 72 / 9 / 144 | 4.83 | 0 |
| rv_mul | Vivado | 1597 | 167/257/171/257/291/454 | 1143 / 374 | 1018 | 782 / 314 | 45 | 123 (18, 19, 0) | 0/0 | 143 / 10 / 156 | 5.41 | 42 |
| rv_mul | base | 1422 | 0/421/119/201/464/217 | 1205 / 267 | 1011 | 690 / 349 | 68 | 148 (30, 8, 11) | 0/0 | 83 / 10 / 140 | 6.30 | 128 |
| rv_mul | syn2 | 1425 | 0/389/167/207/415/247 | 1178 / 308 | 1011 | 696 / 317 | 67 | 144 (29, 6, 11) | 0/0 | 97 / 10 / 176 | 5.81 | 71 |
| rv_mul | sgrtn | 1418 | 0/348/132/260/376/302 | 1116 / 318 | 1011 | 757 / 328 | 73 | 145 (29, 7, 11) | 0/0 | 103 / 11 / 184 | 5.04 | 23 |
| rv_big | Vivado | 1694 | 167/273/200/257/291/506 | 1188 / 394 | 1098 | 862 / 314 | 46 | 123 (18, 19, 0) | 0/0 | 142 / 14 / 156 | 5.41 | 42 |
| rv_big | dq | 1463 | 0/416/134/234/429/250 | 1213 / 296 | 1046 | 692 / 317 | 66 | 148 (30, 8, 11) | 0/0 | 103 / 11 / 173 | 6.24 | 131 |
| rv_big | dq_syn2 | 1458 | 0/396/175/227/414/246 | 1212 / 308 | 1046 | 699 / 317 | 67 | 143 (28, 6, 10) | 2/1 | 109 / 10 / 175 | 5.84 | 74 |
| rv_big | dq_sgrtn | 1474 | 0/388/138/300/379/269 | 1205 / 333 | 1046 | 792 / 359 | 73 | 145 (29, 7, 11) | 0/0 | 127 / 12 / 154 | 5.04 | 23 |
| bram | Vivado | 945 | 10/371/261/40/13/250 | 695 / 310 | 509 | 0 / 0 | 1 | 80 (10, 0, 0) | 0/0 | 36 / 0 / 26 | 5.75 | 224 |
| bram | syn2 | 845 | 0/338/252/100/8/147 | 698 / 306 | 494 | 0 / 0 | 1 | 98 (17, 0, 2) | 0/0 | 36 / 1 / 64 | 5.75 | 224 |
| bram | sgrtn | 845 | (= syn2) | 698 / 307 | 494 | 0 / 0 | 1 | 98 (17, 0, 2) | 0/0 | 36 / 1 / 64 | 5.75 | 224 |
| hft_tick | Vivado | 5702 | 161/906/619/1906/1100/1010 | 4692 / 1858 | 4670 | 2162 / 782 | 101 | 492 (100, 204, 4) | 0/0 | 274 / 83 / 594 | 4.95 | 8 |
| hft_tick | base | 5102 | 0/1040/981/524/1087/1470 | 3632 / 1230 | 4678 | 1786 / 831 | 112 | 459 (115, 88, 26) | 0/0 | 249 / 78 / 617 | 5.73 | 1580 |
| hft_tick | syn2 | 4899 | 0/1011/1043/738/1143/964 | 3935 / 1201 | 4678 | 1784 / 831 | 111 | 459 (115, 88, 26) | 8/4 | 212 / 76 / 618 | 5.18 | 1530 |
| hft_tick | sgrtn | 5328 | 0/917/929/951/1264/1267 | 4061 / 1303 | 4678 | 2069 / 866 | 120 | 459 (115, 136, 26) | 0/0 | 262 / 90 / 617 | 4.86 | 8 |

Other measured items:
- Block RAM / DSP: no output register on any of the 44 block RAMs on either side; DSP48E1 of the 33x33 multiplier:
  Vivado MREG on 3 and PREG on 2 with the partial-product sum in fabric; ours (dq) AREG / BREG on 4, PREG on 2.
- Registers: FF counts within 1 % except rv_big (Vivado 1098 = 1042 + 56 `_rep` copies of `u_cpu.mem_addr`, the
  only synthesis-time replication in the five netlists). No retiming (every Vivado register maps to an RTL name).
- FSM: Vivado leaves `cpu_state` as written and keeps `mem_wordsize` binary; yosys recodes `mem_wordsize` one-hot.
  Recipe `sgfn` (syn2 with `fsm_encoding none` on every wire): rv_soc worst-50 5.83 against 5.89 ns est., rv_mul 5.82
  against 5.81, hft_tick identical: the recoding costs no depth (coordinator's hypothesis 7: no).
- MUXF7 / F8: Vivado's synthesis uses none on all five designs (hypothesis 3: the recipes that let ABC use LUT7 /
  LUT8 put MUXF7 / F8 on the RAM paths; `-maxlut 6` is part of the finalist).

### The largest causes (in this order)
1. Block RAM arrival. ABC does not see the 2.45 ns block RAM clock-to-out (docs/wip/synthesis-depth.md: the
   arrival times written with `abc9.xaiger 1` do not reach the mapper), so the RAM cones are mapped like FF cones:
   5 LUT levels where Vivado has 3. It is the worst path of all three CPUs under Vivado's own P&R of our netlist.
   It is a cut choice on the same structure, not missing restructuring: with the arrival visible (delay box) ABC
   finds Vivado's 3 levels on rv_soc, rv_mul, rv_big (coordinator's hypothesis 1: cuts, not structure, here).
2. Area recovery relaxes every cone to the global critical delay. `&if` area recovery uses one required time for
   all outputs (the maximum arrival); with the RAM arrival visible that maximum grows by 2.15 ns and every FF cone
   is relaxed to 6-7 levels (why `syn2rc` / `syn2rc13` lost in docs/wip/synthesis-depth.md). Even without it,
   `syn2` leaves a wall of near-critical cones: hft_tick 1530 endpoints over 5 ns est. against Vivado's 8, serv
   1990 over 4 ns against base 1401 (coordinator's hypothesis 6).
3. Second-order, left after 1 and 2 (`build/sgap/worse.py <design> sgrtn 4.5`): an extra LUT after a carry chain on
   `reg_next_pc` (15 endpoints, +0.62 ns est.: Vivado merges `pc + 4` / `pc + imm` into one adder with the select on
   the operands; yosys keeps two adders and a mux after them) and on the multiplier sum -> `reg_out` (rv_mul, +0.65
   ns est.); control sets +36-62 % on the CPUs (59-73 against 39-46); fewer compares on carry chains (hft_tick 88 /
   136 against 204); short chains (10-26 of <= 2 CARRY4, Vivado 0-4).

## 2. What was tried (yosys / ABC script space)

Recipes in flow/synth_gap.py (registered into flow/synth_depth.py's RECIPES; all opt-in). Offline model columns:
`python3 flow/synth_gap.py depth --designs ... --recipes ...`.

| recipe | change against syn2 | offline (worst-50 est. ns, endpoints > 5 ns, LUT) | verdict |
|---|---|---|---|
| sgt | `&if -t` | rv_soc 5.23 / 29 / +3 %, 63 MUXF; rv_mul 5.45 / 37; hft_tick LUT +19 %, 635 MUXF | MUXF7/8 on the RAM paths; not timed |
| sgrt / sgrt13 | delay box 2150 / 1300 ps + `-t`, no `&scorr; &sweep` | rv_soc 4.85 / 16, rv_mul 5.01 / 24; MUXF 100-163; hft_tick 1329 MUXF, LUT +43 % | MUXF; not timed |
| sgtn | `-t`, `-maxlut 6` | rv_soc 5.25 / 29; rv_mul 5.55 / 37 (RAM cones still 5 LUT); hft_tick 5.73 (a 6-LUT path to an R pin) | no |
| **sgrtn** | box 2150 + `-t` + `-maxlut 6`, no `&scorr; &sweep` | rv_soc 4.83 / 0 (Vivado 4.87 / 2), rv_mul 5.04 / 23 (5.41 / 42), rv_big 5.04 / 23, hft_tick 4.86 / 8 (4.95 / 8), bram = syn2; LUT +1.9 / -0.5 / +1.1 / +8.8 / 0 % | **finalist** |
| sgrt13n | as sgrtn with 1300 ps | rv_soc = sgrtn; rv_mul 4.95 / 15 | not timed (sgrtn first) |
| sgrtnw7 | sgrtn with `-W 700` (a level costs ~0.9 ns in our P&R) | same depth, LUT -1.7 % (rv_soc), -4.9 % (hft_tick) | cal2 screen: rv_soc -2.2, rv_mul -0.6, hft_tick +10.9 % against sgrtn; Vivado for hft_tick queued |
| sgfn | syn2 with FSM recoding off | = syn2 (see 1) | no |
| sgrtns | sgrtn + `share -aggressive` after coarse (operand muxing, hypothesis 1 / reg_next_pc) | rv_mul 6.89 / 228, worst 7.37 (shares the ALU ops onto critical paths) | rejected offline |
| sgrtk | sgrtn with the box as a black box (keeps `&scorr; &sweep`) | bram = syn2 exactly, but rv_soc 4.94 / 5 (a 6.02 ns path), rv_mul 5.15, hft_tick 5.73 | rejected offline: with `-t`, `&scorr; &sweep` cost depth |

Cal2 screen (nextpnr's own timer, `c2_all2` stack, `python3 build/sgap/tab.py CTL VAR`):

| pair | design: % per seed (mean) |
|---|---|
| sgrtn vs syn2 | rv_soc +7.1 / +1.0 / +13.2 (+7.1); rv_mul +4.6 / +4.7 / +8.2 (+5.8); bram +4.3 / +2.2 / +0.9 (+2.5) |
| sgrtn vs base | hft_tick +9.7 / -6.0 / +0.8 (+1.5); rv_big +2.3 / +2.8 / +0.2 (+1.8) |
| dq_sgrtn vs dq_syn2 | rv_big +12.5 / -0.4 / -0.0 (+4.0) |
| syn2 vs base | hft_tick +17.1 / +16.1 / +4.9 (+12.7) |

The cal2 timer got the sign of bram wrong (+2.5 % against Vivado's -0.7 %) and is weak on hft_tick (syn2 +12.7 %
here against -2.0 % on Vivado's timer with the cb_all2 placer): screening only.

## 3. Why syn2 hurt hft_tick (and rv_mul under Vivado's P&R) with logic delay unchanged

Hypothesis tested: more LUTs or worse packability. Measured on hft_tick, base -> syn2: LUT cells 5102 -> 4899
(-4.0 %), greedy LUT6_2 pairs 1230 -> 1201, FF unchanged, control sets 112 -> 111, nets with fanout >= 16 249 -> 212,
occupied slices in the cb_all2 placements 2216 / 2362 / 2258 -> 2160 / 2110 / 2276 (mean -4.3 %). Packability is
not worse: hypothesis rejected (measured).

On the cal2 stack (section 4c) syn2 does not hurt hft_tick any more: +2.7 % over stock (3 seeds), against -2.0 %
with the cb_all2 placer (synth-depth-adopt agent). So the earlier loss was an interaction with that placer, not a
property of the netlist alone (measured on two different placers, one Vivado series each).

What does change is the depth distribution: syn2 lowers the worst endpoints (worst-50 est. 5.73 -> 5.18 ns) but
area recovery pulls many more cones up to the global required time (endpoints over 4 ns est. 2704 -> 2770; serv,
which loses with syn2 too: 1401 -> 1990). With `&if -t` (sgrtn) the same counts are 1516 (hft_tick) and 229 (serv),
and serv turns from -8.9 % (syn2) into +8.9 % on the nextpnr timer of the breadth screen. Under Vivado's timer
sgrtn takes hft_tick from syn2's -2.0 % (cb_all2 placer, earlier agent) to +0.2 % (cal2 placer, this note; the two
placers differ, so this is not a clean pair). Reading (inferred, not proven): the loss came from the relaxation wall
(many near-critical paths compete for placement), not from packing. rv_mul under Vivado's P&R (D 147.5 against
C 159.2): the worst paths have the same logic delay (3.07 against 2.95-3.20 ns) and 0.5 ns more route; these are
single Vivado runs each (Vivado P&R moves 3-5 %; bram's two nearly identical netlists differ by 2.8 % in column 5
below), so that one is not separable from noise.

hft_tick's real limit in both P&R flows is route on high-fanout nets (worst exact-import paths: logic 1.3-2.1 ns,
route 7.0-7.6 ns at a 4 ns clock), not synthesis depth.

## 4. Vivado timer, exact import (cal2 stack `c2_all2`, our placement, Vivado routes), paired on the seed

`python3 build/sgap/vtab.py CTL VAR [designs]`; control = the current default recipe built on the same stack
(`auto`: syn2 on rv_soc / bram / rv_mul with dsp_pipeline; stock on hft_tick and rv_big without dsp_pipeline).
Names `<d>_p<per>_sg_<recipe>_s<seed>_exact` in C:\Users\finnf\open-dfx-xc7-vivado\build\exact.

| design | control | control s1 / s2 / s3 MHz | sgrtn s1 / s2 / s3 MHz | % per seed | seed mean | place_cell failed (ctl / var) |
|---|---|---|---|---|---|---|
| rv_soc | syn2 | 135.91 / 136.15 / 133.65 | 153.80 / 149.03 / 135.83 | +13.2 / +9.5 / +1.6 | +8.1 | 6,4,2 / 4,5,3 |
| rv_mul | syn2 (dq) | 131.25 / 130.11 / 133.46 | 141.56 / 148.06 / 151.35 | +7.9 / +13.8 / +13.4 | +11.7 | 3,2,2 / 0,2,1 |
| bram | syn2 | 151.19 / 153.59 / 151.58 | 151.86 / 150.94 / 150.26 | +0.4 / -1.7 / -0.9 | **-0.7** | 4,5,0 / 0,4,0 |
| hft_tick | base | 107.94 / 110.28 / 116.39 | 105.47 / 114.06 / 115.82 | -2.3 / +3.4 / -0.5 | +0.2 | 10,9,9 / 0,1,1 |
| rv_big | base | 102.69 / 101.86 / 98.84 | 106.73 / 103.55 / 99.69 | +3.9 / +1.7 / +0.9 | +2.2 | 20,1,17 / 4,23,6 |
| all 15 | | | | mean +4.29 %, sd 5.75, t 2.89, n 15 | worst design -0.7 | |
| rv_big with dsp_pipeline | dq_syn2 | 124.29 / 124.46 / 125.44 | 150.90 / 149.30 / 135.92 | +21.4 / +20.0 / +8.4 | +16.6 (t 4.0) | 8,5,7 / 5,2,1 |

Validity: every import rc 0; place_cell refusals are small and comparable except rv_big s2 (23 refused cells in the
variant against 1; that pair is +1.7 %) and hft_tick (the controls refuse 9-10 cells, the variants 0-1). bram's
netlists differ in 24 non-critical endpoints only (`build/sgap/ep_diff.py bram syn2 sgrtn`: 469 identical, 24
deeper by up to 1.03 ns, none of them within 1 ns of the critical delay); the -0.7 % is inside the noise of a
pair (t -1.2), but the rule is "no design below its baseline on the seed mean", so it fails.

### 4a. Column 5: Vivado places and routes the new netlist (vref, one run each)

| design | Vivado alone (V) | Vivado P&R of our default netlist (C) | ... of the syn2 netlist (D) | ... of the sgrtn netlist | sgrtn / V | worst path (sgrtn) |
|---|---|---|---|---|---|---|
| rv_soc | 171.00 | 148.81 | 163.35 | **180.73** | 105.7 % | RAM -> 3 LUT (logic 2.83 ns, = Vivado's own structure) |
| rv_mul | 172.35 | 159.18 (dq) | 147.45 | 161.32 | 93.6 % | RAM -> 3 LUT (logic 2.83 ns, route 3.21 ns) |
| rv_big | 178.73 | 110.89 (dq 145.86) | 151.77 (dq_syn2) | 175.10 (dq_sgrtn) | 98.0 % | DSP P -> fabric (logic 3.01 ns) |
| bram | 173.73 | 164.07 | 162.50 | 157.95 | 90.9 % | RAM -> 1 LUT + 9 CARRY4 (logic 4.38 ns) |
| hft_tick | 142.27 | 132.00 | 138.48 | 138.99 | 97.7 % | FF -> FF R (logic 2.18, route 4.50 ns) |

Single Vivado P&R runs (3-5 % noise; bram's syn2 / sgrtn netlists are nearly identical and read 162.5 / 158.0).

### 4b. Breadth (QoR suite, plain suite flow, Vivado timer placedx, sa_base = stock mapping)
`python3 build/sgap/stab.py sg_sgrtn x1calsyn2` (nextpnr-xilinx suite flow, not the cal2 stack; Vivado imports our
placement, "missed" = cells Vivado did not take from it):

| design | sa_base s1 / s2 / s3 MHz | sgrtn s1 / s2 / s3 MHz | % per seed | seed mean | missed (ctl / var) | syn2 s1 (earlier) |
|---|---|---|---|---|---|---|
| aes | 60.28 / 63.44 / 64.04 | 72.30 / 70.94 / 65.58 | +19.9 / +11.8 / +2.4 | +11.4 | 75,75,75 / 0,0,0 | +15.8 |
| axi_xbar | 80.81 / 80.94 / 77.97 | 105.04 / 97.17 / 99.86 | +30.0 / +20.1 / +28.1 | +26.0 | 3,3,3 / 0,0,0 | +20.2 |
| serv | 93.22 / 98.34 / 95.80 | 107.83 / 110.10 / 107.34 | +15.7 / +12.0 / +12.0 | +13.2 | 53,52,51 / 5,2,7 | -6.2 |
| sha512 | 51.30 / 51.72 / 53.12 | 53.14 / 55.67 / 53.23 | +3.6 / +7.6 / +0.2 | +3.8 | 0,1,0 / 1,1,0 | -3.3 |
| all 12 | | | mean +13.62 %, sd 9.60, t 4.91, n 12 | worst +3.8 | | |

Validity: the aes and serv controls have 51-75 cells Vivado did not take from our placement (the variants 0-7); those
two controls are therefore partly Vivado-placed. nextpnr's timer on the same runs: aes -0.7, axi_xbar +18.3, serv
+8.9, sha512 -6.4 % (the suite flow's nextpnr timer is weak evidence, docs/wip/synth-depth-adopt.md).
LUT cells: aes +20.7 %, axi_xbar -3.9 %, serv -3.6 %, sha512 +5.2 % against stock.

### 4c. hft_tick on the cal2 stack, the two follow-ups (3 seeds each, same controls)

| pair | % per seed | seed mean |
|---|---|---|
| syn2 vs base | +1.9 / +6.7 / -0.3 | +2.7 (t 1.3) |
| sgrtnw7 vs base | +10.2 / +6.9 / +2.6 | +6.6 (t 3.0) |
| sgrtn vs syn2 | -4.1 / -3.0 / -0.2 | -2.4 |

(place_cell refusals: base 10 / 9 / 9, syn2 14 / 13 / 13, sgrtnw7 6 / 0 / 1.)

## 5. Function
- ABC `&verify`: "Networks are equivalent" in the yosys log of every sgrtn / dq_sgrtn netlist (rv_soc, rv_mul,
  rv_big x2, bram, hft_tick) and of the five ofx-script netlists (build/sgap/ofx_chk).
- Every cell other than LUT / MUXF7/8 / CARRY4 identical in type and parameters to the stock netlist on all five
  designs (RAMB parameters included: the delay-box wrapper leaves them as they were).
- Lockstep firmware simulation against the plain default netlist (157836 cycles, 11 vectors, 0 mismatches):
  rv_soc sgrtn, rv_mul sgrtn, rv_big dq_sgrtn, rv_big sgrtn (build/sgap/sim/<recipe>/<design>/sim.log).
- bram: sequential miter against the default netlist, ABC dprove PROVEN (build/qor/syndepth/equiv/bram/sgrtn_norm).
- hft_tick: gate-level bench strengthened (build/sgap/hftsim/run.sh): every public register vector of the netlist
  whose bits are all flip-flop outputs (438 vectors, 5555 bits) is compared with the RTL register of the same name
  every cycle, on top of the old output lockstep and testbench checks. Mutants of the syn2 netlist at 3000 cycles:
  5 of 5 whole-LUT inversions and 2 of 2 one-minterm flips caught (old bench: 2 of 4 and 0 of 2; the two inversions
  the old bench missed even at 120000 cycles are caught at cycle 4). sgrtn netlist, 120000 cycles, stimuli rx0 /
  rx7 / rx99: PASS, 52.6 M register checks each, 0 mismatches.
- EQY not run (not required for an opt-in draft).

## 6. What a default change would need (not done)
- The rule as written fails on bram (-0.7 %; every other of the nine designs gains). Options for the coordinator:
  (a) wire `sgrtn` as an opt-in value only (the draft patch); (b) more seeds on bram (would be a relaxation of the
  rule as stated; not run); (c) a model gate fixed before seeing more data: keep the new netlist only where the
  placement-free depth model says it is shallower than the current choice (bram: identical worst-50, 24 non-critical
  endpoints deeper -> keep syn2). (c) was formulated after the bram result and needs fresh designs to validate;
  (d) a full round of `sgrtnw7` (hft_tick +6.6 % on the follow-up) under the same rule.
- Why bram's netlist moves at all: dropping `&scorr; &sweep` deepens 24 non-critical cones (the black-box form
  `sgrtk` keeps them and leaves bram identical to syn2, but with `-t` the swept structure costs the CPUs and
  hft_tick a level on a few paths: rejected offline).
- Then: apply docs/drafts/ofx-synth-timing.patch (adds `synth_depth = "timing"` + 5 data files in
  ofx/synth_depth/), change `auto` to use the timing mapping where it keeps the depth mapping today (and decide on
  hft_tick / rv_big without dsp_pipeline: +0.2 % / +2.2 % over stock), extend install/defaults_noop.py's
  "keeps every cell but LUT / MUXF / CARRY4" check to the new value, run install/release_regress.sh, firmware on
  rv_soc seeds 1-3, the DFX anchor checks; plus EQY on the breadth netlists if `auto` widens.
- The delay box is a workaround for the arrival times that `abc9.xaiger 1` writes but ABC ignores; a yosys fix
  would make the four ramdly files unnecessary (the map file is generated from this yosys's cells_sim.v RAMB port /
  parameter lists, so a yosys update needs `flow/synth_depth.py ofx-files --ram-delay 2150` again).

## Resume commands
```bash
cd ~/open-dfx-xc7
python3 flow/synth_gap.py stats --recipes base syn2 sgrtn          # netlist features (Vivado row first)
python3 flow/synth_gap.py paths --recipe syn2 -v 12                # our worst endpoints against Vivado's netlist
python3 flow/synth_gap.py synth --designs rv_soc --recipes sgrtn --run; python3 flow/synth_gap.py depth --designs rv_soc --recipes syn2 sgrtn
bash build/sgap/par.sh 4 < build/sgap/jobs1.txt                    # nextpnr (cal2 stack), lines "design period sg_<recipe> seed"
LANE=1 bash build/sgap/vchain.sh rv_soc sgrtn 1 ...                # export + Vivado timer, one Vivado per lane
python3 build/sgap/tab.py sg_syn2 sg_sgrtn; python3 build/sgap/vtab.py syn2 sgrtn rv_soc rv_mul bram
LANE=1 bash build/sgap/vref.sh rv_soc_p5_sg_sgrtn_s1_exact:rv_soc_p5_vref_sg_sgrtn_exact   # column 5
bash build/sgap/verify.sh rv_soc sgrtn; python3 flow/synth_gap.py equiv --designs bram --recipes sgrtn
bash build/sgap/hftsim/run.sh NAME NETLIST.json 0 7 99             # strengthened gate-level bench (CYCLES=3000 MUT=k for mutants)
python3 build/sgap/ofx_check.py build/sgap/ofx_work                # the draft option reproduces the recipe netlists
LANE=2 bash build/sgap/suite_viv.sh "sg_sgrtn:1,2,3:aes"           # breadth Vivado (qor_suite placedx)
```

## Tools (this note)
- `flow/synth_gap.py`: `stats`, `paths`, `synth` / `depth` / `equiv` (synth_depth.py commands with the sg recipes
  registered; hooks: `sg.share` scratchpad marker, black-box delay box for `sg_bb`).
- `flow/sg_bench.py`: variants `sg_<recipe>` = the cal2 stack (`c2_all2` arguments, binary build/nextpnr-build/tmr,
  chipdb build/tmr/chipdb-cal2) on a recipe netlist; `chain` / `exact` as sd_bench.py.
- Scratch (not committed): build/sgap/ (par.sh, vchain.sh, vref.sh, suite_viv.sh, tab.py, vtab.py, worse.py,
  trace.py, ep_diff.py, suite_depth.py, hftsim/, ofx_work/, ofx_files/, ofx_check.py, sbx/ sandbox).

## FROM the bench-vs-product agent (2026-11-11 ~16:40): read before adopting `sgrtn` through ofx
(docs/wip/bench-vs-product.md) Every sg_* / sd_* netlist (controls and recipes) was made by yosys running in the
source directory with bare file names; `ofx build` passes absolute paths. Same yosys, same script otherwise: ofx's
generated script with the benches' naming gives the bench netlists exactly (cell names too, all 5 designs, stock /
depth / dsp_pipeline). The naming alone changes ABC9's LUT mapping (logic before abc9 identical), i.e. it is a
synthesis seed: the SAME recipe under three namings gave rv_soc 132.5 / 138.2 / 140.4 MHz (3-seed means, Vivado timer,
release 0046 stack) and hft_tick 113.1 / 115.6 / 119.0; product vs bench naming +0.30 % on average (t 0.21, n 15).
Consequences for this note: (1) build/sgap/ofx_check.py also ran ofx's script in the source directory with bare
names, so "the draft option reproduces the recipe netlists" holds for `ofx build` only once ofx passes `--rtl-root`
(docs/drafts/ofx-rtl-root.patch; flow/build_openxc7.py already has the flag). Without it the shipped `timing` mapping
is another draw of sgrtn than the one measured. (2) Effects of the size of the draw spread (bram -0.7 %, hft_tick
+0.2 %, syn2 on hft_tick -2.0 / +2.7 %) cannot be told from the naming draw with one naming; the large ones (rv_soc,
rv_mul, the breadth designs at +11-26 %) are outside it. Suggested check before a default change: the controls and
the recipe under a second naming (`python3 flow/ofx_netlist.py DESIGN --abs` = today's ofx naming, or OFX_BP_RTL_ROOT
style project-relative names) x 3 seeds, and the default verified through `ofx build` itself.

## 7. Round 2 (2026-11-11 evening): sgrtnw7 full round, bram at n = 6, the product check, opt-in

### 7a. Bench round (same bench as section 4: bare source names, cal2 stack c2_all2, old exact import)
`python3 build/sgsh/round.py sgrtnw7 [--gate]`; run names `sh_<d>_p<ns>_sg_<recipe>_s<seed>_exact` for this round
(`build/sgsh/vtab.py` reads both name forms). Control = today's `auto` choice (syn2 on rv_soc / rv_mul dq / bram,
stock on hft_tick / rv_big without dsp_pipeline; breadth: stock, plain suite flow, placedx).

| design | sgrtn (round 1) % per seed, mean | sgrtnw7 % per seed | sgrtnw7 mean | refused (ctl / sgrtnw7) |
|---|---|---|---|---|
| rv_soc | +13.2 / +9.5 / +1.6, +8.1 | +13.6 / -3.3 / +2.1 | +4.15 | 6,4,2 / 3,2,1 |
| rv_mul (dsp_pipeline) | +7.9 / +13.8 / +13.4, +11.7 | +18.8 / +15.1 / +15.8 | +16.58 (t 14.6) | 3,2,2 / 1,2,1 |
| bram, n = 6 | +0.4 / -1.7 / -0.9 / +0.2 / -2.9 / +2.4, **-0.41** (sd 1.84, t -0.55) | -0.4 / -0.4 / -0.2 / -1.0 / +0.1 / -0.1 | **-0.31** (sd 0.37, t -2.04) | 4,5,0,4,4,1 / 1,0,2,0,0,2 |
| hft_tick | -2.3 / +3.4 / -0.5, +0.2 | +10.2 / +6.9 / +2.6 | +6.60 (xf both sides: +9.3 / +5.9 / +1.5 = +5.6) | 10,9,9 / 6,0,1 (xf 0 / 0) |
| rv_big | +3.9 / +1.7 / +0.9, +2.2 | -0.1 / +0.1 / +4.0 | +1.36 (xf both sides: -0.2 / +3.3 / +4.0 = +2.4) | 20,1,17 / 6,16,8 (xf 0 / 0) |
| rv_big dq (vs dq_syn2) | +21.4 / +20.0 / +8.4, +16.6 | +7.0 / +14.8 / +14.1 | +11.93 | 8,5,7 / 4,1,2 |
| aes | +11.4 | +19.9 / +11.8 / +2.4 (netlist = sgrtn's) | +11.39 | missed 75 / 0 |
| axi_xbar | +26.0 | +26.5 / +28.7 / +25.8 | +26.98 | 3 / 0 |
| serv | +13.2 | +10.0 / +3.9 / +14.4 | +9.46 | 52 / 4-11 |
| sha512 | +3.8 | +8.7 / +6.7 / +3.1 | +6.17 | 0 / 0 |
| nine designs | +7.58 % (t 4.70, n 30), bram -0.41 | | **+8.21 % (sd 9.05, t 4.97, n 30)**, bram -0.31 | |

- bram at n = 6: both recipes stay below syn2 on the mean, inside the noise of a pair for sgrtn (t -0.55) and a
  consistent -0.3 % for sgrtnw7 (5 of 6 seeds below, t -2.0). The rule fails for both, ungated.
- `-W` neighbours: W 1000 (`sgrtnw10`): rv_soc +0.7 / -2.2 / +6.5 = +1.65 %, bram -2.4 / -0.7 / -1.6 = -1.59 %;
  hft_tick's W 1000 netlist is byte-identical to W 700's. No trend toward larger W (rv_soc 450: +8.1, 700: +4.2,
  1000: +1.7); W 400 not run (450 = sgrtn).
- Refusals: the doubtful pairs (hft_tick controls 9-10 refused, rv_big s2 variant 16) were re-imported with the
  placement-complete xf mode on both sides (0 refused everywhere): hft_tick +5.6 %, rv_big +2.4 %, same sign and size
  as the old import. aes / serv controls are partly Vivado-placed (51-75 cells "missed" in the suite placedx); the
  suite import has no xf mode, so those two pairs stay as they are (their gains are +9..+11 %, larger than any
  plausible import effect; inferred).
- Gate (validated on all nine, bench): placement-free depth model (flow/synth_depth.py summary = ofx/depth_model.py
  in the draft), mean arrival of the 50 worst endpoints, timing mapping minus the `auto` choice: bram 0.00 ns, every
  other design -0.11 (rv_big) to -1.70 ns (axi_xbar). Rule "keep the timing mapping when it is > 0.05 ns earlier"
  keeps it on the eight gainers and keeps syn2 on bram: gated +10.34 % (t 5.67, n 24), no design below
  (`build/sgsh/gate_table.py`). The coordinator's naming finding (docs/wip/bench-vs-product.md) arrived after this:
  bram's -0.3 % is inside the naming spread, so the gate was NOT taken as evidence on its own; the product check
  below decides.

### 7b. Release-stack bench (bare names, 0046 stack sk_cr = cal2 + crp + repair, cal2 chipdb, old exact import)
sgrtnw7 (`sh_cr_*`) vs the sk_full / sk_cr controls: rv_soc +7.4 / -0.8 / +4.2 (+3.6), hft_tick -0.1 / -2.4 / -4.3
(**-2.3**), rv_big -0.1 / -2.0 / +1.9 (-0.0), rv_mul dq +14.8, rv_big dq +9.8 (all 15: +5.2 %, t 2.9). On the
release placer stack hft_tick and rv_big no longer gain.

### 7c. Product check: `ofx build` itself (release-0047 install ~/ofx-test/prefix, nextpnr 3f7cea47, tuned chipdb)
Two repo copies linked to the install: build/sgsh/ofxo = HEAD's ofx (0047) + docs/drafts/ofx-rtl-root.patch (today's
`auto`), build/sgsh/ofxn = the same + docs/drafts/ofx-synth-timing-auto.patch (`auto` = timing mapping with the
depth-model gate). Naming a = `--rtl-root` (what ofx gives after the rtl-root fix = the bench naming), naming b =
absolute paths (today's ofx; a second draw). Projects as build/bp/product.sh (Arty A7-35T, bench sources, seeds 1-3,
one seed each). Vivado timer on the placement-complete exact import (xf mode, docs/wip/exact-import-fix.md) of both
sides: 0 refused placements on every product import except the old-side hft_tick naming b (6). `python3
build/sgsh/ptab.py`; run names `xf_sh_ofx<o|n>_<design>_<tag>_s<seed>_p<ns>_exact`.

| design | naming | old auto -> new auto, MHz per seed | % per seed | mean (6 points) |
|---|---|---|---|---|
| rv_soc | a | 141.36 -> 155.42 ; 139.88 -> 136.78 ; 139.24 -> 142.88 | +9.9 / -2.2 / +2.6 | |
| rv_soc | b | 124.35 -> 157.75 ; 141.86 -> 148.32 ; 131.51 -> 154.70 | +26.9 / +4.6 / +17.6 | **+9.90** (sd 10.7, t 2.26) |
| bram (gate keeps depth) | a | FASM identical to old (150.31 / 154.77 / 152.49) | 0 / 0 / 0 | 0 (identical netlist) |
| bram, timing forced | a | 150.31 -> 149.97 ; 154.77 -> 152.39 ; 152.49 -> 154.97 | -0.2 / -1.5 / +1.6 | |
| bram, timing forced | b | 154.27 -> 151.75 ; 152.25 -> 150.97 ; 150.40 -> 152.81 | -1.6 / -0.8 / +1.6 | **-0.17** (sd 1.47, t -0.28) |
| rv_big (no dsp_pipeline) | a | 102.69 -> 102.48 ; 104.11 -> 105.22 ; 103.28 -> 102.94 | -0.2 / +1.1 / -0.3 | |
| rv_big | b | 107.91 -> 103.36 ; 107.43 -> 100.31 ; 105.85 -> 108.57 | -4.2 / -6.6 / +2.6 | **-1.29** (sd 3.45, t -0.92) |
| rv_mul (no dsp_pipeline) | a | 97.38 -> 106.12 ; 102.73 -> 104.44 ; 98.77 -> 106.43 | +9.0 / +1.7 / +7.8 | |
| rv_mul | b | 104.98 -> 106.21 ; 99.22 -> 108.12 ; 102.56 -> 106.11 | +1.2 / +9.0 / +3.5 | **+5.33** (sd 3.65, t 3.58) |
| hft_tick | a | 116.31 -> 118.33 ; 112.27 -> 115.05 ; 121.34 -> 114.51 | +1.7 / +2.5 / -5.6 | |
| hft_tick | b | 112.33 -> 115.14 ; 117.94 -> 116.25 ; 113.40 -> 117.25 | +2.5 / -1.4 / +3.4 | **+0.51** (sd 3.44, t 0.36) |
| rv_mul, dsp_pipeline on | a | 136.56 -> 152.77 ; 134.75 -> 155.13 ; 132.43 -> 155.71 | +11.9 / +15.1 / +17.6 | +14.86 (n 3, t 9.0) |
| rv_big, dsp_pipeline on | a | 125.23 -> 138.20 ; 128.52 -> 141.42 ; 132.50 -> 145.20 | +10.4 / +10.0 / +9.6 | +9.99 (n 3, t 44.8) |
| five designs, default config | a + b | | | +3.21 % (sd 6.94, t 2.40, n 27) |

- Naming b pairs also differ in the project path (the two copies live in different directories), so their cell
  names differ even where the netlist is the same (bram: gate kept the depth mapping, FASM not identical); naming a
  pairs are clean. That is why bram naming b has no "gate" row: its netlist equals the old one up to names.
- Reading: the product gain is real on rv_soc and rv_mul (and with dsp_pipeline), zero on hft_tick, and rv_big's 6
  points average below (one naming +0.2, the other -2.8). The gate keeps the timing mapping on rv_big (model 8.50
  against 8.63 ns), so the gated `auto` fails the rule on rv_big; ungated it also fails on bram (-0.17).
- Breadth on naming a: nextpnr runs exist (build/qor_suite/<d>/open/sh_rr_base, sh_rr_sgrtnw7, seeds 1-3); their
  Vivado imports were NOT run (wrap-up). The breadth numbers above are naming b only (the suite flow used absolute
  paths, which is today's product naming).

### End to end (MHz, 3-seed means; Vivado alone = docs/wip/synth-depth-adopt.md column V, one run each)
| design | Vivado alone | ours today (`auto`, release 0047, naming a) | ours with `synth_depth = "timing"` | today / Vivado | timing / Vivado |
|---|---|---|---|---|---|
| rv_soc | 171.00 | 140.16 | 145.03 | 82.0 % | 84.8 % |
| bram | 173.73 | 152.52 | 152.52 (gate) / 152.44 (forced) | 87.8 % | 87.8 % |
| rv_big | 178.73 | 103.36 (dsp_pipeline: 128.75) | 103.55 (dsp_pipeline: 141.61) | 57.8 % (72.0 %) | 57.9 % (79.2 %) |
| rv_mul | 172.35 | 99.63 (dsp_pipeline: 134.58) | 105.66 (dsp_pipeline: 154.54) | 57.8 % (78.1 %) | 61.3 % (89.7 %) |
| hft_tick | 142.27 | 116.64 | 115.96 | 82.0 % | 81.5 % |
dsp_pipeline stays off by default (another agent evaluates it); the rv_mul / rv_big rows show both settings.

### Function (strict checker; build/sgsh/prove.py = synth_timing_equiv.check_regcorr, else check_seq, else bounded)
The checker is flow/synth_timing_equiv.py after the equiv-check fix (commit e901e6d; strict check_seq, check_regcorr),
sha recorded per result. Gold = the stock netlist of the same naming (or today's `auto` netlist, itself proven against
stock by the equiv-check-fix agent); the RAMB36E1 cascade / ECC-inject inputs that the delay-box restore leaves at
constant x (nextpnr's JSON frontend reads x as undriven, frontend_base.h) are dropped from the gate before the miter
(8-96 ports); `$print` cells (axi_xbar's `$display`) are dropped on both sides.

| netlist (product path = naming a unless noted) | result |
|---|---|
| rv_soc, rv_mul, rv_mul dq, rv_big, rv_big dq, hft_tick: timing mapping vs stock / today's auto | PROVEN, unbounded (register correspondence: 764-4678 flip-flops matched, next-state functions equal) |
| bram: timing mapping (product), sgrtnw7 / sgrtn / syn2 (bench) vs stock | PROVEN, unbounded (register correspondence; strict dprove for the bench ones) |
| aes, serv, sha512 (naming a) | PROVEN, unbounded (register correspondence) |
| axi_xbar | naming b: SIMULATED, NOT PROVEN (24 of 3021 flip-flops removed by the mapping, so no register correspondence; strict miter: dprove undecided; bmc3 20 cycles from power-up clean; sim3 of the miter 102400 random input sequences x 500 cycles, every output every cycle, 0 mismatches). Naming a: **PROVEN**, unbounded, by the strict sequential miter (check_seq, ABC dprove "Networks are equivalent"; register correspondence not applicable, the same 24 flip-flops only in gold; build/sgsh/proof/axi_xbar_rr/result.json, proofs5.sh 2026-11-11 20:11-20:13; the first attempt, proof/axi_xbar_rr.err1, failed on `$print` cells) |
| breadth, naming b (bench netlists) | sha512, serv (4535 / 4535 registers), aes (2665 / 2665) PROVEN, unbounded (register correspondence; build/sgsh/proof/{sha512,serv,aes}_abs/result.json, proofs4.sh, finished 2026-11-11 20:09); axi_xbar as above |
| firmware lockstep (157836 cycles, 11 vectors, 0 mismatches) | rv_soc, rv_mul dq, rv_big, rv_big dq (bench sgrtnw7 = naming a netlists, cells identical); rv_mul and rv_big without dsp_pipeline from the product build: PASS |
| hft_tick gate-level bench (438 register vectors every cycle, 120000 cycles) | rx0 / rx7 / rx99 PASS (52.6 M register checks each, 0 mismatches) |
| ABC `&verify` | "Networks are equivalent" in every sgrtnw7 yosys log (5 bench designs, dq forms, 4 breadth designs) |
| cells other than LUT / MUXF / CARRY4 vs stock | identical in type + parameters (flip-flop output names too) on all five bench designs, aes, serv, sha512; axi_xbar 24 flip-flops fewer (as with syn2, round 1 / synth-depth-adopt); RAMB output nets renamed by the techmap |

### What a default still needs
1. A rule that keeps rv_big (DSP48E1 without dsp_pipeline) at today's stock mapping: e.g. `auto` = the timing
   mapping where `auto` picks the depth mapping today (block RAM, no DSP48E1 or with dsp_pipeline) and on netlists
   without DSP48E1, the stock mapping otherwise; with the depth-model gate for bram. Measured coverage of that rule:
   rv_soc +9.9, bram 0 (gate), rv_mul / rv_big unchanged (dsp_pipeline off) or +14.9 / +10.0 (on), hft_tick +0.5;
   it gives up rv_mul's +5.3 % without dsp_pipeline. It is a new rule formed after the data: it needs a fresh design
   with DSP48E1 and no dsp_pipeline (vexriscv, or1200) and the breadth designs on naming a (the queued nextpnr runs:
   `LANE=1 bash build/sgsh/suite_viv.sh "sh_rr_base:1,2,3:aes,axi_xbar,serv,sha512" "sh_rr_sgrtnw7:1,2,3:aes,axi_xbar,serv,sha512"`).
2. hft_tick's product mean is +0.5 % (t 0.4): within noise of zero; the rule as written passes it, a stricter reading
   would want more seeds.
3. The rtl-root fix (docs/drafts/ofx-rtl-root.patch) in the same change; then install/defaults_noop.py's synth_depth
   checks for the timing mapping (its kept_cells / depth_equiv need the x-port normalization of build/sgsh/prove.py),
   and `OFX_MAX_NEXTPNR=8 bash install/release_regress.sh --run` (every netlist changes once).
4. Done: the queued axi_xbar (naming a) and naming-b breadth proofs finished (PROVEN, see Function); only axi_xbar
   naming b stays SIMULATED, NOT PROVEN.

### Resume (round 2)
```bash
cd ~/open-dfx-xc7
python3 build/sgsh/round.py sgrtnw7 [--gate]                       # bench round, nine designs (bram seeds 1-6)
python3 build/sgsh/vtab.py syn2 sgrtnw7 bram --seeds 1 2 3 4 5 6   # bram at n = 6 (sgrtn: CTL syn2 VAR sgrtn)
python3 build/sgap/stab.py sg_sgrtn sh_sgrtnw7                     # breadth (naming b)
python3 build/sgsh/gate_table.py                                   # depth-model gate on all nine designs
python3 build/sgsh/ptab.py                                         # the product table (ofx build, xf imports)
COPY=ofxn NAMING=common bash build/sgsh/product.sh rv_soc _na 1    # one product build (ofxo = today's auto)
LANE=1 bash build/sgsh/xfq.sh ofxn:rv_soc_na_s1                    # its export + xf import (needs builds.log line)
python3 build/sgsh/prove.py GOLD.json GATE.json OUT               # strict proof (regcorr, else check_seq, else bounded)
cat build/sgsh/proof/*/result.json | grep -h verdict                # proof verdicts
```
Scratch (not committed): build/sgsh/ (product.sh, builds.sh, xfq.sh, ofx_exact.py, ptab.py, vtab.py, round.py,
gate_table.py, prove.py, proofs*.sh, e2e_bench.py, exact_sh.py, vchain*.sh, exporter*.sh, qs_rr.py / bo_rr.py,
breadth*.sh, cellcmp.py, hftsim/, sim/, proof/, ofxo/, ofxn/, ofx_work/, sbx/).
