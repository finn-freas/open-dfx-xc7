# RELEASED 2026-11-11: patch 0047 = the bounded critical re-route in router2 (r47 agent, started ~14:30)

Decision (coordinator): adopt `--router2-opt critReroute=3` (docs/wip/router-reroute-adopt.md, draft
docs/drafts/nextpnr-router-reroute.patch) as nextpnr patch 0047 on top of 0046, default on. Before the release two
gaps: (A) the evidence was against crp alone (sk_crp); 0046 makes crp + crit-bel-repair the default (sk_cr), so the
pass is measured again on top of crp + repair; (B) a minimum-gain threshold for keeping a re-route.
Scratch: `build/r47/` (bench wrapper r47_bench.py, import worker qw.sh, logs). Nothing pushed, repo prefix not relinked.

## State (keep current)
- [x] source: worktree build/src/nextpnr-r47, branch r47 from c6c861e9 (rrb46 = 0001-0046 + re-route) +
  `critRerouteKeepGain` (ns, default 0: a re-route is kept only when its estimated gain exceeds it; implemented as the
  search limit old_delay - keep, so 0 = the measured behaviour) and outmuxMain removed (unproven experiment, not part
  of the release). Build dir build/nextpnr-build/r47, binary copy build/r47/bin/nextpnr-r47 (sha ba7fbead) = the
  measured binary of every r47_* run. Release commit d493c819 (branch rel47, `bash build/r47/mkpatch.sh`, message
  build/r47/msg0047.txt, parent c9a5b481 = the 0046 release commit, tree a8ea2af6), exported as
  build/r47/patch/0047-router2-post-route-critical-re-route-router2-opt-cri.patch (not yet in install/patches).
  Series check: 0001-0046 of install/patches + this 0047 apply with git am on ce3f7c18 -> 47 patches, tree a8ea2af6.
  0046 was committed (0624da6, b19330d, e75a152) with TREE bf01e773 = the parent's tree: no rebase needed.
- [x] A PASSES the rule (table "A: certified pairs" below): +4.28 %, sd 3.74, t 3.4, n 9, every design's seed mean
  up. Stack runs r47_crr (crp=8 + -o crit-bel-repair + critReroute=3) seeds 1-3 x 5 designs; control r47_cro = sk_cr
  FASM 15 / 15; full imports tag r47fimp1 of sk_cr (base) and r47_crr (variant), worker build/r47/qw.sh (heavy.lock
  per import, one at a time; ended with STOP), log build/r47/fq.log.
- [x] B own timer: keep thresholds 0 / 30 / 60 / 100 ps (r47_crr / r47_k30 / r47_k60 / r47_k100), 15 points
- [ ] B Vivado: DROPPED at the wrap-up (~18:05, user: no new work): r47_k30 / r47_k60 were exported
  (build/exact/src, designs/exact) but none of their imports had started; they were taken out of the queue. Keep 0
  stays the default (no Vivado evidence for a threshold). Also dropped: the A imports beyond the 9 pairs that were
  certifiable before (rv_soc s2, rv_mul s2 / s3, base and variant; never started).
- [x] budget / run time on the two largest suite designs (LiteX ddr / eth, job2; section below): 3 M kept
- [x] release prep: patch exported, series check (above)
- [x] install (16:15-16:25, `bash build/r47/regress.sh inst "install series"`): 0047 copied to install/patches/nextpnr,
  TREE a8ea2af6 (uncommitted until A passes). install PASS (chipdbs stock 742df034 / ofx 3263315d / cal 333a4969 / tuned
  795bcabe = pinned: no chipdb change), series PASS (47 patches, tree a8ea2af6 = TREE). Installed binary sha 3f7cea47,
  copy build/r47/bin/nextpnr-rel47; BUILD-INFO lists 0047. The test prefix was idle (the build/bp agent's ofx builds
  had ended); a build there without the option is FASM-identical to 0046 (proof (a) below).
- [x] proofs on the INSTALLED binary (copy rel47, cal2 chipdb build/tmr/chipdb-cal2 as every sk_* / r46_* run, cb_all2
  arguments; `bash build/r47/proofs.sh`, result build/r47/proofs.txt; FASM without comment lines, build/r47/fcmp.py):
  (a1) no option = r46_c2 (installed 0046, no option): rv_soc, rv_big, rv_mul, hft_tick s1 IDENTICAL; bram s1 DIFFERED
  (50435 lines): the run diverged in the static placer's first step (`initial density penalty 0.000026`, `next steplen
  = 1.017707` against 1.534505 in every other cal2 bram s1 run of the r46 / sk / rrb / r47 families), before routing
  and with the pass off. The same command twice more (r47i_c2b, r47i_c2c): 1.534505, FASM IDENTICAL to r46_c2 both
  times -> (a1) 5 / 5. Second sighting of the rare placer_static first-step nondeterminism (hft_tick, rrb agent).
  (a2) 0046 release defaults (crp=8 + -o crit-bel-repair) = r46_cr (installed 0046 binary): 5 / 5 IDENTICAL, and = sk_cr
  (the measured base of task A) 5 / 5.
  (b) + critReroute=3 = r47_crr (the measured stack runs): 5 / 5 seed 1 + bram, rv_mul, hft_tick seed 2: 8 / 8 IDENTICAL.
- [x] ofx default `[build] crit_reroute` (working tree): ofx/defaults.py `crit_reroute_args` = `--router2-opt
  critReroute=3`, appended by tuning_args (so only with placer_tuning: static placer + tuned chipdb on xc7a35t-1),
  independent of crit_replace (the pass is a router pass; with crit_replace = false it still runs: NOT measured, the
  evidence is on the crp + repair stack and, by the rrb agent, on crp alone); `default_nextpnr_options` needle
  b"critReroute" (an install without 0047 keeps the old arguments with a note); all_off false; dfx_release gets it
  through tuning_args (needle check as for the repair). install/defaults_noop.py: crp / repair checks with the re-route
  off on both sides, new check_crit_reroute (args, all_off, builds stack_cbr vs stack_crr on blinky / fir / rv_soc,
  "changed" = kept re-routes > 0, no revert, .frames differ); release_regress.sh blinky_off: crit_reroute = false;
  flow/qor_suite.py, flow/release_bench.py `--release` helpers pin crit_reroute = false (they never add the
  placer_tuning arguments, so it is inert there anyway). install/defaults_noop.py also holds another agent's
  uncommitted synth_depth equivalence hunks (equiv_selftest / depth_equiv): my hunks are build/r47/defaults_noop.mine.diff
  (snapshot of theirs: build/r47/defaults_noop.theirs.py) and are committed alone.
- [x] DFX (job2, `bash build/r47/dfx.sh anc|ppt SEED`, build/r47/dfx/summary.txt; release stack crp=8 + repair +
  critReroute=3 on every nextpnr call, installed tuned chipdb copy, r47 binary):
  anchor flow rv_pr seeds 1 / 2 / 3: build exit 0, pr_check 6 / 6 STATIC IDENTICAL OUTSIDE REGION each, RM pips outside
  the region 0 on all 5 builds each, native_check 20 PASS / 0 FAIL each. Where the pass acts: only in the full build
  (xor_a: static + first module): 110 / 91 / 123 re-routes kept (seeds 1 / 2 / 3), all on static nets (module arcs
  are region-contained, boundary arcs have partition pins). In the replayed module builds (xor_n, andn_n, add_n,
  rot_n) it runs and finds no eligible connection (0 search steps, 0.1 s). nextpnr Fmax (static / rot): s1 121.95 /
  103.38, s2 122.16 / 110.74 (= the 0045 release stack), s3 119.89 / 105.05 (0045: 119.82 / 105.44); all meet 10 ns.
  rv_ppt seed 1 (partition pins, build/r47/dfx/ppt): build exit 0 and 125-128 / 112-117 MHz, but pr_check 10 / 14 (the
  4 grey_s vs module checks differ; the hclk_grey_s ones pass), RM pips outside the region 7278 / 7284 / 6611 on
  xor_n / andn_n / grey_s, native_check 4 PASS / 16 FAIL (region2v FAIL-SIM on rot and add). The pass kept 0 re-routes
  in every module build there; it acted in the static builds (98 / 97 kept). Not compared with the same harness
  without the pass (no time at the wrap-up), so it is open whether the pass or my harness (build/r47/dfx_run.py ppt,
  never validated by a no-pass run) causes it. Decision: crit_reroute is GATED OUT of DFX builds
  (ofx/defaults.py dfx_release sets it off): `ofx dfx` builds are the 0046 configuration (the 0047 binary without
  the option = 0046 FASM). The cli stage's `ofx dfx` builds of the first regression invocation still had it (rv_pr,
  dfx_a50, dfxpp_a50, dfx_vhdl: verify 10 / 0 each); the cli stage is rerun after the gate.
- [x] regression invocation 1 (`bash build/r47/regress.sh main "noop ofx cli smoke smoke_rvpr identity revalidate"`,
  17:05-19:25, OFX_MAX_NEXTPNR=8, fresh work dirs, log build/r47/regress_main.log, stage logs copied to
  ~/ofx-test/regress/logs-0047-main): REGRESS_main rc=0, every stage PASS.
  noop PASS (recorded command lines, no ofx defaults: the pass is off in nextpnr by default, verdicts = 0046);
  ofx PASS (blinky's nextpnr args now end in `--router2-opt critReroute=3`; the pass searched 3 connections and kept
  none, worst slack +7.389 ns; blinky_off with crit_reroute = false is still the plain flow; blinky_seeds / _miss /
  hls_isqrt as before); cli 47 PASS / 0 FAIL (flat builds with the pass; `ofx dfx` rv_pr, dfx_a50, dfxpp_a50,
  dfx_vhdl with the pass, before the DFX gate: verify 10 / 0 each; rv_pr's full build kept 90 + 12 + 8 re-routes, the
  same as the anchor flow seed 1 above); smoke, smoke_rvpr, identity, revalidate PASS (flow variants, not ofx
  defaults: no change expected, verdict lines as 0046).
- [x] regression invocation 2 (`bash build/r47/regress.sh dc "defaults cli"`, 19:25-19:40, after the DFX gate; log
  build/r47/regress_dc.log, stage logs ~/ofx-test/regress/logs-0047-dc): REGRESS_dc rc=0. defaults PASS 29 / 29: the
  0046 lines unchanged (crp / repair checks now with the re-route off on both sides: same builds as before), the
  synth_depth equivalence lines another agent committed meanwhile (4), and 5 new check_crit_reroute lines: args PASS,
  all_off PASS, blinky unchanged (3 connections searched, 0 kept, .frames identical), fir changed (9 of 10 kept),
  rv_soc changed (105 of 394 kept). The spec was set from a pre-run (build/r47/pre_crr.py): the first draft listed
  blinky as "changed" and that pre-run failed it, so blinky moved to "unchanged". cli 47 PASS / 0 FAIL; `ofx dfx` no
  longer passes critReroute (rv_pr's full build log: 0 mentions), verify 10 / 0 on rv_pr, dfx_a50, dfxpp_a50, dfx_vhdl.
  After invocation 2 only comments / docs changed (the RESULT text in ofx/defaults.py's crit_reroute_args comment,
  docs/ofx.md); no code path.
- [x] commits (below)
- [ ] docs, regression, commits

Control: r47_cro (r47 binary, crp=8 + -o crit-bel-repair, no re-route) FASM = sk_cr on all 15 points (5 designs x
seeds 1-3, comment lines aside): the base of every pair below is the no-re-route stack itself, and the variant's
first route is the base's route (the pass is the only difference).

Keep 0 = before: r47_rr8 (binary build/rrb/bin/nextpnr-rrb8 = c6c861e9, the rrb agent's measured commit on 0046)
with crp + repair + critReroute=3 gives r47_crr's FASM on 5 / 5 designs (seed 1; `python3 build/r47/fcmp.py r47_rr8
r47_crr --seeds 1`): the threshold edit and the outmuxMain removal change nothing at the defaults.

## A: certified pairs (faithful full import, Vivado timer), r47_crr vs sk_cr, same seed
`python3 build/r47/cmp.py r47_crr` (imports tag r47fimp1, verdicts re-judged with flow/fimp_cmp.verdict; no merge was
needed: every one of the 18 imports is FAITHFUL / FAITHFUL_FMAX on its own).
| design seed | base sk_cr (MHz) | r47_crr (MHz) | gain |
|---|---|---|---|
| rv_soc s1 | 126.7 (FAITHFUL_FMAX) | 129.2 (FAITHFUL_FMAX) | +2.0 % |
| rv_soc s3 | 120.7 (FAITHFUL_FMAX) | 123.5 (FAITHFUL_FMAX) | +2.4 % |
| bram s1 | 136.7 (FAITHFUL) | 149.0 (FAITHFUL) | +9.0 % |
| bram s2 | 135.9 (FAITHFUL_FMAX) | 150.9 (FAITHFUL_FMAX) | +11.0 % |
| bram s3 | 139.9 (FAITHFUL) | 146.6 (FAITHFUL) | +4.8 % |
| rv_big s1 | 102.6 (FAITHFUL_FMAX) | 102.6 (FAITHFUL_FMAX) | 0.0 % |
| rv_big s2 | 101.3 (FAITHFUL_FMAX) | 102.3 (FAITHFUL_FMAX) | +1.0 % |
| rv_big s3 | 93.9 (FAITHFUL_FMAX) | 96.4 (FAITHFUL_FMAX) | +2.6 % |
| rv_mul s1 | 112.3 (FAITHFUL_FMAX) | 118.9 (FAITHFUL_FMAX) | +5.8 % |
**Mean +4.28 %, sd 3.74, t 3.4, n 9 (the 9 pairs certifiable in the crp-only evidence); seed means rv_soc +2.2 (n 2),
bram +8.3 (n 3), rv_big +1.2 (n 3), rv_mul +5.8 (n 1); no pair below base. Rule met.** Not imported (dropped at the
wrap-up, uncertifiable before): rv_soc s2, rv_mul s2 / s3; their own-timer gains are +2.2 / +1.6 / +1.4 %.
Against the crp-only evidence (+5.12 %, n 9): bram the same (+8.3 vs +8.4), rv_mul up (+5.8 vs +3.1 at s1), rv_soc
lower (+2.2 vs +6.6: crp-only rv_soc s1 was +13.6 %; with the repair the base is already 126.7 instead of 104.8) and
rv_big about the same (+1.2 vs +1.5; s1 -0.6 there, 0.0 here). Secondary (own timer, hft_tick, not importable):
+9.0 / +17.6 / +12.0 %.

## A: own cal2 timer (secondary; NOT certified), r47_crr vs sk_cr, same seed (`python3 build/r47/tab.py r47_crr`)
| design | s1 | s2 | s3 | mean |
|---|---|---|---|---|
| rv_soc | 126.4 -> 127.0 (+0.5 %) | 121.5 -> 124.2 (+2.2 %) | 121.1 -> 121.4 (+0.3 %) | +1.0 % |
| bram | 145.7 -> 150.8 (+3.5 %) | 132.5 -> 149.9 (+13.1 %) | 141.5 -> 145.3 (+2.7 %) | +6.4 % |
| rv_big | 101.2 -> 101.2 (0.0 %) | 100.9 -> 101.8 (+1.0 %) | 93.6 -> 95.4 (+1.9 %) | +0.9 % |
| rv_mul | 113.1 -> 118.1 (+4.4 %) | 127.0 -> 129.1 (+1.6 %) | 125.2 -> 127.0 (+1.4 %) | +2.5 % |
| hft_tick | 105.9 -> 115.5 (+9.0 %) | 95.5 -> 112.3 (+17.6 %) | 103.9 -> 116.4 (+12.0 %) | +12.9 % |
Mean +4.74 %, sd 5.50, t 3.3, n 15, no point below base. Pass work: 0.42-1.98 M search steps on the four Vivado
designs (1.7-11.6 s under load), hft_tick 2.5-3.0 M (budget reached on s1; 7.5-9.9 s); connections moved 59-292;
split outputs never more after than before (noSplit).

## B: keep threshold (critRerouteKeepGain), own cal2 timer, 15 points, against keep 0 (r47_crr)
`python3 build/r47/tab.py --base r47_crr r47_k30 r47_k60 r47_k100`
| keep | mean vs keep 0 | sd | t | points below keep 0 | connections kept (sum of 15) |
|---|---|---|---|---|---|
| 0 (r47_crr) | - | - | - | - | 2020 |
| 30 ps (r47_k30) | -0.01 % | 0.18 | -0.2 | 5 (max -0.3 %) | 1611 |
| 60 ps (r47_k60) | -0.16 % | 0.31 | -2.0 | 8 (max -0.9 %) | 1381 |
| 100 ps (r47_k100) | -0.46 % | 0.55 | -3.2 | 10 (max -1.5 %) | 1185 |
Our own timer cannot show the intended effect (fewer re-routes our model underestimates); it shows what a threshold
costs on the model. 30 ps is free on the model, 60 ps costs 0.16 %, 100 ps 0.46 %. Vivado check: certified pairs of
r47_k30 (then r47_k60 if the import queue allows) against r47_crr.

## Run time on the two largest bench designs (seed 1, own timer, r47_crr vs r47_cro)
LiteX SoCs of flow/place_bench.py (Arty, 10 ns): ddr 9.7k cells / 5.1k LUTs, eth 12.4k cells / 6.0k LUTs (2-2.5x
rv_big). The pass: ddr 1.10 M search steps, 3.3 s search, 5.0 s in all, 155 connections kept over 3 rounds, Fmax
83.44 -> 83.49 MHz (+0.06 %); eth 0.90 M steps, 2.4 s search, 4.3 s in all, 132 kept, 77.91 -> 80.46 MHz (+3.3 %).
Splits 115 -> 113, 128 -> 127. The pass's work is bounded per round by critRerouteMax (400 connections), not by design
size, so larger designs cost no more than hft_tick (2.5-3.0 M, 7-10 s here, 18-24 s under heavy load earlier).
Budget kept at 3 M (lowest latency first; 0.5 M would lose bram's gain).

## Log
- 14:42 base imports queued (sk_cr x 12, tag r47fimp1). The first (bram s1) launcher returned after 50 s while
  vivado.exe kept running (the known early return); the worker was stopped before it took the next name, and
  build/r47/start.sh holds heavy.lock + a Vivado slot until that vivado.exe ends; qw.sh now does the same after every
  launcher return (build/r47/winviv.ps1 counts Windows vivado.exe processes naming the run).

## Side findings (handed on, not chased)
- Placement nondeterminism in placer_static's first step: two sightings now. hft_tick s1 (rrb agent: `next steplen`
  1.370914 vs 1.375870 in 11 other runs) and bram s1 here (r47i_c2, no option at all: `initial density penalty
  0.000026`, `next steplen = 1.017707` vs 1.534505 in every other cal2 bram s1 run; the same command twice more gave
  1.534505). Before routing, with every new pass off; cause unknown (a threaded float reduction is a guess).
- router2 routes a few RAMB36 address connections (fanout 33-42 address nets, the U/L pin pairs) at 5.2-6.5 ns that
  the pass brings to 0.7-1.0 ns (bram s1, rrb agent's dump build/rrb/dump/bram_fin_s1/moves.tsv): a main-router
  defect worth its own look.
- `outmuxMain=1` (charging the xMUX extra in the main routing) is unproven and NOT in the release (removed from 0047).
- DFX rv_ppt seed 1 with the pass failed pr_check (4 grey_s checks) / native_check (16 FAIL, region2v FAIL-SIM rot /
  add) in my harness (build/r47/dfx_run.py ppt), with no run without the pass to compare: open. The pass is gated
  out of DFX builds until that is resolved (a no-pass control in the same harness is the next step).
- heavy.lock was shared with three other agents' proofs (eqfix, sgsh, dq) during the import queue; the worker polls
  every 3 s and leaves a 5 s gap between imports.

## Disk
C: free 212 GB at start, 176 GB at the end (other agents' bulk too). My derived bulk: imports ran with FIMP_DCP=0,
their .edf copies deleted after each run (18 imports x ~0.6 MB left); exports of r47_k30 / r47_k60 (24 x ~5 MB, not
imported) and the r47_* bench runs under build/qor/oxc7 remain (routed JSONs are import sources: keep until the k30 /
k60 question is closed or delete with the exports); regression `.prev` dirs under ~/ofx-test/regress
(2.9 GB, the 0046 runs moved aside by the stages) deleted after both invocations passed.

## Resume commands
```bash
cd ~/open-dfx-xc7
python3 build/r47/cmp.py r47_crr                      # task A certified pairs (base sk_cr)
python3 build/r47/tab.py r47_crr                      # own timer, 15 points; --base r47_crr r47_k30 r47_k60 r47_k100 for B
cat build/r47/proofs.txt                              # installed-binary proofs
cat build/r47/dfx/summary.txt                         # DFX runs with the pass
# B Vivado (dropped, ready): queue r47_k30 imports of the 9 pairs and run the worker
#   for n in bram_p5_r47_k30_s1_exact ...; do echo "r47fimp1 direct $n" >> build/r47/queue.txt; done; echo STOP >> build/r47/queue.txt
#   setsid nohup bash build/r47/qw.sh 1 >> build/r47/qw1.out 2>&1 < /dev/null & sleep 5
#   python3 build/r47/cmp.py r47_k30 --base r47_crr
# rv_ppt DFX control without the pass: python3 build/r47/dfx_run.py ppt 1 off  (then native_check as in build/r47/dfx.sh)
```
