# WIP: `[build] dsp_pipeline` as a default (dq agent, 2026-11-11; default review dspdef agent, 2026-11-23)

## 2026-11-23, round 3: the default without the two-register cascade (coordinator's decision: fir must not change)

install/patches/yosys 0008 (TREE 1113fe7d): `xilinx_dsp_qor -pipeline` keeps the input-register merge and the
register move behind adder trees; the A/B cascade through two fabric registers needs `-pipeline-cascade`. ofx: the
default is on only with a marked plugin that has 0008 (else off with a note); `[build] dsp_pipeline_cascade = true`
is the opt-in (outside the defaults, so no build key changes; refused without 0008). Plugins for the checks below
were built from the series (build/dspdef/plug_gate = 0001-0008, plug_rel = 0001-0007); plug_rel reproduces every
netlist of the installed plugin (fir / rv_mul / rv_big on, both namings).

Netlist identity, yosys JSON sha256 (build/dspdef/logs/gate2_identity.txt, logs/cases3.log):
| design | gated default (on) | carries over |
|---|---|---|
| fir rel / abs | 3a220df7 / 1f30653e = today's default (off) netlist | nothing to measure: fir does not change |
| fir with dsp_pipeline_cascade | ab40142f / 440b4449 = round-1 on netlist | the opt-in is today's option |
| rv_mul rel / abs | f58de674 / 5c8d8cf2 = round-1 on netlist | proofs, MUL lockstep, +34.4 % table |
| rv_big rel / abs | 26c80f0f / 933adfe7 = round-1 on netlist | proofs, MUL lockstep, +23.2 % table |
| vexriscv DUT | bc0bc810 = round-1 on netlist | lockstep simulation |
| raygentop DUT | 0ce29e47 = round-1 on netlist | two-step proof |
| 30 corner cases | 29 unchanged; cascade2 now = its off netlist | every case result (cascade2: identical netlists) |

Not done (C: fell to 27-28 GB free, below the 29 GB stop line; stopped): the scan of every DSP48E1 design of the
regression and bench sets (gap dsp*, gap qor_rv_mul*, drc_dsp_nopipe, power pw_dsp*, xdc x_neg_dsp, suite bgm /
or1200 / stereovision1 / diffeq2 / fir), and the round-3 self-test and branch checks.

## 2026-11-23, round 2: the reviewer's four conditions (branch `dspdef` rebased on master 617ab84)

The reviewer's verdict (check item 18): MERGE WITH CHANGES; the default flips only after (1) fir timed by a valid
import, (2) vexriscv's dsp step decided, (3) check_pcorr refusing asynchronous flip-flops, (4) the release regression
on the combined tree with the DSP checks. State:

1. **fir: NOT measured.** The export now drops unloaded SRLC32E Q31 nets (flow/xroute.py `drop_unloaded_q31`; of 2215
   existing export netlists only the fir ones change: 17 pins on, 1 pin off). The faithful full import
   (flow/full_import.sh) of the fir builds (same FASM as round 1, master 617ab84 harness) is INVALID on both sides
   (off and on, seed 1, both namings): off: 9-10 nets not on our pips, one SRLC32E re-placed (want C6LUT, got A6LUT),
   5-6 nets unrouted ("internally routed in site ... directed routing is not supported"; a DSP clock route "did not
   find node DSP_1_CLK"); on: 17 SRLC32E re-placed, 75 nets unrouted, 93 nets off our pips. So neither import mode
   gives a FAITHFUL fir number today; the remaining work is in the import (site pips of a flip-flop fed through the X
   pin next to shift registers, SRL cascades, DSP clock pins), not in the option. For information only, nextpnr's own
   timer on the 12 round-1 builds: fir +5.78 % (sd 8.29, t 1.71, 3 up / 3 down), against rv_mul +28.7 % and rv_big
   +23.6 % on the same timer. The pipeline pass logs no merge or move on fir: what changes fir is the two-register A
   cascade (the delay line into ACASCREG = 2 cascades, 17 + 17 shift registers). A gate, if wanted, would be that
   path alone (not implemented): `-pipeline` without the two-register cascade keeps rv_mul / rv_big (merge + move)
   and leaves fir as today.
2. **vexriscv: lockstep simulation that fetches and multiplies (no proof).** The earlier x-everywhere runs had three
   causes: yosys' cells_sim RAMB18E1 / RAMB36E1 models return x in the SDP x36 / x72 modes the caches use, the
   netlist's undefined block RAM INIT values, and a testbench that returned a new random word per cycle (the CPU
   looped in its first cache line). Now (build/dspdef/sh/vexsim.py): Vivado's RAMB18E1 / RAMB36E1 simulation models,
   block RAM INIT bits as configured (x -> 0), every flip-flop at its configured value, straight-line code indexed by
   the fetch address (LUI x1..x7, then 35 % MUL / MULH / MULHSU / MULHU, 5 % DIV / REM, 30 % LUI / ADDI, 30 % SW of
   x1..x7), the data bus random. Product netlists (off = stock mapping, on = pipeline + depth mapping), 3 seeds x
   20 000 cycles: off vs on EQUAL on every output at every half cycle (40 001 samples each); RTL vs off EQUAL with the
   bus fields masked while that bus's CYC is 0 (unmasked, RTL and netlist differ only in address / data on an idle
   data bus); per seed 4512-4871 distinct fetch addresses and 637-680 distinct stored words, so ~1 600 multiply /
   divide instructions run per seed and their results reach the data bus. Not a proof: the strict proof of the dsp
   step stays UNDECIDED.
3. **check_pcorr refuses FDCE / FDPE** (result "refused", never proven); self-test case pc_async.
4. **Regression prepared, not run** (disk: 34 GB free against a 29 GB stop line; the scratch prefix, cache and work
   need ~11 GB). New stage `dsp` in install/release_regress.sh (default list, after `defaults`): the 29 corner cases,
   flow/dsp_mul_lockstep.py (rv_mul / rv_big product netlists off vs on, MUL firmware, RTL products against Python's)
   and install/dsp_default_rebuild.sh (a DSP project built with DSP_OLD_REV = 617ab84 is cleaned and rebuilt with the
   pipeline, then reused). Run outside the regression on the live prefix: rebuild test PASS (110 flip-flops / 4 DSP
   register stages -> 87 / 10, third build reused); MUL lockstep PASS on both designs (300 000 cycles, 0 mismatches
   off vs on, 1769 products = Python's). The regression has no recorded netlist or frames of a design the default
   changes other than fir in `defaults` (handled by its check_dsp_pipeline) and vhdl_mixed in `cli` (one DSP48E1,
   netlist identical with the option, dq agent 2026-11-11), so no identity or noop reference needs renewing.

## 2026-11-23: default review on release 0050 (branch `dspdef`, NOT merged, NOT installed)

Install: ~/ofx-test/prefix = release 0050 (plugins with install/patches/yosys 0001-0007 and yosys-dsp-init 0001-0003,
both `.default-safe` markers present), ofx = master 8d60f85. Scratch and evidence: build/dspdef (NOTE.txt there).

### Function (blockers 1-5)
Method for whole designs: flow/synth_timing_equiv.py `check_pcorr` (new on this branch): partial register
correspondence on the strict miter of `check_seq`. Flip-flops are paired by the public name of their Q net (1-to-1,
same type and parameters, so the same power-up value) and replaced on both sides by their next-state function; the
unpaired flip-flops (the ones dsp_pipeline moves) and every DSP48E1 register (cells_sim model, power-up 0, `$mul`
lowered) stay state; latches are paired by name as cut cells. Sound over-approximation (a proof covers every value of
the paired registers); a single non-inverted clock is required for "proven". Self-test: flow/equiv_seq_check.py
(4 new pc_* cases next to the 12 old ones).

| pair | verdict |
|---|---|
| rv_big, synth_depth false both sides (dsp_pipeline alone), naming rel / abs | PROVEN / PROVEN (80 s; 1019 flip-flops paired, 89 + 27 unpaired, 438 latches in the miter) |
| rv_mul, the same | PROVEN / PROVEN |
| negative controls on rv_big rel: PREG 1 -> 0 on one DSP; one LUT2 INIT bit after a P output flipped | not proven, counterexample cycle 1 / cycle 2 |
| product pairs (release default synth_depth "auto": on = pipeline + depth mapping, off = stock redo), the netlist `ofx build` makes (checked: the off rel netlist is byte-identical to the `ofx build` top.json) | rv_mul rel / abs PROVEN, rv_big rel / abs PROVEN |
| negative control, rv_mul product rel, LUT bit flipped | not proven (counterexample) |
| fir (bench), product rel / abs | PROVEN / PROVEN (29 s; 1589 -> 597 flip-flops: the delay line goes into ACASCREG = 2 cascades) |
| negative control fir, PREG 1 -> 0 | not proven (counterexample) |
| raygentop (the VTR DUT itself, no wrapper; 794 latches paired by name): dsp_pipeline alone (stock mapping both sides) | PROVEN (14 s); default without dsp_pipeline = the stock-mapping netlist byte for byte |
| raygentop: the LUT mapping step of the product (depth vs stock, same registers) | UNDECIDED (see the open list) |
| vexriscv (DUT): the LUT mapping step of the product | PROVEN (57 s); default without dsp_pipeline = stock netlist byte for byte |
| vexriscv: dsp_pipeline alone (memory_to_writeBack_MUL_LOW moved behind 2 adders onto 3 DSPs' PREG) | UNDECIDED (dprove, pdr 600 s); see the open list |
| wide_const | SIMULATION-ONLY (settled; RTL = off = on from power-up on the live prefix) |

Blocker 5 (cascade clock polarity): nothing is missing. The draft's xilinx_dsp.pmg and xilinx_dsp_CREG.pmg hunks
are in install/patches/yosys 0007 (and yosys-dsp-init 0003); its 7 cascade hunks (a `clkpol` state taken from the
previous DSP in the AREG / BREG code blocks) are in 0007 as one match-time filter in `in_dffe` against
`std::get<0>(chain.back())`, which is that previous DSP at every `subpattern(in_dffe)` call of the cascade pattern
(the stock one-register path and 0001's two-register path). No small reproducer reaches the two-register cascade path:
9 shapes (fabric delay registers between an instantiated AREG = 2 DSP, rising or IS_CLK_INVERTED, and a second DSP,
with and without a P chain) give identical off / on netlists with the plugin with and without 0007, because the main
pass absorbs those registers into the second DSP first; all 9 simulate equal to the RTL.

Blocker 4 (DFX): `ofx dfx build` never applied dsp_pipeline (flow/build_pr_native.py maps multipliers with
xilinx_dsp_init; the DFX key does not hold the option), so a default flip does not reach DFX builds and changes no DFX
key. Not measured or proven with dsp_pipeline in partitioned builds: DFX stays off; the branch prints a note when a DFX
project sets `dsp_pipeline = true`.

### Speed (blocker 6): `ofx build`, Vivado timer, fresh xr exact imports
`ofx build` of the bench sources (Arty A7-35T preset, [clocks] clk 5 ns, seeds 1-3, release 0050 prefix; builds from
03:01 on with the 0051/0052 nextpnr, checked FASM-identical on a rebuilt off point), on = `[build] dsp_pipeline =
true` (pipeline + depth mapping), off = release defaults. Naming a = ofx's --rtl-root, naming b = absolute source
paths (a harness-only hook, a second ABC draw). Import `flow/exact_src.py --mode xr` + `flow/exact_lr.py --run`; a
point counts only when both imports classify xr, rc 0 and verify_all reads moved 0 unlisted 0 missing 0 (all 24 rv
imports do). MHz = 1000 / (5 - wns_noicap); "full" uses wns.

| design | naming | seed | off MHz (wns_noicap / wns) | on MHz (wns_noicap / wns) | % noicap | % full |
|---|---|---|---|---|---|---|
| rv_mul | a | 1 | 97.38 (-5.269 / -5.269) | 136.56 (-2.323 / -2.642) | +40.23 | +34.38 |
| rv_mul | a | 2 | 102.73 (-4.734 / -4.734) | 134.75 (-2.421 / -2.643) | +31.17 | +27.36 |
| rv_mul | a | 3 | 98.77 (-5.125 / -5.125) | 132.43 (-2.551 / -2.780) | +34.09 | +30.14 |
| rv_mul | b | 1 | 104.98 (-4.526 / -4.526) | 137.02 (-2.298 / -2.782) | +30.53 | +22.41 |
| rv_mul | b | 2 | 99.22 (-5.079 / -5.079) | 135.43 (-2.384 / -2.643) | +36.50 | +31.87 |
| rv_mul | b | 3 | 102.56 (-4.750 / -4.750) | 137.17 (-2.290 / -2.612) | +33.74 | +28.09 |
| **rv_mul** | | | | | **+34.38 % (sd 3.59, t 23.47, n 6)**; a +35.16, b +33.59 | full +29.04 % (t 17.21) |
| rv_big | a | 1 | 102.69 (-4.738 / -4.738) | 125.28 (-2.982 / -2.982) | +22.00 | +22.00 |
| rv_big | a | 2 | 104.11 (-4.605 / -4.605) | 126.49 (-2.906 / -2.906) | +21.49 | +21.49 |
| rv_big | a | 3 | 103.28 (-4.682 / -4.682) | 134.39 (-2.441 / -2.441) | +30.12 | +30.12 |
| rv_big | b | 1 | 107.91 (-4.267 / -4.267) | 130.63 (-2.655 / -2.655) | +21.06 | +21.06 |
| rv_big | b | 2 | 107.43 (-4.308 / -4.308) | 129.10 (-2.746 / -2.746) | +20.17 | +20.17 |
| rv_big | b | 3 | 105.85 (-4.447 / -4.447) | 131.67 (-2.595 / -2.595) | +24.38 | +24.38 |
| **rv_big** | | | | | **+23.20 % (sd 3.67, t 15.48, n 6)**; a +24.54, b +21.87 | full +23.20 % (t 15.48) |
| **all** | | | | | **+28.79 % (sd 6.78, t 14.70, n 12, 12 up / 0 down)** | full +26.12 % (t 18.79) |

The off points carry the same FASM as the syntime agent's release-default builds where compared (rv_mul a s1, rv_big
a s1, rv_soc, bram). fir: every on_fir xr import (6 / 6) stops in Vivado's place_design ("Element
SLICE_X14Y103.B5LUT cannot be used as a route-through ... because a RAM or shift register is placed there"; the on
netlist has 17 SRL16E + 17 SRLC32E, our FASM feeds that slice's BFF through BX next to three SRL LUTs); the off imports
are clean (about 207-213 MHz, positive slack at 5 ns). So fir has no xr number; the older xf import of the same exports
fails the same way (6 / 6 on, 0 / 6 off). Every refused site (12 over the 6 placements) is a SLICEM whose A LUT is an
SRL (ALUT.SRL, DI1MUX.AI) and whose B flip-flop is fed through BX with the B LUT empty (FASM BFFMUX.BX); the same
BX bypass next to an SRL in the C LUT only (off fir) imports cleanly. The on netlist is proven equal to the off one,
so this is a placement / packing question (nextpnr puts a bypass flip-flop where Vivado's site router will not route
it), not a synthesis one; whether that slice configuration works in hardware is NOT established (no bitstream-level
check exists for fir: fasm2bels has no DSP tile). It can arise in any design with SRLs; dsp_pipeline makes fir hit it
(SRL16E / SRLC32E 1 / 1 -> 17 / 17). Designs without DSP48E1: rv_soc and bram, both namings, seed 1: FASM
identical on vs off (and the yosys JSON identical on vs off for both namings).

### The change (branch `dspdef` from master 8d60f85; not merged, not installed)
- ofx/defaults.py: `dsp_pipeline` default `true`. Without a matching `xilinx_dsp_qor.default-safe` marker the default
  falls back to off with a note (`dsp_pipeline: default off, ...`; the build keeps today's xilinx_dsp_init path);
  `dsp_pipeline = true` set in `[build]` without it is still refused. `ofx dfx build` prints a note when a project sets
  `dsp_pipeline = true` (DFX keeps xilinx_dsp_init). With the default on, synth_depth "auto" keeps the depth mapping
  on netlists with block RAM and DSP48E1 (rv_mul, rv_big, raygentop, vexriscv): that is the measured product (on =
  pipeline + depth mapping).
- flow/synth_timing_equiv.py: `check_pcorr` (above); flow/equiv_seq_check.py: 4 self-test cases for it.
- install/defaults_noop.py (regression stage `defaults`): the gate check expects default on, off-with-note without
  the marker, refused when set without it; the synthesis no-op and synth_depth checks run with `dsp_pipeline` off
  (fir's flip-flops change on purpose: 1589 -> 597); new `check_dsp_pipeline`: blinky and rv_soc yosys JSON identical
  with and without it, fir changed and proven equivalent from power-up (`check_pcorr`).
- Every project with a DSP48E1 multiplier rebuilds once (new plan key); projects without DSP48E1 rebuild once too
  (the options are in the key) and give the same netlist (rv_soc, bram: identical FASM, below).

### Open (2026-11-23)
- fir: no Vivado-timer number (xr and xf imports refuse the SRL + BX-bypass slices, above); hardware legality of that
  slice configuration not checked. Today's FIR claim stays the old Vivado-own-P&R one (215.75 -> 205.68 MHz, Finding 8).
- vexriscv, dsp_pipeline step (52-bit register moved behind two adders onto three PREGs): strict proof UNDECIDED
  (dprove + pdr 600 s; BMC reaches frame 3 only); gate-level simulation not usable (the CPU never fetches under
  x-pessimism). The mapping step and the no-DSP side are proven / identical.
- wide_const shape: simulation only (settled).
- DFX with dsp_pipeline: not measured or proven; stays off (not applied).
- the two-register A / B cascade path with an inverted-clock previous DSP: no reproducer reaches it (textual check
  only; above).

### Release note text (draft)
`[build] dsp_pipeline` is on by default: yosys maps multipliers with `xilinx_dsp_qor -pipeline`, which moves
registers that are already in the design into DSP48E1 stages (split input registers merged into AREG / BREG, a
two-register A / B cascade for delay lines, a register after an adder tree moved onto the DSP outputs, into PREG). No
pipeline stage is added, the cycle behaviour is unchanged. It runs only with this install's fixed plugin (marker
`xilinx_dsp_qor.default-safe`); an older plugin keeps it off with a note. With it, designs with block RAM and DSP48E1
keep synth_depth's depth mapping. `ofx dfx build` does not apply it. Turn it off with `dsp_pipeline = false`.
Known: wide_const-shaped logic (a constant added behind the multiplier, enabled output register) is covered by
simulation only (proof undecided); vexriscv's 2-adder move and raygentop's depth-mapping step are not proven (see
"Open").

## VERDICT (2026-11-11)
**Not safe as a default with the installed plugin; safe WITH A GATE: the fixed plugin (draft yosys patches
0004-0006) and the marker check in ofx.** Speed: rv_mul +33.6 % (sd 2.1, t 39.9, n 6), rv_big +23.8 % (sd 4.2, t 13.9, n 6), both namings x seeds 1-3, every pair positive; designs without DSP48E1 get identical netlists.

What blocks the default with today's install (`xilinx_dsp_qor.so` = install/patches/yosys 0001 only), each measured
on a minimal reproducer in `flow/dsp_pipeline_check.py`:
1. **Synthesis abort (regression against the shipped default).** `xilinx_dsp_qor` was never given the dsp-init fix
   (install/patches/yosys-dsp-init goes only into `xilinx_dsp_init.so`). With `dsp_pipeline` the default script
   takes the qor pass INSTEAD of `xilinx_dsp_init`, so a register cell with a 1-init bit outside the slice feeding a
   DSP asserts again: QoR suite **diffeq2 does not synthesize** (52 DSP48E1 without the option), case `init1_slice`.
2. **Power-up value changed (silent, functional).** The register move behind an adder tree
   (`xilinx_dsp_retime_output_ffs`) allows constant leaves; a constant 1 among them makes the moved registers' power-up
   0 give the constant at the output: `rd <= a*b + 12345` with an enable reads **12345 instead of 0 from configuration
   until the first enabled edge** (case `wide_const`: simulation off vs on differs at sample -1, strict proof FAILED,
   counterexample cycle 0). The original register has INIT x, which nextpnr configures as 0.
3. **Clock edge changed (silent, functional, rare).** The same pass packs a moved rising-edge register into PREG of a
   DSP48E1 whose `IS_CLK_INVERTED = 1` (an instantiated DSP): it then captures on the falling edge (case `inv_dsp`:
   simulation differs from the first edge on). The one-clock miter cannot see this; the simulation does. New exposure
   of dsp_pipeline (the default pass leaves that DSP alone).

Fix (draft, tested): `docs/drafts/yosys-dsp-pipeline-default/0004-0006` on top of install/patches/yosys 0001-0003:
0004 = the dsp-init fix applied to the qor source (line-neutral), 0005 = two guards in the register move (no
constant-1 leaf; no PREG packing into an inverted-clock DSP; line-neutral), 0006 = the pre-adder fix
(docs/drafts/yosys-xilinx-dsp-preadd-reg.patch, unchanged). With 0004-0006 all three issues are gone (25 of 26 cases
simulate equal off vs on and match the RTL; the 26th, preadd_shared, now matches the RTL where the DEFAULT pass does
not: 0006 fixes a live bug of today's default); wide_const's strict proof is undecided (simulation equal). **rv_mul,
rv_big (both namings, synth_depth auto and false), fir, raygentop, vexriscv give byte-identical netlists with and
without 0004-0006**, so every speed and function result below holds for the fixed plugin, and diffeq2 synthesizes
(netlist identical to the default's).
Whole designs: rv_mul with the option is **proven** equivalent from power-up to rv_mul without it (DSP48E1 modelled,
same LUT mapping on both sides); rv_mul / rv_big pass 200 000 cycles of a multiplying firmware in lockstep (1195
products each, equal to Python's). Still MISSING as a proof: rv_big (dprove did not finish in 22 min, stopped at the wrap-up) and the product pairs (depth mapping + pipeline vs stock, rv_mul and rv_big), which mix a LUT remapping into the comparison; the proofs waited the whole session for build/vivwd/heavy.lock (release-0047 full imports) and got it at 19:05. Resume: `bash build/dq/big_seq.sh` (holds the lock; rv_mul_nodepth is cached as proven). Gate in ofx: `default_plugins["dsp_pipeline"] = "xilinx_dsp_qor.default-safe"`, a marker install.sh writes
next to the fixed plugin (an older install keeps the option off with a note).

## What the option does (code: install/patches/yosys/0001, xilinx_dsp.cc / xilinx_dsp_cascade.pmg, read in full)
ofx/defaults.py `synth_script`: synth_xilinx in pieces, map_dsp with `xilinx_dsp_qor -family xc7 -pipeline` instead of
`xilinx_dsp_init`. Three additions to stock xilinx_dsp, all under `-pipeline`, xc7 only:
- **Merge of split input registers** (`xilinx_dsp_merge_input_ffs`, before matching): when the A or B port of a DSP
  is driven by several register cells (`$dff/$dffe/$sdff/$sdffe/$sdffce`) with the same positive clock, all bits
  0/x init, no async reset / aload, and compatible enables, the bits are re-cut into one cell; a sync reset not all
  bits share is moved into D (`FfData::unmap_srst`, which also moves the enable where reset has priority). Pure
  restructuring (same D/Q per bit, inits kept); then the normal matcher packs A2REG/B2REG. picorv32: the operand sign
  bit (`rs1[32]`, own reset) was what kept two DSPs without input registers.
- **Two-register A/B cascade** (cascade.pmg): ACOUT->ACIN / BCOUT->BCIN through two fabric registers when the
  previous DSP has AREG/BREG = 2 (ACASCREG/BCASCREG = 2), enables/resets checked against CEA1/CEA2/RSTA (stricter
  than needed: the second register's enable must equal both CEA1 and CEA2). Register reset value must be 0, init 0/x
  (in_dffe). FIR delay line.
- **Register moved behind an adder tree** (`xilinx_dsp_retime_output_ffs`, after cascades): a `$dff/$dffe` (no reset,
  positive clock, init all x) whose D is a tree of fabric `$add` cells (outputs read by nothing else) whose leaves are
  P bits of DSPs with PREG = 0 (plus constants) is replaced by one register per DSP on its P bits (same clock, same
  enable, init x); each is packed into PREG when P and PCOUT feed nothing else and the clocks match (CEP = the enable,
  RSTP = 0), else stays in the fabric. This is a **retiming across the adder, not a new stage**.
- Latency / behaviour: **no pipeline stage is added anywhere**; registers only move into DSP stages (AREG/BREG
  A1/A2, ACASCREG/BCASCREG, PREG; MREG/CREG/ADREG/DREG are unchanged from stock). Cycle-exact from power-up EXCEPT
  issue 2 (constant leaf) and issue 3 (inverted DSP clock) above, both closed by 0005.
- Registers with: sync reset (value must be 0 to be absorbed; non-zero reset stays in fabric: `wide_rst1`), enable
  (`enable`, `wide_en`, `rst_en`), INIT != 0 (never absorbed; `wide_init`, `init1_in`; a 1 bit outside the slice:
  issue 1 without 0004), fanout to fabric (register stays for the other users / is duplicated: `fanout`,
  `wide_fanout`), another clock domain (merge requires one clock; the moved register keeps its own clock and is only
  packed into a DSP with the same clock: `two_clk`, `two_clk_in`), falling edge (never merged / moved / absorbed:
  `neg_edge`, `mixed_edge`), async reset (never: `async_rst`).

## Why it was opt-in, and whether the reasons hold
`git log -S dsp_pipeline`: added 2026-11-06 (49ab30c / 65bbd82 checkpoints), opt-in in ofx 0.1 (3598e68,
docs/release-0.1.md), coupled to synth_depth "auto" in 93b1d8f. Reasons written down (docs/ofx.md,
docs/release-0.1.md, docs/qor-vivado.md Finding 8):
- "changes every multiplier netlist" - true and the point of it; designs without DSP48E1 do not change (below).
- "equivalence by random simulation only" - now: strict power-up proofs with the DSP MODELLED on 26 corner cases,
  and a multiplying firmware in lockstep on rv_mul / rv_big (below). Finding: **the bench firmware has no RV32M
  instruction** (build/qor/src/rv_*_p5/main.hex: 0 MUL/MULH/...; the program drives the custom-0 RM slot), so every
  earlier "lockstep" pass on rv_mul / rv_big never reached the multiplier; Finding 8 already said so for rv_big.
- "FIR slower in Vivado's P&R (215.75 -> 205.68 MHz)" - Vivado's own P&R, one run, older stack. FIR speed on the
  release stack was NOT measured here (stopped at the wrap-up; FIR P&R killed before export).
- The two yosys DSP bugs (docs/drafts/yosys-xilinx-dsp-clk-polarity.md): both live in xilinx_dsp.pmg / in_dffe,
  i.e. in the DEFAULT pass too. Clock polarity: dsp_pipeline adds one new path (PREG packing of moved registers,
  issue 3, closed by 0005); its two-register cascade uses in_dffe and inherits the stock behaviour (not closed:
  needs the clk-polarity patch rebased onto 0001, textual conflict in xilinx_dsp_cascade.pmg; only instantiated
  cascaded DSPs with an inverted clock). Pre-adder: **reproduced in the shipped default** (case `preadd_shared`,
  RTL vs netlist differs, off and on identical netlists); 0006 fixes it for every build once dsp_pipeline is the
  default (the qor pass then runs everywhere).
- Not in the notes, found here: issue 1 (dsp-init missing; dsp_init became a default after dsp_pipeline was made,
  7a130a7, and dsp_pipeline silently replaces it) and issue 2.

## Functional safety
Method (all strict, from power-up): (a) `flow/dsp_pipeline_check.py` - each case synthesized with ofx's script at
ee3c0c2 (installed plugins or a plugin dir), simulated RTL / off / on (Icarus, yosys cells_sim.v, DSP48E1 model
clocked by CLK ^ IS_CLK_INVERTED from docs/drafts/yosys-xilinx-dsp-clk-polarity/mk_sim_lib.py, random stimulus,
every output 0.5 ns before every edge of every clock incl. the power-up sample, FF INIT x = configured value), plus
`flow/synth_timing_equiv.py check_seq` (strict miter) with **the DSP48E1 modelled by yosys's cells_sim.v
behavioural model** (not cut; registers power up at 0; `$mul` lowered to gates). The one-clock miter is blind to clock
edges and domains: those cases rely on simulation. Self-checks: the proof found issue 2 (cex cycle 0); the sim found
issues 2 and 3. (b) `flow/dsp_mul_lockstep.py` - rv_mul / rv_big with a hand-assembled MUL/MULH/MULHSU/MULHU firmware
(corner operands x corner operands, then xorshift streams), every result nibble to the LEDs, off vs on netlist in
lockstep from cycle 1; the RTL's products against Python's.

### Corner cases (installed plugin / qorfix = +0004+0005 / qorfix2 = +0004-0006)
| case | what | pipeline acts (merged / moved / PREG) | installed | +0004/0005 | +0004-0006 |
|---|---|---|---|---|---|
| basic_u | unsigned 16x16, input and output registers | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| wide_mixed | picorv32 fast-mul shape: sign bit with its own reset (merge), 4 DSPs, rd behind the adder tree (retime) | 2 / 1 / 2 | sim =, seq proven | sim =, seq proven | sim =, seq proven |
| signed_pipe | signed 24x17, A1/A2, B1/B2, M, P | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| wide_en | as wide_mixed with an enable on rd (retimed $dffe) | 2 / 1 / 2 | sim =, seq proven | sim =, seq proven | sim =, seq proven |
| wide_rst | resets everywhere (rd with reset is not retimed) | 2 / 0 / 0 | sim =, seq proven | sim =, seq proven | sim =, seq proven |
| wide_rst1 | input registers with a non-zero reset value (DSP registers reset to 0) | 1 / 1 / 2 | sim =, seq proven | sim =, seq proven | sim =, seq proven |
| wide_init | INIT != 0 on input and output registers | 1 / 0 / 0 | sim =, seq proven | sim =, seq proven | sim =, seq proven |
| wide_const | constant addend in the adder tree behind the DSPs, enabled output register | 2 / 1 / 2 | **sim off != on**, seq **FAILED** | sim =, seq undecided | sim =, seq undecided |
| wide_fanout | input registers and rd also read by fabric logic | 2 / 1 / 2 | sim =, seq proven | sim =, seq proven | sim =, seq proven |
| init1_slice | register cell with a 1-init bit outside the slice that feeds the DSP (the dsp-init case) | - | off ok / on **ASSERT** | sim =, seq identical netlists | sim =, seq identical netlists |
| init1_in | 1 init inside the A register | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| fanout | input and product registers shared with fabric logic | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| ab_shared | one register on A of one DSP and B of another | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| enable | different enables per register | 0 / 1 / 2 | sim =, seq proven | sim =, seq proven | sim =, seq proven |
| rst_en | reset over enable and enable over reset | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| async_rst | asynchronous reset on the input registers | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| preadd | pre-adder with AD register | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| preadd_shared | a register that is the pre-adder's input and a multiplier operand (pre-adder bug shape) | 0 / 0 / 0 | sim =, seq identical netlists, RTL vs off **!=** / on **!=** | sim =, seq identical netlists, RTL vs off **!=** / on **!=** | **sim off != on**, seq **FAILED**, RTL vs off **!=** / on = |
| acc | multiply-accumulate (P feedback) with reset and enable | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| macc_c | post-adder with the C register | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| mixed_edge | rising-edge input registers, falling-edge product registers | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |
| two_clk | input registers on clk, product registers on clk2 | 0 / 1 / 0 | sim =, seq proven | sim =, seq proven | sim =, seq proven |
| two_clk_in | the two operands' registers on different clocks | 0 / 1 / 0 | sim =, seq proven | sim =, seq proven | sim =, seq proven |
| cascade2 | systolic FIR, two registers per tap on the A path (ACASCREG = 2), P cascade | 0 / 0 / 0 | sim =, seq proven | sim =, seq proven | sim =, seq proven |
| inv_dsp | instantiated DSP48E1 with IS_CLK_INVERTED=1, PREG=0, P outputs summed into a rising-edge register | 0 / 1 / 2 | **sim off != on**, seq proven, RTL vs off = / on **!=** | sim =, seq proven | sim =, seq proven |
| neg_edge | falling-edge registers | 0 / 0 / 0 | sim =, seq identical netlists | sim =, seq identical netlists | sim =, seq identical netlists |

Reading: the installed plugin fails 3 cases on its own account (init1_slice ASSERT = issue 1, wide_const = issue 2, inv_dsp = issue 3); +0004/0005 closes all three (wide_const: no register is moved any more; the remaining difference is the input-register merge, simulation equal, strict proof undecided after dprove + 300 s PDR). preadd_shared is the pre-adder bug of the DEFAULT pass (RTL != netlist on both sides, identical netlists); with 0006 the dsp_pipeline netlist equals the RTL while the default (off) one stays wrong, so "sim off != on" in that column is the fix, not a regression. neg_edge: one DSP, no register absorbed (falling edge), identical netlists. cascade2 did not reach the new two-register cascade path (stock already packs AREG = 2 per DSP); the real user of that path is the FIR (below).

### Designs
345 stand-alone syntheses (`python3 build/dq/syn_all.py`: every QoR-suite design, the bench designs, blinky,
rv_soc, designs/{gap,xdc,drc,timing,power}, Verilog examples; build/dq/syn/summary.json) + VHDL examples
(build/dq/vhdl.py). With the installed plugin:
- **no DSP48E1: 282 designs, yosys JSON identical** on vs off (creator line aside). axi_xbar (suite and example)
  differs between two runs of the SAME script (`$display` cell numbering, yosys run-to-run noise), not by the option.
  36 designs (DFX static / RM sources that do not elaborate stand-alone in this reader) failed on BOTH sides: not
  covered here (no DFX RM with DSP was checked: designs/dfx_dsp).
- DSP48E1 and **identical** netlist: bgm (22), or1200 (4), stereovision1 (152), gap_dsp* (7 designs), power pw_dsp*
  (4), x_neg_dsp, drc_dsp_nopipe, vhdl_mixed (1, VHDL): the option does not touch them.
- DSP48E1 and the netlist **changes**: rv_mul, rv_big (bench, suite, gap_qor_rv_mul*), fir (bench + suite, 32 DSPs),
  raygentop (18), vexriscv (4). **diffeq2 (52): does not synthesize with the option (issue 1)**; with 0004-0006 it
  synthesizes and its netlist is IDENTICAL to the default's.
- With 0004-0006 the dsp_pipeline netlists of rv_mul / rv_big (rel + abs naming, synth_depth auto and false: 8 / 8),
  fir, raygentop, vexriscv are **byte-identical** to the installed plugin's (build/dq/logs/netfix.out,
  build/dq/fix2syn.sh): the fix changes only the corner cases.

| design | strict power-up proof, DSP modelled (off vs on) | lockstep simulation |
|---|---|---|
| rv_mul, synth_depth false on both sides (isolates dsp_pipeline) | **PROVEN** (unbounded, 84 s) | MUL firmware 200 000 cycles: 0 mismatches off vs on, 1195 products, RTL products = Python |
| rv_big, synth_depth false | not finished: ABC dprove still running after 22 min (1924 latches, 37 k AIG nodes), stopped at the wrap-up; no verdict | MUL firmware 200 000 cycles: 0 mismatches, 1195 products = Python |
| rv_mul / rv_big product pair (synth_depth auto: depth mapping + pipeline vs stock) | not run (stopped at the wrap-up; queued behind rv_big) | (as above; the MUL-firmware netlists are the product scripts) |
| fir (bench, suite) | not run | random stimulus 40 000 samples: equal (only 17 distinct output values: weak); Finding 8: 200 000 cycles with coefficient loads, 0 mismatches |
| raygentop | not run | **inconclusive**: off output goes x (sample 9174 on), on stays 0; x-pessimism, not a defined mismatch |
| vexriscv | not run | inconclusive: output x on both sides throughout (wrapper) |
| suite rv_big | - | random stimulus: equal, but 1 output value (no activity) |

The bench firmware lockstep (`flow/retime_check.py --sim`, the evidence quoted so far) was not rerun: its firmware
never multiplies, so it cannot speak for the DSPs; flow/dsp_mul_lockstep.py replaces it for this question.

## Speed (Vivado timer, placement-complete exact import `xf`, product path)
Netlists `flow/ofx_netlist.py` with ofx/defaults.py at ee3c0c2 (copy build/dq/head; synth_depth "auto": with the
option rv_mul / rv_big keep the depth mapping, so ON = pipeline + depth, OFF = stock - the product difference);
nextpnr = release 0046 binary copy build/r46/bin/nextpnr-rel46 (8871b225) with ofx's own arguments at ee3c0c2
(`-o hardblock-timing -o dsp-cascade-place --placer static` + tuning args with crp=8 + `-o crit-bel-repair`),
installed tuned chipdb (795bcabe); `flow/dq_bench.py`, imports `flow/exact_xf.sh` (names xf_dq_*), table
`python3 flow/dq_tab.py`. Two namings: rel (yosys in the source dir = ofx with --rtl-root) and abs (absolute paths).
| design | naming | off s1 / s2 / s3 | on s1 / s2 / s3 | on vs off per seed | mean |
|---|---|---|---|---|---|
| rv_mul | rel | 97.30 / 102.59 / 98.77 | 132.63 / 134.79 / 132.43 | +36.3 / +31.4 / +34.1 | +33.93 % (sd 2.46, t 23.85, n 3) |
| rv_mul | abs | 104.98 / 99.58 / 102.56 | 137.68 / 134.72 / 136.87 | +31.2 / +35.3 / +33.5 | +33.30 % (sd 2.07, t 27.91, n 3) |
| rv_big | rel | 102.69 / 104.14 / 101.21 | 125.28 (m3) / 127.52 (m3) / 133.07 (m3) | +22.0 / +22.4 / +31.5 | +25.30 % (sd 5.34, t 8.20, n 3) |
| rv_big | abs | 107.91 / 107.43 / 104.48 | 130.60 (m3) / 129.10 (m3) / 131.27 (m3) | +21.0 / +20.2 / +25.6 | +22.28 % (sd 2.94, t 13.11, n 3) |

rv_mul: mean off 100.96 MHz, on 134.85 MHz (+33.57 %); paired +33.61 % (sd 2.06, t 39.91, n 6)
rv_big: mean off 104.65 MHz, on 129.47 MHz (+23.72 %); paired +23.79 % (sd 4.20, t 13.88, n 6)
all designs, paired on vs off: +28.70 % (sd 6.02, t 16.51, n 12)

(mN = N cells Vivado moved in the xf import, 3 on every rv_big ON import, 0 elsewhere; off rows: abs = the product
of today, matching build/bp's xf re-timings 104.98 / 102.56 and 107.91 / 104.48 exactly.)
Acceptance rule: positive mean (+28.7 %, t 16.5, n 12) and no design below baseline on its seed mean (every single
pair is +20 % or more): **PASSES**. rv_mul: 101.0 -> 134.9 MHz (the 22 % bench-vs-product gap closes and more);
rv_big: 104.7 -> 129.5 MHz. Designs without DSP48E1 cannot change (identical netlists). fir, raygentop, vexriscv
(netlists change) have NO speed run: fir P&R was stopped at the wrap-up (Finding 8's Vivado-own-P&R result,
215.75 -> 205.68 MHz, is the only number; inferred: not a latency risk for the CPUs, open for the FIR).

## Hardware truth
- DSP register bits, rv_mul / rv_big with the option (`flow/dsp_fasm_check.py RUN_DIR...`): **PASS 8 / 8 runs** (dq_on rv_mul / rv_big s1-3, dq_ona s1): every DSP48E1's AREG / BREG / ACASCREG / BCASCREG / MREG / PREG / C / D / AD / INMODE / OPMODE / ALUMODE / CARRYIN(SEL) register bits, IS_CLK_INVERTED and A / B cascade input in the FASM = the netlist's parameters, and the assembled bitstream decoded again (bit2fasm) = the FASM on every DSP tile. Negative
  control (PREG flipped in the expectation): detected on 4 / 4 DSPs.
- Bitstream-level firmware bench (flow/bit2netlist.sh, fasm2bels): **not possible** for rv_mul / rv_big: fasm2bels
  has no DSP_L / DSP_R tile model (docs/equiv.md); and the bench firmware does not multiply anyway.

## Draft (ready to apply; NOT applied: ofx/ and install/ belong to the release agents)
- `docs/drafts/yosys-dsp-pipeline-default/0004..0006-*.patch` -> install/patches/yosys/ (after 0003);
  `install/patches/yosys/TREE` = `10201f37fff881d9daa54064b6a7576df00f4cbc` (checked: upstream 3718f7f13 + git apply of
  0001-0006 = this tree; without 0006: 8107f3f861df64150c814176c6e880c9898261f7).
- install/install.sh `build_yosys_plugins`, after `plugin_cxx "$PLUGINS/xilinx_dsp_qor.so" ...`:
  `echo "xilinx_dsp_qor.so carries install/patches/yosys 0004-0006 (dsp-init, -pipeline guards, pre-adder)" > "$PLUGINS/xilinx_dsp_qor.default-safe"`
  (the stamp key already hashes the patch series, so the plugin rebuilds).
- `docs/drafts/ofx-dsp-pipeline-default.patch` (against ee3c0c2): ofx/defaults.py `"dsp_pipeline": True` +
  `default_plugins["dsp_pipeline"] = "xilinx_dsp_qor.default-safe"`; docs/ofx.md row. Hand-apply if the working tree
  moved (two edits).
- install/defaults_noop.py (not drafted as a patch: the file has two agents' uncommitted hunks): its synthesis no-op
  checks compare the default script with `synth_depth` off against plain synth_xilinx on blinky / rv_soc / fir; with
  dsp_pipeline on, **fir FAILS** that check on purpose (32 DSPs, FF 1589 -> 597). Make those comparisons with
  `dict(on, synth_depth=False, dsp_pipeline=False)`, and add one dsp_pipeline function check, e.g.
  `python3 flow/dsp_pipeline_check.py --plugins <prefix plugins>` (exit 0 required once 0004-0006 are installed;
  ~40 min) or at least the cases wide_const, init1_slice, inv_dsp, preadd_shared.
- Regression stages that change: **defaults** (fir, above); nothing else expected: noop / identity use recorded
  netlists or rv_pr (no DSP); ofx / smoke / smoke_rvpr / revalidate build blinky, rv_soc, rv_pp*, rv_pr (no
  DSP48E1: identical JSON, `build/dq/syn`); cli builds vhdl_mixed (1 DSP48E1, JSON identical with the option,
  build/dq/vhdl.py) and the blinky / dfx examples (no DSP).
- Ride with the synthesis default change? **Yes**: it is a synthesis default, its regression footprint is the
  defaults stage, which that change reruns anyway; and synth_depth "auto" already keys on dsp_pipeline (rv_mul /
  rv_big get the depth mapping only with it). It needs the install patch (plugin rebuild) in the same release.

## Open
- Strict proofs of the whole netlists (off vs on, DSP modelled; `bash build/dq/big_seq.sh`): rv_mul with
  synth_depth false on both sides PROVEN (build/dq/big/rv_mul_nodepth/seq_result.json). Still MISSING as a proof: rv_big (dprove did not finish in 22 min, stopped at the wrap-up) and the product pairs (depth mapping + pipeline vs stock, rv_mul and rv_big), which mix a LUT remapping into the comparison; the proofs waited the whole session for build/vivwd/heavy.lock (release-0047 full imports) and got it at 19:05. Resume: `bash build/dq/big_seq.sh` (holds the lock; rv_mul_nodepth is cached as proven).
- wide_const with the fix: simulation equal; strict proof UNDECIDED (dprove + 300 s PDR; a longer PDR stuck in frame
  2 was stopped). Its only remaining difference is the input register merge (no register is moved any more).
- vexriscv / raygentop / fir (netlists change): only random-stimulus simulation (vexriscv x throughout, raygentop
  x-vs-0 from sample 9174, fir weak coverage) - no proof, no speed run. DFX RMs with DSP (designs/dfx_dsp) not
  covered (did not elaborate stand-alone in build/dq/syn_all.py).
- The miter's seq artifacts of the corner cases were deleted (disk); the summaries (build/dq/check*/summary.json)
  and the reproducers remain; rerunning the check rebuilds everything.
- FIR speed on the release stack, the clk-polarity patch rebased onto 0001.

## Resume
```bash
cd ~/open-dfx-xc7
python3 flow/dsp_pipeline_check.py                                   # 26 cases, installed plugin (FAIL: issues 1-3 + pre-adder)
python3 flow/dsp_pipeline_check.py --plugins build/dq/plug/qorfix2 --tag _fix2   # with 0004-0006
bash build/dq/plug.sh qorfix2 $PWD/install/patches/yosys/0001-*.patch docs/drafts/yosys-dsp-pipeline-default/000[456]-*.patch
python3 flow/dsp_mul_lockstep.py [--plugins DIR --tag T]             # MUL firmware lockstep rv_mul / rv_big
python3 build/dq/syn_all.py --jobs 4                                 # on vs off over every Verilog design (build/dq/syn)
python3 flow/dq_bench.py --designs rv_mul rv_big --variants dq_off dq_on dq_offa dq_ona --seeds 1 2 3 --run
setsid nohup bash build/dq/vq.sh 2 > build/dq/logs/vq.out 2>&1 < /dev/null &   # exports + xf imports (touch build/dq/logs/vq.stop)
python3 flow/dq_tab.py rv_mul rv_big
python3 flow/dsp_fasm_check.py build/qor/oxc7/dq_on/rv_mul_p5/s{1,2,3} build/qor/oxc7/dq_on/rv_big_p5/s{1,2,3}
bash build/dq/big_seq.sh                                             # whole-design strict proofs (heavy.lock), then firmware sims
```
