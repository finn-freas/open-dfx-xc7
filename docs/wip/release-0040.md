# WIP: release patches 0040 / 0041, full regression, `ofx dfx` on the release stack (started 2026-11-10 ~17:30)

Keep this note current. Scratch: `build/rel0040/` (scripts, logs). Test install: `~/ofx-test/prefix`, cache
`~/ofx-test/cache`, regression work `~/ofx-test/regress` (all new; `prefix-cb2` / `cache-cb2` / `regress-cb2` are the
0039 install and are left untouched, other agents use them as control).

## Plan
1. 0040 = carry-DI timing arcs (generator, changes every chipdb), 0041 = A6-permutation pip closed in
   routing-contained pblocks (`xilinx.cc`). Worktree `build/src/nextpnr-rel41` (60ad3efd, e5304312 on 9c382b6e),
   made by `build/rel0040/mk_patches.sh`; messages in `build/rel0040/msgs/`. New TREE 776985f6.
2. Fresh install into `~/ofx-test/prefix`, new chipdb shas into `install/sources.toml`.
3. `install/release_regress.sh --run`, all default stages, `OFX_MAX_NEXTPNR=4 OFX_JOBS=2`.
4. `ofx dfx` variants onto the release binary; `cli` DFX part, anchor flow rv_pr s1-3, rv_ppt.
5. Two local commits (never push). Do not relink the repo prefix (`install/link_repo.sh`): report the command.

## DONE 2026-11-10 23:45: commits 45f365d (patches 0040 / 0041) and d468aee (`[dfx] stack = "release"`), local only
Regression: every stage PASS. Invocation 1 (17:23, cap 4, regress_full.log): install, series, noop, defaults, ofx,
cli, smoke_rvpr, identity PASS; smoke FAIL (another agent's gt_clocks hook, 20:40); revalidate starved from 21:03,
stopped by hand 22:45. Invocation 2 (22:45, cap 8, coordinator decision): revalidate whole (regress_reval.log; the
rv_pr / rv_b / rv_c build directories of invocation 1 reused, rv2 rebuilt from scratch), then smoke
(regress_smoke.log). Commit 1: patches 0040 / 0041, TREE, sources.toml,
install.sh, release_regress.sh, smoke_test.sh, install docs. Commit 2: `[dfx] stack = "release"` + DFX docs.

## Relink (not done, by hand when the other agents' benches are over)
The repo's `toolchain/openxc7` is a link to the openXC7 nightly (`~/xc7-qor/toolchain/openxc7-20261104/root`) and
`build/nextpnr-build/*` are the dev binaries; `install/link_repo.sh` leaves existing paths alone. To put the repo on
the 0041 install: `rm toolchain/openxc7` (a symlink) and
`mv toolchain/openxc7-BUILD-INFO.json toolchain/openxc7-BUILD-INFO.nightly.json`, then
`bash install/link_repo.sh --run --prefix ~/ofx-test/prefix --repo ~/open-dfx-xc7`
(dry run without `--run`; `toolchain/oss-cad-suite`, `toolchain/byteman-build/byteman` and the existing
`build/nextpnr-build/<variant>` binaries are kept as they are, with a "[keep]" line each). Not tried here.

## State (2026-11-10 20:45; the PC slept 18:05-20:28, everything resumed by itself)
- [x] patches 0040 / 0041, TREE 776985f6, new chipdb shas in install/sources.toml (uncommitted; details below)
- [x] chipdb evidence: `build/rel0040/bba/{stock,tuned}.diff`: only the CARRY4 cell-timing block (16 arcs added).
- [x] install/release_regress.sh: install stage fails on any chipdb sha warning; noop stage regenerates the stock
  chipdb without patch 0040, requires sha = nightly (ee4ff400), runs noop_check on it.
- [x] 0041 alone is a no-op on the flat release stack (old tuned chipdb, rv_soc s1 frames = n39/flat/s1).
- [x] full regression, invocation 1 since 17:23 (see DONE above for invocation 2): `build/rel0040/regress_full.log`, stage logs `~/ofx-test/regress/logs`.
  install, series, noop (9 identical / 18 ICAP line / 0 other), defaults 7/7, ofx, cli (47 PASS 0 FAIL; DFX verify
  10 PASS 0 FAIL on rv_pr, dfx_a50, dfxpp_a50, dfx_vhdl) PASS.
  **smoke FAIL, two causes, both handled, stage must be RERUN ALONE after the full run ends** (never start a second
  release_regress.sh while one runs: make_gated removes the gated prefix):
  1. another agent's commit ca281a9 (20:37) made flow/build_openxc7.py call flow/gt_clocks.py, which raised KeyError
     on the placement-proxy netlist (module pp_proxy): fixed, commit 6c18d2b.
  2. grey_s / union_p `.frames` differ from the repo's recorded rv_ppt build with an identical netlist: the stock
     chipdb changed (carry-DI arcs). The same netlists on the nightly chipdb reproduce (noop stage, rv_ppt/partpin3/*).
     install/smoke_test.sh now reports a reference built on another chipdb (versions.json, sha256) as INFO.
  rerun: `bash build/rel0040/regress.sh smoke > build/rel0040/regress_smoke.log 2>&1`
- [x] DFX on the new release stack (`build/rel0040/dfx_run.py`, `dfx_jobs.sh`, out `build/rel0040/dfx/`,
  --timing-allow-fail): anchor flow rv_pr seeds 1-3 pr_check 6/6; rv_ppt seeds 1-3: module pairs 6/6, greybox
  hclk-full-column 4/4, partpin_check PASS (strict greybox differs in the HCLK leaf word at seed 1, as before).
  nextpnr timer at 100 MHz: anchors xor/andn/add 94.02 / 89.57 / 94.82, rot 90.44 / 84.53 / 85.38;
  rv_ppt 90.53 / 94.42 / 96.81. native_check: dfx_q3.sh running (logs build/rel0040/dfx/native_check_*.log).
- [x] `ofx dfx`: coordinator decision 20:30: all three seeds miss 10 ns on nextpnr's timer, so the default stays on
  the old variants and the release stack is opt-in: `[dfx] stack = "release"` (ofx/project.py, defaults.py
  dfx_release, cli.py, _native_run.py; uncommitted). Checked in a linked repo copy `~/ofx-test/dfxrel`
  (`build/rel0040/ofx_dfxrel.sh`, logs build/rel0040/ofxrel/): rv_pr at 10 ns stops at xor_a, 94.02 MHz FAIL;
  at 12.5 ns dfx build exit 0, dfx verify 10 PASS 0 FAIL, timing --dfx PASS. DFX seed retries: not implemented.
- [x] commit 1 (patches + TREE + sources.toml + install.sh + release_regress.sh + smoke_test.sh + install docs)
- [x] commit 2 (ofx stack option + DFX docs + RESUME)
- Not done: chipdb shas for xc7a200t xc7s100 xc7z030 xc7z045 xc7z100 (generator RSS > 4 GB):
  `XRAY=~/xc7-qor/toolchain/openxc7-20261104/root/share/nextpnr/external/prjxray-db bash build/rel0040/more_chipdb.sh xc7s100 xc7z030 xc7z045 xc7z100; bash build/rel0040/more_chipdb.sh xc7a200t`
  (raise `ulimit -v` in the script if it stops), then add the lines to `[chipdb-sha256]`.

## Resume commands
- patches again: `rm -rf build/src/nextpnr-rel41; git -C upstream/openXC7_nextpnr worktree prune; bash build/rel0040/mk_patches.sh`
- regression, all stages: `cd build/rel0040 && setsid nohup bash regress.sh > regress_full.log 2>&1 &`
  one stage: `bash build/rel0040/regress.sh "revalidate"` (env in regress.sh: prefix/cache/work under ~/ofx-test,
  OFX_MAX_NEXTPNR=4, OFX_JOBS=2)
- DFX builds: `bash build/rel0040/dfx_jobs.sh anc|ppt SEED...`; checks `bash build/rel0040/dfx_nc.sh anc|ppt SEED`
- ofx dfx on the release stack: `bash build/rel0040/ofx_dfxrel.sh`
