# EQY equivalence checking (`ofx check equiv`) - work in progress

Workstream notes. Resumed 2026-11-10 after the hard stop; the first agent left no notes, the "state found" section is
reconstructed from the code and from `build/equiv/` (logs by mtime).

## What it is
- `ofx check equiv --from synth|bits|all [--gold auto|rtl|coarse] [--negctl] [--seq] [--run]` (ofx/cli.py
  `cmd_check_equiv`) calls `flow/equiv.py synth|bits`; results in `<project>/build/equiv/<mode>/{summary.txt,equiv.json,eqy.log}`.
- `synth`: RTL (gold) vs the yosys netlist (gate). `bits`: yosys netlist (gold) vs the netlist fasm2bels decodes from the
  bitstream (`flow/bit2netlist.sh` with `B2N_TOP`/`B2N_XDC`), flip-flops and hard cells named through the nextpnr placement.
- Hard blocks (BRAM, DSP, LUTRAM, MMCM, ...) are cut on both sides (pins become ports), parameters compared separately.
  Inferred hard blocks: gold goes through the run's own `synth_xilinx -run begin:fine` ("coarse" gold) - stated as trusted.
- `flow/equiv_bench.py`: runs it over a project list and writes `build/equiv/bench/results.json`.

## State found on disk (2026-11-10 11:11, when the first agent was killed)
| run (build/equiv/t or examples/*/build/equiv) | time | result |
|---|---|---|
| proto (hand EQY, blinky100) | 10:30 | PASS 5/5 |
| examples/blinky100 synth + negctl | 10:59 | PROVEN 5/5, negctl detected (INV made a buffer) |
| examples/vhdl_blinky synth | 10:59 | NOT PROVEN 0/4, sat=UNKNOWN (no shared register names with the GHDL netlist) |
| examples/vhdl_blinky bits | 11:02 | PROVEN 32/32 |
| qor_blinky synth (t/syn_blinky) | 11:05 | PROVEN 5/5 |
| qor_fir synth (t/syn_fir), coarse gold | killed 11:10 | 1732 partitions proven, 1 counterexample (`qor_fir.coef.0`), unfinished |
| qor_rv_soc synth (t/syn_rv_soc) | killed 11:11 | 114 proven, 6 unknown, unfinished (rerun to the end with that code: 635/824, 189 unknown, 430 s) |
- flow/equiv.py was last saved 11:11:15, after those two runs started. No `bits` run with hard cells, `--negctl` only
  in `synth`, equiv_bench.py never ran. No function "reconcile" existed; the constant-pin gap was `match_names()`
  deleting every cut hard-cell input pin that only one side has, whatever drives it.

## Finding on resume: the 11:11 code could prove a wrong design (fixed)
- Rerun of examples/blinky100 with the code as found: PROVEN, **negative control NOT DETECTED**, and `ofx` exit 0.
- Cause: each register was proven inside a partition that contains its own flip-flops (`sat -tempinduct`). EQY's miter
  accepts any gate value where gold is `x`; the gold `count` had lost the init of 4 bits (init attribute left on the
  `led` alias), `$add` with an x input is all-x, so gold was x forever and every gate "matched". Any gold register
  without a reset/initial value has the same problem. The 10:59 PASS predates that code state.
- Fix (flow/equiv.py `cut_state`): register correspondence. Flip-flop bits with a name both sides have form a class
  (aliases, duplicated/merged registers share a class); each class is cut on both sides: Q -> input `eqy_q.<name>`,
  D -> output `eqy_d.<name>`, clock -> `eqy_c.<name>` (enables/sync resets folded into D by `dffunmap`, async resets by
  `async2sync`), power-up values compared in Python. EQY then proves purely combinational partitions: nothing can rest
  on an undefined initial state. Flip-flops without a common name stay as state (sequential strategies) and are
  counted in the summary; gold ones without init are flagged WEAK.
- Other fixes: outputs isolated with inverter pairs (EQY cuts at every matched net; an output net that feeds other
  logic gave false counterexamples in `bits`); `[collect] join/group` (blinky 33 -> 6 partitions); gold RTL keeps every
  public alias (`setattr -set keep 1 w:*`, fixes vhdl_blinky synth); `--negctl` in both modes, a missed negative
  control fails the check; one-sided hard-cell pins: driven on one side = FAILED, constant on one side = listed;
  time limit kills the whole EQY process group; status PROVEN / FAILED / TIMEOUT / UNPROVEN.

## Results with the fixed code (log)
- 12:20 examples/blinky100 and examples/vhdl_blinky, synth + bits, all PROVEN with the negative control detected
  (6-33 partitions, 7-14 s each).

- 12:55 qor_rv_soc synth (build/equiv/t/syn_rv_soc): PROVEN 324/324, all combinational, negctl detected, 225 s.
  Needed register proposals for bits only one side has (`state_hints`): yosys opt_merge/opt_dff -sat/abc on a scratch
  copy proposes "constant", "same as register X", "unused"; `sim_hints` (iverilog random simulation, same stimulus on
  both sides) proposes more for what is left. Proposals are assumptions with proof obligations in EQY (constant: D
  equals the constant; same: all D equal; unused: replaced by a free input), never trusted.
  Without them the run "proved" (induction over x-initialised gold state, flagged WEAK) or failed.
- 13:10 qor_fir synth: 892/892 partitions, negctl detected, 685 s; reported FAILED only by a too coarse power-up
  comparison of merged classes (fixed after: per-name pairs + conflict check; rerun pending in the bench).
- 13:20 qor_bram synth: PROVEN 478/478 (1 partition by induction: 23 lfsr bits unnamed in the netlist; gold has
  init, not WEAK; the gold simulation failed on `$macc_v2`, fixed with maccmap), negctl detected.
- 13:25 qor_bram bits: NOT reconciled. fasm2bels gives 4 of the 24 RAMB36E1 as 2 RAMB18E1 each, READ/WRITE_WIDTH of
  unused ports decode as a width (netlist 0), 144 pins constant on gold only, 72 pins of the 4 split RAMs driven on
  gold only. This is the constant-pin / reconcile problem the first agent was on; state: every such pin is now
  classified and reported (constant vs driven), unused-port widths are counted separately, nothing is dropped
  silently; the RAMB36 <-> 2x RAMB18 pin mapping is NOT implemented, so `bits` on such designs is FAILED.

- 13:55 qor_rv_soc bits: PROVEN 936/936, negctl detected. The constant-pin problem was programmable pin inversion:
  yosys ties unused RAMB36E1 CLKBWRCLK/ENBWREN/RSTRAM*/RSTREG* to 0, the bitstream has them tied to 1 with
  IS_<pin>_INVERTED=1. `evert()` now compares pin xor IS_<pin>_INVERTED. Also: ICAP site list taken from the routed
  JSON (cell type there is ICAP_ICAP), RAM32M DID open on gold / driven on gate listed as "gold open", false logic
  loops of fractured LUT6_2 folded on the decoded side (CONFIG decoded_cleanup).
- 14:45 examples/axi_xbar bits: PROVEN 1335/1335, negctl detected. Needed the SRLC16E INIT from the FASM: fasm2bels
  returns INIT 0 for SRL16 (the bitstream has it right, LUT INIT[63:32] with every bit twice); `srl16_inits()`.
- Regression: `install/release_regress.sh --stages cli` (CLI_FLAT=vhdl_blinky, prefix ~/ofx-test/prefix-cb2,
  work ~/ofx-test/regress-eqv): 7 PASS 0 FAIL including the new `vhdl_blinky_equiv_synth` step (7 s);
  `flow/bit2netlist.sh rv_pr_xor_c ... xor pass` 11 vectors 0 fails, negative control `... andn fail` fails as required.
- Commit f78175f (code). Full table: docs/equiv.md "Benchmark" (build/equiv/bench/results.md).

## Open
- `synth` examples/vhdl_mixed: stopped after 400 s in the sequential strategies. 48 gold register bits (`acc`, `crc`,
  `_05_`) have no name in the netlist yosys makes from the GHDL-converted Verilog and the simulation proposals did
  not pair them. Look at `examples/vhdl_mixed/build/equiv/synth/sim_gold.iverilog.log` and
  `python3 build/eqv_simdbg.py examples/vhdl_mixed/build/equiv/synth acc` first.
- `bits` with a RAMB36E1 that fasm2bels returns as two RAMB18E1 (qor_bram: 4 of 24): pin and parameter mapping
  RAMB36 <-> 2x RAMB18 not implemented -> FAILED on the hard-cell comparison.
- `bits` with DSP48E1: NOT RUN (fasm2bels has no DSP tile model).
- Hard-cell parameters only one side gives are not checked against primitive defaults; pins constant on one side
  and open on the other are listed, not compared (no table of open-pin defaults).
- qor_rv_big not built/checked (nextpnr time); qor_fir does not place with the plain toolchain here (32 DSP), its
  `synth` check needs only the yosys outputs.
- Sequential leftovers use EQY `sat`/`seq`/PDR; a failing design with unmatched state runs every strategy on every
  failing partition (slow). `seq` depth 40 on DSP-sized cones can take minutes.
- Helper scripts of this session are in build/ (untracked): eqv_run1.sh, eqv_syn.sh, eqv_cex.sh (counterexample of
  a partition), eqv_unm.py (unmatched flip-flops), eqv_cls.py (labels and hint groups), eqv_pins.py (constant pins
  and inversions of hard cells), eqv_simdbg.py (simulation traces), eqv_kill.sh / eqv_kill1.sh.

## Resume
    cd ~/open-dfx-xc7
    python3 bin/ofx -p examples/vhdl_blinky check equiv --from all --negctl --run
    python3 flow/equiv_bench.py --negctl --run        # table: build/equiv/bench/results.json
    bash build/eqv_kill.sh                            # stop this workstream's EQY runs only
