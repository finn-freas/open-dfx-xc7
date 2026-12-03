# WIP: the sequential equivalence check was half-blind; fixed, every proof rerun

## VERDICT (2026-11-11 18:10, final for this session)
- **Every proof behind a committed default holds under the strict check.** No counterexample anywhere; nothing
  needs switching off.
  - `[build] synth_depth = "auto"` (93b1d8f) on block RAM netlists: bram, syn2 netlist of the CURRENT committed flow
    (`ofx build`, defaults: "synth_depth: auto, on (block RAM, no DSP48E1)") against the same flow with
    `synth_depth = false`: **proven, unbounded** (strict miter, ABC dprove/PDR, 8 s; 24 block RAMs equal by name, type
    and every parameter; 0 x bits; one clock; 0 flip-flops without INIT) and again by register correspondence.
    The older netlists the note quoted (x1_cal_syn2 = syn2, syn2rc, syn2rc13, syn2rb, sgrtn): proven, unbounded.
  - rv_soc (the other block RAM design `auto` switches): its evidence was the firmware lockstep only (not the weak
    check); now also **proven, unbounded** (synth_depth netlist vs plain synth_xilinx, the netlists of today's
    release regression defaults stage, register correspondence, 12 s).
  - Release regression netlists blinky / fir, synth_depth vs plain synth_xilinx: proven, unbounded.
- hft_tick syn2 (not a default; `synth_depth = true` only): **proven, unbounded**, current flow pair and the old
  pair, by register correspondence (4678 flip-flops matched by name, next-state functions equal, 17 s / 64 s).
  The strict miter itself (9356 latches; dprove gave no verdict in 3600 s before the fix either) was not rerun to
  the end: stopped to run the register-correspondence proof first, not restarted at wrap-up. Not needed for an
  unbounded result; listed under Open.
- Results of the old check that were wrong: one. The 2026-11-08 negative control bram_k0 (a LUT INIT flip,
  reported as "equivalent, the bit is not observable") is NOT equivalent (cycle 1, `uart_rxd_out` gold 0 / gate 1).
  Every netlist pair claimed equivalent is equivalent under the strict check (syn2rt: open, see table). What changed: the old proofs did not prove anything for gold-0 / gate-1 mismatches or for block RAM / LUT RAM /
  DSP parameters; on the real bram pair the old check "proved" 6 of 16 broken netlists equivalent (table below).
- The release regression did not check synth_depth's function at all (structural `kept_cells` only); now it does
  (install/defaults_noop.py: checker self-test + a power-up proof of the synth_depth netlist on blinky, rv_soc, fir).
- Announcement for other agents: `flow/synth_timing_equiv.py check_seq(out, gold, gate)` keeps its interface and
  its result keys (`proven`, `failed`, `log`), and is now strict. New: `check_regcorr`, `check_seq_bounded`,
  `netlist_facts`, `compare_cut`. Results land in NEW files (`miter_strict.*`, `seq_strict.log`); old
  `miter.aig` / `seq.log` in existing directories are the weak results and are never reused. An UNDECIDED dprove
  is now followed by `pdr` for `CONFIG["pdr_s"]` = 300 s (0 switches it off). For a synthesis recipe that keeps the
  flip-flops (LUT remapping: syn2, sgrtn, c_unit ...) `check_regcorr(out, gold_json, gate_json)` is unbounded and
  takes seconds where the miter takes an hour (hft_tick 17 s, rv_soc 12 s).

## The hole (confirmed)
`miter -equiv -ignore_gold_x` builds "gold bit is x OR gold == gate"; the following `setundef -zero` turns the x
constant of that test into 0, so it became "gold == 0 OR gold == gate": every cycle in which a gold output is 0 was
ignored. Reproducer `build/rt/inittest` (INIT 0 vs 1 on a flip-flop driving a pin: "Networks are equivalent") and the
self-test below: the old check "proves" `init01`, `lutbit` and `bram_param`.

Two more holes found while fixing it:
1. Cut hard cells were compared only at their pins. `expose -evert` removes the cell, so block RAM contents
   (INIT_xx / INITP_xx), INIT_A/B, SRVAL, DOx_REG, WRITE_MODE, widths, LUT RAM INIT, DSP attributes never reached the
   miter: a netlist with different RAM contents was "equivalent" (`bram_param`; real bram: `raminit`, `ramreg`).
2. ABC's dprove prints `UNSATISFIABLE` (not "Networks are equivalent") when the miter collapses to a combinational
   one; flow/retime_check.py's strict copy did not accept it (conservative only). And dprove writes `sm01.aig` into
   its working directory (= the repo root before; that is where the untracked `sm01.aig` comes from).

## The fix (flow/synth_timing_equiv.py)
`check_seq` (strict; default):
- `miter -equiv -flatten gold gate` WITHOUT `-ignore_gold_x`: every output and every input pin of every cut hard cell
  compared in every cycle from power-up; hard-cell outputs are free inputs shared by name (an over-approximation of
  the block: equal inputs every cycle + equal parameters = equal behaviour).
- x handling, option (a) of the brief: both sides get the same defined initial state. On a 7-series device every
  flip-flop is loaded from its INIT at configuration (GSR), so there is no unknown register state: a flip-flop
  without INIT gets the primitive's power-up value (FDRE / FDCE 0, FDSE / FDPE 1; `hw_init`, as before), and that
  value is then compared, not ignored. Leaving such registers free (option b) would only be needed for state with
  no defined power-up value, which the FPGA does not have. Caveat: hw_init assumes nextpnr writes the primitive
  default for a missing INIT; every netlist proved here has 0 flip-flops without INIT except fir (992, the same
  rule on both sides; inferred harmless). The bits still x after that (x / z on cell inputs or outputs) are tied to
  0 on both sides and counted (`x_tied_zero`); every proof below: 0, except hft_tick (8 RAM64M DIA pins x on both
  sides, the same cell pins, so the same hardware value on both).
- Cut cells must be the same on both sides: name, type, every parameter (`compare_cut`; a difference = `failed`).
- Clocks: the AIGER miter has one implicit clock; the result lists the flip-flop clock roots per side and marks
  more than one / an inverted clock (`caveat_clock`). All proofs here: one clock.
- A dprove that ends UNDECIDED gets `pdr -T CONFIG["pdr_s"]` (900 s) on the same miter.
- On failure: `cex` = first differing output from a yosys `sat` replay (cycle, signal, gold / gate values, driving
  cells).
- `check_seq(..., UNSOUND_ignore_gold_zero=True)`: the old miter, kept only so the self-test can show the hole.

`check_regcorr(out, gold_json, gate_json)` (new; for variants that keep the flip-flops, like synth_depth): every
FDRE / FDSE / FDCE / FDPE is replaced by its next-state function (Q = free input shared by name; reset ? value :
CE ? D : Q with the pin inversions = compared output; clock net = compared output); SRLs and hard cells cut;
flip-flops must match by name, type and parameters (INIT). The combinational miter (ABC `&cec -m`) then shows equal
outputs, next states, clocks and hard-cell inputs for EVERY state and input; with equal initial states that is
equality from power-up for all cycles (induction over cycles). Unbounded, and fast where dprove is hopeless
(hft_tick: 17 s). A mismatch is only "inconclusive" (the state may be unreachable). It compares next states, not
pins, so xilinx_dffopt moving logic between CE and D is fine (self-test `rc_ce_fold`; the first pin-level version
was inconclusive on hft_tick for exactly that reason).

`check_seq_bounded(out, gold, gate, frames, ...)`: ABC bmc3 over `frames` cycles from power-up + sim3 random
simulation of the same strict miter (every output, every cycle).

`check_struct` is unchanged but documented as NOT a power-up proof (equiv_induct has no base case).

flow/retime_check.py: `check_seq_strict` now calls `check_seq`; `--seq` also compares the parameters of the DSP48E1
it cuts (`dsp_cut_diff`).

## Self-test (flow/equiv_seq_check.py --run; wired into flow/full_check.sh and install/defaults_noop.py)
| pair | expected | strict | old check |
|---|---|---|---|
| init01: flip-flop driving the output, INIT 0 vs 1 | not equivalent | cex frame 0 | "proven" |
| lutbit: one LUT bit reachable only when a register is 0 (gold 0 / gate 1) | not equivalent | cex frame 1 | "proven" |
| lutbit_rev: the same, gold 1 / gate 0 | not equivalent | cex frame 1 | cex |
| equiv_recode: gate keeps the inverted state (other INIT, other LUTs) | equivalent | proven | proven |
| equiv_xinit: FDRE INIT x vs 0 | equivalent | proven | proven |
| xinit_fdse: FDSE INIT x vs 0 | not equivalent | cex frame 0 | cex |
| bram_param: block RAM INIT_00 one bit | not equivalent | cut cells differ | "proven" |
| bram_equiv: same block RAM netlist | equivalent | proven | proven |
| rc_equiv / rc_ce_fold (check_regcorr) | equivalent | proven / proven | - |
| rc_init / rc_lutbit (check_regcorr) | not equivalent | INIT differs / mismatch | - |
12 / 12 pass.

## Negative controls on the real pair (bram, current flow, gate = syn2 netlist mutated; build/eqfix/mutants.py)
16 single changes to the syn2 netlist of the current flow, each proved against the default-mapping netlist.
Strict check: 16 / 16 NOT equivalent. Old check: 6 of 16 "proven equivalent" (all gold-0 / gate-1 or a parameter).
| mutant | change | strict check (first differing output) | old check |
|---|---|---|---|
| lut0 | LUT3 INIT bit 6 | cycle 1, block RAM DIADI | not proven |
| lut1 | LUT2 INIT bit 3 | cycle 3, `led` 0101 vs 0100 | not proven |
| lut2 | LUT2 INIT bit 0 | cycle 0, block RAM DIADI (gold 0 / gate 1) | **"proven"** |
| lut3 | LUT2 INIT bit 0 | cycle 2, block RAM DIPADIP 1011 vs 1111 | **"proven"** |
| lut4..lut6 | LUT4 / LUT3 / LUT3 INIT bits | cycle 2 / 1 / 2, block RAM DIADI | not proven |
| lut7 | LUT2 INIT bit 3 | cycle 0, block RAM DIADI | **"proven"** |
| ffinit0..3 | FDRE INIT 0 -> 1 | cycle 0, block RAM DIADI | not proven |
| ffinit4 | FDRE INIT 0 -> 1 | cycle 1, `led` 0000 vs 0010 | **"proven"** |
| ffd | a flip-flop's D on another flip-flop's D net | cycle 1, block RAM DIADI | not proven |
| raminit | block RAM INIT_00 one bit | cut cell parameter differs | **"proven"** |
| ramreg | block RAM DOA_REG 0 -> 1 | cut cell parameter differs | **"proven"** |

The negative control of 2026-11-08 (`build/qor/synx/equiv/neg/bram_k0`, docs/wip/synthesis.md: "7 of 8 flips found,
the remaining flip proved equivalent, i.e. that bit is not observable") was this hole: strict, k0 is NOT equivalent,
cycle 1, `uart_rxd_out` gold 0 / gate 1. 8 / 8 negative controls are detected.

Negative controls for check_regcorr on hft_tick (mutants of its syn2 netlist) were queued and cancelled at
wrap-up (open). check_regcorr's own teeth so far: self-test cases rc_init (INIT flip, refused by the parameter
comparison) and rc_lutbit (a LUT bit reachable only with a register at 0: mismatch found); the cut-cell comparison
is the same code that caught raminit / ramreg on bram.

## Every result that rested on the old check, rerun strictly
Found by grep (`check_seq`, `ignore_gold_x`, `synth_timing_equiv`, `dprove`) over flow/, install/, ofx/, build/*
scripts and every `seq.log` under build/: callers flow/synth_depth.py `equiv`, flow/synth_area.py `equiv`,
flow/synth_timing_equiv.py `main`, flow/equiv_negctl.py, build/rt/*.sh (retiming, already strict). install/ and
ofx/ have no caller (install/defaults_noop.py and install/synth_noop_suite.py compare JSON / cells, no miter).
Inputs = the exact prepared netlists of the old run (`DIR/gold.hw.json`, `DIR/gate.hw.json`), results in
build/eqfix/proof/legacy/.

| result (old directory) | behind | old | strict | method, time |
|---|---|---|---|---|
| **bram syn2, current flow** (`ofx build` defaults = auto -> syn2, vs `synth_depth = false`; build/eqfix/sbx) | **default synth_depth = "auto"** | (new) | **proven, unbounded** | dprove (PDR) 8 s; check_regcorr 7 s (495 flip-flops) |
| bram x1_cal_syn2 (= syn2) build/qor/synx/equiv/bram/x1_cal_syn2_3f79d5a4f8f876a4 | the default's evidence (docs/wip/synthesis.md, place_bench.py) | equivalent | **proven, unbounded** | dprove 7 s |
| bram syn2rc_norm, syn2rc13_norm, syn2rb_norm (build/qor/syndepth/equiv/bram) | rejected recipes | equivalent | **proven, unbounded** | dprove 8 / 7 / 15 s |
| bram sgrtn_norm (synthesis-gap agent, draft `synth_depth = "timing"`) | draft, not wired | equivalent | **proven, unbounded** | dprove 10 s |
| bram syn2rt (ABC dretime) | rejected recipe | equivalent | **undecided** (open): no mismatch in 10 cycles of BMC from power-up (all inputs), none in 102400 random sequences of 500 cycles (sim3) | dprove 69 s UNDECIDED (its PDR 60 s); BMC stopped at frame 10 (435 s); retiming changes the flip-flops, so no register correspondence |
| bram negative control k0 (build/qor/synx/equiv/neg/bram_k0) | the check's own control | "equivalent" | **NOT equivalent** (correct) | cex cycle 1 |
| bram c_unit, cu_rep (build/qor/synarea/equiv/bram) | synthesis-area research, not adopted | equivalent | **proven, unbounded** | dprove 7 / 10 s |
| aes c_unit, sha256 c_unit (build/qor/synarea/equiv) | research, not adopted | equivalent | **proven, unbounded** | check_regcorr 57 s (2665 flip-flops) / 80 s (2676) |
| serv / sha512 / vtr_sha c_unit | research | no result (timeout) | not rerun (never claimed) | |
| **hft_tick syn2, current flow** (`synth_depth = true` vs `false`) | opt-in only (`auto` keeps the stock mapping on hft_tick) | (new) | **proven, unbounded** | check_regcorr 17 s (4678 flip-flops; 88 RAM64M + 648 RAM64X1S cut, parameters equal); strict miter not rerun (open) |
| hft_tick syn2 (build/qor/syndepth/equiv/hft_tick/syn2, the one the note called "did not finish") | same | no result (dprove 3600 s limit) | **proven, unbounded** | check_regcorr 64 s |
| **rv_soc synth_depth vs plain synth_xilinx** (the 2026-11-11 regression's defaults-stage netlists) | **default "auto"** (block RAM) | (lockstep only) | **proven, unbounded** | check_regcorr 12 s (751 flip-flops; 2 RAMB36E1, 14 RAM32M, ICAPE2 and the DFX slot `rm_slot` cut, parameters equal) |
| blinky, fir synth_depth vs plain (same regression) | regression designs | (structural only) | **proven, unbounded** | check_regcorr 2 s / 4 s (fir 32 DSP48E1 cut, parameters equal) |
| retiming netlists (build/rt/t1/check*, net/*/check seq.log) | not adopted | weak runs | already redone strictly by the retiming agent (`seq_strict.log`) | |

Bounds: none of the proofs behind a default is bounded; all are unbounded (all cycles from power-up).

Not affected: the retiming proofs (docs/wip/retiming.md) already used the strict miter (retime_check.py --seq);
the EQY path (flow/equiv.py, `ofx check equiv`, the regression's cli stage) models x in SAT (`-set-init-undef`,
`xprop`) instead of `setundef -zero` and compares register INITs itself, so it does not have this hole.
The firmware lockstep benches (rv_soc / rv_mul / rv_big) are simulation, not this check (they skip cycles 1-2).

## Regression (task 5)
Before: `install/defaults_noop.py` checked synth_depth only structurally (`kept_cells`: every non-LUT cell with the
same type and parameters), the `cli` stage proves RTL vs netlist with EQY on vhdl_blinky only (no block RAM, so
`auto` maps it with the stock script): a functionally wrong depth mapping could pass the release regression.
Now `defaults_noop.py` adds (only when synth_depth is on in the defaults):
- `sequential equivalence checker self-test` (flow/equiv_seq_check.py, 12 cases, ~30 s);
- per design (blinky, rv_soc, fir): "synth_depth netlist equivalent to plain synth_xilinx's from power-up, every
  output every cycle": check_regcorr, else strict check_seq (1800 s per ABC run). Offline on the 2026-11-11
  regression's own netlists: blinky proven (2 s), fir proven (4 s), rv_soc proven (12 s), all by register
  correspondence; plus the self-test (~30 s). The release regression's next run adds about a minute.
Edited after the 0046 regression had finished (pgrep empty); not yet run inside a regression.

## Also fixed on the way (all in flow/synth_timing_equiv.py)
- `expose -evert` leaves cells with internal `$`-names alone: hard cells with such names were never cut and the miter
  failed with "Unsupported cell type" (this is why DSP48E1 "could not be cut" in retime_check.py). Cut cells now
  get a public name (`pub$...`, the same on both sides) before the cut.
- Any cell type without a model (e.g. the DFX slot `rm_slot` of rv_soc) is cut and parameter-compared instead of
  failing the miter.
- dprove / pdr run in the proof directory (no more `sm01.aig` in the repo root); a cached AIGER or log is reused only
  when the stored miter command is the same (`miter_<tag>.cmd`).

## Open (not run; wrap-up)
- hft_tick: the strict miter (check_seq) with bounded fallback, for a second method next to check_regcorr;
  check_regcorr negative controls on hft_tick (mutants).
- bram syn2rt: PDR beyond 60 s (rejected recipe; not behind anything).
- rv_soc / rv_mul / rv_big through `ofx build` of the current flow (only rv_soc's regression netlists were proved;
  rv_mul / rv_big keep the stock mapping under `auto` unless dsp_pipeline is on).
- install/defaults_noop.py's new checks have not run inside a release regression yet.
- docs/wip/synthesis.md still says the k0 negative control was "not observable" (it is; see above).

## Files and commits
- e901e6d: flow/synth_timing_equiv.py (fix), flow/equiv_seq_check.py (self-test), flow/retime_check.py,
  flow/full_check.sh, install/defaults_noop.py (only these hunks; the crit_reroute hunks of the release-0047
  agent in the same file are left uncommitted). 718a6cd: PDR 300 s, regcorr replay off by default.
- build/eqfix/: sbx (HEAD tree of 0ee728c's ofx/flow, toolchain linked to ~/ofx-test/prefix-cb2; ofx projects
  bram_auto / bram_off / hft_on / hft_off), prove.py, lockrun.sh (heavy.lock, ulimit -v 7 GB, nice), mutants.py,
  proof/*/result*.json + logs (intermediates deleted), mut/bram/mutants.json, inputs/ (regression netlists).
- blinky / fir proofs (seconds, < 200 MB) ran without the lock; everything else under it, one at a time.

## Resume commands
```bash
cd ~/open-dfx-xc7
python3 flow/equiv_seq_check.py --run [--with-unsound]        # self-test, 12 cases (--with-unsound: old check too)
S=build/eqfix/sbx/proj
python3 build/eqfix/sbx/bin/ofx -p $S/bram_auto build --run   # netlists of the current flow (also bram_off, hft_on, hft_off)
bash build/eqfix/lockrun.sh bram python3 build/eqfix/prove.py $S/bram_off/build/impl/qor_bram.json \
    $S/bram_auto/build/impl/qor_bram.json build/eqfix/proof/bram_syn2_vs_off --regcorr
bash build/eqfix/lockrun.sh hft python3 build/eqfix/prove.py $S/hft_off/build/impl/hft_tick.json \
    $S/hft_on/build/impl/hft_tick.json build/eqfix/proof/hft_syn2_vs_off --regcorr --dprove-timeout 900 \
    --bmc 20 --bmc-timeout 900 --sim 1000 --sim-rounds 20      # open item: strict miter + bounded fallback
MUT_METHOD=regcorr bash build/eqfix/lockrun.sh hft_mut python3 build/eqfix/mutants.py $S/hft_off/build/impl/hft_tick.json \
    $S/hft_on/build/impl/hft_tick.json build/eqfix/mut/hft 8 5 3   # open item: regcorr negative controls
python3 build/eqfix/mutants.py GOLD.json GATE.json OUT [N_LUT N_FF SEED]   # strict vs old check on mutants
```
