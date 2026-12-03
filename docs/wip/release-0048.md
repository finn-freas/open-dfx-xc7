# READY FOR REGRESSION: release 0048 = nextpnr 0048 (FFT-table init) + 0049 (sa-refine without wall-clock stops) + ofx DFX gate lift (+ M2)

Started 2026-11-19 ~15:30 by an agent that was stopped without a note; resumed 19:40 (rel48 agent 2). Scratch
`build/rel48/` only. Branch `rel48` (worktree `build/rel48/wt`), based on `synrel` (3d32fcc). Nothing installed into
a shared prefix, nothing merged or pushed. Diagnosis: docs/wip/dfx-reroute-determinism.md; independent review:
build/review_dfxrr2/REPORT.md (FFT race + fix confirmed by TSan and identity; caps never fired; critReroute
containment-safe in DFX; finding M2).

## State (keep current)
- [x] nextpnr worktree `build/rel48/nextpnr` (of upstream/openXC7_nextpnr), branch rel48: d493c819 (= 0047 release
  commit, tree a8ea2af6 = the previous install/patches/nextpnr/TREE) -> 80609e2b (0048, the draft
  docs/drafts/nextpnr-placer-static-fft-init.patch verbatim, its comment kept as 0040-0047 keep theirs) -> 6964d6a7
  (0049). Exported with `bash build/rel48/mkpatch.sh` (format-patch --zero-commit --no-signature --no-numbered
  --start-number 48) to `build/rel48/patch/` and install/patches/nextpnr; TREE after 0048 7d3f7a82, after 0049
  b07f90e8.
- [x] binaries (`build/rel48/build.sh`: install.sh's cmake options, buildenv compiler, -j3): `bin/nextpnr-0048a`
  b5aaecf9 (80609e2b; rebuilt from a clean checkout of 80609e2b as `bin/nextpnr-0048b`: byte-identical, so the
  stopped agent's binary is trusted), `bin/nextpnr-0049` e4f2466f (6964d6a7), `bin/nextpnr-tsan-0048a` (TSan,
  RelWithDebInfo, 80609e2b), `bin/nextpnr-rel47` 3f7cea47 = installed `~/ofx-test/prefix/bin/nextpnr-himbaechel`
  (0047; checked again at 19:47), `bin/tuned-xc7a50t.bin` = the installed tuned chipdb.
- [x] own prefix `build/rel48/prefix` (`bash build/rel48/inst.sh`, log logs/tmux_inst.log, 560 s): install.sh of this
  worktree, cache `build/rel48/cache` seeded with copies of build/synrel/cache's dl / mamba / src (not its work/ or
  build/: those hold synrel's absolute paths). The series 0001-0049 applied and matched TREE b07f90e8; chipdbs stock
  742df034 / ofx 3263315d / cal 333a4969 / tuned 795bcabe (= the pinned references, no chipdb change); BUILD-INFO
  lists 0048 and 0049. Installed nextpnr 5b922f56 (differs from bin/nextpnr-0049 only by version string / build
  paths; its runs equal 0047's, below).
- [x] 1 (0048): TSan clean; identity 15 / 15
- [x] 2 (0049): identity 15 / 15; temps=5; time=1; crptime=0.5
- [x] commits: WIP note 23ee418, 0048 39dca69, 0049 0149de7
- [x] 3 (gate lift): dry runs; ofx dfx build + verify rv_pr, dfx_vhdl, rv_ppt s1 in `build/rel48/cli_g`, all pass
- [x] 4 (M2): rv_ppt s3 completes and selects grey_s_cu0; rv_ppt s1 / rv_pr unchanged; all-fail message (unit level)
- [x] commits: gate lift 9fee884, M2 (this note's commit)
- [ ] regression (coordinator, command below); install (below)
- Prefix dependence: every run here used copies or my own prefix, none the live `~/ofx-test/prefix`: identity / TSan
  use `bin/nextpnr-rel47` and `bin/tuned-xc7a50t.bin`, copied from `~/ofx-test/prefix` at 15:42 (the release-0047
  install; sha re-checked 19:47); DFX / dry runs use `build/rel48/prefix` (installed 19:49-19:58 from this branch,
  plugins and chipdbs from synrel's install/ as of 3d32fcc). The coordinator's master install after 20:50 does not
  change them; a later comparison against the new `~/ofx-test/prefix` must rebuild.

## Evidence
### 1. Patch 0048 (FFT tables built before the parallel run_fft)
- ThreadSanitizer (`build/rel48/tsan1.sh`, `setarch -R`, release command line, 8 threads; `tsan/summary.txt`):
  bram s1 place + route + critReroute with `bin/nextpnr-tsan-0048a`: **0 reports**, FASM 1db343632b1e (= the release
  binary's bram s1). Positive control with the same harness, the review's TSan build of the 0047 code
  (build/review_dfxrr2/bin/nextpnr-tsan-base, read only), bram s1 place: 17 reports, all 17 with oourafft frames
  (cftb1st / rftbsub / cftmdl1 / dctsub / ddct2d).
- Identity (`build/rel48/id1.sh` = build/review_dfxrr2/id1.sh's bench command line: crp=8, -o crit-bel-repair,
  --router2-opt critReroute=3, installed tuned chipdb, 8 threads; queue `idq.sh`, table `python3 build/rel48/idcmp.py`,
  rows `id/results.tsv`), placement hash (every cell's bel), routing hash and FASM (comment lines out):

| design | s1 0047 FASM | s2 | s3 | 0048 = 0047 | 0049 = 0047 |
|---|---|---|---|---|---|
| rv_soc | bb4b11c63ad8 | aa8fa3047e62 | 0bd78e60fea3 | 3 / 3 | 3 / 3 |
| bram | 1db343632b1e | 4bcd9000eed5 | 07c49ba3a35b | 3 / 3 | 3 / 3 |
| rv_big | 5da237032135 | f63bad51b1ff | 82eab7ac16b2 | 3 / 3 | 3 / 3 |
| rv_mul | e505e92251a3 | f44947f6d7e9 | 426211463b75 | 3 / 3 | 3 / 3 |
| hft_tick | 3053d97f3857 | 2c4459f29ebe | 8873ea29d7b0 | 3 / 3 | 3 / 3 |

  **0048: 15 / 15 identical, 0049: 15 / 15 identical** (placement, routing and FASM). The s1 / s2 hashes equal the
  review's (build/review_dfxrr2/id/results.tsv). The installed prefix binary: rv_soc s1 identical too (bram s1 queued
  last).
### 2. Patch 0049 (no wall-clock stop in sa-refine)
- The 15 identity runs above (0049 column). No run logged the new warning (cap_warnings 0); SA loops 6-108 s here.
- Count stop: `sa-refine=...:temps=5` on rv_soc s1: 0049 and 0047 both end the annealing at temperature #5, same
  placement / routing / FASM (b11e841a881f): the count limit works and is unchanged.
- Old cap firing, `time=1` on rv_soc s1: 0047 stops the annealing after temperature #7 (FASM 12c607f372fc, 122.41
  MHz); 0049 logs `Warning: SA refinement: 1 s, past the old time limit of 1 s; not stopped (temps and the cooling
  bound the annealing)` once, runs to temperature #33 and gives the default run's result (FASM bb4b11c63ad8, 126.97
  MHz).
- `crptime=0.5` on rv_mul s1: 0047 cuts the crp pass after 2 rounds / 3624 candidates (FASM ef87b31d2765); 0049
  logs one `critical-cell re-placement: 1 s, past the old crptime limit of 0 s; ...` warning, does all 6 rounds /
  23728 candidates and gives the default result (FASM e505e92251a3).
- Parsing: the keys are parsed as before (std::stod, `time` -> time_limit, `crptime` -> crp_time); both runs above
  accepted them; ofx passes neither (its sa-refine string is in every identity run). A malformed value still ends in
  std::stod's exception as before (unchanged code).
- Cosmetic: the warning prints the seconds with %.0f, so crptime=0.5 reads "limit of 0 s". Left as is (changing it
  means a new binary and the proofs again).

### 3. ofx: crit_reroute in `ofx dfx` (gate lifted)
- Dry runs (`build/rel48/dry.sh`, `drynorm.sh`, `dry/summary.txt`), repo copies `cli_base` (synrel) and `cli_g` (the
  gate edit) linked to the own prefix, outputs compared with the copy name and path-derived VHDL hashes normalised:
  - rv_pr `ofx dfx build`: the only difference is ` --router2-opt critReroute=3` appended to the release args;
    rv_ppt the same.
  - rv_pr with `[build] crit_reroute = false`, gate lifted: identical to the base (no critReroute).
  - non-DFX builds unchanged: vhdl_blinky (xc7a35t, release stack incl. critReroute=3) and blinky_a50: 0 differing
    lines.
  - dfx_a50, dfxpp_a50 (xc7a50t, "variants" stack): 0 differing lines.
  - dfx_vhdl: 0 differing lines; its dry run stops in both copies on the VHDL stage file a dry run does not write
    (pre-existing, not from this change).
- Runs, `ofx dfx build --run` + `ofx dfx verify --run` in `build/rel48/cli_g` (synrel + the gate edit, linked to the
  own prefix with nextpnr 0001-0049; `dfxq.sh`, logs `dfx/<copy>_<project>_s<seed>.{build,verify}.log`, summary
  `dfx/dfxq.txt`), each followed by the review's independent containment check (build/review_dfxrr2/rcheck.py, run
  read only through `post48.sh`; `dfx/checks/*.txt`):

| project | build / verify | static pips in region / module pips outside (rcheck, every build) | outside identity (rcheck) | project checks | critReroute (static / anchor build) | Fmax |
|---|---|---|---|---|---|---|
| rv_pr s1 (anchors) | ok / 10 PASS 0 FAIL | 0 / 0 | modules strict OK; vs anchor xor_a only 16 NOCLKINV lines (review L1; the same 16 in the review's no-pass control) | pr_check IDENTICAL | xor_a kept 90 + 12 + 8 | 121.95 all |
| dfx_vhdl s1 (anchors) | ok / 10-0 | 0 / 0 | strict incl. anchor xor_a | pr_check IDENTICAL | xor_a 11 | anchor 269.40 |
| rv_ppt s1 (partpins auto, timed, release stack; project from the review) | ok / 51 PASS 0 FAIL 4 INFO | 0 / 0 | modules strict; vs grey_s only the HCLK_R_X32Y130 leaf pip (known, seed 1) | pr_check modules IDENTICAL, greybox `--hclk-full-column` 4/4 IDENTICAL (plain 4 DIFFERS: that HCLK word), partpin_check 4/4 | grey_s 98 + 21 + 5; modules 0 eligible | 117.18 all (grey_s_cu0, rot_n_c1) |

  The module builds kept nothing (no eligible arc), as the review found. Cross-check (`xrev.sh`, `xrev2.sh`,
  `dfx/vs_review*.txt`): every final build's FASM and .frames and every raw partial (.bin) of these three runs is
  byte-identical to the review's `cli_on` run of the same project and seed (0047 binary, gate deleted): rv_pr 5 / 5,
  dfx_vhdl 5 / 5, rv_ppt s1 17 / 17. (The .bit files differ only because their header holds the .frames path.)
- Release note: `ofx dfx` builds on the release stack now run the post-route critical re-route too
  (`[build] crit_reroute = false` turns it off). It is not an Fmax gain for DFX: the slowest configuration is a module
  build, where the pass has nothing it may move; on rv_ppt seeds 1-4 the slowest configuration moved +0.4 % on mean
  (review L2: +3.3 / -1.3 / -0.1 / -0.3 %), rv_pr within 0.1 %. Static / greybox builds get faster (+0.4 to +8.8 %).

### 4. M2 (static / module candidates built with --timing-allow-fail, timing judged on the candidates)
- Unit check on the review's real rv_ppt seed 3 candidate builds (`bash build/rel48/m2unit.sh`,
  logs/m2unit_ppttaf_s3.txt): grey_s_cf0 (96.60 MHz, misses 100 MHz) + grey_s_cu0 (121.70) -> picks grey_s_cu0;
  grey_s_cf0 alone -> exits "greybox ...: no candidate meets timing (grey_s_cf0: Max frequency for clock
  'u_bridge.clk': 96.60 MHz (FAIL at 100.00 MHz)), builds under ..."; alone with allow_fail -> takes it; rot module
  candidates (both pass) -> the faster, as before.
- What changed (flow/build_pr_native.py main_auto, partition-pin flow only; the anchor flow is untouched): when there
  is more than one greybox candidate (`fix_endpoints` + `static_try_unfixed`, `static_seeds`) or module candidate
  (`module_seeds`, `module_place_alts`), each candidate's nextpnr runs (the module's `_p` proxy build too) get
  `--timing-allow-fail`; `select` then takes the fastest candidate that meets timing, where "meets timing" is what
  nextpnr would have judged without the option: no `Warning: Max frequency ... (FAIL at`, `Max delay ... (FAIL at`
  or `Hold/min time violation` line in its log (the lines `--timing-allow-fail` turns from errors into warnings,
  common/kernel/timing_log.cc; ofx never passes --ignore-rel-clk, and hold-fix, which resets the verdict, is not
  used). None meets timing -> exit naming each candidate's failing lines; a module in `[dfx] timing_allow_fail` takes
  the fastest instead. `selected.json` lists the misses when there are any. Single builds (one candidate) are
  unchanged: no option added, nextpnr's own verdict as before.
- Runs (`build/rel48/cli_m` = synrel + gate edit + M2, own prefix; `dfx/dfxq.txt`, `dfx/checks/cli_m_*.txt`):
  - rv_ppt seed 3 (RV_SEED=3; the review's M2 case): **completes**, build log `select greybox static: grey_s_cf0
    missed timing; took grey_s_cu0`; grey_s 121.70 MHz, modules 121.70 / rot 111.82; verify 51 PASS 0 FAIL 4 INFO;
    rcheck 5 / 5 + 4 / 4 OK (0 static pips in region, 0 module pips outside, strict identity incl. grey_s);
    pr_check all IDENTICAL, partpin_check 4/4. Every final FASM / .frames / partial equals the review's
    `rv_ppttaf_s3` run (0047, --timing-allow-fail on every build): 17 / 17 (`dfx/vs_review.txt`). Before the fix this
    seed stopped after grey_s_cf0 (review, with and without the pass).
  - unchanged where every candidate passes: rv_ppt s1 and rv_pr s1 with M2 against the same runs without it
    (cli_g): same selected candidate for grey_s and all 4 modules, FASM / .frames / partials 17 / 17 and 5 / 5
    identical (`dfx/m2_vs_gate.txt`). rv_pr (anchor flow) gets no --timing-allow-fail at all (0 logs).
  - all candidates failing: shown only on the unit level above (real candidate builds, `pick` as `select` calls it);
    no real flow where every candidate misses was built (a tighter clock also makes the union placement build, which
    has no candidates, fail first on rv_ppt).
- Effect on the regression: install/release_regress.sh's revalidate / native stages run build_pr_native variants;
  those with several candidates now pass --timing-allow-fail to the candidate builds (same results where all pass).

## Release note (draft)
- nextpnr 0048: the static placer's first step no longer races on the FFT tables: placements are reproducible run
  to run (before: about 1 % of hft_tick runs under load differed). No result change for runs that did not hit the race
  (15 / 15 bench runs identical).
- nextpnr 0049: `-o sa-refine` keys `time` / `crptime` only log a warning when passed; the annealing and the
  critical-cell re-placement are bounded by counts only, so results no longer depend on machine speed or load. No
  change for any measured run.
- ofx: `ofx dfx` on the release stack also runs the post-route critical re-route (`[build] crit_reroute`, default
  on). Containment checked (no static pip in the region, no module pip outside, verify clean); NOT an Fmax gain for
  DFX: the slowest configuration is a module build and is unchanged (+0.4 % mean on rv_ppt seeds 1-4, rv_pr within
  0.1 %); the static / greybox build gets faster.
- ofx: a `timed` partition-pin DFX build no longer stops when its first greybox or module candidate misses the clock;
  it keeps the fastest candidate that meets timing and stops only when none does.

## Install step (after the regression passes; coordinator)
`bash install/install.sh --run --prefix ~/ofx-test/prefix --cache ~/ofx-test/cache` from the merged tree (or
`release_regress.sh` without `--prefix` / `--cache`, as for 0047): rebuilds nextpnr with 0048 + 0049 (no chipdb
change: stock 742df034 / ofx 3263315d / cal 333a4969 / tuned 795bcabe stay), BUILD-INFO then lists 0048 / 0049.
Check afterwards: `ln -sf ~/ofx-test/prefix/bin/nextpnr-himbaechel build/rel48/bin/nextpnr-inst && bash
build/rel48/id1.sh inst rv_soc 1` must give FASM bb4b11c63ad8 (the 0047 / 0048 / 0049 result, id/results.tsv).

## Open items
- 0049's warning prints seconds with %.0f (crptime=0.5 shows "limit of 0 s"); cosmetic, needs a new binary + proofs.
- `[dfx] timing_allow_fail` is ignored by the partition-pin flow for a module with a single build (pre-existing; the
  anchor flow honours it); M2 made it work for modules with several candidates only.
- The M2 all-fail exit is shown on real candidate builds through `pick`, not in a complete flow.
- dfx_vhdl's `ofx dfx build` dry run fails on the not-yet-written VHDL stage file (pre-existing, base too).
- rcheck's strict anchor comparison on rv_pr flags the 16 NOCLKINV lines (review L1, pre-existing).

## Regression command (coordinator; not run by me)
```bash
cd ~/open-dfx-xc7/build/rel48/wt
S=~/open-dfx-xc7/build/rel48
pgrep -f "^bash install/release_regress.sh" || \
OFX_MAX_NEXTPNR=6 bash install/release_regress.sh --run --prefix $S/prefix --cache $S/cache --work $S/regress \
  > $S/logs/regress_rel48.log 2>&1; echo "REGRESS rc=$?" >> $S/logs/regress_rel48.log
```
The install stage finds the prefix's stamps and skips (everything was installed from this worktree's install/).

## Resume commands
```bash
cd ~/open-dfx-xc7
cat build/rel48/logs/build_progress.txt          # builds
python3 build/rel48/idcmp.py                     # identity + patch-2 cases (id1.sh, queue idq.sh / mkq.sh)
cat build/rel48/tsan/summary.txt                 # TSan
cat build/rel48/dfx/dfxq.txt build/rel48/dfx/checks/*.txt   # DFX runs (dfxq.sh, post48.sh)
tmux attach -t rel48                             # running jobs
```

## After the reviews (2026-11-19 late): what a user of this release has to know
- 9660dd0 (review M-1): the candidate timing check reads nextpnr's `ERROR:` timing lines as well as the `Warning:`
  ones, so a candidate directory left by a run without `--timing-allow-fail` is judged by what its log says.
- Existing `ofx dfx` build directories are not rebuilt after this upgrade (the DFX cache key has neither the nextpnr
  binary nor its arguments); delete `build/dfx` to get the new behaviour. `[build] crit_reroute = false` on a
  finished DFX project likewise changes nothing until that directory is deleted.
- With an older nextpnr (before patch 0047) `ofx dfx` drops critReroute without a message unless
  `[build] crit_reroute` is set; `ofx build` prints a note in that case.
- "TSan clean" holds for the 8-thread runs. At 16 threads three upstream router2 races remain
  (`was_visited_fwd` / `was_visited_bwd` read before `thread_test_wire` rejects the wire); they do not change results.
- There is no wall-clock cut-off any more: the default limits (900 s annealing, 300 s re-placement) are gone too, so
  a run the old limits would have cut now runs to the end. Worst case by the count limits: about 135 temperatures.
- Regression on 9660dd0: 10 stages, 117 PASS / 0 FAIL (`build/rel48/logs/regress_rel48.log`). It does not exercise
  the candidate `select` path; that rests on the unit tests (review `m2test.py` 15 / 15, checker `c1.py` 43 lines),
  the review's end-to-end run and the rv_ppt s3 run above.
- Post-install check (replaces the FASM check above, which 0047 passes too): `grep -c "past the old"
  <prefix>/bin/nextpnr-himbaechel` gives 2; `<prefix>/share/ofx/stamps/nextpnr` changed; `openxc7-BUILD-INFO.json`
  lists 0048 and 0049; the four chipdb sha256 are the pinned ones and the install log has no "differs" warning. The
  install regenerates the four chipdbs in place, so nothing may read the prefix while it runs.
