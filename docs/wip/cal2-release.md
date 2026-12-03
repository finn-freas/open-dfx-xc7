# WIP: cal2 release (task A) + what stacks on cal2 (task B) (started 2026-11-11 ~04:45)

Brief: (A) execute docs/wip/cal2-qor.md "Release change" as the next release patch, full release regression, DFX
default decision; (B) measure cal2 + crp, cal2 + 5LUT/x5FF repair, cal2 + both, the full stack (+ syn2 / dsp_pipeline),
cal2 + LUT-RAM / SRL arcs, exact import, 3 seeds x 5 designs, against cb_all2 and against c2_all2.
Scratch: `build/stk/` (scripts, logs, binaries). Nothing pushed, repo prefix not relinked.

## State (keep current)
- 04:45 crp (0044) regression running (build/crp/regress_B.log, cli stage); task A waits for its commit.
- 04:50 worktree `build/src/nextpnr-stk` (branch stk) on crp44 head 8cf0ae1d (= patches 0001-0044, tree 62c9e7c1):
  3f22d26f cal2 draft (git apply, clean), 3e6b40e5 LUT-RAM / SRL arcs draft (git am, clean), 8dc8b87e LUT-pairing
  draft (docs/drafts/nextpnr-lut-pairing.patch; `git apply -3`: sa_refine.cc merged with crp without conflict).
  Build `CRP_SRC=build/src/nextpnr-stk bash build/nextpnr-build/crp_build.sh stk` -> build/nextpnr-build/stk.
- 05:00 stk binary built (copy build/stk/bin/nextpnr-stk, sha256 edf4d348...). No-op runs (build/stk/noop.sh) and
  the task-B queue (build/stk/runB.sh: chains sk_cr sk_lr sk_crp sk_rep sk_full + one Vivado queue, 2 workers)
  started 05:05.
- Release patch prepared (not installed): worktree `build/src/nextpnr-c2rel` (branch c2rel) = 8cf0ae1d + the cal2
  draft with a release message (build/stk/msg0045.txt), commit d3353876, tree fc8d270e (= the stk branch's cal2
  commit 3f22d26f, message only differs); `build/stk/0045-cal2.patch` (format-patch --zero-commit; hunks = the draft,
  line offsets only).
- The pcr agent (docs/wip/pcr-adopt.md) cut the 5LUT/x5FF repair down to `-o crit-bel-repair` (build/src/nextpnr-pcr)
  and also aims at "0045"; whoever installs first takes the number. Its proof (b) is FASM = pr_c0p7
  (`lut-pair-crit=0,39`, what the stk binary runs), so task-B numbers carry over if that proof holds. Its order is
  crp then the repair, as here.

- 05:35 crp committed (4c512b2, c3c988f). Installed in the tree (uncommitted): patch 0045 (= build/stk/0045-cal2.patch),
  TREE fc8d270e (`bash build/stk/series_check.sh`: 45 patches on ce3f7c18, tree = TREE), chipdb inputs
  route-timing-xc7a50t.json + lut-pin-delay-xc7a50t.txt (the cal2 ones), new cell-timing-tuned-xc7a50t.json (cal2 cell
  timing); install.sh step_chipdb: the tuned flavour reads cell-timing-tuned-<dev>.json when it exists (else the cal
  flavour's file, as before). The "cal" flavour keeps cell-timing-xc7a50t.json.
- FOUND: the revalidate stage of the 0042 / 0043 / 0044 regressions rebuilt nothing: build_pr_native skips every step
  whose output exists, and ~/ofx-test/regress/reval/build held the 0041 builds (log lines "[skip] pnr ...: rv_soc.bit
  exists", 0-2 s per design). Moved aside to ~/ofx-test/regress/reval/build-0041 so that this regression rebuilds.
- 05:37 regression part 1 (install series): `bash build/stk/regress.sh inst "install series"` (the install stage must
  FAIL once on the new tuned sha, which is then pinned from it).
- 06:10 install stage (965 s): stock 742df034, ofx 3263315d, cal 333a4969 = pinned (unchanged); tuned 795bcabe (new;
  FAIL as expected). Independent check `bash build/stk/tuned_pristine.sh`: the installed generator with the
  PRISTINE meta and the installed tuned inputs gives 59914138..., byte-identical to build/tmr/chipdb-cal2 (the chipdb
  of all c2_all2 QoR runs). Pinned 795bcabe in sources.toml [chipdb-sha256-tuned]. Nightly: checked by the noop stage.
- No-op proofs of the stk binary (FASM, comment lines excluded, build/crp/fcmp.sh): sk_noop = cr_rel (0042 binary,
  no jitter option) on rv_soc / bram / hft_tick / rv_mul s1; sk_noopc = cr_r44 (installed 0044 + crp=8) on rv_soc s1,
  rv_mul s2; sk_c2 = c2_all2 (tmr binary) on rv_soc / hft_tick / rv_mul s1: IDENTICAL (9 / 9; rv_big and bram's
  sk_c2 still running). So the 35 ps jitter default changes nothing on the static flow with the release chipdb either.
- 06:25 full regression started: `bash build/stk/regress.sh full "install series noop defaults ofx cli smoke
  smoke_rvpr identity revalidate"` (log build/stk/regress_full.log, stage logs ~/ofx-test/regress/logs; 0044's in
  logs-0044). Copies of the installed binary / tuned chipdb: build/stk/rel45/ (binary sha 12ddeecf).
- FOUND (06:45), same defect in more stages: install/noop_check.py, install/defaults_noop.py and smoke_test.sh skip
  every build whose output exists in ~/ofx-test/regress/{noop,defaults,smoke,smoke_rvpr}. noop's candidate builds
  date from 2026-11-10 17:28-17:39 (the 0040 regression), defaults' from 05:02-05:06 today (0044): the noop stage
  of the 0041-0044 regressions and of this run (46 s for "27 builds") compared OLD builds; only install, series, ofx
  and cli (both rm -rf their work dir) and this run's revalidate really ran the new binary. Plan: after this run,
  release_regress.sh moves those work dirs to <dir>.prev before the stage (fresh every time), then rerun noop,
  defaults, smoke, smoke_rvpr, identity.
- 06:28 DFX evidence on the release stack + crp=8 (as `[dfx] stack = "release"` builds): `build/stk/dfx_jobs.sh anc 1 2 3`
  then `ppt 1 2 3` (build/stk/dfx_run.py; out build/stk/dfx/<kind>/seed<N>/rel45).

- 07:00 full regression (invocation 1) PASS: install, series, noop, defaults, ofx, cli (47 PASS), smoke, smoke_rvpr,
  identity, revalidate (FRESH, 2354 s: rv_pr / rv_b / rv_c / rv2 / rv_ppa / rv_ppt / rv_m all pr_check / region pips
  as before; rv_ppa's grey_s STATIC DIFFERS = the reference's verdict). noop / defaults / smoke in it were stale
  (see FOUND) -> harness fix + invocation 2 of those stages.
- DFX evidence (release stack + crp=8, cal2 tuned chipdb, nextpnr timer, 10 ns): anchor flow rv_pr seeds 1 / 2 / 3
  xor_a = xor_n = andn_n = add_n 121.95 / 122.16 / 119.82 MHz, rot_n 103.38 / 110.74 / 105.44: ALL PASS (0041
  stack: 94.02 / 89.57 / 94.82, rot 90.44 / 84.53 / 85.38); pr_check 6 / 6 STATIC IDENTICAL each seed. rv_ppt seeds
  1-3: modules + greybox 103.0-114.5 MHz PASS, grey_s_cf0 (diagnostic) 104.26 / 101.53 / 95.78 (seed 3 FAIL);
  pr_check 14 identical + seed 1's 4 strict-greybox STATIC DIFFERS (the HCLK leaf word, as with 0041), partpin
  check PASS. `ofx dfx build` with stack = "release" (build/stk/ofx_dfxrel.sh, repo copy build/stk/ofxrel linked to
  the test install): rv_pr at 10 ns exit 0 (timing gate passed at seed 1, 121.95 MHz), verify 10 PASS 0 FAIL,
  timing --dfx PASS; dfx_vhdl (the other arty-a7-35t DFX example) exit 0, verify 10 / 0, 268.7-282.7 MHz.
- DECISION (standing rule): rv_pr meets its 10 ns clock on the release stack at seed 1 (and 2, 3) -> `ofx dfx`
  default becomes `[dfx] stack = "auto"`: release when available (one partition, no variant / timed, partpins anchors
  or auto, xc7a35t-1, placer_tuning, install with 0039 / 0041 and the 0045 timer), else variants; ofx prints the
  choice. Work copy build/stk/ofx_work/ofx, tested in build/stk/ofxrel (build/stk/ofx_auto_test.sh: rv_pr -> release,
  verify 10 / 0, 121.95 MHz; dfx_a50 -> variants "tuned for xc7a35t-1 only"; flat blinky_b3 builds), moved into place.
- flow/xdc5_check.sh on the 0045 binary: 27 / 37 -- the 10 failures are requirement asserts (4.00 -> 3.96, 8.00 ->
  7.97, 30.00 -> 29.97 ...): the 35 ps jitter default. With -o system-jitter=0: 37 / 37. The check now passes
  `-o system-jitter=0` when the binary has the option (flow/xdc5_check.sh, 5 lines). flow/negedge_check.sh 22 / 22
  with the default jitter.
- Harness fix in install/release_regress.sh (fresh_work: noop / defaults / smoke / smoke_rvpr / revalidate move
  their work dir to <dir>.prev; REGRESS_KEEP_WORK=1 to resume). Invocation 2 running:
  `bash build/stk/regress.sh rerun "noop defaults ofx cli smoke smoke_rvpr identity"` (log build/stk/regress_rerun.log).
- Release binary = stk binary: sk_r45c (installed 0045 binary, cal2 chipdb, crp=8) FASM IDENTICAL to sk_crp on rv_soc
  s1 and rv_mul s1.
- 07:40 HANDED BACK (run ended by the harness), NOTHING COMMITTED. Open, in order:
  1. invocation 2 of the regression (fresh noop / defaults / ofx / cli / smoke / smoke_rvpr / identity) running:
     `tail build/stk/regress_rerun.log`; if it dies: `bash build/stk/regress.sh rerun "noop defaults ofx cli smoke
     smoke_rvpr identity"` (no other release_regress.sh may run: `pgrep -f "^bash install/release_regress.sh"`).
  2. native_check of the DFX anchor / rv_ppt seed-1 builds: `bash build/stk/dfx_nc.sh anc 1; bash build/stk/dfx_nc.sh ppt 1`
     (logs build/stk/dfx/native_check_*_s1.log).
  3. if 1 (and 2) PASS: commit 1 = install/patches/nextpnr/0045-*.patch, TREE, install/patches/chipdb/{route-timing,
     lut-pin-delay}-xc7a50t.*, cell-timing-tuned-xc7a50t.json, install/sources.toml, install/install.sh,
     install/release_regress.sh, flow/xdc5_check.sh, docs/install.md; commit 2 = ofx/{project,defaults,cli}.py
     (stack "auto"), docs/ofx.md, docs/xdc-coverage.md, docs/drafts/nextpnr-timer-cal2.md, docs/wip/cal2-qor.md,
     docs/wip/cal2-release.md, flow/stk_bench.py, RESUME entry. Explicit pathspecs only (other agents have
     uncommitted hunks in docs/open-vivado-roadmap.md, docs/wip/synth*.md, flow/place_bench.py).
  4. task B queue keeps running (build/stk/runB.sh + a third worker VQTAG=x): tables with
     `python3 flow/cal2_cmp.py sk_cr sk_rep sk_crp sk_lr sk_full [--ctl c2_all2]`; exclude imports with > 5 refused
     placements (`grep -o "failed [0-9]*" <exact>/place_log.txt`; hft_tick's normal is 8-11). sk_full is on other
     netlists: its share of Vivado must use the syn2 vref (rv_big_p5_vref_sd_dq_syn2_exact etc.), not the default vref.
## Task B setup
- Bench wrapper `flow/stk_bench.py` (variants on the stk binary; rv_mul `<name>_dq`, hft_tick `--periods 4`):
  sk_noop / sk_noopc / sk_c2 (no-op proofs), sk_crp (1), sk_rep (2), sk_cr (3), sk_full (4), sk_lr (5).
  Chipdbs: cal2 = build/tmr/chipdb-cal2 (the c2_all2 one), LUT-RAM = build/lram/chipdb-cal2-lram.
  sk_full netlists: rv_soc / bram syn2, rv_big / rv_mul dq_syn2 (= synth_depth "auto" with dsp_pipeline);
  hft_tick has no block RAM, "auto" keeps its default netlist, so its full-stack runs = sk_cr's.
- `build/stk/chain.sh VARIANT [DESIGNS] [SEEDS]`: nextpnr (npwait) + exact export, restartable.
- `build/stk/vq.sh NW "VARIANTS"`: one Vivado queue, seed-major, RTE_NET_DELAYS=0 (+WSLENV), RTE_ROUTE_DUMP=0,
  any slot, claims in build/exact/claims; workers loop until every expected name has status.txt.
- Comparison: `python3 flow/cal2_cmp.py sk_cr` (vs cb_all2 = ua_dxy, hft_tick cb_all2) and
  `python3 flow/cal2_cmp.py sk_cr --ctl c2_all2`.

## Task B results (2026-11-11 ~13:00, crash-recovery agent; 72 / 72 imports)
Vivado timer on the exact import (our placement, Vivado routes), paired on the seed, 5 designs x seeds 1-3
(rv_mul `_dq`, hft_tick 4 ns). Tables: `python3 flow/tableB.py A:B ...` / `--mhz` / `--maxref 12`
(`--maxref 12` also drops rv_big s1 / s3, whose 17-20 refused placements are the CARRY4 / O5
export gap on both sides). Validity: every comparison below pairs imports whose refused placements differ by <= 5
(all of them except the bracketed sk_lr / sk_full / cm_crp pairs); pre-pass check `python3 build/stk/prepassB.py`: on all 15
design-seeds sk_rep starts from c2_all2's SA placement, sk_crp's crp pass from c2_all2's SA result, and sk_cr =
sk_crp up to the repair (SA + crp log lines identical).

### Answers
1. **crp alone does NOT earn its place on cal2.** sk_crp vs c2_all2: +0.8 % (sd 3.3, t 0.9, n 15), seed means
   rv_soc -2.7 (s1 -8.2), bram +2.4, rv_big +1.0, rv_mul +2.2, hft_tick +1.0: fails the rule (rv_soc below).
   Mechanism seen on rv_soc s1 (`python3 flow/wpath.py rv_soc_p5_sk_crp_s1 rv_soc_p5_c2_all2_s1
   rv_soc_p5_sk_cr_s1`): crp moved a LUT of the new worst path onto A5LUT (shared with A6LUT); the repair moves it
   to B6LUT. crp's arc model does not see the xMUX / 5LUT exit, so on cal2 it can create the defect the repair fixes.
2. **LUT-RAM / SRL arcs: no gain, leaning to a cost.** sk_lr vs c2_all2: -0.8 % (sd 4.6, t -0.6, n 12 valid;
   all 15: -0.5 %), seed means rv_soc -4.2, bram +1.5, rv_big -2.7 (s2 only), rv_mul +3.8, hft_tick -2.0. Fails
   the rule; not significant either way. Excluded: rv_big s1 / s3 (refused 1 / 7 against the control's 20 / 17)
   and rv_mul s3 (10 against 1). It changes the placement as a whole (another chipdb), so these are seed draws.
3. **The repair passes the acceptance rule on cal2 stacked on crp, and fails alone.**
   - sk_cr vs sk_crp (the default decision; sk_crp = release 0045 + crp default, FASM-identical to the installed
     binary, sk_r45c): **+2.3 % (sd 2.6, t 3.4, n 15)**, seed means rv_soc +3.4, bram +0.7, rv_big +0.5,
     rv_mul +2.9, hft_tick +4.1: PASS. Without the rv_big refused pairs: +2.6 % (t 3.4, n 13), but rv_big then
     rests on one pair, s2: 104.03 vs 104.05 MHz = -0.02 % -- technically below; n = 1 is too small to read and
     the two dropped pairs are +0.6 / +0.8 with identical refusals on both sides.
   - sk_cr vs c2_all2 (stack vs cal2 alone): +3.1 % (sd 2.4, t 5.1, n 15), every seed mean positive
     (+0.5 / +3.1 / +1.5 / +5.2 / +5.1); without rv_big s1 / s3 +3.4 % (t 5.2, n 13), rv_big +2.1: PASS.
   - sk_rep vs c2_all2 (repair alone): +2.1 % (sd 2.7, t 3.0, n 15), seed means rv_soc +3.2, bram -0.3,
     rv_big +1.7, rv_mul +0.2, hft_tick +5.7: FAIL (bram below; -1.3 on s3).
4. **Repair without crp sits between and passes against neither.** sk_rep vs sk_crp +1.4 % (t 1.3, n 15), seed
   means +6.1 / -2.6 / +0.7 / -2.0 / +4.8 (worse on bram and rv_mul); sk_cr vs sk_rep +1.0 % (t 1.2, n 15), seed
   means -2.5 / +3.4 / -0.2 / +5.0 / -0.6 (sk_rep better on rv_soc, rv_big, hft_tick, worse on bram, rv_mul).
   Neither difference is significant at n = 15. Only sk_cr passes against both c2_all2 and sk_crp, so the order
   "crp then the repair" is the one to release; repair-only is not a better default (it fails on bram).
5. **hft_tick puzzle (existing data; `flow/wpath.py` = worst Vivado path cells and their bels per run).**
   On cal2 the c2_all2 worst path passes through a cell the repair moves: s1 starts at a flip-flop on A5FF
   (slice$19127, net 7.57 ns, 1.3 ns worse than the next paths) -> DFF in sk_rep / sk_cr; s2 has a LUT on D5LUT ->
   B6LUT. On the old base the cb_all2 worst paths on all three seeds pass only through 5LUTs feeding a CARRY4
   (xr_* B5LUT / D5LUT), which the repair leaves alone, so its ~900 bulk changes only added route delay (the pcr
   note's route growth). So the sign flip follows from where each seed's worst path happens to sit, not from the
   number of marks. The "capped repair reached the same Fmax on s1" observation does not show a low draw: the cap
   run left slice$19127 on A5FF, and its gain came from crp (it includes crp=8), which moved another LUT of the same
   path (22262 D6LUT X15Y67 -> C6LUT X15Y65): sk_crp alone on s1 gives 114.3 MHz (+5.9 %), on s2 110.4 (+0.1;
   its worst path keeps an A5FF and a B5LUT that sk_cr moves to DFF / B6LUT). Measured: bels and slacks above;
   inferred: that this per-seed position, not the timing data itself, decides the sign; s3 (+1.9 % for sk_cr) has
   a carry-tied B5LUT and an endpoint on A5FF, consistent with a small gain.
6. **Recommendation: release the repair as patch 0046, order crp then repair (the sk_cr stack).** Expected gain
   over the committed release (0045 + crp default = sk_crp): +2.3 % Fmax (t 3.4, n 15; +2.6 % without the rv_big
   refused pairs); over the 0044 release on the old timing data (cm_crp): +7.3 % (t 4.8, n 13 valid; +6.6 % all
   15). Share of Vivado placing the same netlist (vref; exact import with LUT pin locks, not the lock-free
   yardstick): sk_cr 87 / 93 / 93 / 83 / 89 % (rv_soc / bram / rv_big / rv_mul / hft_tick, mean 89 %) against
   sk_crp 84 / 92 / 92 / 80 / 85 % (mean 87 %). The LUT-RAM / SRL arcs stay out. Full stack (synth_depth "auto"
   netlists + crp + repair, sk_full): +7.0 % vs c2_all2 (t 4.1, n 13 valid), share of the syn2 vrefs 85 / 93 / 85 /
   91 / 89 %; the netlist part belongs to the synth_depth decision (below sk_cr on bram, see the tables).

### Tables
MHz (Vivado timer, exact import; refused placements in brackets; sk_full on hft_tick = sk_cr, "auto" keeps its
netlist; vref = Vivado placing the same netlist, vref syn2 = the sk_full netlists):
| design | c2_all2 s1 / s2 / s3 | sk_crp | sk_rep | sk_cr | sk_lr | sk_full | vref | vref syn2 |
|---|---|---|---|---|---|---|---|---|
| rv_soc | 131.84 / 125.99 / 129.42 (2/2/2) | 121.07 / 126.55 / 129.07 (2/2/2) | 131.13 / 132.47 / 135.74 (2/2/2) | 131.98 / 126.01 / 131.22 (2/2/2) | 118.08 / 130.46 / 122.07 (7/0/1) | 142.53 / 138.01 / 134.17 (6/4/2) | 148.81 | 163.35 |
| bram | 147.30 / 148.46 / 147.71 (0/2/2) | 151.95 / 151.54 / 150.65 (0/2/2) | 147.99 / 148.46 / 145.77 (0/2/2) | 153.66 / 151.54 / 152.21 (0/2/2) | 146.63 / 153.75 / 149.93 (0/0/1) | 150.31 / 152.02 / 152.79 (4/5/0) | 164.07 | 162.50 |
| rv_big | 102.69 / 101.86 / 98.84 (20/1/17) | 102.07 / 104.05 / 100.33 (20/1/17) | 102.69 / 104.14 / 101.72 (20/1/17) | 102.69 / 104.03 / 101.10 (20/1/17) | 103.97 / 99.08 / 101.10 (1/4/7) | 125.34 / 127.55 / 134.59 (8/5/7) | 110.89 | 151.77 |
| rv_mul | 122.80 / 129.74 / 122.94 (2/2/1) | 127.78 / 130.28 / 125.74 (2/2/1) | 122.88 / 130.99 / 122.31 (2/2/1) | 129.40 / 135.19 / 130.34 (2/2/1) | 125.79 / 136.37 / 121.27 (3/1/10) | 135.24 / 134.75 / 132.56 (3/2/2) | 159.18 | 147.45 |
| hft_tick | 107.94 / 110.28 / 116.39 (10/9/9) | 114.29 / 110.35 / 112.80 (10/9/9) | 115.77 / 116.55 / 121.27 (10/9/9) | 116.04 / 116.67 / 118.61 (10/9/9) | 102.40 / 109.52 / 116.02 (10/9/9) | 116.04 / 116.67 / 118.61 (10/9/9) | 132.00 | 132.00 |

% Fmax paired on the seed (s1 s2 s3; brackets = excluded, refused placements differ by > 5):
| comparison | rv_soc | bram | rv_big | rv_mul | hft_tick | mean % (sd, t, n) valid | seed means | all pairs (t, n) | share of vref |
|---|---|---|---|---|---|---|---|---|---|
| sk_crp vs c2_all2 | -8.2 +0.4 -0.3 | +3.2 +2.1 +2.0 | -0.6 +2.1 +1.5 | +4.1 +0.4 +2.3 | +5.9 +0.1 -3.1 | +0.79 (3.3, 0.94, 15) | -2.7 / +2.4 / +1.0 / +2.2 / +1.0 | +0.79 (0.94, 15) | 84 / 92 / 92 / 80 / 85 % |
| sk_rep vs c2_all2 | -0.5 +5.1 +4.9 | +0.5 +0.0 -1.3 | +0.0 +2.2 +2.9 | +0.1 +1.0 -0.5 | +7.2 +5.7 +4.2 | +2.10 (2.7, 2.98, 15) | +3.2 / -0.3 / +1.7 / +0.2 / +5.7 | +2.10 (2.98, 15) | 89 / 90 / 93 / 79 / 89 % |
| sk_cr vs c2_all2 | +0.1 +0.0 +1.4 | +4.3 +2.1 +3.0 | +0.0 +2.1 +2.3 | +5.4 +4.2 +6.0 | +7.5 +5.8 +1.9 | +3.08 (2.4, 5.05, 15) | +0.5 / +3.1 / +1.5 / +5.2 / +5.1 | +3.08 (5.05, 15) | 87 / 93 / 93 / 83 / 89 % |
| **sk_cr vs sk_crp** | +9.0 -0.4 +1.7 | +1.1 +0.0 +1.0 | +0.6 -0.0 +0.8 | +1.3 +3.8 +3.7 | +1.5 +5.7 +5.1 | **+2.32 (2.6, 3.41, 15)** | +3.4 / +0.7 / +0.5 / +2.9 / +4.1 | +2.32 (3.41, 15) | 87 / 93 / 93 / 83 / 89 % |
| sk_lr vs c2_all2 | -10.4 +3.5 -5.7 | -0.5 +3.6 +1.5 | (+1.2) -2.7 (+2.3) | +2.4 +5.1 (-1.4) | -5.1 -0.7 -0.3 | -0.77 (4.6, -0.59, 12) | -4.2 / +1.5 / -2.7 / +3.8 / -2.0 | -0.47 (-0.44, 15) | 83 / 91 / 91 / 80 / 83 % |
| sk_full vs c2_all2 | +8.1 +9.5 +3.7 | +2.0 +2.4 +3.4 | (+22.1) +25.2 (+36.2) | +10.1 +3.9 +7.8 | +7.5 +5.8 +1.9 | +7.03 (6.2, 4.11, 13) | +7.1 / +2.6 / +25.2 / +7.3 / +5.1 | +9.98 (3.86, 15) | 85 / 93 / 85 / 91 / 89 % (syn2 vref) |
| sk_cr vs cm_crp | +11.2 +12.0 +18.7 | +3.0 -1.7 +1.0 | (+7.8) +4.8 (-4.2) | +8.4 +12.7 +9.7 | +4.3 +5.4 +6.0 | +7.34 (5.5, 4.81, 13) | +14.0 / +0.8 / +4.8 / +10.3 / +5.2 | +6.60 (4.33, 15) | 87 / 93 / 93 / 83 / 89 % |
| sk_rep vs sk_crp | +8.3 +4.7 +5.2 | -2.6 -2.0 -3.2 | +0.6 +0.1 +1.4 | -3.8 +0.6 -2.7 | +1.3 +5.6 +7.5 | +1.39 (4.0, 1.34, 15) | +6.1 / -2.6 / +0.7 / -2.0 / +4.8 | +1.39 (1.34, 15) | 89 / 90 / 93 / 79 / 89 % |
| sk_cr vs sk_rep | +0.6 -4.9 -3.3 | +3.8 +2.1 +4.4 | +0.0 -0.1 -0.6 | +5.3 +3.2 +6.6 | +0.2 +0.1 -2.2 | +1.02 (3.2, 1.22, 15) | -2.5 / +3.4 / -0.2 / +5.0 / -0.6 | +1.02 (1.22, 15) | 87 / 93 / 93 / 83 / 89 % |
| sk_full vs sk_cr | +8.0 +9.5 +2.3 | -2.2 +0.3 +0.4 | (+22.1) +22.6 (+33.1) | +4.5 -0.3 +1.7 | +0.0 +0.0 +0.0 | +3.60 (6.7, 1.95, 13) | +6.6 / -0.5 / +22.6 / +2.0 / +0.0 | +6.80 (2.47, 15) | 85 / 93 / 85 / 91 / 89 % (syn2 vref) |

Without rv_big s1 / s3 (`--maxref 12`): sk_crp vs c2_all2 +0.84 (t 0.87, n 13; rv_big +2.1), sk_rep vs c2_all2
+2.20 (t 2.76; bram still -0.3), sk_cr vs c2_all2 +3.37 (t 5.15; all seed means > 0), sk_cr vs sk_crp +2.58
(t 3.37; rv_big = s2 alone, -0.02 %), sk_rep vs sk_crp +1.45 (t 1.21), sk_cr vs sk_rep +1.22 (t 1.28).
sk_full (synth_depth "auto" netlists + crp + repair) mixes a netlist change with the placement passes: rv_big's
+22-36 % is the dsp_pipeline netlist (Vivado on it: 151.8 against 110.9 MHz), rv_mul's syn2 vref is LOWER than the
default one (147.5 against 159.2), so its 91 % share is partly the reference; against sk_cr it is below on bram
(-0.5 seed mean) and flat on rv_mul s2: the netlist part is the synth_depth decision, not this one. All imports
complete: `failed N` present in every place_log.txt of the 72 sk_* imports.

### Crash hygiene (08:15 disk full)
- Inventory `python3 build/stk/crash_inv.py` (source, WSL export cache, result files, mtimes, claims). Every source
  under designs/exact (sk_*, pcs_*, pcr_r0 / r6) is byte-identical to its WSL export cache build/exact/src/<name>
  (routes.txt / const_routes.txt aside, emptied by design) and older than 07:47: no export was truncated or reused.
- Truncated, moved aside (Windows build/exact; result + vivado_*.log + stdout_*.txt as `.trunc`):
  hft_tick_p4_sk_crp_s1_exact and rv_soc_p5_sk_lr_s2_exact (status "rc 1 ... no space left on device", 08:20-08:21).
  Claims cleared for both and for rv_soc_p5_sk_rep_s3_exact (claim, no result). The WSL side had nothing to move.
- Written after 08:10 but complete (all files, normal sizes, Vivado "Exiting", no error): rv_mul_p5_sk_crp_dq_s1
  (08:12), rv_mul_p5_sk_full_dq_s2 (08:17), hft_tick_p4_pcs_k100_s3 / pcs_w1000_s3 (08:17-08:18): kept.
- Incident on restart: one `cmd.exe /c vivado.bat` launcher returned after 48 s while its vivado.exe ran on, so
  the name was retaken and two Vivados wrote hft_tick_p4_sk_crp_s1 (kept as `.dup`). It was retimed alone under
  the guarded queue build/stk/vqB3.sh (retakes a claimed name only when no Windows vivado.exe names it): slack.txt
  and paths_noicap.txt identical to the .dup, i.e. Vivado is deterministic on the same import.
- Other agents' results written after 08:10 (not touched, candidates): rv_mul_p5_pk_pin_dq_s2_exact (rc 1),
  bram_p5_pk_pin_s2, bram_p5_el_wl3_s1, rv_mul_p5_el_wl3_dq_s1, hft_tick_p4_pk_wp_s1 (rc 0), build/fimp
  rv_big / rv_soc sk_crp_s1_rrafimp1, rv_mul cm_crp_dq_s2_pcrfimp1, build/tmr hft_tick_p4_cb_all2_s1_tmrf_exact;
  claim without result: rv_big_p5_pk_wp_s1_exact.

### Safety checks of the repair (build/pcs/checks.sh, rerun after the crash; log build/pcs/checks.out)
- rv_soc firmware bench + bitstream decode on sk_cr seeds 1-3 (crp=8 + repair): 11 / 11 vectors, 0 fails on
  each seed (build/pcs/func_rv_soc_s{1,2,3}.log, CHECK_DONE rc=0).
- DFX anchor flow rv_pr seed 1 on the pcr46 binary (0001-0045 + repair; cal2 tuned chipdb copy; crp=8 + repair):
  exit 0, pr_check 6 / 6 STATIC IDENTICAL OUTSIDE REGION, RM pips outside the region 0 on all five builds,
  nextpnr timer 121.95 MHz (rot_n 103.38) = the release-stack crp-only anchor build. The repair marked nothing
  (worst estimated slack +1.724 ns at 10 ns), so this run proves only that the option is inert there.
- Threshold variant `crit-bel-repair=2000` (checks.sh kind anc_t2000): on cal2 still 0 positions (1 flip-flop
  below 2 ns, on a primary bel), so it does not exercise the repair either. Added (13:10) kind anc_t6000
  (`python3 build/pcs/dfx_run.py anc_t6000 1`), the threshold at which the old-base check moved 288 cells.
- anc_t2000: exit 0, pr_check 6 / 6 identical, RM pips outside 0 (5 / 5), 121.95 / rot 103.38 MHz (= anc).
- native_check (partials gate + CRC + simulated load, byteman, region2v sim + proof) on the anc build: 20 PASS /
  0 FAIL (build/pcs/dfx/native_check_anc_s1.log). checks.sh: CHECKS_DONE.
- anc_t6000 (the repair acting next to the pblock): xor_a 209 positions (163 to the primary bel, 1 swap, 44 moved
  away); `build/pcr/dfx_moves.py` anc vs anc_t6000 xor_a: 227 cells changed bel, 0 u_rm members, 0 static cells
  moved into the region, 0 u_rm slice cells outside, 0 static cells inside; pr_check 6 / 6 STATIC IDENTICAL
  OUTSIDE REGION; RM pips outside the region 0 on all five builds; 121.95 MHz (rot_n 112.07); native_check 20 PASS
  / 0 FAIL (build/pcs/dfx/native_check_anc_t6000_s1.log). Safety: PASS on cal2.

## Resume commands
Task A (release 0045) and task B (72 / 72 imports) are FINISHED: do not restart build/stk/runB.sh or its Vivado
queues. The repair went out as release 0046 (docs/wip/release-0046.md). Tables can be re-read from disk:
```bash
cd ~/open-dfx-xc7
python3 flow/tableB.py sk_cr:sk_crp sk_cr:c2_all2 sk_rep:c2_all2    # also --mhz, --maxref 12
python3 build/stk/prepassB.py                                        # pre-pass check (SA / crp lines = control's)
```

## Resumed 2026-11-11 ~07:25 (WSL clock; finishing agent)
- Invocation 2 of the regression alive (noop stage started 07:20 on a fresh work dir: "moved ... noop to noop.prev").
  DFX native_check anc s1: 19 PASS lines so far, ppt s1 queued behind it. Task B: 22 / 72 imports done at 07:20, 3
  Vivado workers (vq 1, 2, x1) alive; all five nextpnr chains done (CHAIN_NP_DONE).
- 07:50 invocation 2, noop stage PASS on FRESH builds (27 rebuilt, ~30 min): 9 / 27 identical .frames, 18 differ only
  by the ICAP IN_USE bit; per-build verdicts identical to the last fresh noop run (0040 / 0041, logs-0041/noop.log).
  So the stale noop of 0042-0045 hid nothing.
- 08:00 defaults PASS fresh (15 / 15). FOUND: the identity stage is stale as well (not covered by the first harness
  fix): build_pr_native under ~/ofx-test/regress/identity/build/identity/{old,new} skipped every step ("[skip] pnr
  xor_a: rv_soc.bit exists"), its .frames date from 2026-11-10 20:48 (between the 0041 and 0042 regressions), so the
  identity stage of 0042, 0043, 0044 and invocation 1 compared those. Moved ~/ofx-test/regress/identity to
  identity.prev by hand before invocation 2 reached it (ofx stage running), so invocation 2 rebuilds; the harness fix
  gets fresh_work for identity after invocation 2 ends (not edited while the script runs).
- 08:05 native_check (partials gate + CRC + simulated load, byteman, region2v sim + proof) on the 0045 release-stack
  DFX builds, seed 1: anchor flow rv_pr 20 PASS / 0 FAIL (541 s), rv_ppt 30 PASS / 0 FAIL (800 s); logs
  build/stk/dfx/native_check_{anc,ppt}_s1.log.
- 08:40 invocation 2: ofx PASS, cli 47 PASS / 0 FAIL (rv_pr and dfx_vhdl pick stack "auto" -> release, dfx_a50 /
  dfxpp_a50 -> variants "tuned for xc7a35t-1 only"; verify 10 / 0 each), smoke PASS on a fresh work dir (blinky,
  rv_ppt 471 s, pr_check 5 / 5 identical; PASS / FAIL / INFO lines identical to the last fresh smoke, logs-0041).
- 09:05 invocation 2 PASS (REGRESS_rerun rc=0): smoke_rvpr PASS fresh (PASS / FAIL / INFO lines identical to
  logs-0041), identity PASS on FRESH from-RTL builds (0 "[skip]" lines; blinky identical, rv_soc + router andn_n /
  xor_a / xor_n differ only by the ICAP IN_USE bit, as before). No hidden failure in any stage that had been stale.
  Harness: fresh_work now also in st_identity (+ comment, docs/install.md row); invocation 3 = identity alone to
  prove it (`bash build/stk/regress.sh ident identity`; it printed "moved the previous run's .../identity to
  identity.prev").

## Resumed 2026-11-11 ~10:28 (after the disk-full WSL crash ~08:15; release-finishing agent)
- Crash sanity: HEAD 83abcba, git fsck clean (coordinator). Every uncommitted file non-empty, no NUL bytes, tails
  intact; ofx/*.py + flow/place_bench.py py_compile OK; release_regress.sh / install.sh / xdc5_check.sh bash -n OK;
  the three chipdb JSONs parse; 0045 patch = build/stk/0045-cal2.patch, series_check: 45 patches on ce3f7c18, tree
  = TREE fc8d270e. Installed prefix ~/ofx-test/prefix: bin/nextpnr-himbaechel 12ddeecf (= build/stk/rel45), chipdbs
  stock 742df034 / ofx 3263315d / cal 333a4969 / tuned 795bcabe = sources.toml. No reinstall needed.
  build/vivwd/heavy.lock (empty dir, 08:15, no owner process) removed. C: 40 GB free.
- 10:30 invocation 3 (fresh; ofx / cli / smoke / smoke_rvpr / identity ran around the crash, so rerun):
  `bash build/stk/regress.sh rerun2 "ofx cli smoke smoke_rvpr identity"` (log build/stk/regress_rerun2.log; the
  invocation-2 stage logs copied to ~/ofx-test/regress/logs-0045-inv2). noop + defaults of invocation 2 stand.
- 11:06 invocation 3 PASS (REGRESS_rerun2 rc=0), all on fresh work dirs: ofx PASS; cli 47 PASS / 0 FAIL (rv_pr and
  dfx_vhdl: `[dfx] stack = "auto": release`, dfx_a50 / dfxpp_a50: variants "tuned for xc7a35t-1 only"; verify 10 / 0
  each); smoke PASS (581 s; PASS / FAIL / INFO lines = logs-0041 apart from build times); smoke_rvpr PASS (387 s;
  = logs-0041); identity PASS (harness moved identity to identity.prev itself, 0 "[skip]" lines; blinky identical,
  rv_soc + router andn_n / xor_a / xor_n differ only by the ICAP IN_USE bit). So every stage of the 0045 regression
  has passed on fresh builds. Removed ~/ofx-test/regress/{noop,defaults,smoke,smoke_rvpr,identity}.prev. Left
  ~/ofx-test/regress/reval/build-0041 (1.2 GB, the stale 0041 revalidate builds moved aside by hand; no longer
  needed, candidate for deletion). C: 220 GB free at 11:06 (space was freed elsewhere during the run).
- 11:15 COMMITTED (local, not pushed, prefix not relinked): 811b874 harness fix (release_regress.sh fresh_work +
  docs/install.md row), 18c014e release patch 0045 (patch, TREE, chipdb inputs, sources.toml, install.sh,
  xdc5_check.sh, docs), d0658e7 `ofx dfx` `[dfx] stack = "auto"` (+ docs/ofx.md stack row), then the RESUME entry
  (0045, harness finding, disk-full incident + guard 83abcba). Task A DONE.
