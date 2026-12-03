# WIP svfe: SystemVerilog that "just works" in ofx (2026-11-15)

Roadmap row "Verilog / SystemVerilog". Agent tag `svfe`. The ofx change is on branch `svfe` (worktree
build/svfe/wt), merged into master 2026-11-20 (ee9c7c9). Scratch: build/svfe/. Background and the 2026-11-06 numbers: docs/sv-frontend.md.
docs/drafts/ofx-sv-frontend-auto.patch is the 2026-11-15 draft on base 5e88810 and is stale: review the branch.

## State after the rebase onto stalefasm 44b32e7 (2026-11-19 night), for review and merge
Branch `svfe` = `stalefasm` 44b32e7 (= master 21503c4 + af9d6b7, 44b32e7; expected to be fast-forwarded into master)
+ the 8 commits of the previous section (rebased, new ids 5ff9404 7626cbb 8dc6737 4159204 ae2ba18 b48d10f a115ef8
5adb2b8) + 2 fixes of the checker's findings + this note. Backup of the branch before this rebase:
`svfe-pre-rebase2-7fa9c0b`. If stalefasm is NOT merged as is, rebase svfe onto what master becomes; the only overlap
is `stage()` in flow/build_openxc7.py (below).

    29f11b4 svfe: a front-end failure is told by yosys' real error lines, not any line with the word ERROR
    33f3f21 svfe: an unreadable or old-layout frontend.json is no record (no traceback); with a netlist, synthesize again
    (+ this note's commit)

Conflicts (only flow/build_openxc7.py; everything else applied cleanly; the diff old svfe -> new svfe is exactly
stalefasm's diff plus the merged `stage()`, checked file by file):
- 3be87da, CONFIG: stalefasm's `rc_file` / `log_done` / `log_footer` vs svfe's `slang_plugin` / `probe` /
  `auto_slang_args` / `names`: both kept (stalefasm's first).
- b8e3b24, `stage()` signature and docstring: stalefasm `done=None, rc_file=None` vs svfe `fatal=True` ->
  `stage(name, out, cmd, log, dry, cwd=None, done=None, rc_file=None, fatal=True)`, stalefasm's skip rule
  (`out.exists() if done is None else done`) and docstring, plus one sentence for fatal; svfe's True/False returns.
- b8e3b24, `stage()` failure branch: stalefasm "remove out when the tool fails, unless rc_file" vs svfe "return False
  when not fatal" -> the removal first, then the return / exit: `if not rc_file: out.unlink(...)`, then
  `if not fatal: return False`, then `sys.exit`. The nextpnr and fasm2frames calls in main() (done=/rc_file=, the
  `[redo] nextpnr` block, the .tmp + mv) were not in conflict and are stalefasm's byte for byte.
- The stage-failure interaction, decided: the built-in attempt of `--frontend auto` (fatal=False) and the yosys-slang
  fallback both lose their netlist when yosys exits non-zero. Right for both: the netlist of a failed run is never
  used (yosys writes it last, so normally there is none); the fallback must not skip on a netlist of the failed
  built-in run (yosys_stage's own `js.unlink` before the fallback is now redundant, kept); when the fallback fails
  too the build fails with no netlist, so a re-run cannot skip yosys and go on to place and route. yosys.log of the
  built-in attempt is moved to yosys_builtin.log before the fallback, as before. frontend.json is written before the
  fallback runs, so after a failed fallback a re-run on the same sources goes straight to yosys-slang (fails the
  same way; the built-in error stays in yosys_builtin.log and in the `frontend:` line). versions.json / yosys.cwd are
  written only after a successful stage, as before.

Fixes (checker 2026-11-19), each its own commit with tests in flow/frontend_test.py:
- MEDIUM, 29f11b4: `failed_in_frontend` and `first_error` took any line containing "ERROR" as the error. yosys echoes
  the command (`-- Running command ...`) and the source paths (`Parsing ... from /x/ERROR_CORR/top.v`, process
  names), so a source path with ERROR in it turned every later failure (checker: PROC_DFF "Multiple edge sensitive
  events") into a "front-end failure" retried with yosys-slang. Now an error line is CONFIG["error_re"], matched at
  the start of the line: `ERROR: ` (log_error), `file:line[.col-line.col]: ERROR: ` (log_file_error; the yosys-slang
  plugin reports its diagnostics with log_file_nonfatal_error in this form, its source excerpt lines start with
  blanks), or slang's own `file:line:col: error: `. Same rule in the sv-tests harness copy (flow/svtests_run.py
  ERROR_RE; its first_error also keeps `Assertion ... failed`, `terminate called`, `Segmentation fault`). Tests:
  t_error_in_path_not_frontend (the checker's case A: MEDGE in .../ERROR_CORR/ and in .../src/: exit with "yosys
  failed after reading the design (not a front-end failure)", no read_slang, no yosys_builtin.log, no netlist),
  t_error_path_frontend_failure_falls_back (SV in .../ERROR_CORR/ still falls back; the note quotes the real
  `file:3: ERROR:` line, not the echoed command), t_hierarchy_failure_falls_back (checker's case B: a missing module
  is a front-end failure, the fallback runs and fails with "unknown module", no netlist left), t_error_lines (the
  classifier of both copies on real log lines of both front ends). Negative control: the four new tests that cover
  the bug fail on the code before the fix (an export of the pre-fix head with the new test file,
  build/svfe/scripts/s7_neg.sh: 4 FAIL, among them the checker's "front-end failure" retry and the json traceback;
  the hierarchy test passes on both, as it should).
- LOWs, 33f3f21: a corrupt frontend.json ended the yosys stage with a json traceback, an old-layout one (no
  slang_args / why) with KeyError. `frontend_record` returns None for unreadable JSON, a non-object, or a missing /
  wrong-typed frontend, why, slang_args. With no netlist that is "no record" (the built-in attempt runs). With a
  netlist and an unusable record, which front end read it is unknown: `[redo] yosys` synthesizes again and removes
  what place and route made from the old netlist (routed json, fasm, nextpnr.rc, frames, bit), so no later stage
  skips on them (re-synthesize rather than trust). A missing frontend.json with a netlist is still master's case (a
  build from before svfe: built-in). ofx/cli.py slang_stale ignores a frontend.json that is not an object (it
  already ignored unreadable ones). Test t_frontend_record_unusable (the checker's case E: three bad records with a
  netlist and fake fasm/bit/nextpnr.rc: rc 0, no traceback, `[redo] yosys`, the fakes gone, a valid record after;
  a bad record without a netlist: rc 0, no redo line).
- Known limit (checker's case C, not fixed): the fallback cannot build SystemVerilog that instantiates a Xilinx
  primitive directly (`BUFG g(...)`): yosys-slang has no cell library loaded and stops with "unknown module 'BUFG'";
  the build fails, and the real reason (the built-in parser's error) is in yosys_builtin.log and the `frontend:`
  line. Workaround today: rewrite the construct the built-in parser rejects, so that read_verilog (which knows the
  Xilinx cells through synth_xilinx) reads the design. A fix (loading the cell library as blackboxes for
  yosys-slang) is not attempted here.
- Harness-only changes the earlier sections did not list: flow/sv_core_synth.sh reads its output root from SVC_OUT
  (default build/svcores, as before); flow/svtests_run.py reads SVT_OUT (results directory) and SVT_SLANG (plugin
  name or .so), has the `slang_ofx` front end (ofx's fallback flags + the test's include dirs / defines) and the
  `ofx build` auto column (auto_result, failed_in_frontend).

Proofs on the new head (code = 33f3f21; the note commit after it changes no code). Verified by running:
- FULL `ofx build --run` of a design only yosys-slang reads, xc7a50t (Nexys A7 pins from examples/blinky_a50),
  release prefix ~/ofx-test/prefix (nextpnr 0048/0049) through an export of 33f3f21 linked with install/link_repo.sh
  (build/svfe/proof/repo; script build/svfe/scripts/p1_proof.sh, outputs build/svfe/proof/{b1..b4,eq}.out).
  Design build/svfe/proof/svb/src/sv_blinky.sv: a package struct localparam with a named assignment pattern
  (`'{hi: 4'h3, lo: 24'h0}`), which read_verilog rejects.
  b1 (first build): exit 0; `frontend: yosys-slang (auto: the built-in parser fails: sv_blinky.sv:3: ERROR: syntax
  error, unexpected ':' (yosys_builtin.log))`; ofx's synth_depth redo re-synthesized straight with yosys-slang (no
  second built-in attempt); nextpnr seed 1 rc 0 (nextpnr.rc 0), 386.25 MHz (PASS at 100 MHz); bitstream
  build/svfe/proof/svb/build/impl/sv_blinky.bit (2192176 bytes); yosys.cwd = the rtl root (src/); versions.json
  frontend slang + plugin path / sha256 + frontend_why.
  b2 (re-run): exit 0, full skip (`[skip]` yosys, nextpnr, fasm2frames, xc7frames2bit), the `frontend:` line still
  printed, md5 of bit / fasm / netlists / frontend.json unchanged.
  b3 (`touch` of the source, same bytes): exit 0, full skip, outputs unchanged (the build key digests content).
  b4 (source edited, INIT 3 -> 5): exit 0; `inputs changed since the last build: clean`, built-in attempt fails again,
  yosys-slang reads, full place and route and a new bitstream (bit / fasm / netlists / frontend.json differ from b1).
  `ofx check equiv --from synth --negctl` on b4: exit 0, PROVEN 6/6 partitions, power-up values 28 bits compared, 0
  differ, negative control detected.
- stalefasm's core scenario on this head (scripts/p3_timing.sh, build/svfe/proof/tf{1,2}.out): blinky_a50 with a
  1 ns clock, `seeds = 1`: run 1 exit 1 (nextpnr failed, nextpnr.rc 1); run 2 exit 1 with
  `[redo] nextpnr: blinky_a50.fasm is from a nextpnr run that failed or was cut off`, nextpnr re-run, rc 1 again; no
  frames / bit in the directory after either run.
- stalefasm's unit tests on this worktree's flow/: build/stalefasm/scripts/unit_done.py 21 OK 0 BAD (the author's
  log: 21 OK), build/review_rel48/scripts/m2test.py 15 OK (logs build/svfe/r2/unit_done.txt, m2test.txt).
- flow/frontend_test.py: 19 of 19 PASS (14 old + 5 new; build/svfe/ftest_r2.log).
- Identity, frontend OFF-equivalent (designs the built-in parser reads), base 44b32e7 (stalefasm) vs new 33f3f21,
  flow/frontend_identity.py as before (same directory, same output path, ofx's own build_openxc7.py command up to
  yosys), full sets, nothing skipped: release path (prefix-linked) 19 of 19 byte-identical (axi_xbar, blinky_a50/b3/
  cma7, dbg_ila, dbg_rtl, gtp_1000x, gtp_1000x_ll, gtp_b3, gtp_lbm, hls_isqrt, pcie_bare, vhdl_blinky, vhdl_mixed,
  rv_soc, rv_mul, rv_big, bram, hft_tick), synth_depth redo netlists 15 of 15 identical, 13 min; plain path (repo
  toolchain/) 31 of 31 byte-identical, 8 min; plus the five bench designs on the plain path (new this time) 5 of 5
  byte-identical. Every new-side line `frontend: yosys read_verilog -sv (auto: the built-in parser reads the design)`.
  Not compared, same failure on both sides: as in the previous section (20 release-path projects on fabrics the
  prefix does not install; blinky_k325t, blinky_k70t, gtp_lb on the plain path). Results
  build/svfe/ident_{rel,plain,plainbench}_r2/results.json, logs alongside (*.log); netlists deleted after the
  comparison (scripts/p4_ident.sh, p5_plainbench.sh).

What a reviewer should re-check (in addition to the list of the previous section, whose item 1 is now fixed):
1. The merged `stage()` (flow/build_openxc7.py): removal of out before `return False` for fatal=False; nextpnr
   (rc_file) keeps its outputs on failure as in stalefasm.
2. CONFIG["error_re"]: a failure that prints no line of these forms (a crash, an abort without ERROR) is classified
   by the last announced step, as before. Residual: a line a design prints that starts with `ERROR: ` while it is
   being read (e.g. a `$display("ERROR: ...")` yosys evaluates during elaboration, if any) would still end the scan
   in the front-end step; not reproduced, not tested.
3. The unusable-record redo deletes routed json / fasm / nextpnr.rc / frames / bit in the build directory (not
   seeds/, report.json, nextpnr.log); nextpnr_done needs the fasm, so place and route runs again.
4. svtests_run.py's results.json fields `error` / `frontend_fail` change for tests whose path contains ERROR on the
   next sv-tests run (none re-run here).

Regression command on this head: unchanged (build/svfe/tools/regress.sh, see the previous section); it checks
`git diff master HEAD -- install/`, empty both against today's master 21503c4 and after stalefasm is merged
(stalefasm changes no file under install/). Not run here (stalefasm's release regression held the machine).

Re-run the proofs on this head:

    cd ~/open-dfx-xc7/build/svfe/wt
    python3 flow/frontend_test.py --out ~/open-dfx-xc7/build/svfe/ftest_r2               # 19 tests, ~4 min
    bash ../scripts/p4_ident.sh               # identity base 44b32e7 vs HEAD, release + plain path (deletes its netlists)
    bash ../scripts/p1_proof.sh               # full build of sv_blinky (slang), re-run, touch, edit, check equiv
    bash ../scripts/p3_timing.sh              # 1 ns blinky_a50, seeds 1: exit 1 twice, [redo] nextpnr
    python3 ../../stalefasm/scripts/unit_done.py $PWD/flow ~/open-dfx-xc7/build/svfe/r2/unit_done_work
    python3 ../../review_rel48/scripts/m2test.py $PWD/flow ~/open-dfx-xc7/build/svfe/r2/m2test_work

Not verified: the release regression (regress.sh) on this head; DFX (unchanged, no caller passes --frontend);
the sv-tests sweep after the error_re change (harness only); the checker's own script v7.sh (its tree build/check/v0
is the checker's; its cases A, B, E are reproduced by the tests above, C is the known limit, D was a pass);
the Vivado three-way beyond 2026-11-15.

## State after the rebase onto master 3d32fcc (2026-11-19), superseded by the section above
Branch `svfe` = master 3d32fcc + 7 commits (backup of the old branch: `svfe-pre-rebase-71f60ae`):

    3be87da WIP svfe: --frontend auto (built-in parser, yosys-slang fallback), ofx [project] frontend, tests
    b8e3b24 WIP svfe: auto = run builtin, fall back to yosys-slang only on a front-end failure (no extra parse)
    ae3fbe0 svfe: include_dirs/defines for either front end, ofx.md keys, tests
    8cc85fa svfe: identity harness runs both revisions from one directory; rtl_netlist_sim negative control
    e06f58b svfe: identity harness synthesizes both sides in one output path
    93ca2d0 svfe: fallback reads with --ignore-assertions (concurrent assertions otherwise stop yosys-slang)
    7bc501e svfe on master's rtl root and plugin key: the rtl-root check runs with the front end that reads; ...
    (+ this note's commit)

Conflicts (all in flow/build_openxc7.py; ofx/cli.py, ofx/project.py, docs/ofx.md merged without conflict):
- 3be87da: master's rtl_root_differs + `reads()` closure + rtl-root block in main() vs svfe's pick_frontend probe.
  Kept both: master's rtl-root block computes the directory and source names, the svfe probe runs after it with them.
- b8e3b24: master's `ran` / `yosys.cwd` lines vs svfe's yosys_stage call. Kept both: yosys_stage(...) between `ran`
  and the yosys.cwd write. The later commits applied without conflict.
- The mechanical merge left three integration bugs, fixed in their own commit 7bc501e:
  1. master's rtl-root check ran with `reads()`, which knows only an explicit `--frontend slang` (stock plugin name,
     no `--incdir/--define`, no fallback flags); under `--frontend auto` it always checked with read_verilog, so a
     design yosys-slang reads ran in the rtl root unchecked (yosys-slang looks up an `include next to the including
     file first, read_verilog in its working directory first; both look up a $readmem file in the working directory
     first, then next to the source: measured, build/svfe/rr/probe). Now every yosys run (auto's built-in attempt, the
     fallback, an explicit front end) asks `where(fe, args)`, which runs rtl_root_differs with that front end's read
     command (logs of the yosys-slang check in `rtl_root_check_slang/`).
  2. yosys-slang writes `src` paths relative to its working directory (`../src/a.sv` for /abs/src/a.sv), so its
     check "differed" on every design with an include / readmem: rtl_root_differs maps those forms too (only for
     yosys-slang; read_verilog's check is byte-for-byte master's).
  3. `yosys.cwd` (read by `ofx check equiv`) must name the directory of the run that wrote the netlist (the fallback
     may run elsewhere than the built-in attempt): yosys_stage returns it.
  Also in 7bc501e: an `OFX_SLANG_PLUGIN` path is made absolute (yosys may now run in the rtl root); auto's built-in
  attempt prints no `rtl root ...` line when the built-in parser cannot read the sources at all (the `frontend:` line
  says why); the frontend.json digest is taken over the absolute paths.
- Build cache vs the frontend plugin (master keys `ofx build` on the sha256 of every yosys plugin it loads): the
  yosys-slang plugin (stock `share/yosys/plugins/slang.so` of the yosys build_openxc7.py runs, or `OFX_SLANG_PLUGIN`)
  is now covered. `frontend = "slang"`: its sha256 is in the build key (`extra["frontend"]["slang_plugin_sha256"]`).
  `"auto"`: it cannot be in the key (which front end reads is known only after the yosys stage, and a design the
  built-in parser reads does not depend on the plugin), so build_openxc7.py writes the plugin's sha256 into
  frontend.json when yosys-slang read the netlist, and `ofx build` cleans the build directory when that sha256 differs
  from the plugin a build would load now (cli.py slang_stale; resolver defaults.slang_plugin, the same rule as
  build_openxc7.py slang_plugin, checked by a test). The key of a default project is unchanged (no `frontend` entry),
  so the merge invalidates no existing build.

Proofs re-run on the rebased head (verified by running unless marked):
- flow/frontend_test.py: 14 of 14 PASS (12 old + t_rtl_root_check_per_frontend: yosys-slang runs in the rtl root
  with an include and a $readmemh file, a shadowing m.hex in the working directory keeps the old resolution with the
  `rtl root` line; t_ofx_slang_plugin_stale: the two resolvers name the same bytes, a frontend.json naming other
  bytes cleans the build, the same bytes / a builtin record do not). Log build/svfe/ftest_rebase.log.
- Identity, frontend OFF-equivalent (designs the built-in parser reads; base = master 3d32fcc, new = svfe, same
  directory, same output path; ofx's own build_openxc7.py command incl. master's `--rtl-root`, run up to yosys; the
  synth_depth redo netlist too), base 3d32fcc vs new 7bc501e:
  release path (repo linked to ~/ofx-test/prefix): 19 of 19 byte-identical (axi_xbar, blinky_a50/b3/cma7, dbg_ila,
  dbg_rtl, gtp_1000x, gtp_1000x_ll, gtp_b3, gtp_lbm, hls_isqrt, pcie_bare, vhdl_blinky, vhdl_mixed, rv_soc, rv_mul,
  rv_big, bram, hft_tick), the redo netlist identical for all 15 that re-synthesize; plain path (repo toolchain/, every
  installed part): 31 of 31 byte-identical. Every new-side line `frontend: yosys read_verilog -sv (auto: ...)`. Master's
  read_verilog rtl-root check ran on dbg_ila, dbg_rtl (both paths) and rv_soc, rv_mul, rv_big (release path) and gave
  the same netlist. Not compared (same staging failure on both sides): fabrics the prefix does not install (20 on the
  release path), blinky_k325t / blinky_k70t, gtp_lb (missing source). Results build/svfe/ident_{rel,plain}_rb/
  results.json, logs build/svfe/ident_{rel,plain}_rb.log.
- Frontend ON, function checks (`ofx build` netlists from a release-linked export of the rebased head, yosys-slang
  read them in the rtl root after its check passed, yosys.cwd = rtl root; RTL in Verilator vs netlist in Icarus,
  20000 cycles, negative control 8 inverted LUT INITs): ibex_top (decl-init plugin via OFX_SLANG_PLUGIN) PASS, 19936
  cycles compared, 0 mismatches, 14758 distinct output words, negative control detected (19934 mismatching cycles);
  scr1_core_top (stock plugin) PASS, 19936, 0, 5691, negative control detected (19936). build/svfe/fcheck_rb/.
  Same cell counts as the 2026-11-15 netlists (ibex_top 4228 LUT / 1963 FF / 83 CARRY4 / 1 DSP48E1; scr1_core_top
  6307 / 2491 / 130 / 4); synthesis 28 s / 47 s including the yosys-slang rtl-root check.
- `ofx check equiv --from synth --negctl` on a yosys-slang build that ran in the rtl root (include + $readmemh,
  build/svfe/eqchk_rb): PROVEN 11/11, negative control detected (the gold side elaborates in yosys.cwd). nextpnr was
  not run there (the scratch XDC has no pins).
- svfe vs rel48 (release 0048, `git diff 3d32fcc rel48`: docs/install.md, docs/ofx.md, docs/wip/release-0048.md,
  flow/build_pr_native.py, install/patches/nextpnr/*, ofx/defaults.py): `git merge-tree --write-tree rel48 svfe` is
  clean. Shared files docs/ofx.md (different table rows) and ofx/defaults.py (rel48: crit_reroute comment, dfx_release;
  svfe: slang_plugin / slang_sha256 after file_sha256 and `import os`); no semantic overlap (svfe does not touch DFX).
- Skipped, with reason: the sv-tests sweep (hours): flow/svtests_run.py writes its own yosys scripts, does not call
  build_openxc7.py, and neither it nor the toolchain changed in the rebase (`git diff svfe-pre-rebase-71f60ae svfe --
  flow/svtests_run.py` empty, no master commit touches it), so its 2026-11-15 numbers stand. black-parrot / cva6 /
  rsd / tnoc not re-run (sv-tests only). The scr1_top_axi check (its negative control was never detected) not re-run.

After a merge: default-on is `[project] frontend = "auto"` for `ofx build` (flat designs only). A design the built-in
parser reads gets master's netlist byte for byte and master's build key; a design it cannot read (a front-end failure)
is synthesized with yosys-slang instead of failing. Opt-in: `frontend = "builtin" | "slang"` / `ofx build
--frontend`, `slang_args`, `include_dirs`, `defines`, `OFX_SLANG_PLUGIN`. Unchanged: `ofx dfx build`
(build_pr_native.py has no fallback), every script that calls build_openxc7.py without `--frontend` (benches,
regressions). Install step: none; the stock plugin ships in the pinned oss-cad-suite. The ibex decl-init plugin fix
(docs/drafts/yosys-slang-decl-init-net.patch) is not installed by anything; ibex_top needs `OFX_SLANG_PLUGIN` with a
locally built plugin until that is a release decision.

What a reviewer should attack first:
1. flow/build_openxc7.py failed_in_frontend: "front-end failure" = the last step yosys announced before the ERROR is
   the Verilog / AST frontend or the hierarchy pass. A failure in a command that announces no step right after the
   read (e.g. `plugin -i` of a release synth script with an unloadable plugin) counts as a front-end failure and is
   retried with yosys-slang (which then fails the same way, so the build still fails, with the slang log).
2. The rtl-root check for yosys-slang (7bc501e): rtl_root_differs maps cwd-relative `src` forms by string
   replacement; check that this cannot hide a real difference, and that the quiet case (built-in parser fails on the
   absolute paths) only hides a line.
3. The auto plugin-staleness path (cli.py slang_stale): relies on frontend.json in build/impl; a build directory from
   before this change with a slang record but no sha256 is cleaned once.
4. auto keeps the built-in result whenever it reads (12 sv-tests should-fail tests are wrongly accepted by the
   built-in parser) and never switches front ends on a source scan; fallback flags `-DYOSYS --ignore-timing
   --single-unit --ignore-assertions` (assertions dropped, as Vivado synthesis drops them).
5. Pre-existing, made more visible by `include_dirs`: the `ofx build` key digests the listed sources and the XDC, not
   included headers or $readmem data; the frontend.json digest (which lets a re-synthesis go straight to yosys-slang)
   has the same blind spot. The yosys binary itself is not keyed either (master's policy; a release install changes
   VERSION, which is in the key).
6. `install.sh --yosys source` builds yosys with YOSYS_WITHOUT_SLANG: there the fallback fails at `plugin -i slang`
   (the build fails as it did before svfe, with a less direct message).

Not verified: a full `ofx build` (place and route, bitstream) of a yosys-slang-read design on the rebased head; the
release regression (command below; another regression held the machine); DFX; the Vivado three-way beyond the
2026-11-15 table; the `OFX_SLANG_PLUGIN` key path through a real rebuild (only the dry-run clean decision is tested).

Regression on the rebased head (no install stage: svfe changes nothing under install/, the installed release prefix
is its install; stages that run the code svfe changes; refuses to start while another release_regress.sh runs):

    bash ~/open-dfx-xc7/build/svfe/tools/regress.sh svfe1            # stages "defaults ofx cli smoke"
    bash ~/open-dfx-xc7/build/svfe/tools/regress.sh svfe1all "series noop defaults ofx cli smoke smoke_rvpr identity revalidate"
    log build/svfe/logs/regress_TAG.log, work dir build/svfe/regress_TAG
    (it refuses when `git diff master HEAD -- install/` is not empty: once rel48 is merged into master and installed,
    rebase svfe onto that master first; the rebase is clean, see above)

Re-run the proofs:

    cd ~/open-dfx-xc7/build/svfe/wt
    python3 flow/frontend_test.py --out ~/open-dfx-xc7/build/svfe/ftest_rebase           # 14 tests, ~3 min
    bash ../scripts/ident_rb.sh rel; bash ../scripts/ident_rb.sh plain                   # master vs svfe, ~1.5 h
    bash ../scripts/fcheck_rb.sh                                                         # ibex / scr1_core, ~30 min
    bash ../scripts/eq_rb.sh                                                             # check equiv, ~1 min

## Verdict in one paragraph
`ofx build` now reads any source set: it synthesizes with yosys' built-in parser exactly as before, and only when that
run fails while reading or elaborating the sources does it synthesize again with the yosys-slang plugin (already in
oss-cad-suite), printing one `frontend:` line with the reason. Designs the built-in parser reads get byte-identical
netlists (19 of 19 release-path projects incl. the five bench designs; 31 of 31 plain-path examples). Of the three
named cores: black-parrot was never a parser bug (basejump_stl poisons a module under SYNTHESIS for tools it does not
recognize; read_verilog predefines YOSYS, read_slang did not; the fallback now defines it, bp_default elaborates in
41 s); scr1's assertion comes from sv-tests' testbench top, not the core (scr1_top_axi / scr1_core_top read with the
shipped plugin, and scr1_core_top's netlist matches its RTL in Verilator); ibex needs a 12-line plugin fix (draft
docs/drafts/yosys-slang-decl-init-net.patch, built under build/svfe only), after which unmodified ibex_top reads,
synthesizes and matches its RTL in Verilator.

## Toolchain today (unchanged since 2026-11-06)
oss-cad-suite 20261021, yosys 0.70+186 (3718f7f13); slang plugin = yosys-slang 3e15213 (2026-10-18; slang 545f88b2e,
identified from the submodule pin and the suite date). Also built here (build/svfe/plugins, nothing installed):
yosys-slang release 2026-11-09 (2cfcfbe, builds and loads against yosys 0.70+186) and 3e15213 + the decl-init patch.

## sv-tests (chipsalliance/sv-tests 3969249; 622 = 607 chapter/generic + 15 core tests)
Re-run today with flow/svtests_run.py (results build/svfe/svtests*/results.json):

| front end | 2026-11-06 | 2026-11-15 |
|---|---|---|
| yosys read_verilog -sv | 292/622 | 292/622 (same tests) |
| yosys-slang, sv-tests runner flags (`--ignore-initial --ignore-assertions ...`) | 590/622 | 590/622 (scr1: timeout at 3600 s instead of the assertion at 1752 s) |
| yosys-slang with ofx's fallback flags (`-DYOSYS --ignore-timing --single-unit --ignore-assertions`) | - | chapters 484/607, cores 11/15 |
| `ofx build` auto (built-in result, or slang when the built-in parser fails in its front end) | - | 498/622: chapters 487/607 (built-in alone 292/607), cores 11/15 |
| same with the decl-init plugin patch | - | no test changes result (607 chapter tests: slang and slang_ofx; 14 core tests without scr1: slang_ofx) |

- Of the 120 chapter tests the auto mode fails: 97 pass with the sv-tests flags, i.e. they are simulation code in
  initial blocks (`$dist_*`/`$random`, mailboxes, strings, dynamic arrays, real math): ofx does not pass
  `--ignore-initial`, because initial blocks carry power-up values and `$readmemh` contents the built-in parser honours.
  12 are should-fail tests the built-in parser wrongly accepts (auto keeps the built-in result whenever it reads).
- No auto failure comes from a built-in failure after the front end (0 tests).
- Silent misreads by the built-in parser (scratch build/svfe/fe_equiv.py: equiv_make/equiv_simple/equiv_induct of
  read_verilog vs read_slang on the 264 non-should-fail chapter tests both read): 111 have named signals to compare, 93
  equivalent, 2 not provable for $print cells, 2 differ: 11.4.2 unary `a++`/`a--` in an initial block on `int a = 12`,
  where read_verilog drives `a` twice (constant 12 and the initial-block result). No construct where the built-in
  parser silently builds a plausible wrong netlist, so the auto mode does not switch front ends on a source scan (that
  would also change netlists of designs the built-in parser reads).

## Three-way with Vivado (Vivado 2025.2 synth_design -rtl, logs of 2026-11-07, ingested 2026-11-15)
Ingested into a copy first (build/svfe/svtests_viv), then into build/svtests/results.json; checked: 622 SVT_END
lines, every test name in the results, 473 rc 0, 495 passes by the sv-tests rule. 49 tests have no module (44
class-only chapter-18 tests, 5 chapter-22 directive tests): Vivado "Top module not set" (rc 1; 13 of them are
should-fail, so they count as Vivado passes), the yosys flows elaborate an empty design; they say nothing about
reading hardware, so the second row leaves them out.

| tests | built-in read_verilog -sv | yosys-slang (sv-tests flags) | `ofx build` auto | Vivado |
|---|---|---|---|---|
| all 622 | 292/622 | 590/622 | 498/622 | 495/622 |
| without the 49 no-module tests | 281/573 | 541/573 | 451/573 | 482/573 |
| chapter/generic (607) | 292/607 | 584/607 | 487/607 | 488/607 |
| cores (15) | 0/15 | 6/15 | 11/15 | 7/15 |

Vivado reads, yosys-slang does not (7; the real gaps for a Vivado user):
- generated/ariane/cva6_cv32a6_imac_sv32: slang errors on a reversed part-select `[31:34]` (cva6_mmu.sv:400) inside
  a term gated by the constant `CVA6Cfg.IS_XLEN64` = 0; `-Wno-error=range-select-reversed` (a `slang_args` entry)
  turns it into a warning: with it the sv-tests elaboration of cva6_cv32a6_imac_sv32 passes (306 s, 1.8 GB,
  build/svfe/cores/cva6_32). Not made a fallback default (it would hide real errors in live code).
- chapter-6/6.6.8 `interconnect` net ("Feature unimplemented"), 6.9.2 `vectored` / `scalared` (plugin assertion
  "unreachable"), chapter-7 unpacked union, chapter-8 8.26.3 class `extends` (yosys count_id assertion),
  chapter-9 9.4.2 `@(edge)` (needs `--allow-dual-edge-ff`: a `slang_args` entry).
yosys-slang reads, Vivado does not (66): "dynamic range not supported" (associative / dynamic arrays, array
ordering and reduction methods; 28), `string` (20), queues / `$isunbounded` (3), mailbox (2), randcase (2), an
associative array indexed by a type (1), a string-to-unpacked-array initialization (1), 7 should-fail tests Vivado
wrongly accepts (slang rejects them), and 2 harness artefacts of the Windows copy (5.6.4 `include "/dev/null"`, an
IEEE-1735 pragma file). Apart from those, simulation constructs.
`ofx build` auto vs Vivado: Vivado reads 52 chapter tests auto does not: the 6 above, 5 should-fail tests the built-in
parser wrongly accepts (auto keeps its result), and 41 tests whose content is simulation code in initial blocks
(`$dist_*`, real math, `$display` formats, file I/O, `$typename`, tagged unions, unpacked-array compares, `disable`)
that Vivado ignores and yosys-slang refuses without `--ignore-initial`. Black-parrot fails in Vivado too, at the same
basejump `BSG_VIVADO_SYNTH_FAILS` line (syntax error near 'always_ff'), and scr1 at the testbench (`string`, 
scr1_top_tb_axi.sv:152): both confirm the diagnoses below.

Cores under `ofx build` auto (shipped plugin, ofx fallback flags + each test's include dirs/defines): 11/15 vs
Vivado 7/15: black-parrot 6/6 (Vivado 0/6), cva6 64-bit 3/3 (749-1238 s), rsd, tnoc; not: cva6 32-bit (reversed
part-select, a `slang_args` entry fixes it), the cva6 testbench (duplicate module `lzc` in sv-tests' file list), fx68k
(`fx68k.sv:1189`: non-blocking assignments in an initial block that zero a register file; yosys-slang refuses NBAs in
design initialization, Vivado and read_verilog accept them, the sv-tests flags hide it with --ignore-initial; the same
idiom as verilog-axi in examples/axi_xbar; next action: a plugin draft that treats NBAs in initial procedures as
blocking for the time-zero value), scr1 (testbench top; stopped after 17 min).

## The ofx change (branch svfe; draft patch docs/drafts/ofx-sv-frontend-auto.patch)
- `[project] frontend = "auto"` (default) | `"builtin"` | `"slang"`; `ofx build --frontend X` overrides the project;
  `slang_args`, `include_dirs`, `defines` (the last two for either front end). ofx passes
  `--frontend/--slang-arg/--incdir/--define` to flow/build_openxc7.py. The build key gains a "frontend" entry only
  when one of those is set, so existing builds are not invalidated.
- flow/build_openxc7.py `--frontend auto`: runs the yosys stage with read_verilog -sv, command unchanged; when it fails
  and the last step yosys announced before the ERROR is "Verilog-2005 frontend", "AST frontend" or "HIERARCHY pass",
  it keeps that log as yosys_builtin.log and runs the stage again with `plugin -i slang; read_slang -DSYNTHESIS --top T
  -DYOSYS --ignore-timing --single-unit --ignore-assertions [slang_args] FILES`. A failure after the front end (e.g.
  an abort in a synthesis pass) is reported, never retried with another front end. One line in the build output:
  `frontend: yosys read_verilog -sv (auto: the built-in parser reads the design)` or
  `frontend: yosys-slang (auto: the built-in parser fails: <first ERROR line> (yosys_builtin.log))`; the choice and a
  digest of the sources go to frontend.json; with the same sources a re-synthesis (synth_depth redo) goes to slang
  directly; versions.json records frontend, slang_args and frontend_why when slang read the design.
- Why run-then-fall-back and not a parse probe first: a read_verilog + hierarchy probe doubled the front-end time on
  axi_xbar (read_verilog is 103 of its 123 s synthesis); now designs the built-in parser reads pay nothing.
- `--frontend` without a value (every other caller of build_openxc7.py: build_pr_native, benches, regressions): no
  output change, command unchanged. DFX builds (`ofx dfx build`) synthesize in build_pr_native.py with their own
  read_verilog commands: not covered by the fallback (an SV-only DFX design still needs work there).
- `OFX_SLANG_PLUGIN=/path/slang.so` selects another plugin build (used for ibex with the draft fix).
- `ofx check equiv` works on slang-read builds (equiv.py takes the frontend commands from yosys.log): sv_only test
  design PROVEN, negative control detected. It proves synthesis under the same front end, not the front end.
- Tests: flow/frontend_test.py (12 cases, all PASS): plain Verilog -> builtin, byte-identical JSON to no --frontend;
  SV-only -> slang with the note and yosys_builtin.log; explicit builtin never falls back; explicit slang; YOSYS and
  SYNTHESIS defined in the fallback (proved with sat); re-run keeps the choice and skips the built-in attempt; late
  failure not retried; ofx default auto; project setting; CLI wins; include_dirs/defines through both front ends;
  bad value rejected.

## Identity (designs the built-in parser reads), 2026-11-15 before the rebase (re-run after it: see the top)
flow/frontend_identity.py: base 5e88810 and new = svfe exported to the same directory one after the other, each
side's `ofx build` prints its build_openxc7.py command, run up to yosys, into the same output path; JSON compared
byte for byte; when ofx's synth_depth "auto" re-synthesizes, the second netlist too.
- Release path (repo linked to ~/ofx-test/prefix, release defaults): 19 of 19 byte-identical: axi_xbar,
  blinky_a50/b3/cma7, dbg_ila, dbg_rtl, gtp_1000x, gtp_1000x_ll, gtp_b3, gtp_lbm, hls_isqrt, pcie_bare, vhdl_blinky,
  vhdl_mixed and the bench designs rv_soc, rv_mul, rv_big, bram (5 ns) and hft_tick (4 ns); redo netlists identical
  for all 15 that re-synthesize. Every new-side line: `frontend: yosys read_verilog -sv (auto: ...)`. Not compared:
  the 19 examples on fabrics the prefix does not install (fail on both sides at "missing chipdb"/"not in the
  inventory") and gtp_lb (its src/gtp_lb.v is not in the repo).
- Plain path (repo linked to toolchain/, every installed part, no release defaults): 31 of 31 byte-identical:
  axi_xbar, all blinky_* on a50/a100/a200/s25/s50/s75/s100/z007s/z010/z020/z030/z035/z045/z100 parts, dbg_ila,
  dbg_rtl, gtp_1000x, gtp_1000x_ll, gtp_b3, gtp_lbm, gtp_nv, hls_isqrt, pcie_bare, ps7_axi_z7, vhdl_blinky,
  vhdl_mixed. Not compared: blinky_k325t, blinky_k70t (Kintex parts not in this toolchain), gtp_lb (as above).
- DFX / flow/regress.sh / release-regression DFX designs (rv_pr, dfx_a50, dfxpp_a50, dfx_vhdl, pr_open, rv_flash,
  ...): synthesized by build_pr_native.py / build_pr.py with their own read_verilog commands; nothing they run is
  changed (no caller passes --frontend). Identical by construction, not re-run.
- Side finding (affects any netlist comparison in the project): yosys output on axi_xbar depends on the length of its
  command line. Same command except a 3- vs 4-character output directory name (`.../new/` vs `.../base/`): different
  autoidx cell names (`$procmux$60972` vs `$procmux$60772`; hierarchy derives the parametrized modules in another
  order), same cell-type counts. Same path on both sides: byte-identical. Compare netlists only from equal paths.

## The three cores
### scr1 (syntacore, sv-tests submodule ebb5e35): not ours; the sv-tests test reads a testbench
- sv-tests' scr1 test elaborates the testbench top `scr1_top_tb_axi` (with src/tb/scr1_memory_tb_axi.sv, a 1 MiB
  AXI memory model). Today with the shipped plugin it times out at 3600 s (2026-11-06: plugin assertion
  `branch_updates.empty() || finished`, statements.h:421, after 1752 s); the 2026-11-09 plugin ran 56 min / 5.1 GB
  without a result (stopped).
- The memory model is not synthesizable by any tool: two loops whose start is a run-time value
  (`for (int i = byte_lane; i < bytes_max & bytes_num != 0; ++i)` in mem_read/mem_write, lines 110/157) and
  `$readmemh(test_file, memory)` with a run-time file name (line 251). With `-G SIZE=1024` the shipped plugin reports
  exactly these three as errors (370 s, 8.3 GB: 4000-iteration unrolling); with the full 1 MiB memory it runs out of
  time or ends in the assertion. The assertion is a plugin bug in an error path (SwitchHelper destructor while an
  error unwinds); no small reproducer found: build/svfe/repro/dyn_loop*.sv give the clean "unroll limit of 4000
  exhausted" error in 1.2 s.
- The core reads: scr1_top_axi (28 files, -I src/includes) with the shipped plugin: 46 s, 6772 LUT, 2941 FF,
  16 RAMB36E1, 4 DSP48E1; through `ofx build` (release synthesis) 129 s. The built-in parser fails at
  scr1_hdu.svh:22 (`$clog2` of a package parameter), so auto picks slang.
- Upstream report: none needed for scr1 itself; optional plugin report "assertion instead of diagnostic when an
  error is raised inside a case/if branch", without a minimal reproducer (only: sv-tests generated/scr1 test, 30+ min).

### black-parrot (sv-tests submodule): not a parser bug; fixed in ours (fallback defines YOSYS)
- basejump_stl bsg_misc/bsg_defines.sv: under `SYNTHESIS`, unless one of DC / CDS_TOOL_DEFINE / SURELOG / YOSYS is
  defined, `BSG_VIVADO_SYNTH_FAILS` expands to `this_module_is_not_synthesizeable_in_vivado`, a deliberate syntax error
  in bsg_mem_1rw_sync_mask_write_bit_synth.sv:108 (Vivado has hardened replacements). yosys read_verilog predefines
  YOSYS and SYNTHESIS; yosys-slang only SYNTHESIS (checked with a 3-macro probe module). sv-tests' own yosys-slang
  runner skips black-parrot for this reason.
- With `-DYOSYS` (now part of the fallback flags, for parity with read_verilog): bp_default elaborates in 41 s, 955 MB
  (also without `--allow-use-before-declare`). Not synthesized to LUTs (memory/time on a shared machine), not simulated.

### ibex (lowRISC 626034d): plugin's; draft fix + upstream report written
- Built-in parser: ibex_pkg.sv:322 named assignment pattern (unchanged). yosys-slang (shipped and 2026-11-09):
  `ibex_top.sv:659: reading net state during design initialization unsupported`: `logic unused_scramble_inputs =
  <expression of input ports>;`. A variable declaration initializer runs once at time zero (1800-2017 6.8/10.5); nets
  have no value then, so the LRM answer is x = no initial value. The plugin already substitutes x and only the
  severity is wrong. Draft: docs/drafts/yosys-slang-decl-init-net.patch (warning for declaration initializers, error
  kept for initial procedures), master version and the upstream report text in docs/drafts/yosys-slang-decl-init-net.md.
- With the patched plugin (OFX_SLANG_PLUGIN): unmodified ibex_top through `ofx build` auto in 41-65 s: 4418 LUT,
  1963 FF, 83 CARRY4, 1 DSP48E1 (stand-alone synth_xilinx; the hand-edited 2026-11-06 run had 4444 LUT).

## Function checks (flow/rtl_netlist_sim.py)
RTL in Verilator 5.053 (its own SV front end; --x-assign 0 --x-initial 0, defines SYNTHESIS YOSYS) vs the `ofx build`
netlist (release synthesis, slang-read) in Icarus with yosys' xc7 cell models (unisim RAMB*, glbl); 20000 cycles of
random stimulus on every input except clock/resets/held strap pins, every output word compared each cycle after
cycle 64; netlist with setundef -zero -params (INIT x and don't-care constants 0, as Verilator's 0); negative control:
the netlist with 8 LUT INITs inverted must mismatch.

| design (slang-only) | compared cycles | mismatches | distinct output words | negative control |
|---|---|---|---|---|
| ibex_top (patched plugin) | 19936 | 0 | 14758 | detected (19934 mismatching cycles) |
| scr1_core_top (shipped plugin) | 19936 | 0 | 5691 | detected (19936) |
| scr1_top_axi | 19936 | 0 | 1 | NOT detected: the core sits idle after reset under random AXI responses, the check says nothing; counted as failed |

Re-run on netlists from the final code (`--ignore-assertions` added after the first run; build/svfe/fcheck/sim2):
ibex_top PASS 19936 cycles, 0 mismatches, 14758 distinct words, negative control 19934 mismatching cycles;
scr1_core_top PASS 19936, 0, 5691, negative control 19936. Same numbers as the first run.

## Not done / not verified
- Vivado column of sv-tests: still staged only (needs a Vivado slot; skipped, no Vivado run in this task).
- DFX flow (build_pr_native.py) has no front-end fallback.
- black-parrot not synthesized or simulated; cva6 / rsd / tnoc / fx68k not re-checked beyond sv-tests elaboration.
- The decl-init plugin patch is not in any install; installing it means building yosys-slang in install/ (a release
  decision for the reviewer).

## Resume commands (2026-11-15; after the rebase use the commands at the top)
    cd ~/open-dfx-xc7/build/svfe/wt                       # branch svfe
    python3 flow/frontend_test.py --out ~/open-dfx-xc7/build/svfe/ftest          # 12 tests then, 14 now
    bash ../run_ident.sh                                  # release + plain identity (base 5e88810 vs svfe), ~1.5 h
    SVT_OUT=~/open-dfx-xc7/build/svfe/svtests_ofx python3 flow/svtests_run.py report
    bash ../run_svtests2.sh svtests_ofx shipped yosys slang_ofx
    bash ../run_svtests2.sh svtests_fix ~/open-dfx-xc7/build/svfe/plugins/slang-3e15213-declinit.so slang slang_ofx
    SRC=~/open-dfx-xc7/build/svfe/ys-3e15213 bash ../build_plugin.sh b-fix    # yosys-slang 3e15213 + decl-init patch
    function checks (projects build/svfe/fcheck/proj/{ibex,scr1,scr1_core}; netlists via build/svfe/fcheck/synth.py
    with FREPO=<a release-linked export, e.g. build/svfe/ident_rel/repo>; ibex also OFX_SLANG_PLUGIN=<patched .so>):
    python3 flow/rtl_netlist_sim.py --top ibex_top --netlist NET.json --rtl $(cat ../cores/ibex/files.f) \
      --incdir $I/rtl $I/vendor/lowrisc_ip/ip/prim/rtl $I/vendor/lowrisc_ip/dv/sv/dv_utils --define SYNTHESIS YOSYS \
      --clock clk_i --reset rst_ni --hold test_en_i=0 scan_rst_ni=1 fetch_enable_i=5 cheriot_enable_i=10 \
      mcounteren_writable_i=5 ram_cfg_icache_tag_i=0 ram_cfg_icache_data_i=0 hart_id_i=0 boot_addr_i=0 \
      trvk_heap_base_addr_i=0 debug_req_i=0 instr_err_i=0 data_err_i=0 scramble_key_valid_i=0 trvk_revbm_err_i=0 \
      --cycles 20000 --negctl 8 --out OUT --run                         (I = upstream/lowRISC_ibex)
    python3 flow/rtl_netlist_sim.py --top scr1_core_top --netlist NET.json --rtl <files_synth.f without src/top/> \
      --incdir $S/includes --define SYNTHESIS YOSYS --clock clk --reset pwrup_rst_n rst_n cpu_rst_n \
      --hold test_mode=0 test_rst_n=1 tapc_trst_n=0 tapc_tck=0 tapc_tms=0 tapc_tdi=0 core_fuse_mhartid_i=0 \
      tapc_fuse_idcode_i=0 --cycles 20000 --negctl 8 --out OUT --run    (S = sv-tests third_party/cores/scr1/src)
