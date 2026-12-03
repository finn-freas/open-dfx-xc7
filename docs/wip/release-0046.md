# WIP: release patch 0046 = the critical-bel repair, default with crp (started 2026-11-11 ~13:40)

Decision (coordinator, on docs/wip/cal2-release.md "Task B results"): release `-o crit-bel-repair` as nextpnr patch
0046 and turn it on by default wherever `crit_replace` (crp, 0044) is on, running after crp. Evidence: sk_cr vs sk_crp
+2.3 % (sd 2.6, t 3.4, n 15), every seed mean positive; vs cal2 alone +3.1 % (t 5.1). The repair alone fails (bram
-0.3 %), so it never runs without crp.
Scratch: `build/r46/` (scripts, logs, bench). Nothing pushed, repo prefix not relinked.

## State (keep current)
- [x] 1 patch: release commit c9a5b481 in worktree build/src/nextpnr-pcr46 (branch rel46) = tree of 1f359a7f with a
  release message (build/r46/msg0046.txt), parent d3353876 (tree fc8d270e = TREE of 0045). Exported with
  `git format-patch --zero-commit --start-number 46` (build/r46/mkpatch.sh) as
  install/patches/nextpnr/0046-xilinx-critical-bel-repair-after-placement-o-crit-be.patch. TREE bf01e773.
  `bash build/r46/series_check.sh`: 46 patches apply with git am on ce3f7c18, tree bf01e773 = TREE.
- [x] 2a install into ~/ofx-test/prefix (`bash build/r46/regress.sh inst "install series"`, 482 s): PASS, chipdbs
  stock 742df034 / ofx 3263315d / cal 333a4969 / tuned 795bcabe = pinned (no chipdb change), series PASS (46
  patches, tree bf01e773 = TREE). Installed binary sha 8871b225, copy build/r46/bin/nextpnr-rel46; BUILD-INFO lists 0046.
- [x] 2b proofs on the INSTALLED binary (copy rel46, cal2 chipdb build/tmr/chipdb-cal2 as every sk_* run, cb_all2
  arguments; `bash build/r46/proofs.sh`, bench build/r46/r46_bench.py, result build/r46/proofs.txt; FASM without
  comment lines, build/crp/fcmp.sh): 18 / 18 IDENTICAL.
  (a1) no option = pcr_rel45 (installed 0001-0045) on rv_soc, bram, rv_big, rv_mul, hft_tick s1: 5 / 5.
  (a2) release defaults (crp=8, no repair) = sk_crp on the same 5 (5 / 5) and = sk_r45c (installed 0045 + crp) on
  rv_soc s1, rv_mul s1 (2 / 2).
  (b) crp=8 + `-o crit-bel-repair` = the measured sk_cr runs on all 5 designs s1 and rv_mul s2 (6 / 6), so the 15-run
  sk_cr Vivado numbers stand for the released binary. Repair lines: rv_soc s1 56 positions (43 to the primary bel,
  13 moved away), bram 69, rv_big 135, rv_mul 105 / 109, hft_tick 913 (592 / 3 swaps / 264 away / 55 dropped).
- [x] 3 ofx default `[build] crit_bel_repair` (working tree; build/r46/patch_defaults.py = build/pcr/patch_defaults.py
  revised: the pcr draft appended the repair whenever crit_bel_repair was on, also with crit_replace = false; now
  tuning_args appends it only after crp, and plan() turns it off when crit_replace is off, with a note when the
  project asked for it). Old install: `default_nextpnr_options` needle b"crit-bel-repair" (absent from the 0045
  binary, 5 hits in 0046) -> off with a note, as for crp; dfx_release the same. install/defaults_noop.py: crp check
  now with the repair off on both sides, new check_crit_bel_repair (args; all_off; blinky / fir unchanged, rv_soc
  changed; the off side reuses crp's stack_crp build). release_regress.sh blinky_off: crit_bel_repair = false.
  flow/qor_suite.py / flow/release_bench.py `--release` helpers pin crit_bel_repair = false (they never add the
  placer_tuning arguments, so it was inert there anyway). ofx/cli.py, ofx/project.py: no change needed (they only
  call defaults.plan / dfx_release).
  DFX gating = what was measured: `ofx dfx` release stack passes tuning_args to every nextpnr call, exactly the
  argument list of build/pcs/dfx_run.py (dfx_release_args, --placer static, hardblock / dsp-cascade, tuning args with
  crp=8, then -o crit-bel-repair). Partition contents stay out by the pass's own rules: pblock members
  (`region != nullptr`) and fixed cells never move, every move goes through isBelLocationValid (EXCLUDE_PLACEMENT),
  and nothing runs with -o preplaced / -o prerouted (replayed module builds). No extra ofx-side gating.
- [x] 4 docs: docs/install.md row 0046 + worktree paragraph, docs/ofx.md `crit_bel_repair` row + stack row + all-off
  line; RELEASED headers in docs/wip/pcr-adopt.md (untracked, left so), pcr-selective.md, lut-pairing.md (the draft
  docs/drafts/nextpnr-lut-pairing.patch is NOT the same code: a superset prototype whose `lut-pair-crit=0,39` gives
  the same FASM); cal2-release.md "Resume commands" replaced (task B finished)
- [x] 6 product check (build/r46/ofx_product.sh, ofx_exact.py, vq.sh; Vivado timer, exact import, `RTE_NET_DELAYS=0`):
  `ofx build` (plain release defaults, seed 1, `seeds = 1`, bench sources build/qor/src/*, Arty A7-35T) ran
  crp=8 + `-o crit-bel-repair` on the installed tuned chipdb (rv_soc: synth_depth auto keeps syn2, 94 positions
  repaired; hft_tick: stock mapping, 832 positions). Both exit 1 = nextpnr's own timing miss at 5 / 4 ns (non-fatal,
  routed JSON and FASM written), as every bench run of these clocks.
  Vivado: rv_soc 124.21 MHz (wns_noicap -3.051, refused 9), hft_tick 112.47 MHz (-4.891, refused 17).
  Measured counterparts: sk_full rv_soc s1 142.53 (syn2 netlist, refused 6; sk_cr on the stock netlist 131.98, refused 2), sk_cr hft_tick s1 116.04
  (refused 10).
  Why they differ (measured): ofx's exact nextpnr command line (build/r46/ofxargs_bench.sh: installed binary, installed
  tuned chipdb 795bcabe, + `-o dsp-cascade-place`, `-o delay-matrix`, no --timing-allow-fail) run on the BENCH
  netlists gives FASM IDENTICAL to sk_cr hft_tick s1 and to sk_full rv_soc s1. So the place-and-route of the product is
  the measured one; the difference is the netlist: the bench netlists were synthesized with an older yosys. Today's
  repo yosys = the prefix yosys (same sha 7c3e3396) with plain synth_xilinx gives hft_tick a netlist whose cell types
  and parameters equal ofx's (LUT2-6 / MUXF7/8 counts differ from the bench netlist; build/r46/synth_iso.sh). A
  different netlist is a different draw (rv_soc seed spread is up to 8 %). Paired control on today's netlists:
  the same projects with `crit_bel_repair = false` (build/r46/ofx_product_off.sh), running.
  Paired control on today's netlists (`crit_bel_repair = false`, same projects otherwise; netlists type + parameter
  identical, crp lines identical): rv_soc off 124.15 MHz (wns -3.055, refused 9) -> on 124.21 = +0.05 %; hft_tick s1
  off 114.86 (-4.706, refused 17) -> on 112.47 = -2.1 %. hft_tick seeds 2-3 (build/r46/ofx_product_seeds.sh):
  s2 off 109.67 (-5.118) -> on 117.66 (-4.499) = +7.3 %, s3 off 110.52 (-5.048) -> on 109.25 (-5.153) = -1.1 %
  (refused 20 / 20, 19 / 19). hft_tick on today's netlist: -2.1 / +7.3 / -1.1, seed mean +1.4 % (sk_cr vs sk_crp on
  the bench netlist: +1.5 / +5.7 / +5.1). Reading (inferred): the product runs exactly the measured place and route
  (FASM identity above); on a fresh netlist the per-seed sign is a draw, as on the bench (rv_soc sk_cr vs sk_crp
  ranged -0.4 .. +9.0); the seed mean stays positive. Today's ofx netlists refuse 17-20 placements on hft_tick in
  the exact import (bench netlist 8-11), equal on both sides of every pair.
  Note for the benches: hft_tick's bench netlist was made by an older yosys (today's plain synth_xilinx = ofx's
  netlist in types / parameters); rv_soc's syn2 bench netlist also differs from ofx's (LUT3 / LUT6 / CARRY4 counts),
  cause not isolated (yosys age and / or ofx's abc_depth.abc vs the bench's abc_syn2 script).
- [x] 5 full regression `bash build/r46/regress.sh full "install series noop defaults ofx cli smoke smoke_rvpr
  identity revalidate"` (OFX_MAX_NEXTPNR=8, fresh work dirs): REGRESS_full rc=0, every stage PASS (logs
  ~/ofx-test/regress/logs-0046-full; 0045's in logs-0045; per-stage comparison build/r46/stage_cmp.sh).
  install PASS (cached, 4 s; the 482 s build was the inst run), series PASS (46 / tree bf01e773), noop PASS (845 s,
  verdict lines = 0045), defaults PASS 20 / 20 (0045: 15 / 15; the 5 new lines are check_crit_bel_repair), ofx PASS
  (verdicts = 0045; the blinky line now lists `-o crit-bel-repair` in the nextpnr args, the repair marks nothing:
  worst slack +7.663 ns; blinky_off with crit_bel_repair = false is still the plain flow), cli 47 PASS / 0 FAIL (same
  steps as 0045; rv_pr picks stack "auto" -> release, its full build ran the repair: worst slack +1.724 ns, 0
  positions, as in the measured anchor runs; verify 10 / 0 on rv_pr, dfx_a50, dfxpp_a50, dfx_vhdl), smoke, smoke_rvpr,
  identity, revalidate PASS with verdict lines identical to 0045 (they build with flow variants, not ofx defaults).
  - defaults stage: the new check_crit_bel_repair found 0 critical cells on rv_soc too (the recorded rv_soc netlist
    meets its clock on the placement estimate with the stack), so the planned "changed" design was in fact unchanged
    (.frames identical, PASS but mislabelled). defaults_noop.py now lists blinky, fir, rv_soc as unchanged and no
    "changed" design; the defaults stage is rerun after the full run to prove the edit.
    Rerun (`bash build/r46/regress.sh defaults defaults`, fresh): PASS 20 / 20, rv_soc now "unchanged" (.frames
    identical, 0 critical cells).
- [x] 7 commits (local, explicit pathspecs). The other agent's synth_depth = "timing" hunk of ofx/defaults.py was
  taken out of the working tree by its owner during the run (f6c53c0: "draft ... not wired"), so the working file =
  HEAD + build/r46/patch_defaults.py exactly (checked with cmp). Some regression stages copied the repo while that
  opt-in hunk (not a default, unused by any stage) was still present.

## Log
- 13:45 0045 stage logs copied to ~/ofx-test/regress/logs-0045 (invocation 3 + earlier). install + series started.
- ~14:20 install + series PASS. Proof runs (16 nextpnr) and the product builds (build/r46/ofx_product.sh: repo copy
  build/r46/ofxrel linked to the test prefix, projects rv_soc 5 ns / hft_tick 4 ns from build/qor/src) started; full
  regression started (`bash build/r46/regress.sh full "install series noop defaults ofx cli smoke smoke_rvpr identity
  revalidate"`, log build/r46/regress_full.log, OFX_MAX_NEXTPNR=8). The working tree holds another agent's uncommitted
  opt-in hunk in ofx/defaults.py (synth_depth = "timing", not a default): the regression's repo copies include it.
