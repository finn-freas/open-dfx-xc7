# DRAFT release note: `synth_depth = "auto"` takes the timing mapping behind a two-part gate (branch timingdef)

Status: prepared, NOT installed. Branch `rel54` = timingdef rebased onto master 8704011; the 10-stage release
regression PASSED on it (section "Regression").
Verdict basis: Vivado 2025.2 timer on the **xr exact import** of `ofx build` (placement-complete import, Vivado
routes). The shipped table by faithful full import follows after install.

## What changes
`synth_depth = "auto"` (the default) keeps everything it did before and adds one step. Where it keeps the depth
mapping (part 1 of the gate, synth_redo's own condition: the netlist has block RAM and either no DSP48E1 or
`dsp_pipeline` on), yosys runs once more with the `"timing"` mapping (recipe sgrtnw7) and the timing netlist replaces
the depth one only when the depth model (ofx/depth_model.py, mean arrival of the 50 worst endpoints) puts it more
than 0.05 ns earlier (part 2). Otherwise the depth netlist stays byte for byte.

- Netlists without block RAM, or with DSP48E1 while `dsp_pipeline = false`: never reach the gate, byte-identical to
  release 0053 (checked: hft_tick both namings; rv_mul, rv_big with `dsp_pipeline = false`).
- An explicit `synth_depth` (`true`, `false`, `"timing"`) skips the gate (checked: rv_soc, bram with `true`).
- `ofx dfx` builds keep the stock mapping: flow/build_pr_native.py synthesizes with its own synth_xilinx and never
  reads `synth_depth` (unchanged by this branch, no warning needed: nothing is dropped that a DFX build had before).
- Build key: the timing script, the gate constants (model, its delay constants, 50 endpoints, 0.05 ns) are in the
  plan, so EVERY project with the default `synth_depth` is rebuilt once after the install, also those without block
  RAM; the netlist changes only where the gate keeps the timing mapping. `<impl>/synth_auto.txt` holds the sha256 of
  the netlist kept, its mapping (stock / depth / timing) and the seconds of the further syntheses + model; while the
  FASM exists an unchanged build keeps that netlist without synthesizing again, so a project does not change mapping
  between runs without a source change. Opt-out: `synth_depth = true` (the depth mapping as in 0053).
- One decision for `ofx build` and the helpers that mirror it (defaults.auto_scripts + defaults.auto_mapping:
  synth_redo, then the gate): flow/ofx_netlist.py, flow/dsp_pipeline_check.py, flow/dsp_mul_lockstep.py and
  flow/frontend_identity.py give the netlist `ofx build` gives (checked: build/synround/helpers_proof.txt).
- Cost: one more yosys run plus the model on netlists with block RAM (10-26 s on the measured designs; on a
  large design a second full synthesis), measured, synthesis only, this machine:
  rv_soc 10.2-11.0 s, bram 8.6-9.4 s, rv_mul 12.5-13.1 s, spree 8.8-9.5 s, vexriscv 15.8-16.1 s, raygentop
  17.6-18.6 s, mkdelayworker 20.1-21.1 s, rv_big 25.5-25.7 s. None on hft_tick (no block RAM).

## Which designs change (gate outcome, synthesis-only netlists; timingdef's own netlists equal the round-1 ones)
| design | naming a | naming b |
|---|---|---|
| rv_soc | timing (model 5.890 -> 4.833 ns) | timing (5.824 -> 4.831) |
| rv_mul | timing (5.809 -> 4.958) | timing (5.853 -> 4.962) |
| rv_big | timing (5.839 -> 4.956) | timing (5.841 -> 4.957) |
| raygentop | timing (6.171 -> 5.493) | timing (6.102 -> 5.460) |
| mkdelayworker | timing (5.515 -> 5.093) | depth kept (5.137 vs 5.153) |
| bram | depth kept (5.755 = 5.755) | depth kept |
| vexriscv | depth kept (7.003 vs 7.018) | depth kept |
| spree | depth kept (6.491 vs 9.280) | depth kept |
| hft_tick | no block RAM: stock, gate not run | same |

## Speed (Vivado timer, xr import, wns_noicap decides, 5 ns clock, 2 namings x 3 seeds unless stated)
Gated timing mapping against today's default netlist of the same point, paired on the seed. Round 1 (rv_soc,
rv_mul, rv_big; rv_soc's imports reused from worker syntime after FASM identity) and round 2 (the two fresh designs,
chosen on the default netlist only and pre-registered before their first import; importer = branch xrram 8704011 on
both sides, which unlocks mkdelayworker's LUT-RAM slices and leaves every import that completed before unchanged).

| design | naming a (3 seeds) | naming b (3 seeds) | design mean | full wns |
|---|---|---|---|---|
| rv_soc | +3.45 % | +16.35 % | **+9.90 % (t 2.26)** | +2.80 % (ICAP path) |
| rv_mul | +14.86 % | +4.10 % | **+9.48 % (t 3.76)** | +1.40 % (ICAP path) |
| rv_big | +10.05 % | +6.13 % | **+8.09 % (t 4.81)** | +8.09 % |
| raygentop (fresh) | +7.58 % | +8.38 % | **+7.98 % (t 2.84, 5 up / 1 down)** | same |
| mkdelayworker (fresh) | +1.39 % (6 seeds, t 1.11, 4 up / 2 down) | depth kept (0) | **+1.39 %** (with b's zeros +0.93 %) | same |
| all 30 changed points | | | **+7.37 % (sd 7.00, t 5.77, 26 up / 4 down)** | +4.33 % (t 4.61) |

No changed design is below its baseline; none lies within +-1 %, so no extra seeds were due. Unchanged by
construction (no build): bram, hft_tick, vexriscv, spree, mkdelayworker naming b. Per-seed tables:
build/synround/synround-results.txt (tab_BA.txt, tab_r2_raygentop.txt, tab_r2_mkdel.txt).

## Function
Every changed netlist proven against the netlist it replaces (flow/synth_timing_equiv.py check_regcorr, unbounded
register correspondence; block-RAM x ports and flip-flop control-pin normalization as in build/synround/prove.py;
DSP48E1 compared as cut cells by type and parameters), each with a negative control that must not prove:
rv_soc a/b, rv_mul a/b, rv_big a/b, mkdelayworker a, raygentop a/b (build/synround/proofsum.txt).

## Evidence in one sentence
Five designs measured, xr import only (Vivado timer on our placement, Vivado routes): rv_soc, rv_mul, rv_big (the
recipe-tuning designs) and two fresh ones; raygentop gains (+8.0 %, t 2.8), mkdelayworker is neutral (+1.4 %, t 1.1:
no loss, no shown gain); bram and every netlist without block RAM are unchanged.

## ctl2d (opt-in key only, rides along)
`[build] ctl2d = true` stays opt-in. With the key absent the netlist is byte-identical to the gate commit alone (9
designs x 2 namings). Its gain exists only on top of the timing mapping (+4.4 %, t 3.5, n 18 on rv_soc / rv_mul /
rv_big; +0.58 %, t 0.82 on the old default mapping); on raygentop and mkdelayworker it selects nothing.
Checker item 27 fixes (rule version 2): flip-flops with async_reg / keep / dont_touch / IOB (cell or Q wire) are never
selected, the enable of FDCE / FDPE is never folded; the model constants are in the build key. On rv_soc, rv_mul,
rv_big, raygentop (a, b) and mkdelayworker a the version-2 netlists equal the measured version-1 netlists byte for
byte, so the measured numbers carry over. Regression pins: install/ctl2d_regress.sh (cases a-e, run from the
`defaults` stage of install/release_regress.sh with CTL2D_OLD_REV); proofs use flow/ctl2d_equiv.py (the normalization
of build/synround/prove.py, with --negctl and an INIT mutant).

## Regression pins (stage `defaults` of install/release_regress.sh)
- install/defaults_noop.py: check_synth_gate (gate only where the depth mapping is kept; explicit synth_depth and
  dsp_pipeline = false never reach it; bram keeps the depth netlist; hft_tick no gate; ctl2d absent = no plan entry)
  and, per design, the netlist "auto" keeps (gate included) against plain synth_xilinx: kept cells + power-up
  equivalence (rv_soc: timing mapping kept, PROVEN, 751 flip-flops, 74 normalized, 8 RAMB x ports dropped).
- install/synth_gate_regress.sh (old revision GATE_OLD_REV = parent of the commit that added ofx/depth_model.py):
  (i) qor_rv_soc default build keeps the timing mapping, proven from power-up against its stock netlist, INIT mutant
  not proven; (ii) unchanged rebuild 0 yosys runs; (iii) record or FASM removed: same netlist, timing again;
  (iv) qor_bram old -> new revision in place: key changes, netlist sha256 equal, depth kept. A mutant with the gate
  decision inverted fails (i)-(iv); a mutant that never accepts the record fails (ii).
- install/ctl2d_regress.sh (CTL2D_OLD_REV = parent of the commit that added ofx/ctl2d.py) cases a-f.
Both old revisions are derived from the history at run time, so a rebase or merge cannot leave them stale.

## Regression (rel54 worker; build/rel54/NOTE.txt, logs under build/rel54/logs/)

Branch `rel54` = timingdef rebased onto master 8704011 with the commit order kept (gate 0163964, shared decision
8cc2b2c, ctl2d 2d10226, docs). The old revisions derived from the history, as printed at the head of the log:
GATE_OLD_REV = 8704011 (the parent of the commit adding ofx/depth_model.py = master, as intended), CTL2D_OLD_REV =
8cc2b2c (the parent of the commit adding ofx/ctl2d.py = the shared-decision commit, as intended); DSP_OLD_REV 617ab84.
No nextpnr or yosys patch: install/patches and install/install.sh have no diff against master (TREE nextpnr e9baaecf,
yosys 1113fe7d). Test prefix: build/holdrel's, which holds 0053; an install.sh dry run from this tree finds nextpnr
and the yosys plugins cached (only the cal / tuned chipdb stamps name the earlier worktree's path of the same
timing JSONs). Its binaries differ from the live install by build paths only (nextpnr 88c30c34 vs 4c9e310f,
xilinx_dsp_qor.so fee355fb vs b3c10651: same sources, other prefix paths compiled in).

`install/release_regress.sh --run`, all ten stages, fresh work directory, `OFX_MAX_NEXTPNR=2`
(build/rel54/logs/regress_A.log; 18:18-20:44): **10 / 10 stages PASS, 144 PASS / 0 FAIL**.

| stage | result | PASS | FAIL |
|---|---|---|---|
| series | PASS (nextpnr 53 patches = TREE e9baaecf; yosys = TREE 1113fe7d) | 3 | 0 |
| noop | PASS (27 builds: 9 identical .frames, 18 differ only by ICAP.IN_USE) | 1 | 0 |
| defaults | PASS: defaults_noop 48 / 48 (gate plan cases; bram depth kept byte-identical; hft_tick no gate; rv_soc: auto keeps the timing mapping and that netlist is proven from power-up against plain synth_xilinx, 751 flip-flops, 74 normalized, 8 RAMB x ports dropped); install/ctl2d_regress.sh cases a-f 10 / 10 (case c proven, INIT mutant and negative control not proven); install/synth_gate_regress.sh i-iv 6 / 6 (qor_rv_soc keeps timing, 4.83 vs 5.89 ns, proven against stock, mutant not proven; unchanged rebuild 0 yosys runs; record / FASM removed: same netlist; qor_bram old -> new: key changes, netlist ee5344974e38 both, depth) | 64 | 0 |
| ofx | PASS | 7 | 0 |
| cli | PASS (47, incl. the four DFX examples build + verify) | 47 | 0 |
| identity | PASS (blinky / rv_soc stock from noop; rv_pr native old vs new nextpnr 3 / 3 identical apart from ICAP.IN_USE) | 5 | 0 |
| dsp | PASS: 29 corner cases; MUL lockstep 300000 cycles rv_mul and rv_big, 0 mismatches off vs on and RTL vs off, 1769 products = Python; rebuild test (110 FF / 4 DSP stages -> 87 / 10) | 3 | 0 |
| smoke | PASS | 9 | 0 |
| smoke_rvpr | PASS | 5 | 0 |
| revalidate | PASS (rv_pr, rv_b, rv_c, rv2, rv_ppa, rv_ppt, rv_m exit 0) | 0 | 0 |

The worktree had a real `build` directory (links to the main build entries, `dq` real): flow/dq_bench.py's origin
check fails through a symlinked `build` (seen on the 0053 candidate).

MUL lockstep on the gate-chosen netlists: its `why.txt` reads, for the dsp_pipeline-on side, rv_mul "timing: ...
timing mapping 4.96 ns, depth mapping 5.81 ns: the timing mapping is kept", rv_big "timing: ... 4.96 ns, depth mapping
5.84 ns: the timing mapping is kept" (off side: stock, DSP48E1 with dsp_pipeline off). rv_mul's on netlist (sha256
f74eb4dba48d656b) runs the lockstep's MUL firmware, so its bytes differ from the `ofx build` netlist (4040fcd3f1bd1334)
only in the block-RAM contents: with RAMB INIT_* / INITP_* masked the two are identical cell for cell and net for net
(2797 cells, 2227 net names; build/rel54/scripts/netcmp.py).

DFX stages: smoke, smoke_rvpr and revalidate print the same PASS / INFO / FAIL lines as on release 0053
(17 / 10 / 8 lines, 0 differing after paths and seconds; build/rel54/logs/dfxcmp.txt); the DFX path (cmd_dfx,
flow/build_pr_native.py) is unchanged apart from a ctl2d warning line.

flow/frontend_identity.py, first real two-revision run (base 8704011, new rel54, test prefix, the five bench
designs): the first (depth) netlists are identical on all five; the final netlists are identical for bram (depth
kept) and hft_tick (stock), and differ for rv_soc, rv_mul, rv_big, where the new side records mapping "timing" and
the base side keeps the depth netlist (exit 1 by design); its new-side rv_soc / rv_mul netlists equal the
`ofx build` ones with RAM contents masked.

Identity through plain `ofx build` with the TEST prefix, seed 1, naming a (recipes of build/synround/sr.py: whole-file
sha256 of the FASM, 16 hex; and of build/l1base/build.sh: sha256 of the FASM without `#` lines, 12 hex):

| build | expected | found | mapping kept |
|---|---|---|---|
| nextpnr options off, rv_soc s1 (release command line) | bb4b11c63ad8 | bb4b11c63ad8 | (build/rel54/logs/off.log) |
| nextpnr options off, bram s1 | 1db343632b1e | 1db343632b1e | (build/rel54/logs/off.log) |
| bram (default) | 7f56fd5adaa8 | 7f56fd5adaa8 | depth (5.75 = 5.75 ns) |
| hft_tick (default, 4 ns) | 3053d97f3857 | 3053d97f3857 | stock (no block RAM) |
| rv_soc (default) | 893e536b9aa574f8 | 893e536b9aa574f8 | timing (4.83 vs 5.89 ns) |
| rv_mul (default) | 41e9425d5bb7e5f1 | 41e9425d5bb7e5f1 | timing (4.96 vs 5.81 ns) |
| rv_big, dsp_pipeline = false | 5da237032135 | 5da237032135 | stock (gate not reached) |
| rv_soc, synth_depth = true | 64469bfaf940 | 64469bfaf940 | depth (explicit, no gate) |

Every 5 ns build exits 1 only for its missed clock (no other ERROR line), as the references did.
hold_fix builds (test prefix): qor_bram at 7 ns rc 0, 144.51 MHz, depth kept, 7 detours + 4 buffers, 0 hold
violations left, setup WNS 0.080 ns before and after; qor_rv_soc at 8 ns (gate-changed: timing kept) rc 0, 42
detours + 4 buffers (one short detour kept at the model's zero slack), 0 left, setup WNS 0.511 ns before and after.

## Not done / open
- The new pins also ran standalone earlier (build/synround: gatereg_mT.log 6/6, gatereg_mTg.log / gatereg_mTr.log
  mutants failing, ctl2dreg3.log 10/10, noop_gate2.txt 10/10, helpers_proof.txt).
- No Vivado import in this regression; faithful full-import table after install.
- The MUL lockstep still uses the live prefix's yosys (hard-coded; no yosys change in this release).

## INSTALLED 2026-11-23

Merge only, no toolchain change, live prefix untouched (review item 34: install by merge, install.sh not run). master
before aae95d8, after c95f914 (rel54 rebased onto aae95d8 by the coordinator; diff to the regression head a48c51d:
flow/xroute.py only). The live prefix's 12 checked files (nextpnr-himbaechel 4c9e310f, the four chipdbs, the yosys
plugins and markers) hash as before the merge and again after the checks below (build/rel54/sha_before.txt,
sha_after.txt, sha_after_checks.txt).

Post-install checks on the live setup: a `git archive master` tree linked to ~/ofx-test/prefix
(build/rel54/live_cli, scripts/live.sh, log build/rel54/logs/live.log), plain `ofx build`, seed 1, naming a, same
recipes as the regression's identity table:

| build | expected | found | `<impl>/synth_auto.txt` (sha256 of the netlist kept, mapping, seconds) |
|---|---|---|---|
| rv_soc | 893e536b9aa574f8 | 893e536b9aa574f8 | `31134e764ea7... timing 10.4` |
| rv_soc, second build | 0 yosys runs | 0 yosys runs, same FASM | `31134e764ea7... timing 10.4` (the record kept) |
| bram | 7f56fd5adaa8 | 7f56fd5adaa8 | `5dc9418d20e5... depth 8.4` |
| rv_mul | 41e9425d5bb7e5f1 | 41e9425d5bb7e5f1 | `23df1ab30ebe... timing 12.6` |
| hft_tick (4 ns) | 3053d97f3857 | 3053d97f3857 | `7eca23626117... stock 21.4` |
| examples/blinky_a50 | rc 0 | rc 0 (386.25 MHz) | `38ebb00b96de... stock 3.7` |
| rv_soc at 8 ns, hold_fix = true | rc 0, 0 left | rc 0, `Hold-fix verdict: 0 hold violation(s) remain.` | `31134e764ea7... timing 11.4` |

The 5 ns / 4 ns builds exit 1 for their missed clock only (no other ERROR line), as their references did.
