# Restore after the 2026-11-19 10:04 cleanup

A cleanup at 10:04 (`/tmp/clean.sh`) deleted (a) every `build/nextpnr-build/<variant>/` directory not modified since
2026-11-12 except r47, rel4*, tail, slicem, rrb46, and (b) every `*.json` > 5 MB older than 7 days under
`build/patched` and `build/gap` (893 files, 11.2 GB). No file list was kept; the inventory below is from what the
scripts read and what is missing now. Scratch: `build/restore/` (tools, logs, regen, validate, regress).

## 1. Inventory (what the release regression and `ofx` read under build/nextpnr-build, build/patched, build/gap)

Last passing run with everything in place: `build/synrel/logs/regress_rel1119b.log`, work dir kept as
`build/synrel/regress_rel1119b` (noop: 9/27 identical, 18 differ only by the ICAP line, 0 otherwise).
Native references checked with `build/restore/tools/natcheck.py` (runs `capture_native` the way noop_check does and
lists every non-pnr step output it requires, every pnr input and every reference `.frames`/`.fasm`).

| Read by | Path | State before restore | Needed by the default regression |
|---|---|---|---|
| release_regress.sh `OLD_NPNR` (identity stage) | build/nextpnr-build/ofx/nextpnr-himbaechel | deleted | yes |
| noop_check.py `stock` rows (rerun binary) | build/nextpnr-build/stock/nextpnr-himbaechel | deleted | only if a stock row differs |
| noop_check.py rv_ppa `rerun_nextpnr` | build/nextpnr-build/partpin3/nextpnr-himbaechel | deleted | yes (rv_ppa grey_s needs the rerun) |
| build_pr_native.py variant `partpin3` (rv_ppt rerun binary) | same | deleted | only if an rv_ppt row differs |
| ofx.toml `[timing] nextpnr` (build/timing/ofx_blinky100), flow/timing_report_check.py, project.py message | build/nextpnr-build/timrep/nextpnr-himbaechel | deleted | no (ofx timing paths) |
| toolchain/buildenv/gen_chipdb.sh, build/{lram,tmr}/gen.sh, build/k7_gen.sh | build/nextpnr-build/stock/bba/bbasm | deleted | no |
| noop_check.py stock rows, defaults_noop.py `recorded` | build/patched/baseline/blinky_stock/blinky.json, rv_soc_stock/rv_soc.json | deleted | yes (noop, defaults) |
| noop_check.py capture_native (existence check of every synth step) | build/patched/rv_pp_native/partpin/{static,rm_xor_ref,rm_xor,rm_andn,rm_add,rm_rot}_synth.json | deleted | yes |
| same | build/patched/rv_ppa_native/partpin2/{static,rm_xor,rm_andn,rm_add,rm_rot}_synth.json | deleted | yes |
| same | build/patched/rv_ppt_native/partpin3/{static,rm_xor,rm_andn,rm_add,rm_rot,rm_union}_synth.json | deleted | yes |
| noop_check.py pnr inputs (cfg_*_linked/proxy.json, xdc, preplaced, prerouted, partpins) of rv_pp/rv_ppa/rv_ppt | build/patched/rv_pp*_native/... | present (all < 5 MB) | yes |
| noop_check.py references (.frames, .fasm) of all 27 rows | build/patched/... | present | yes |
| noop_check.py full run (no `--only`): rv_pr/rv_b/rv_c/rv_m/rv2 synth JSONs (`static_synth.json`, `rm_*_synth.json`, rv2 `rp*/rm_*_synth.json`) | build/patched/{rv_pr,rv_b,rv_c,rv_m,rv2}_native/... | deleted, NOT restored | no (`NOOP_DESIGNS` = blinky rv_soc rv_pp rv_ppa rv_ppt) |
| build_pr_native.py variants router, replay, rtkeep, partpin, partpin2, pblock (noop_check rerun binaries of those designs) | build/nextpnr-build/{router,replay,rtkeep,partpin,partpin2,pblock} | missing, NOT restored | only if a row differs (partpin/partpin2) or for a full run |
| smoke_test.sh `REF=$REPO/build` | build/openxc7/blinky/.../blinky.frames, build/patched/{rv_ppt_native/partpin3,rv_pr_native/router}/*/rv_soc.frames and checks/*.log | present | yes |
| defaults_noop.py fir | build/qor/synth/fir/3b84a4562f8f4000/qor_fir.json | present (not under patched/gap) | yes |
| revalidate / identity / smoke / cli / ofx stages | their own work dir copies (link_repo.sh links the prefix) | not affected | - |
| ofx/*.py | only `timing_nextpnr` (a message; the binary comes from ofx.toml) | - | - |
| build/gap | nothing in the regression or ofx reads it | - | - |

Other deleted JSON > 5 MB (routed JSONs in the pnr subdirs, `*_routed.json`, repro_a/seed*/exp_* copies, build/gap)
are not read by the regression or ofx and were not regenerated.

## 2. Binaries rebuilt

Same recipe as `toolchain/buildenv/build_nextpnr_variant.sh` / docs/buildenv.md section 2 (buildenv gcc 14.4, Release,
`HIMBAECHEL_XILINX_DEVICES=`, toolchain prjxray-db), `ninja -j4`, one at a time, from the source worktrees that are
still there; built in `build/restore/nextpnr-build/<v>`, only the binary (and stock's `bba/bbasm`) copied to
`build/nextpnr-build/<v>/` after validation (those dirs are not ninja build trees). Logs: `build/restore/logs/build_<v>.log`.

| Variant | Source | Why this is the revision it was built from | Version string | sha256 (new binary) |
|---|---|---|---|---|
| stock | build/src/nextpnr-stock, clean ce3f7c18 | docs/buildenv.md; versions.json of the baseline says `Version ce3f7c18` | ce3f7c18 | dcc1dccf3503e288... |
| partpin3 | build/src/nextpnr-partpin3, e62fafd1 + 9 modified files (diff sha256 6c9be5f9...) | newest source file 2026-11-06 01:15, last logged build `partpin3.build.log` 02:32 compiled xilinx.cc; docs/phase15 §3 | e62fafd1-partpin3 | b88147d8efb98d79... |
| ofx | build/src/nextpnr-ofx, ce3f7c18 + 14 modified files (df8cc7d8...) | every file of the worktree dated 2026-11-06 00:29, `ofx.build.log` 00:35 (ninja -j4) | ce3f7c18-ofx | 52b5c7fc0968787d... |
| timrep | build/src/nextpnr-timrep, e62fafd1 + 17 staged/unstaged changes (bab1a3aa...) | newest source 2026-11-06 08:30 (timing.cc), `timrep.build3.log` 08:30 recompiled timing.cc; its cmake line is in `timrep.build.log` | e62fafd1-timrep | 076f13541bc1bec6... |

The worktree diff hashes were the same before and after each build. The exact binaries cannot be compared (gone);
each rebuild is validated by reproducing outputs the deleted binary made:

- **stock:** baseline blinky_stock and rv_soc_stock rebuilt with the flow of commit 4cc7ac3 (the commit that recorded
  the baseline; bind-mounted over `flow/` so every path is the original): `.fasm`, `.frames`, `report.json`,
  `versions.json`, `blinky_routed.json` byte-identical; `nextpnr.log` identical apart from lines with wall-clock times;
  `.bit` differs in 6 header bytes (date). With today's flow the routed JSON / log also differ by the delay-matrix cache
  file (a flow change since), FASM/frames still identical. rv_soc's routed JSON equals the nightly's
  (build/openxc7/rv_soc/xc7a35tcsg324-1_s1), as docs/buildenv.md recorded.
- **ofx:** three of the 2026-11-06 `build/ofx_noop` runs of the old binary (blinky_stock, rv_soc_stock,
  rv_ppa/partpin2/xor_n; flow of dea7f43, original paths via bind mounts): `.fasm`, `.frames`, `report.json`,
  `versions.json`, copied JSON byte-identical, `nextpnr.log` identical apart from times.
- **partpin3:** rel1119b's `noop/rv_ppa/partpin2/grey_s/ref_rerun` (made by the old binary at ~03:30 today), same
  command with the a671834 flow: `.fasm`, `.frames`, `report.json`, JSON byte-identical; `versions.json` differs only
  in the npwait path, the routed JSON only in the `delayMatrixFile` setting (the output path), the log only in
  times and measured-vs-loaded delay matrix.
- **timrep:** build/timing/ofx_blinky100 (`ofx build` with `[timing] nextpnr` = timrep, `report_paths = 5`, made
  2026-11-06 08:51) rebuilt in a copy at the same path: `.fasm`, `.frames`, `blinky100.json`, `report.json` (with the
  timing paths) byte-identical; `versions.json` differs only in `nextpnr_binary` (npwait then), the log only by the
  delay-matrix "wrote" line.

## 3. JSON inputs regenerated

- **baseline blinky.json / rv_soc.json:** build_openxc7.py's `copy-json` step is `cp` of the input; docs/buildenv.md
  §6 names the input `build/openxc7/<d>/xc7a35tcsg324-1_s1/<d>.json` (still there, dated 11-04/05). Byte-identical to
  the copies the passing run made from the pre-deletion files this morning
  (`build/synrel/regress_rel1119b/noop/<d>_stock/ofx/<d>.json`) and to `build/ofx_noop/<d>_stock/ofx/<d>.json`
  (2026-11-06). Restored with `cp`.
- **native synth JSONs (rv_pp/partpin, rv_ppa/partpin2, rv_ppt/partpin3):** regenerated by build_pr_native.py
  itself (only its `synth`/`link` steps, `build/restore/tools/regen_driver.py`) inside `unshare -rm` with a scratch
  copy of the reference dir bind-mounted over the original path, so every yosys command line, source path and
  `write_json` path is the original (`build/restore/tools/regen_native.sh`). rv_ppt's partpin3 was built in
  `rv_ppt_native/repro_a/partpin3` and copied (docs/phase15 §5; the surviving logs name repro_a; all 78 surviving
  top-level files of the two dirs are identical), so it was regenerated at the repro_a path
  (`regen_ppt_repro.sh`). Validation: every synth and link yosys log identical to the surviving one apart from ABC
  run times (so also the same `Logfile hash` inputs); every downstream `cfg_*_linked.json` / `cfg_*_proxy.json`
  regenerated from them byte-identical to the surviving file (5 + 10 + 10 files). `static_synth.json` came out
  identical in all four runs (e15a7e30...). The synth JSONs themselves have no surviving copy or hash, so their own
  bytes are validated only through the logs and the linked outputs.

## 4. Proof

- **noop stage:** `install/release_regress.sh --run --prefix ~/ofx-test/prefix --cache ~/ofx-test/cache --work
  build/restore/regress --stages noop` (master's script, installed release 0047 prefix, nothing reinstalled):
  nightly chipdb PASS (sha256 ee4ff400...), noop_check exit 0 in 668 s, **9/27 identical, 18 differ only by
  CFG_CENTER_MID_X46Y32.ICAP.IN_USE, 0 otherwise**, noop PASS. Every one of the 27 rows has the same result and the
  same FASM deltas as rel1119b's summary (rv_ppa grey_s again `expected-difference-to-rerun`, rerun with the restored
  partpin3). Logs: `build/restore/logs/regress_noop.log`, `build/restore/regress/logs/noop.log`, summary
  `build/restore/regress/noop/summary_blinky_rv_soc_rv_pp_rv_ppa_rv_ppt.json`.
- **ofx timing path:** the only consumer of the timrep binary in ofx is `[timing] nextpnr` in ofx.toml
  (`timing_nextpnr` in ofx/project.py is only named in an error message). A copy of build/timing/ofx_blinky100 at
  `build/restore/ofx_timing/ofx_blinky100`: `bin/ofx build --run` exit 0 (versions.json: e62fafd1-timrep),
  `bin/ofx timing --paths 2` exit 0 with the path report. FASM and frames byte-identical to the 2026-11-06 build,
  report.json identical once the project path is replaced (cell/net names carry the source path).
- Not run: the identity stage (uses the restored `ofx` as OLD_NPNR; the binary is validated in section 2 on three of
  its own 2026-11-06 outputs, not on the identity build itself), defaults stage (reads the restored baseline JSONs,
  byte-identical to this morning's copies).

## 5. Not restored / open

- rv_pr/rv_b/rv_c/rv_m/rv2 synth JSONs and the router/replay/rtkeep/partpin/partpin2/pblock binaries: needed only by
  a full `noop_check.py --run` (no `--only`) or when an rv_pp/rv_ppa row differs. The worktrees
  build/src/nextpnr-{router,replay,rtkeep,partpin,partpin2,pblock} and their build logs are there; the same method
  (bind-mounted regeneration, outputs of the old binaries as references) would apply.
- Historical bench scripts in master that point at variant builds that do not exist now (deleted today when a
  `<name>.build.log`/`.cmake.log` is still in build/nextpnr-build, otherwise possibly never built here); not rebuilt:
  see section 6.

## 6. Tracked scripts that point at a variant build that does not exist now (not rebuilt)

flow/build_pr_native.py (router, replay, rtkeep, partpin, partpin2, pblock, pp3hb, pp3hb28, rthb, pp3pl, rkcrit,
rel01, rel01tr), flow/timing_report_check.py (rel01, rel01tr, tmrfix, xdc2), flow/place_bench.py (afo, combo,
dfxfix, dtab, legal, place_ref, place_v1..v18, qorperm, rel04, repl, split, split2, ua), flow/place_bench_sa.py and
flow/sa_dumprun.py (sa, sa_v1..v4), flow/qor_bench.py (gapfix, qor, qorarea, qordsp, qorfix), flow/qor_area_litex.py
(qorarea), flow/ddr_build.py (gapfix, qorfix), flow/xroute.py (qorperm), flow/xdc_audit.py and flow/xdc_noop.py
(router, xdc, xdc2, xdc3, xdc4, corners), flow/corner_compare.py (corners), flow/xdc5_check.sh (xdc5),
flow/xdc_srcsync_repro.sh (gtt), flow/negedge_check.sh (negedge), flow/prim_noop.py (ofx-prim), flow/cmac_bench.py
(cmac, cmac2), flow/dpf_bench.py (dpf), flow/dpl_bench.py (dpl0-2), flow/dtab/{eval_run,noop}.py (dtab),
flow/elf_bench.py (elf, elf2, elf3), flow/kmr_bench.py (kmr, kmr2, kmr3), flow/pk_bench.py (pack, pinsort),
flow/pk_mix.py (pack), flow/pair_bench.py (pair), flow/rrt_bench.py (rrt, rrt-run*), flow/runtime_prof.py (rtbb),
flow/wpr_bench.py (wpr, wpr2, wpr3), flow/cal2_bench.py, flow/lram_replay.py, flow/tmr_build.py, flow/tmr_replay.py
(tmr). No build log remains for place_ref, place_v1-v4, rrt-run*, sa_v1-v4 (possibly never built here); the
others have a `<name>.build.log`/`.cmake.log` and were most likely deleted today.
