# READY FOR INSTALL (opt-in; regression 117 PASS / 0 FAIL): release 0050 = nextpnr 0050 (hold model + hold fix) + ofx `[build] hold_fix`

2026-11-20, holdrel agent. Scratch `build/holdrel/` only. Branch `hold` of the main repo (worktree `build/hold/wt`,
on master ee9c7c9) and branch `hold` of `build/hold/nextpnr` (on 6964d6a7 = 0049). Nothing installed into a shared
prefix, nothing merged or pushed, no default changed. Background: docs/wip/hold-release.md (diagnosis, calibration,
verdict run), independent review build/check/NOTE.txt item 9 ("ship as opt-in after five conditions").

## What the release adds
- nextpnr patch 0050 (`install/patches/nextpnr/0050-xilinx-opt-in-hold-model-and-hold-fix-o-hold-model-o.patch`,
  TREE d7f081b0): `-o hold-model`, `-o hold-fix` under the model, `-o hold-report`; all off unless given; with them
  off placement, routing, FASM and reports are 0049's. No chipdb change. It is branch `hold` f51d3093..c8aed31b as
  one commit (branch `rel50` 714549c8 in build/hold/nextpnr, the tree of hold c8aed31b on 6964d6a7; earlier cuts of
  rel50 were replaced with `git branch -f`, branch `hold` keeps its full history).
- ofx: `[build] hold_fix = true` (opt-in, outside the defaults, no build key changes without it) passes
  `-o hold-model -o hold-fix`; refused off xc7a35t-1 / xc7a50t-1 and with a nextpnr without `hold-model`.
  `ofx dfx build` does not apply it and now says so (warning line). User text: docs/ofx.md "Opt-in: hold-correct
  build (`hold_fix`)"; patch row in docs/install.md.

## Changes in this round (on top of the reviewed candidate d66d921c / 96136fe)
nextpnr branch `hold`:
- 561dad2b: the startpoint walk (4 cells) is memoised per endpoint: per (net, depth) the startpoints with their
  minimum arrival, in first-met order (same startpoints, same minimum per startpoint, same first unmodelled pair);
  `build_critical_path_report` reads the timer's stored route pair only under `-o hold-model` (with the options off
  the code path is 0049's); closing line `Hold-fix: setup WNS X ns before the fix, Y ns after.` (warning if worse).
- 7a8e59bb: **bug found and fixed**: the setup guard's WNS was the minimum of every input port's setup slack, and a
  port without a setup check holds the timer's "none" value (INT_MAX as a float, 2^31), whose conversion back to an
  integer gives INT_MIN: the WNS was -2147483 ns on every bench run, so the guard ("never where the arc would come
  within 50 ps of the WNS") never fired in any verdict run. Values outside +-1e9 ps are now left out (the WNS line
  shows the real value, e.g. -1.633 ns on bram s1 at 5 ns, 0.209 ns on bram s1 at 7 ns).
- c8aed31b: **bug found and fixed** (condition 5): after a pass that changed anything, the fix resets the sticky
  error flag and re-judges with an analysis that prints no hold paths, so a run with violations left **exited 0**
  (rv_big s1 at 10.5 ns: "Hold-fix verdict: 7 hold violation(s) remain.", exit 0). Now N > 0 also logs
  `Hold/min time violation: N remain after hold-fix`: a nonfatal error (exit 1), a warning with
  `--timing-allow-fail`. This also applies to `-o hold-fix` without the model.
ofx branch `hold`: 1482060 (dfx warning), e0fb987 / 491687c / 248da3f / 5060ecb (patch 0050 and its recuts),
cbdb79b (`post_fix_lines` keeps the level of nextpnr's residual line: Warning under --timing-allow-fail), this note
and docs/ofx.md.

## Review conditions
1. **DFX warning** (ran): `ofx dfx build` with `[build] hold_fix = true` prints, before any work,
   `ofx: WARNING: [build] hold_fix = true is NOT applied to ofx dfx builds: the hold fix is not region-aware, so the
   static and module builds are made without the hold model and without the fix; check the hold timing of a DFX
   design in Vivado` (rv_pr copy `build/holdrel/cli/examples/rv_pr_hold`, dry run, `build/holdrel/logs/cli_dfx_dry.log`).
   The DFX build itself is unchanged (as b848269: no hold options passed).
2. **docs/ofx.md** (written): section "Opt-in: hold-correct build (`hold_fix`)".
3. **A build that meets its clock** (ran):
   - `ofx build --run` of the bench's qor_bram (sources of build/qor/src/bram_p5) at 7.0 ns on Arty, with and without
     `hold_fix` (`build/holdrel/cli/examples/bram_{off,hold}`, logs `build/holdrel/logs/cli_bram_*.log`): both exit 0,
     seed 1 kept, nextpnr Fmax **144.51 MHz / 144.51 MHz** (PASS at 142.86 MHz, +1.2 %); with hold_fix 7 detours +
     1 feed-through buffer, verdict 0, setup WNS 0.080 ns before and after the fix.
   - nextpnr release command line at a relaxed clock, same seed, options off vs `-o hold-model -o hold-fix` (no
     --timing-allow-fail; `build/holdrel/runs/rlx_{off,hold}_hr17`, `scripts/cmp2.sh`): Fmax equal on all 5 pairs:
     bram s1 7.0 ns 147.25 / 147.25 (fix: 27 detours + 19 buffers, 0 left), rv_mul s1 8.5 ns 121.86 / 121.86 (35 + 1,
     0 left), rv_soc s1 8.5 ns 118.34 / 118.34 (22 + 1, **3 left**), rv_big s1 10.5 ns 95.38 / 95.38 (57 + 2, **7
     left**), rv_big s2 10.5 ns 101.85 / 101.85 (115 + 23, **2 left**). The setup guard did not fire in any of them and
     the WNS line was equal before and after in every run.
   - Vivado, faithful full import of bram s1 at 7.0 ns (`build/holdrel/fimp/bram_p7_holdrel_{off,hold}_s1_holdrelfimp1`,
     both FAITHFUL_FMAX: 1 split net, 2 Vivado-routed sinks, none within 0.5 ns of WNS): options off WNS +0.030,
     **WHS -0.033, THS -0.043, 2 failing hold endpoints**; with the fix WNS **+0.417**, WHS +0.113, 0 failing. Setup met
     on both, hold clean only with the fix. The fixed build's Vivado setup is better here: the off build's worst path
     is an FF -> RAMB36 ADDRBWRADDR net of 5.85 ns that is not the worst path after the fix (cause not analysed);
     one run, not a claim that the fix gains Fmax.
   - `ofx build --run` of the bench's qor_rv_soc (sources of build/qor/src/rv_soc_p5) at 8.0 ns, with and without
     `hold_fix` (`examples/soc8_{off,hold}`): both exit 0, **128.09 / 128.09 MHz** (PASS at 125.00, +2.5 %); with
     hold_fix 16 detours + 1 buffer, 0 left, setup WNS 0.193 ns before and after. At 9.0 ns the same (128.09 both,
     16 + 1, WNS 1.193 ns; `examples/soc9_*`).
   - Not met everywhere: at the relaxed clocks 3 of the 5 nextpnr pairs keep model-flagged endpoints, so the same
     builds through `ofx build` would fail that seed (seeds 2, 3 are tried with seeds = "auto").
4. **Bitstream equivalence with feed-through buffers** (ran; `build/holdrel/logs/equiv*.log`):
   - `ofx check equiv --from bits --run`: bram_hold (7 ns, seed 1; 1 buffer on a RAMB36 address L/U pair, 7 detours)
     **1 of 1 proven** (371 s); soc8_hold (qor_rv_soc 8 ns; 1 buffer, 16 detours) **1 of 1 proven**.
   - bram seed 2 at 7 ns (`examples/bram_s2_hold`, **5 buffers** on four RAMB36 address pins, 5 detours, 148.08 MHz):
     **not proven** (822 of 824 partitions; counterexample in bank_0_mem_0_0 DIADI / DIPADIP; 6 RAMB36 decoded from
     the bitstream as RAMB18 pairs). The same project **without** hold_fix (`examples/bram_s2_off`, same netlist,
     148.08 MHz) fails identically (same 822 / 824, same two partitions, same six RAMB36), so this is a pre-existing
     problem of the bitstream check (or of release 0049) on that placement, not of the fix; the four partitions of the
     buffered pins (bank 0 / 2 / 7 ADDRBWRADDR, big.0.8 ADDRARDADDR) are proven. The bench netlist of bram s1 at 7 ns
     (19 buffers, `runs/rlxw_hold`) gives the same pattern with and without the fix (913 / 914, one RAMB36 decoded as a
     RAMB18 pair, the same DIADI partition). Not investigated further.
5. **Residual violations fail the build** (ran; it did NOT before, fixed in c8aed31b):
   - rv_big s1 at 10.5 ns, release command line without --timing-allow-fail, hold options (`runs/rlx_hold_hr18`):
     setup met (95.38 MHz at 95.24), `Hold-fix verdict: 7`, then `ERROR: Hold/min time violation: 7 remain after
     hold-fix`, **exit 1** (the same run with the reviewed code, `runs/rlx_hold_hr17`, exited 0; FASM identical).
     `build_pr_native.timing_misses` on that directory = `['Hold/min time violation: 7 remain after hold-fix']`,
     `failed_timing` True (`build/holdrel/logs/cond5_misses.txt`, `scripts/misses.py`).
   - rv_big s2 at 5 ns (the verdict run with 5 residuals), without --timing-allow-fail: exit 1, timing_misses = the
     setup miss + one `Hold/min time violation: 5 remain after hold-fix`; with --timing-allow-fail: exit 0, the line
     is a Warning, the same two misses, failed_timing False. FASM = the verdict run's (a2f698cf043b) in all three.
   - `ofx build --run` (seeds = "auto") of the bench's qor_rv_big at 10.5 ns with hold_fix (`examples/big10_hold`,
     `logs/cli_big10_hold.log`): seed 1 98.19 MHz (setup met) but 1 endpoint left -> `seed 1: failed (rc 1)`; seed 2
     105.34 MHz, 8 left -> failed (rc 1); seed 3 101.43 MHz, 42 detours + 1 buffer, 0 left -> kept, exit 0. ofx
     prints only "failed (rc 1)"; the reason is the last ERROR line of `build/impl/seeds/sN/nextpnr.log`.
   - `python3 flow/hold_verdict_test.py`: 13 cases ok.

## Reviewer observations
- Walk memo: done (561dad2b). Results identical: 12 of 12 verdict runs (not only 3) give the verdict FASM, the same
  hold report (`-o hold-report`, byte-identical) and the same detour / buffer / residual counts as the Vivado-checked
  fix5 runs (`build/holdrel/logs/cmp1_hr19.txt`).
- `build_critical_path_report`: option-gated (561dad2b). With the options off, bram s1 and rv_soc s1 logs of the
  final binary against the release 0049 binary (build/rel48/bin/nextpnr-0049, same command line): same line count,
  the critical path sections byte-identical (2 reports each, 141 / 87 lines); the only differing lines carry wall-clock
  seconds (delay-matrix time, SA placement time, SA temperature lines).
- WNS before / after: done (561dad2b, 7a8e59bb); it exposed the guard bug above.

## Identity proofs (final binary)
- `build/holdrel/bin/nextpnr-hr19` = clean build of branch hold c8aed31b (sha256 0362d554..., byte-identical to hr18,
  the build of the same content before the commit); TEST prefix nextpnr `build/holdrel/prefix/bin/nextpnr-himbaechel`
  (install.sh from patches 0001-0050, sha256 b77507ff...).
- Options off = release 0049 FASM: bram s1 1db343632b1e, rv_mul s1 e505e92251a3, rv_soc s1 bb4b11c63ad8 (hr19, also
  hr16 / hr17; installed binary rv_soc s1). Release command line of `build/qor/oxc7/r47_crr*`, hashes as
  build/rel48/id/results.tsv.
- With `-o hold-model -o hold-fix`: the 12 verdict runs (bram, rv_big, rv_mul, rv_soc x seeds 1-3) FASM = fix5
  (12 / 12 with hr16, hr17 and hr19; installed binary bram s1). So the Vivado verdict of docs/wip/hold-release.md
  (12 / 12 hold-clean, Fmax unchanged) stands for the release binary; no new faithful import was needed for it.
- install.sh (TEST prefix): series 0001-0050 applied, tree = TREE, chipdbs stock 742df034 / ofx 3263315d / cal
  333a4969 / tuned 795bcabe (= the pinned references; no chipdb change).

## Release regression
`install/release_regress.sh --run` (all ten stages) from the hold worktree at cbdb79b (only docs changed after it),
TEST prefix `build/holdrel/prefix` (install.sh of this worktree; env/ and opt/ hard links of build/rel48/prefix, which
install.sh leaves alone by their stamps), cache `build/holdrel/cache`, work `build/holdrel/regress`,
OFX_MAX_NEXTPNR=4; 04:54-06:13 (79 min). Log `build/holdrel/logs/regress_holdrel.log`, counts by
`build/holdrel/scripts/regsum.sh` (lines starting PASS / FAIL per stage; the same script gives 117 / 0 on rel48's log).

| stage | result | PASS | FAIL |
|---|---|---|---|
| install | PASS (stamps current, nothing rebuilt) | 0 | 0 |
| series | PASS (nextpnr: 50 patches apply with git am, tree d7f081b0 = TREE; yosys, openFPGALoader) | 3 | 0 |
| noop | PASS (27 builds: 9 identical .frames, 18 differ only by CFG_CENTER_MID_X46Y32.ICAP.IN_USE) | 1 | 0 |
| defaults | PASS (40/40 checks) | 40 | 0 |
| ofx | PASS | 7 | 0 |
| cli | PASS (47; rv_pr / dfx_a50 / dfxpp_a50 / dfx_vhdl verify 10 PASS 0 FAIL each) | 47 | 0 |
| smoke | PASS | 9 | 0 |
| smoke_rvpr | PASS | 5 | 0 |
| identity | PASS | 5 | 0 |
| revalidate | PASS (rv_pr, rv_b, rv_c, rv2, rv_ppa, rv_ppt, rv_m exit 0) | 0 | 0 |
| **total** | **10 / 10 stages PASS** | **117** | **0** |

The regression runs no build with `hold_fix` (the key is opt-in); it shows the release is unchanged with it off.

## Known limits (ship as opt-in with these)
- The model is conservative: builds Vivado passes can fail. Bench at 5 ns: 7 of 12 runs keep 1-5 flagged endpoints;
  relaxed clocks: 3 of 5. hft_tick (2598 flagged endpoints, LUT-RAM write addresses across region rows) cannot be
  fixed and has no valid faithful import.
- Measured on one die (xc7a35t / a50t), one BUFG clock; second clocks, BUFR / BUFH / BUFIO / BUFMR / fabric clocks
  and input-port paths are reported and never fixed (build fails). Route bound fitted on four seed-1 runs; LUT-RAM
  and DSP row / column skews never observed (block RAM's values used); DSP route class uses the global bound.
- The walk stops at 4 cells; deeper short paths are judged on the timer's single shortest path.
- The fix's arc choice reads the analyser's per-port setup slack as before; a sink port without a setup check ranks
  last (the same INT_MIN conversion as the old WNS), i.e. such arcs are never preferred. Only the WNS was corrected.
- "Clean" is the model's verdict, not a Vivado sign-off. DFX builds ignore the key (warning).
- With seeds = "auto" a seed with endpoints left is a failed seed: the build may keep a slower seed than without
  hold_fix (rv_big 10.5 ns: seed 2 at 105.34 MHz dropped for 8 endpoints left), and ofx says only "failed (rc 1)".
- `-o hold-fix` without the model now also fails a run with violations left (before: exit 0 after any change).
- Run time: the fix adds analysis and routing passes; on the bench 40-147 s per run with it against 32-93 s without,
  measured under varying machine load (no clean timing made).

## Rollback
Remove `install/patches/nextpnr/0050-*.patch`, restore `install/patches/nextpnr/TREE` to b07f90e8 and rerun
install/install.sh (nextpnr is rebuilt; the chipdbs are regenerated with the same bytes). A project with
`hold_fix = true` then stops with "needs a nextpnr with -o hold-model"; removing the key restores its old build key.
The ofx side (opt-in key, dfx warning, build_pr_native verdict parsing) is inert without the key.

## Install step (coordinator; not done)
`bash install/install.sh --run --prefix ~/ofx-test/prefix --cache ~/ofx-test/cache` from the merged tree (nextpnr
rebuilt; chipdbs regenerated in place, same bytes; nothing may read the prefix meanwhile). Check afterwards:
`grep -c hold-model <prefix>/bin/nextpnr-himbaechel` > 0; BUILD-INFO lists 0050; options-off rv_soc s1 FASM
bb4b11c63ad8 (`build/holdrel/scripts/run.py <prefix nextpnr> TAG "" rv_soc:1`).

## INSTALLED 2026-11-22 17:13 (live prefix ~/ofx-test/prefix)

- master fast-forwarded ee9c7c9..ebcda59 (branch hold). Install: == open-dfx-xc7 install: prefix /home/finnf/ofx-test/prefix, cache /home/finnf/ofx-test/cache, devices 'xc7a50t', yosys oss-cad-suite, jobs 4
== micromamba
[cached] /home/finnf/ofx-test/cache/dl/micromamba-linux-64
== conda-forge build environment (/home/finnf/open-dfx-xc7/install/conda-linux-64.lock)
[cached] /home/finnf/ofx-test/prefix/env
== sources (/home/finnf/open-dfx-xc7/install/sources.toml)
[cached] nextpnr ce3f7c18c6b589b9645ccf156aaa198c0fcd8fc4
[cached] nextpnr-xilinx-meta 8a3f5a09d87e382a5dc98f2d14caa54d7c35a367
[cached] prjxray a5589d5187964aceeccd1650c37a405c5d0128d8
[cached] prjxray-db a8b09269beb6e3d3c07e2a0901f845420df1c802
[cached] byteman 24752871a2616dfac36e2e96e27ef221b4413362
[cached] openfpgaloader befbab4f646207dbaf1daf8b144dd980ad283dd5
[cached] yosys 3718f7f135dc25381c50f18e550bdc5f48663ec3
== prjxray submodules (pinned by prjxray's gitlinks)
[run] retry git -C /home/finnf/ofx-test/cache/src/prjxray submodule update --init --depth 1 third_party/abseil-cpp third_party/cctz third_party/googletest third_party/gflags third_party/yaml-cpp third_party/sanitizers-cmake third_party/fasm > /home/finnf/ofx-test/cache/logs/prjxray-submodules.log
[cached] /home/finnf/ofx-test/prefix/share/nextpnr/external/prjxray-db
== nextpnr-himbaechel (xilinx) + 50 patches
[cached] /home/finnf/ofx-test/cache/work/nextpnr-ofx (series applied)
[cached] /home/finnf/ofx-test/prefix/bin/nextpnr-himbaechel
== prjxray tools + fasm (python)
[cached] prjxray tools
[run] mkdir -p /home/finnf/ofx-test/prefix/py3bin
[run] ln -sf ../libexec/tabbypy3 /home/finnf/ofx-test/prefix/py3bin/python3
== byteman
[cached] /home/finnf/ofx-test/prefix/bin/byteman
== openFPGALoader v1.2.0 + --partial
[cached] /home/finnf/ofx-test/cache/work/openfpgaloader-ofx (series applied)
[cached] /home/finnf/ofx-test/prefix/bin/openFPGALoader
== yosys from the pinned oss-cad-suite release
[cached] /home/finnf/ofx-test/cache/dl/oss-cad-suite-linux-x64-20261021.tgz
[cached] /home/finnf/ofx-test/prefix/opt/oss-cad-suite
== yosys plugins: 7 patches on yosys 3718f7f13, built against the oss-cad-suite headers
[cached] /home/finnf/ofx-test/cache/work/yosys-ofx (series applied)
[cached] /home/finnf/ofx-test/prefix/share/ofx/yosys-plugins
markers: e0f93ef783cf32ad... xilinx_dsp_qor.so, 0bfc8e5e324745f8... xilinx_dsp_init.so
== chipdbs: xc7a50t
[cached] /home/finnf/ofx-test/cache/work/nextpnr-xilinx-meta-ofx (meta additions applied)
[cached] /home/finnf/ofx-test/prefix/share/nextpnr/himbaechel/xilinx/chipdb-xc7a50t.bin
[cached] /home/finnf/ofx-test/prefix/share/nextpnr/himbaechel/xilinx/ofx/chipdb-xc7a50t.bin
[cached] /home/finnf/ofx-test/prefix/share/nextpnr/himbaechel/xilinx/cal/chipdb-xc7a50t.bin
[cached] /home/finnf/ofx-test/prefix/share/nextpnr/himbaechel/xilinx/tuned/chipdb-xc7a50t.bin
== env.sh and build info
   source /home/finnf/ofx-test/prefix/env.sh
== done, rc 0 (log build/holdrel/logs/install_live.log). The first attempt was cut by a WSL VM hang during chipdb generation; the VM was restarted and the install rerun (nextpnr step skipped, chipdbs regenerated).
- nextpnr-himbaechel sha256 976e3699 (was 467ae6a2); contains hold-model; BUILD-INFO lists patch 0050.
- chipdbs unchanged: 742df034 (stock), 333a4969 (cal), 3263315d (ofx), 795bcabe (tuned).
- Options off: rv_soc seed 1 FASM bb4b11c63ad8 = release 0049.
- `ofx build` examples/blinky_a50 with defaults: rc 0, bitstream written.
- `ofx build` qor_bram at 7.0 ns with `[build] hold_fix = true`: rc 0, 7 detours + 1 buffer, 0 hold violations remain, setup WNS 0.080 ns before and after.
- Checks log build/holdrel/logs/inst50_checks.log (script build/holdrel/scripts/inst50_chk.sh). Rollback copy of 0049: build/holdrel/rollback_0049/.
