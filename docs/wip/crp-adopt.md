# WIP: adopting critical-cell re-placement (crp) into the release stack (started 2026-11-11 ~03:00)

Decision (coordinator, acceptance rule): sa-refine `crp=8` passed on Vivado's timer, exact import, 3 seeds x 5
designs, +1.8 % mean vs cb_all2 (t 2.3, n 15), no design below cb_all2 (docs/wip/carry-macro.md part 2 (c)).
This note: isolate it from the cmac experiments, prove it, make it the default, release patch, regression.
Scratch: `build/crp/` (scripts, logs, binaries). Nothing pushed, repo prefix not relinked.

## State (06:00): DONE, committed locally (two commits, see the end); open items at the end
- [x] 1 isolate: worktree `build/src/nextpnr-crp` (branch `crp`, on 33a16c2a = patches 0001-0042), source edit =
  `build/crp/patch_crp.py` (the cmac agent's patch_crp.py, the version that produced the cm_crp runs of rv_mul and
  rv_soc / bram / rv_big seed 1, retargeted) + the sa-refine help text. Not taken: hifo-pull / hifo-log (global
  placer), crpdbg, crpchain (never scored), crpg group moves. Build `bash build/nextpnr-build/crp_build.sh crp`,
  copy `build/crp/bin/nextpnr-crp`; release control `build/crp/bin/nextpnr-rel42` (= build/xdc5/bin/nextpnr-final).
  - (a) no option: FASM = release binary on rv_soc, rv_mul, bram, rv_big, hft_tick s1
  - (b) crp=8: FASM = cm_crp (cmac2) on rv_soc s1, rv_mul s2
- [x] 2 safety: rv_soc s1-3 decode + firmware bench; DFX anchor flow rv_pr s1-3 (pr_check / native_check);
  determinism; route errors 0
- [x] 3 full import sanity (pk_full.sh method, see the log: since found not faithful by the full-import agent)
- [x] 4 default: `[build] crit_replace` (default true, appends `:crp=8` to the sa-refine argument of placer_tuning,
  also in the `[dfx] stack = "release"` arguments); defaults_noop expectations; docs
- [x] 5 release patch 0044, full release_regress.sh PASS, commits
- Bench: `flow/crp_bench.py` (variants cr_rel = release binary, cr_noop = crp binary without the key, cr_crp,
  cr_crpb = second identical run for determinism; `_dq` for rv_mul).

## Resume commands
```bash
cd ~/open-dfx-xc7
bash build/nextpnr-build/crp_build.sh crp && cp build/nextpnr-build/crp/nextpnr-himbaechel build/crp/bin/nextpnr-crp
python3 flow/crp_bench.py --designs rv_soc bram rv_big --variants cr_rel cr_noop --seeds 1 --run
bash build/crp/fcmp.sh RUN_A RUN_B                       # FASM compare without comment lines
bash build/crp/series_check.sh                           # git am 0001-0044, tree vs TREE
bash build/crp/regress2.sh [A|B]                         # release regression (A: install series noop; B: the rest)
FIMP_NET_DELAYS=0 bash flow/full_import.sh -t fimpcrp rv_soc_p5_cr_crp_s1_exact bram_p5_cr_crp_s1_exact  # faithful
```

## Regression (0044), every stage PASS
- install: four chipdb shas = pinned (no chipdb change); series: 44 patches, tree 62c9e7c1 = TREE; noop: 9 identical,
  18 ICAP line only, 0 other (= 0043).
- defaults 15 / 15 (new: crit_replace structural 2, blinky / fir unchanged with 0 moves, rv_soc 24 moves changed on
  purpose; the synth-depth agent's 3 new checks also pass).
- ofx: PASS. Like-for-like with the 0043 logs: blinky seed 1 295.07 MHz (crp 0 moves), blinky_seeds / blinky_miss
  seeds 2-3 295.95 MHz (crp 1 move each) = the 0043 values; blinky_off (crit_replace = false) plain flow.
- cli 47 PASS 0 FAIL (= 0043). Flat builds, nextpnr Fmax 0043 -> 0044 and moves kept: blinky_a50 391.54 = (xc7a50t:
  no placer_tuning, no pass), blinky_b3 295.95 = (1 move), blinky_cma7 295.95 = (0), vhdl_blinky 295.07 = (0),
  vhdl_mixed 174.06 = (0). The DFX examples use the default variants (no sa-refine): unaffected.
- smoke, smoke_rvpr, identity, revalidate PASS; these stages build with flow defaults (no sa-refine key) and, as in
  the 0043 run, reuse their cached builds (1 s per build); the pass is dead code there (proof (a)).

## Open items
- (2026-11-11 collected) crp group mode (`crpg`, carry-macro agent): seed 1 on rv_mul only; depth 2 -0.2 % against
  plain crp at the same 0.5 ns window, depth 3 -3.9 %; NOT adopted, incomplete (docs/wip/carry-macro.md, "crp
  group mode"). The release default stays plain `crp=8`.
- Faithful full import pairs (flow/full_import.sh): crp rv_soc s1 / bram s1 queued (tag fimpcrp, log
  build/crp/fimp.out, results build/fimp/results.txt) against the full-import agent's ua_dxy fimp1 runs (bram s1
  FAITHFUL -2.234; rv_soc s1 INVALID_FMAX). More pairs need cb_all2 faithful imports on the same seeds first.
- Repo prefix not relinked (`install/link_repo.sh`, docs/wip/release-0040.md "Relink").
- crptime (300 s) is a wall-clock cap: if a pass ever ran that long the result would depend on machine speed; the
  pass takes 2-8 s on the bench designs.

## Log
- 03:20 build crp OK (ninja rc 0). Proof (b) PASS: cr_crp FASM (comment lines aside, `build/crp/fcmp.sh`) identical
  to cm_crp on rv_soc s1 and rv_mul s2 (29 / 11 moves kept, model worst -4.631 -> -4.210 / -4.869 -> -4.590 ns,
  the same log lines). So the Vivado numbers of carry-macro.md stand for this source.
- defaults_noop WIP (copy `build/crp/defaults_noop_wip.py`, sandbox `build/crp/sandbox` + test prefix
  `build/crp/prefix`, `bash build/crp/mk_sandbox.sh`): structural checks PASS; design runs in progress.
- Worktree commit e65b54e0 (branch crp, tree 9ab27932) = the built source. 0043 (xdc5 agent, uncommitted file in
  install/patches) applies on it with `git apply --check` (no common file).
- Proof (a) PASS: FASM identical cr_rel (0042 release binary) vs cr_noop (crp binary, no key) on rv_soc, rv_mul,
  bram, rv_big, hft_tick seed 1 (5 / 5).
- Determinism: cr_crp vs cr_crpb (second run, same seed) FASM identical on rv_soc s1, rv_mul s2.
- Functional rv_soc s1: 11 / 11 vectors (build/crp/func_rv_soc_s1.log).
- DFX anchor flow rv_pr seed 1 (release stack + crp=8, crp binary, tuned chipdb c71918eb; `build/crp/dfx_run.py`,
  out build/crp/dfx/anc/seed1/crp): exit 0; crp ran in xor_a only (5 moves kept, model worst -0.622 -> -0.355 ns)
  and in none of the replayed builds (`-o preplaced` skips sa-refine); pr_check 6 / 6 "STATIC IDENTICAL OUTSIDE
  REGION", region pips: 0 outside on all five. nextpnr timer at 10 ns: xor_a/xor_n/andn_n/add_n 94.86 MHz (rel41
  control 94.02), rot_n 86.34 (90.44). native_check and seeds 2-3: `bash build/crp/dfx_more.sh` running.
- rv_soc s1-3 crp, 0 route errors on every cr_crp / cr_crpb run (bram s1-2, rv_soc s1-3, rv_mul s1-2).
  Functional rv_soc s2: 11 / 11.
- native_check on the crp anchor build seed 1: 19 PASS, 0 FAIL (partials gate + CRC + simulated, byteman,
  region2v SIM+PROVED).
- defaults_noop WIP on the test prefix (`build/crp/defaults2.log`): 12 / 12. blinky and fir: the pass keeps 0 moves,
  `.frames` identical with and without the key -> "unchanged"; rv_soc: 24 moves, `.frames` differ -> "changed".
  The stack runs need `--timing-allow-fail` (rv_soc's recorded netlist misses 10 ns on nextpnr's timer with the
  stack: 99.13 MHz without the pass, 96.25 with it).
- ofx with the WIP defaults.py on a fake release prefix (`bash build/crp/mk_relprefix.sh`, `build/crp/ofxsb_test.sh`,
  logs build/crp/ofxsb_logs): blinky_b3 builds (sa-refine argument ends in `:crp=8`, 1 move kept); axi_xbar misses
  10 ns on nextpnr's timer on all three seeds with the pass (89.77 / 92.55 / 89.82 MHz) AND without it
  (`crit_replace = false`: 89.67 / 89.89 / 91.02), so not a crp effect.
- Full import rv_soc s1: cr_crp wns_noicap -3.830 against cb_all2 -3.708 (-1.4 %).
- DFX anchor seeds 2-3 with crp (dfx_more.sh): exit 0, pr_check 6 / 6 each, crp kept 13 / 29 moves in xor_a.
  nextpnr timer 10 ns, crp vs rel41 control: xor 94.86 / 92.85 / 98.88 vs 94.02 / 89.57 / 94.82 (s1-3), rot 86.34 /
  86.80 / 86.35 vs 90.44 / 84.53 / 85.38. Functional rv_soc s3: 11 / 11 (s1-3 all 11 / 11).
- 04:11-04:27 WSL went down (OOM, coordinator notice): killed full.sh (rv_soc s1 was done; restarted, restartable,
  log build/crp/full2.out) and the first rv_pr_rel80 ofx run (restarted with the merged defaults.py).
- 0043 committed (14edb00) -> my patch is 0044: worktree `build/src/nextpnr-crp44` (branch crp44: 33a16c2a + 0043
  via git am (tree c331c2c9 = TREE) + cherry-pick e65b54e0 = 8cf0ae1d), tree 62c9e7c1. Patch file
  install/patches/nextpnr/0044-xilinx-sa-refine-critical-cell-re-placement-crp-ROUN.patch, TREE 62c9e7c1;
  `bash build/crp/series_check.sh`: 44 patches apply on ce3f7c18, tree = TREE.
- ofx/defaults.py: the synth-depth agent committed 93b1d8f first; my hunks re-applied on it by
  `python3 build/crp/patch_defaults.py ofx/defaults.py build/crp/defaults_wip2.py` (then copied into place, 04:28);
  dry runs in the sandbox show `:crp=8` in the flat and the DFX release-stack arguments.
  install/release_regress.sh: blinky_off gets `crit_replace = false`.
- 04:28 regression started: `bash build/crp/regress.sh` (part A = install series noop under
  build/vivwd/heavy.lock, log build/crp/regress_A.log; part B = the other stages, build/crp/regress_B.log; 0043
  stage logs saved to ~/ofx-test/regress/logs-0043). Waiting for heavy.lock (held by another job).
- 04:56 coordinator: run without heavy.lock (wait only while available memory < 6 GB). Waiter killed; regression
  restarted: `bash build/crp/regress2.sh` (A = install series noop -> build/crp/regress_A.log, then B = defaults ofx
  cli smoke smoke_rvpr identity revalidate -> build/crp/regress_B.log; `regress2.sh B` reruns part B alone).
- Regression part A PASS (05:20): install (all four chipdb shas = pinned, prefix BUILD-INFO with 0044), series (44
  patches, tree 62c9e7c1 = TREE), noop (9 identical / 18 ICAP line / 0 other, as for 0043).
- The installed 0001-0044 binary (copy build/crp/bin/nextpnr-rel44, variant cr_r44) with crp=8 gives FASM identical
  to cr_crp on rv_soc s1 and rv_mul s2: the measured results hold for the release binary too (0043 changes nothing here).
- Full import rv_mul s1: -3.843 against -3.332 (-5.8 %); rv_soc s2: -4.217 against -4.514 (+3.2 %).
- FULL IMPORT DONE (our own routes timed by Vivado, `bash build/crp/full.sh`, results build/pk/vq_crpfull.res;
  RTE_NET_DELAYS=0 + WSLENV via flow/pk_vq.sh), MHz = 1000 / (5 - wns_noicap):
  | design seed | cb_all2 full | cr_crp full | change | (exact import, carry-macro.md) |
  |---|---|---|---|---|
  | rv_soc s1 | 114.8 | 113.3 | -1.4 % | +2.9 % |
  | rv_soc s2 | 105.1 | 108.5 | +3.2 % | +2.8 % |
  | bram s1 | 140.9 | 142.0 | +0.8 % | +0.1 % |
  | bram s2 | 144.5 | 147.6 | +2.2 % | +2.5 % |
  | rv_mul s1 | 120.0 | 113.1 | -5.8 % | -4.3 % |
  | rv_mul s2 | 109.9 | 118.3 | +7.6 % | +5.3 % |
  Mean +1.1 % (se 1.8, n 6); per design rv_soc +0.9, bram +1.5, rv_mul +0.9. Not systematically worse; the signs
  follow the exact import run by run. A route-again control moves the full import by -4.9..+1.3 % (bram up to 6 %,
  packing-decomposition.md), so this confirms nothing beyond "no systematic loss". Cell-placement failures in the
  import ("failed N") are the same counts as cb_all2's on every run.
- Sandbox with the merged defaults.py (`bash build/crp/ofxsb_dfx80.sh`): `ofx dfx` with `[dfx] stack = "release"` on
  rv_pr at 12.5 ns: build exit 0 (`:crp=8` in the stack arguments), verify 10 PASS 0 FAIL, `timing --dfx` exit 0.
- Full import bram s1: cr_crp wns_noicap -2.044 against cb_all2 -2.099 (+0.8 %).
- (synth-depth agent, 04:20, coordination; see docs/wip/synth-depth-adopt.md) `[build] synth_depth` (default
  "auto": the syn2 LUT mapping, kept after synthesis only on netlists with block RAM and, with DSP48E1, only with
  dsp_pipeline; otherwise yosys runs again with the current default script) is in the working tree now:
  ofx/defaults.py (keys synth_depth, synth_depth_dir, synth_depth_cmds; plan() synth_fallback; synth_redo(); the
  choice check in options()), ofx/cli.py (re-synthesis after the yosys stage), ofx/synth_depth/,
  install/defaults_noop.py (my hunks only: kept_cells() and the synth block in main(); your crit_replace hunks are
  untouched and not staged by me), install/release_regress.sh (blinky_off gets `synth_depth = false`; your
  `crit_replace = false` goes next to it). No nextpnr argument changes. I run the stages defaults, ofx, cli, smoke only
  after your release regression has finished, never concurrently. If your regression runs with my change in the tree,
  its ofx stage builds blinky with the stock mapping (no block RAM) and the defaults stage has one new check per design.
