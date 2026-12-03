# Release candidate 0053: nextpnr patch 0053 (opt-in hold fix fallback) + yosys patch 0008 + dsp_pipeline default on

Combined candidate, ofx branch `rel53` (worktree `build/rel53/wt`) = master 617ab84 + holdz f9402b0 + dspdef de91525
(merged without conflict). Pre-install set of review build/check/NOTE.txt item 21 section C run by the rel53 worker
(`build/rel53/NOTE.txt`); results in "Combined pre-install set" below. Not merged to master, not installed, not pushed.

## What changes for a user after the install

- **dsp_pipeline is now a default** (`[build] dsp_pipeline`, ofx/defaults.py; docs/wip/dsp-pipeline-default.md):
  `ofx build` synthesises with `xilinx_dsp_qor -pipeline` (registers moved into and merged with DSP48E1 stages).
  Measured +34.4 % Fmax on rv_mul and +23.2 % on rv_big (xr imports, Vivado's timer; 2 source namings x 3 seeds).
  Of the scanned designs only rv_mul, rv_big, raygentop, vexriscv and gap qor_rv_mul / qor_rv_mul_t5 get a different
  netlist; the 17 others are byte-identical. vexriscv is covered by lockstep simulation (3 seeds x 20000 cycles, off
  vs on equal), not by a proof. fir is unchanged because the two-register A / B cascade is gated: yosys patch 0008
  takes it only under `-pipeline-cascade`, which ofx passes only with the new opt-in key `dsp_pipeline_cascade = true`.
  Side effects: a project that already sets `dsp_pipeline = true` loses the cascade after the install unless it adds
  `dsp_pipeline_cascade = true`; DFX builds (`ofx dfx`) do not apply the option; the synthesis script and the plugin
  hash are part of the build key, so every project re-synthesises once after the install. The default turns on only
  when the installed xilinx_dsp_qor.so carries the fixed-plugin marker and the `-pipeline-cascade` option (so a tree
  merged before the install keeps the default off).
- **nextpnr patch 0053 is opt-in** (only under `-o hold-model -o hold-fix`, i.e. `[build] hold_fix = true`). It is not
  a general improvement: on hft_tick (model only, no Vivado import) seed 1 is worse (382 -> 410 flags) and seed 2
  better (592 -> 571); see "hft_tick" below.

## Combined pre-install set (rel53 worker, 2026-11-23)

All ran; logs under `build/rel53/logs/` (work directories deleted after recording, their logs kept as
`logs/regress_*_logs/`). No Vivado was used.

- **Branches and trees.** `rel53` = 617ab84 + holdz f9402b0 + dspdef de91525 (bd40869); docs/install.md merged
  automatically. Series stage: nextpnr 53 patches apply with `git am` on ce3f7c18, tree e9baaecf = TREE; yosys
  0001-0008 tree 1113fe7d = TREE; openFPGALoader as before.
- **Test install** into the reused build/holdrel prefix / cache (`install/install.sh --jobs 4`, 347 s, rc 0): only
  nextpnr and the yosys plugins rebuilt. nextpnr-himbaechel sha256 88c30c34; chipdbs the pinned four (742df034,
  333a4969, 3263315d, 795bcabe); xilinx_dsp_qor.so fee355fb (carries the `-pipeline-cascade` option and its
  marker), xilinx_dsp_init.so a25b0692.
- **Options-off identity of the new nextpnr** (TEST prefix binary, release command line, `build/rel53/logs/off.log`):
  rv_soc s1 bb4b11c63ad8, bram s1 1db343632b1e, rv_mul s2 f44947f6d7e9 = expected.
- **xilinx_dsp_init.so** (the DFX path's plugin): a25b0692 against the live install's 0bfc8e5e. The dsp-init
  patches did not change since master; the two files have the same size and differ only through build paths
  (RPATH and two compiled-in source paths, `~/ofx-test` vs `build/holdrel`), which also shift the code
  (`logs/dspinit_cmp.txt`). The sha256 condition cannot be met across prefixes, so the DFX stages were run (below)
  instead of skipped.
- **Release regression**, `OFX_MAX_NEXTPNR=2`, `DSP_OLD_REV=617ab84`, fresh work directories:

| stage | result | PASS | FAIL |
|---|---|---|---|
| series | PASS (nextpnr 53 patches = TREE e9baaecf; yosys = TREE 1113fe7d) | 3 | 0 |
| noop | PASS (27 builds: 9 identical .frames, 18 differ only by CFG_CENTER_MID_X46Y32.ICAP.IN_USE) | 1 | 0 |
| defaults | PASS (44 checks; dsp_pipeline gate: default on with the install's plugin, off with a note without marker / with a wrong sha256 / without patch 0008; dsp_pipeline_cascade opt-in accepted with 0008, refused without) | 44 | 0 |
| ofx | PASS | 7 | 0 |
| cli | PASS (47, incl. rv_pr / dfx_a50 / dfxpp_a50 / dfx_vhdl dfx build + verify) | 47 | 0 |
| identity | PASS (blinky / rv_soc stock from the noop summary; rv_pr native from RTL with the previous and the new nextpnr: 3 / 3 identical apart from ICAP.IN_USE) | 5 | 0 |
| dsp | PASS on the second run (below): dsp_pipeline_check 29 PASS / 0 SIM-ONLY / 0 FAIL; MUL lockstep rv_mul and rv_big 300000 cycles, 0 mismatches off vs on and RTL vs off, 1769 products = Python; dsp_default_rebuild PASS (old build 110 flip-flops / 4 DSP register stages -> 87 / 10, "inputs changed ... clean", third build reuses) | 1 | 0 |
| smoke | PASS | 9 | 0 |
| smoke_rvpr | PASS | 5 | 0 |
| revalidate | PASS (rv_pr, rv_b, rv_c, rv2, rv_ppa, rv_ppt, rv_m exit 0) | 0 | 0 |
| **total** | **10 / 10 stages PASS** | **122** | **0** |

  The first run of the dsp stage (with series ... identity, `logs/regress_A.log`) failed only in
  `flow/dsp_mul_lockstep.py`, after 1 s, on an assertion of `flow/dq_bench.py` (its ofx copy must lie under the
  unresolved `ROOT/build/dq/head`): the release worktree's `build` was a symlink to the main build directory, so the
  resolved path left that prefix. The stage was run again alone with `build` as a real directory (links to the main
  build entries, `dq` real; `logs/regress_A2.log`) and passed. This is a worktree setup issue, not a property of the
  candidate; a plain checkout (or the live install's repo) has a real `build`.
  The identity stage builds blinky, rv_soc and rv_pr only (none with DSP48E1 under the default), so no identity
  reference had to be renewed; rv_mul / rv_big are not identity references of this regression.
- **hold_fix build** (`ofx build --run` of the bench's qor_bram at 7.0 ns, `[build] hold_fix = true`, TEST prefix;
  `build/rel53/cli/examples/bram_hold`, `logs/cli_bram_hold.log`): rc 0, seed 1 kept, 144.51 MHz (PASS at 142.86),
  `hold-model: guard band 20 ps`, 7 detours + 4 feed-through buffers, 0 hold violations left, setup WNS 0.080 ns
  before and after the fix (same as with 0051).
- **Default on with the TEST prefix**: that build's ofx defaults line reads `"dsp_pipeline": true` and its synthesis
  script runs `xilinx_dsp_qor -family xc7 -pipeline` (no `-pipeline-cascade`).
- **check_pcorr, off vs gated on** (`build/rel53/scripts/pc53.py`, rel53 synthesis scripts, TEST prefix plugins,
  `logs/pc53.json`): gap/qor_rv_mul and gap/qor_rv_mul_t5 both change (merged 2, moved 1, packed into PREG 2) and are
  **PROVEN** equivalent from power-up (984 flip-flops paired, one clock, 59 s each).
- **fir** (bench source, `scripts/pcfir.py`, `logs/pcfir.json`): the new default netlist (dsp_pipeline on, gated,
  TEST prefix plugins) is identical to today's default (off, live plugins), 32 DSP48E1, no pipeline action.

Not verified here: no Vivado import or timing of any 0053 build; no DFX build with dsp_pipeline (ofx dfx does not
apply it); designs outside the regression / scan sets; the dsp-init plugin byte identity (see above).

## 0053 hold fix (holdz worker's section)

2026-11-23, holdz worker. Scratch `build/holdz/` (NOTE.txt: every run, log and resume line; holdz-results.txt: the
round-1 results). nextpnr worktree `build/holdz/nextpnr` (branches `holdz`, `rel53`), ofx worktree `build/holdz/wt`
(branch `holdz` on master 617ab84). Nothing merged, installed or pushed; no default changed. Review: build/check/NOTE.txt
item 20 (MERGE WITH CHANGES as 0053; changes 1-3 done here, change 4 = the release steps below).

## What the candidate adds

- nextpnr patch 0053 (`install/patches/nextpnr/0053-xilinx-hold-fix-under-o-hold-model-keeps-a-detour-sh.patch`):
  branch holdz 606f76e8..69bdf404 squashed on rel52 6acdf84b (commit `rel53` 8eb6a748), tree `e9baaecf` =
  install/patches/nextpnr/TREE. One file: `himbaechel/uarch/xilinx/hold_fix.cc`. `git am` of the patch on rel52 gives
  that tree.
- ofx: no code change. `[build] hold_fix = true` passes `-o hold-model -o hold-fix` as before and so gets 0053.
  docs/install.md: row 0053 and its source line.

## Behaviour (only under `-o hold-model -o hold-fix`)

0051 tries one detour walk per violating pin, aimed at the guard band (`-o hold-guard`, default 20 ps, plus the fix's
20 ps margin). 0053 keeps that walk exactly when it reaches the target and binds. Otherwise four more walks aim between
the zero-slack target (guard deficit minus the guard plus the margin, at least 10 ps) and the guard target; the first
candidate that binds is kept, by level: reaches the guard target (at most 20 ps past it, least delay first), then
reaches the zero-slack target (most delay first). Every kept candidate adds no more than the delay the fix's setup
guard (arc setup slack minus the added delay at least WNS + 50 ps) was sized for. When no candidate reaches a level
the first walk stays bound if it reached the sink, as in 0051 (review item 20, change 1; the "adds at least 10 ps"
tier of the first version was removed, change 2: never taken). A LUT-RAM pin (no buffer is made into one) keeps such a
detour as its fix; other pins still get a feed-through buffer first. New log lines for short detours kept;
`HOLDFIX_VERBOSE=1` logs every detour decision of the model path.

## Proofs and bench (all ran; binary `build/holdz/bin/nextpnr-hz5` = holdz 69bdf404 = the tree of rel53)

- Options off = the install: bram s1 1db343632b1e, rv_soc s1 bb4b11c63ad8, rv_mul s2 f44947f6d7e9 (`runs/off5`).
- 20 bench runs (bram, rv_big, rv_mul, rv_soc x seeds 1-5, 5 ns, release command line, guard 20), against the
  installed binary re-run on the same command lines (`runs/i51`, FASM = rel51's r51a guard-20 FASM on 20 / 20):
  `build/holdz/matrix_i51_hz5.txt`.

| | installed (0051 + 0052) | 0053 |
|---|---|---|
| runs failing the model after the fix | 10 / 20 | 8 / 20 (rv_mul s1, rv_mul s5 now pass) |
| model flags below 0 | 21 in 6 runs | 19 in 5 runs |
| detours + buffers | 1215 + 333 | 1221 + 331, + 21 short detours at the zero level |
| nextpnr setup WNS before / after the fix | | identical on all 20 |
| FASM | | 14 identical to the install's, 6 differ (rv_big s1, s2, s4, rv_mul s1, s3, s5) |

  No run has more flags or a lower worst model slack. The 20 FASMs equal those of the first version (606f76e8 +
  04d3bcb5, holdz-results.txt), so its Vivado pairs below hold for 0053.
- Vivado, faithful full imports (Vivado's timer decides; all FAITHFUL_FMAX, none fully FAITHFUL):
  - with master's current `vivado/full_import.tcl` (617ab84, pip-level check, md5 2e0b7a6c), rv_mul s1, both sides:
    installed WHS -0.101 (8 failing hold endpoints, one LUT-RAM write-address pin) -> 0053 +0.086 (0); setup WNS
    -3.413 both, TNS -985.54 -> -985.09; 32 split nets / 235 Vivado-routed sinks both.
  - with the pre-merge Tcl (md5 b6c961d5, one version per pair; holdz-results.txt section 4), the six changed runs:
    WHS rv_mul s1 -0.101 -> +0.086, rv_big s2 +0.054 -> +0.076, rv_big s1 / rv_mul s3 / rv_big s4 / rv_mul s5 equal
    (+0.073 / +0.074 / +0.101 / +0.093); setup WNS equal on all six, TNS equal or better.

## hft_tick (guard 20, model only; no Vivado import)

Same release command line for both binaries (`build/holdz/scripts/hftcmp.py`); flags = endpoints with model slack
below the guard after the fix's 8 passes.

| seed | installed: flags (below 0), detours + buffers | 0053: flags (below 0), detours + buffers + short | nextpnr setup WNS before / after (both) |
|---|---|---|---|
| s1 | 382 (313), 1954 + 354 | 410 (337), 2106 + 396 + 123 | -4.659 / -4.659 (0053: -4.657) |
| s2 | 592 (505), 2402 + 516 | 571 (496), 2411 + 454 + 183 | -4.903 / -5.050 |

One seed worse (+28 flags), one better (-21); the sum of negative model slack is worse on s1 (-20.9 vs -18.3 ns) and
equal on s2 (-38.7 both). In both binaries the multi-pass fix does not converge on this design, and which pins end up
fixed depends on the order of earlier passes (on s1 of the first version, 58 endpoints were left only by the
installed fixer and 74 only by the new one). The s2 setup WNS loss of the fix (0.147 ns in nextpnr's own timer) is
the same in both binaries.

## Limits (ship as opt-in with these)

- hft_tick is worse in the model on the seeds above (see the table): more endpoints left below the guard than the
  installed fixer. Both fixers leave hundreds of flags there and hit the 8-pass limit; neither is a hold sign-off.
- LUT-RAM pins: buffers into them are blocked by the fixer's own rule; detours mostly fail because the walk's path
  cannot be bound (it runs through the net's own trunk or back over its own wires; holdz-results.txt section 5).
- Only the 20 bench runs and hft_tick were run; no DFX (the fixer does not run in partitioned builds, unchanged).
- The release regression was run on the combined tree by the rel53 worker (see "Combined pre-install set").

## Rollback

Remove `install/patches/nextpnr/0053-*.patch`, restore `install/patches/nextpnr/TREE` to 3c0d7b44 and rerun
install/install.sh. ofx is unchanged by 0053.

dsp_pipeline default: removing `install/patches/yosys/0008-*.patch` and restoring `install/patches/yosys/TREE` to
277985f1, then rerunning install/install.sh, rebuilds xilinx_dsp_qor.so without `-pipeline-cascade`; ofx's gate then
keeps the default off (with a note) without any ofx change. A project can also set `dsp_pipeline = false`.

## INSTALLED 2026-11-23 12:20

Pre-install review: INSTALL (review notes `build/check/NOTE.txt` item 23). Master fast-forwarded 617ab84..8af0416;
`install/install.sh` on the live prefix rc 0 (script `build/rel53/inst53.sh`, log `build/rel53/logs/install_live.log`).

- nextpnr binary sha256 4c9e310f2b34 (was f3574709288d); build info lists 0050-0053.
- Chipdbs unchanged: 742df034a8b5, 333a4969820b (cal), 3263315d8c07 (ofx), 795bcabee4a3 (tuned).
- Yosys plugins: xilinx_dsp_qor.so b3c10651eb43 (has `-pipeline-cascade`), marker equal; xilinx_dsp_init.so
  0bfc8e5e3247 unchanged (not rebuilt), marker equal.
- Options off: rv_soc s1 FASM bb4b11c63ad8, bram s1 1db343632b1e, rv_big s1 5da237032135, all equal to 0052.
- `ofx build` of blinky_a50: rc 0. bram at 7.0 ns with `hold_fix = true`: rc 0, guard 20 ps, 7 detours + 4 buffers,
  0 hold violations left, setup WNS 0.080 ns before and after, 144.51 MHz.
- `ofx build` of rv_mul with no `[build]` keys: rc 0, defaults line `"dsp_pipeline": true`, netlist has
  `xilinx_dsp_pack` cells.
- Rollback: `build/rel53/rollback_0052/` (nextpnr binary, build info, yosys plugins and markers, hashes).

Correction to the text above: the test-prefix xilinx_dsp_init.so differed from the live one in bytes; what is shown is
that its sources are unchanged, not that only build paths differ. The live file was not replaced by this install.

Not measured by this release: no Vivado timing of a 0053 build; the speed figures for the `dsp_pipeline` default are
those of the same netlists measured before the release.

Open after the install: the regression's MUL lockstep takes `ofx/defaults.py` from a fixed revision and the live
prefix's yosys wrapper (same text today); it should use the tree under test and `--prefix`, and the path assertion in
`flow/dq_bench.py` should compare resolved paths.
