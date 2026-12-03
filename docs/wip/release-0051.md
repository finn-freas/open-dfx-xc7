# INSTALLED 2026-11-23 (opt-in): release 0051 = hold model refit + guard band; 0052 = router2 exit swap (experimental, not adopted)

2026-11-23, rel51 agent. Scratch `build/rel51/` only (NOTE.txt there: every run, log and resume line). nextpnr
worktree `build/rel51/nextpnr` (branches `rel51-dev`, `rel51`, `rel52`), ofx worktree `build/rel51/wt` (branch
`rel51` on master 8d60f85). Nothing merged, installed into a shared prefix, pushed, and no default changed.
Inputs: holdres (build/holdres/NOTE.txt, holdres-results.txt), router gap work rgap (build/rgap/NOTE.txt,
rgap-results.txt), independent review build/check/NOTE.txt items 13 (hold refit: MERGE WITH CHANGES) and 15 (router
variant g1: RELEASE OPT-IN).

## What the candidate adds

- nextpnr patch 0051 (`install/patches/nextpnr/0051-xilinx-hold-model-refit-with-a-20-ps-guard-band-o-ho.patch`):
  the holdres refit of the opt-in hold model (branch holdres c8aed31b..8d992b8d) plus the review's changes: guard
  band `-o hold-guard=PS` (default 20) and `-o hold-eval` restoring the installed model. One commit on 0050
  (`rel51` 23d96c26 = the tree of `rel51-dev` 425b1a15), tree `7468a87e`. Nothing changes without `-o hold-model`.
- nextpnr patch 0052 (`install/patches/nextpnr/0052-router2-opt-in-critRerouteMulti-critRerouteExitSwap-.patch`):
  rgap bb53ee83 (written on 0049) applied on 0051 without conflict (cherry-pick, patch-id equal to the rgap diff):
  `--router2-opt critRerouteMulti=1`, `critRerouteExitSwap=N` (+ `critRerouteExitWindow`, `critRerouteExitGain`),
  `-o reroute-casc-delay=PS`. All off by default; no ofx key (so neither `ofx build` nor `ofx dfx` can reach it).
  Experimental, not adopted (+0.44 %, t 1.51, rv_big -0.12 %, 18 faithful pairs); kept only because the regression
  already ran on the combined tree (see its section).
  Commit `rel52` 6acdf84b on `rel51`, tree `3c0d7b44` = install/patches/nextpnr/TREE.
- ofx: no code change. `[build] hold_fix = true` passes `-o hold-model -o hold-fix` as in 0050 and so gets the
  refitted model and the 20 ps guard. docs/ofx.md (hold_fix section) and docs/install.md (rows 0051, 0052) updated.

## 0051: what changed against holdres (review item 13)

1. Guard band, chosen over raising the thin table entries. Under `-o hold-model` a hold check fails when its model
   slack is below the guard (default 20 ps, `-o hold-guard=PS`, 0 = holdres' rule "below zero"); `-o hold-fix` pads
   to it (the violation's clock-skew segment carries the guard, so the fix's deficit is guard - slack, plus its own
   20 ps detour margin as before). `-o hold-report` keeps printing the model slack itself (comparable to Vivado's)
   and adds a `# guard N` line; nextpnr logs `hold-model: guard band N ps`.
   Why a guard and not the three thin entries (ICAP hold class 0 margin, same-column skew 6 ps, cross-spine 2 ps):
   - The model is conservative only as a sum. Term by term several classes sit below Vivado on the review's data
     (build/check/bq/g12.out): the data-arrival term is NOT a lower bound (model arrival above Vivado's on 793 of
     13,355 fitted and 540 of 8,889 held-out endpoints, by up to 113 ps held-out), LUT-RAM write-address holds are
     40-110 ps below Vivado's, LUT-RAM data-in 47, FF SR 9; the per-endpoint sum held with margins down to 5 ps.
     Raising the three named entries protects the endpoints where those terms decide, not one where another term is
     the short one. A guard covers every endpoint, including the fallback cases (any other clock buffer or die
     falls back to the 0050 table, never measured with this refit).
   - It is one number that can be lowered when more than one die / clock buffer has a faithful dump, and
     `-o hold-guard=0` reproduces holdres exactly (proof below).
   - Its cost is measured below (more padding, more seeds that fail the model's verdict; no setup cost seen).
2. `-o hold-eval` saves the hook (route minimum, adjustment) and the LUT-RAM DI2 timing state before it installs
   the evaluated tables and puts them back after its reports, so whatever runs later in the flow sees the model that
   was installed before (or none).
3. Limits are stated below.

## Guard 20 on the 20 fix runs (bench: bram, rv_big, rv_mul, rv_soc x seeds 1-5, 5 ns, release command line)

Same placements and routes as holdres' f9 runs (the model does not act before routing; with guard 0 the binary
gives f9's FASM, see proofs); only the fix's work differs. `build/rel51/matrix_g20.txt`, `resid_g20.txt` [ran]:

| | holdres f9 (guard 0) | 0051 (guard 20) |
|---|---|---|
| runs whose model verdict fails after the fix | 6 / 20 | 10 / 20 |
| detours + feed-through buffers (20 runs) | 816 + 218 = 1034 | 1215 + 333 = 1548 (+50 %) |
| endpoints of f9's routes with model slack in [0, 20) ps | - | 352 report entries (the review estimated ~300) |
| setup WNS after the fix, nextpnr Fmax | | equal to f9 on all 20 runs |

Residual flags with guard 20: 36 (21 below 0, 15 in [0, 20)). Runs failing only because of the guard: bram s1 (2
RAMB36 address halves at 11 ps), bram s5 (1 LUT-RAM DI at 15), rv_big s1 (6 LUT-RAM WA4 at 0), rv_mul s5 (1 FF D at
13). Runs that now also keep endpoints below 0 that f9 had fixed (the fix's path through the passes changed): bram
s2 (DIADI0 -88), rv_mul s1 (two LUT-RAM WA4 -162), rv_soc s5 (six LUT-RAM WA3 -6); rv_big s2 / s4 / s5 as in f9.
rv_soc s1 and s3 pass now (f9: 2 / 1 left). The reasons the fix gives are the known ones: no detour into a LUT-RAM
pin and no buffer into a LUT-RAM, no free LUT bel nearby, no output mux free in the source slice.

Matrix model x Vivado on the faithful imports of the guard-20 builds (tag r51fimp; `build/rel51/logs/fimp.log`,
dumps `build/rel51/dump/`, per endpoint `scripts/impsum.sh`):

| run | model after fix (flags < 20 / of them < 0) | Vivado WHS, failing endpoints | import | Vivado setup WNS (= f9's) |
|---|---|---|---|---|
| bram s1 | FAIL 2 / 0 (guard only) | +0.109, 0 | FAITHFUL | -1.506 |
| bram s2 | FAIL 1 / 1 (DIADI0 -88) | +0.125, 0 | FAITHFUL_FMAX (2 sinks Vivado-routed) | -1.627 |
| bram s3 | pass | +0.103, 0 | FAITHFUL | -1.823 |
| rv_big s1 | FAIL 6 / 0 (guard only) | +0.073, 0 | FAITHFUL_FMAX (84) | -4.745 |
| rv_big s3 | pass | +0.066, 0 | FAITHFUL_FMAX (179) | -5.377 |
| rv_mul s1 | FAIL 2 / 2 (LUT-RAM WA4 -162) | **-0.101, 8** | FAITHFUL_FMAX (214) | -3.413 |
| rv_mul s3 | pass | +0.074, 0 | FAITHFUL_FMAX (118) | -2.816 |
| rv_mul s5 | FAIL 1 / 0 (guard only) | +0.093, 0 | FAITHFUL_FMAX (111) | -2.826 |
| rv_soc s1 | pass | +0.076, 0 | FAITHFUL_FMAX (63) | -2.844 |
| rv_soc s3 | pass | +0.099, 0 | FAITHFUL_FMAX (19) | -3.096 |
| rv_soc s5 | FAIL 6 / 6 (LUT-RAM WA3 -6) | +0.086, 0 | FAITHFUL_FMAX (160) | -2.738 |

Matrix over these 11: model pass / Vivado pass 5, model FAIL / Vivado pass 5, model FAIL / Vivado FAIL 1, **model
pass / Vivado FAIL 0**. Endpoint level (`scripts/ana.py`, L/U halves merged, pins below 0.6 ns): 0 missed, 0
optimistic, closest model - Vivado -5 ps (rv_mul s5, the ICAP pin of the review; with the guard that endpoint now
needs 20 ps of model slack), -10 to -72 elsewhere. The rv_mul s1 build: Vivado's 8 failing endpoints are the
RAMA..RAMD(_D1) write-address pins of one LUT-RAM slice (one physical pin) fed from slice$11550, which is exactly the
endpoint pair the model leaves at -162 ps; the build fails nextpnr's verdict. Its guard-0 build (holdres f9) was
hold-clean in Vivado (WHS +0.086): with the guard the fix took a different path through its passes and found no
detour into that LUT-RAM pin. So the guard did not hide anything here, but it can cost a seed this way. The Vivado
setup WNS of every imported guard-20 build equals that of the guard-0 build of the same seed.
The 9 runs not imported (bram s4 / s5, rv_big s2 / s4 / s5, rv_mul s2 / s4, rv_soc s2 / s4) have no Vivado verdict
for their guard-20 FASM.

Two-root nets in these 11 imports (STEP2.txt check, `build/rel51/scripts/multiroot.sh`, upper bound: every sink of
a "multiroot ... imposed" net that verifies as ours; the exact pip-level reclass was not run): none in the 3 bram
imports; 3-10 such nets (12-71 sinks) in each rv_* import. None of their sinks is on the worst hold path of any
import. 18 of their sinks are endpoints of dumped hold paths (`multiroot_holdhits.txt`, `multiroot_model.txt`):
Vivado slack 263-516 ps and the model's own slack on our routes 28-271 ps, so none of them is near a violation by
either. Setup: in rv_big s3 such a sink lies on the WNS path (gap 0.000; the placement STEP2 re-judged
INVALID_FMAX), so that import's setup WNS is not trustworthy; its hold verdict (WHS +0.066, not through those sinks)
stands. In the other rv_* imports the nearest such sink is 0.51-1.66 ns above WNS.

## 0052: router variant g1 (rgap, review item 15) - EXPERIMENTAL, NOT ADOPTED

**Experimental, not adopted: +0.44 %, t 1.51, rv_big -0.12 %, 18 faithful pairs.** It stays in this candidate
only because the release regression had already started on the combined tree when the decision changed; its
options are nextpnr-only, off by default, and no ofx key reaches them. By project practice a variant that fails the
adoption rule (t >= 2, no design below baseline) belongs on its own branch (rgap bb53ee83); the coordinator may
drop 0052 at install (rollback below: TREE 7468a87e).
History of the number (rgap faithful imports built on 0049, same placements): first +0.56 %, t 2.47 (18 pairs,
7 better / 0 worse / 11 equal; review item 15); after the import-classification fix of build/hftimp/scan/STEP2.txt
(two-root nets had been judged "ours" by node set, not by pip) the rv_big s3 pair was dropped as its base import was
re-judged INVALID_FMAX: 17 pairs +0.49 %, t 1.73; after a pip-level re-import of that baseline the pair is back at
-0.49 %: 18 pairs +0.44 %, across designs t 1.51, rv_big mean -0.12 % (one design below baseline). Setup TNS worse on 4 of 20 runs
(e.g. rv_mul s1 -1000.1 -> -1030.3 ns with WNS +3.1 %); Vivado hold unchanged base vs g1 in all 20 pairs. Untested in DFX, on
hft_tick / the breadth designs, and (before this candidate) with hold_fix. Variant line g1:
`--router2-opt critRerouteMulti=1 --router2-opt critRerouteExitSwap=200 --router2-opt critRerouteExitWindow=1
-o reroute-outmux-delay=150 -o reroute-casc-delay=30`.

With hold_fix (this candidate, ran): the exit swap runs again inside every router2 call of the hold fix
(bram s1: 7 more calls, rv_soc s1: 1 more; in all of them 0 nets were tried). The fix judges the routes after each
of its re-routes, so a re-route that undid a detour would show in the verdict, not pass silently; a case where the
swap acts inside the fix has not been seen. g1 + hold (bram s1, rv_soc s1): nextpnr Fmax equal to g1 alone and to
the guard-20 build (150.76 / 126.97 MHz), setup WNS unchanged by the fix, both bitstreams proven equivalent (below).

## Proofs (all [ran]; final binaries `build/rel51/bin/nextpnr-r51a` = rel51-dev 425b1a15 (0051), `nextpnr-r52a` = e00b7572 (0051 + 0052), TEST prefix nextpnr = install.sh of 0001-0052)

- Options off = live 0050 = 0049 FASM, bram s1 1db343632b1e, rv_soc s1 bb4b11c63ad8, rv_big s1 5da237032135: r51a
  (`runs/off`) and r52a (`runs/off52`) on all three; the TEST prefix nextpnr (sha256 fb82e6a0) on rv_soc s1 and
  bram s1 (`runs/pfxoff`), and with `-o hold-model -o hold-fix` on bram s1 it gives r51a's guard-20 FASM
  b9d17282b53b (`runs/pfxg20`).
- `-o hold-eval=,FILE` alone (r51a, bram s1): FASM 1db343632b1e, report.json identical to the options-off run, the
  log after routing identical apart from the hold-model lines (`logs/evalchk.txt`). With holdres' hr8 the
  report.json was identical too: the missing restore was not visible on this run; the change is a code-level fix.
- `-o hold-model -o hold-guard=0 -o hold-fix` (r51a) = holdres f9 FASM on bram s1, rv_big s2, rv_soc s1, rv_mul s5
  (`runs/g0`): the squash and the guard code are neutral at 0.
- Guard 20 with the combined binary r52a = r51a's FASM on rv_mul s5, bram s1, rv_soc s1 (`runs/g20c`), so the
  imports of those builds hold for the final binary.
- g1 options with r52a, rgap's chipdb (build/rel48/bin/tuned-xc7a50t.bin) = rgap's g1 FASM: bram s1 4eb41fe99c89,
  rv_mul s1 0d1fb6d8ce7f (`runs/g1`).
- g1 + `-o hold-model -o hold-fix` (r52a, `runs/g1h`, release command line, which includes
  `--timing-allow-fail`; the bench's 5 ns clock is missed by every run anyway): both exit 0. bram s1: exit swap 6
  nets tried, 2 kept; fix 69 detours + 60 buffers, 2 endpoints left in the guard band (logged as a warning under
  `--timing-allow-fail`; without it the run would exit 1, as would the guard-20 run without g1), FASM c0b5dcf0eddb.
  rv_soc s1: 3 tried, 2 kept; 19 detours + 1 buffer, 0 left, FASM f471b4fbb1ec (`logs/g1hsum.txt`).
- Bitstream equivalence of these two builds (`flow/equiv.py bits --negctl`, recipe of the review's r15e.sh, tools of
  the TEST prefix, one decode at a time; `build/rel51/logs/equiv.log`): bram s1 **PROVEN 933 / 933** partitions
  (727 s), rv_soc s1 **PROVEN 936 / 936** (394 s); the negative control (one LUT INIT inverted) was detected in both.
- `ofx build --run` of the bench's qor_bram at 7.0 ns with `[build] hold_fix = true` against the TEST prefix
  (`build/rel51/cli/examples/bram_hold`, `logs/cli_bram_hold.log`, `scripts/mkcli.sh`): exit 0, seed 1 kept,
  **144.51 MHz (PASS at 142.86 MHz)**, `hold-model: guard band 20 ps`, 7 detours + 4 feed-through buffers, 0 hold
  violations left, setup WNS 0.080 ns before and after the fix (0050: 144.51 MHz, 7 detours + 1 buffer).
- Faithful imports of guard-20 builds (r51a FASM = r52a FASM for these, see above), including the three the review
  calls thin: rv_mul s5 WHS +0.093, bram s1 +0.109, rv_soc s1 +0.076, 0 failing hold endpoints each; 8 more imports
  in the matrix above (one, rv_mul s1, fails in Vivado on the endpoint the model flags).

## Release regression

`install/release_regress.sh --run` (all ten stages) from the rel51 worktree at 9946b8b (only docs changed after it),
TEST prefix `build/rel51/prefix` (install.sh of this worktree, series 0001-0052, tree 3c0d7b44; env/ and opt/ hard
links of build/holdrel/prefix), cache `build/rel51/cache`, fresh work dir `build/rel51/regress`,
`OFX_MAX_NEXTPNR=2`, tmux session rel51. Log `build/rel51/logs/regress_rel51.log`, counts by
`build/rel51/scripts/regsum.sh`.

Run 01:09-02:45 (96 min), rc 0, `== release regression PASSED`. A first start (01:02) failed in noop / defaults
with "missing tool yosys" because the new worktree lacked the untracked links the hold worktree has (toolchain/* to
the main toolchain, build to the main build; `build/rel51/scripts/linkwt.sh`); it was stopped, the links made, the
work dir removed and the run started again fresh (first log kept as `logs/regress_rel51_try1.log`).

| stage | result | PASS | FAIL |
|---|---|---|---|
| install | PASS (stamps current) | 0 | 0 |
| series | PASS (nextpnr: 52 patches apply with git am, tree 3c0d7b44 = TREE; yosys, openFPGALoader) | 3 | 0 |
| noop | PASS (27 builds: 9 identical .frames, 18 differ only by CFG_CENTER_MID_X46Y32.ICAP.IN_USE) | 1 | 0 |
| defaults | PASS (40/40 checks) | 40 | 0 |
| ofx | PASS | 7 | 0 |
| cli | PASS (47) | 47 | 0 |
| smoke | PASS | 9 | 0 |
| smoke_rvpr | PASS | 5 | 0 |
| identity | PASS | 5 | 0 |
| revalidate | PASS (rv_pr, rv_b, rv_c, rv2, rv_ppa, rv_ppt, rv_m exit 0) | 0 | 0 |
| **total** | **10 / 10 stages PASS** | **117** | **0** |

The regression runs no build with `hold_fix` and none with the 0052 options; it shows the release is unchanged with
them off.

## Known limits (ship as opt-in with these)

- Import quality behind the refit: of the 20 verdict imports of holdres only 4 were fully FAITHFUL; 15 were
  FAITHFUL_FMAX (19-214 sinks routed by Vivado; 48 compared endpoints touch one) and 1 INVALID_FMAX (rv_mul s2).
- Coverage of the comparison: 27 LUT-RAM data pins (RAMx_D1/I) and 5 FF D pins have no model endpoint at all (their
  minimum Vivado slack was 118 ps); the Vivado dumps list paths below 0.6 ns slack only.
- One die (xc7a50t / xc7a35t) and one clock buffer measured (X60Y103/BUFGCTRL_X0Y0); any other clock buffer falls
  back to the 0050 relation table (unmeasured with this refit), any other die is "not modelled" as in 0050.
- The data-arrival term is not a lower bound per endpoint (above Vivado on 6 % of held-out endpoints, up to 113 ps);
  only the sum of the terms held, with margins down to 5 ps on held-out seeds; hence the 20 ps guard.
- The 308 ps WRITE_FIRST / NO_CHANGE block RAM data-in class comes from a Vivado-routed probe and is never exercised
  by our benches (all their block RAMs are READ_FIRST).
- All 20 holdres fix runs (and its 20 imports) used binary hr8; hr9 (= the squashed source) was shown equal on 2
  designs; this candidate's own guard-0 check adds 4 more runs equal to f9 with the final source.
- The guard costs: 10 of 20 bench seeds keep model flags after the fix (f9: 6), so with seeds = "auto" `ofx build`
  drops more seeds; +50 % fix actions. No setup cost was seen on the bench (WNS and nextpnr Fmax equal on all 20).
- hft_tick: not rerun with the guard (holdres, guard 0: 1372 flagged, 325 left after the fix).
- 0052: experimental, not adopted (fails the adoption rule: t 1.51, rv_big below baseline); untested in DFX (no ofx
  key, so ofx cannot use it), on hft_tick and the breadth designs; with hold_fix only the two runs above; TNS worse
  on 4 of 20 runs.
- "Clean" stays the model's verdict, not a Vivado sign-off.

## Rollback

Remove `install/patches/nextpnr/0051-*.patch` and `0052-*.patch`, restore `install/patches/nextpnr/TREE` to
d7f081b0 and rerun install/install.sh (nextpnr rebuilt; chipdbs regenerated with the same bytes). 0052 alone:
remove 0052 and set TREE to 7468a87e. ofx is unchanged, so nothing else moves.

## Install step (coordinator; not done)

After review: merge branch rel51 of the main repo, then
`bash install/install.sh --run --prefix ~/ofx-test/prefix --cache ~/ofx-test/cache --jobs 4` (nextpnr rebuilt,
chipdbs regenerated in place with the same bytes; nothing may read the prefix meanwhile). Checks afterwards:
`grep -c hold-guard <prefix>/bin/nextpnr-himbaechel` > 0, BUILD-INFO lists 0051 and 0052, options-off rv_soc s1
FASM bb4b11c63ad8 (`build/rel51/scripts/run.py <prefix nextpnr> TAG "" rv_soc:1`).

## INSTALLED 2026-11-23 03:00

Pre-install review: INSTALL both patches (review notes `build/check/NOTE.txt` item 17). Master fast-forwarded
8d60f85..d77fa42; `install/install.sh` on the live prefix rc 0 (log `build/rel51/logs/install_live.log`).

- nextpnr binary sha256 f3574709288d (was 976e369991c9); series 52 patches; build info lists 0050, 0051, 0052.
- Chipdbs unchanged: 742df034a8b5, 333a4969820b (cal), 3263315d8c07 (ofx), 795bcabee4a3 (tuned).
- Options off: rv_soc s1 FASM bb4b11c63ad8 and bram s1 FASM 1db343632b1e, both equal to 0049 / 0050.
- Binary accepts `-o hold-guard` and `critRerouteExitSwap`.
- `ofx build` of blinky_a50: rc 0. `ofx build` of bram at 7.0 ns with `hold_fix = true`: rc 0, guard band 20 ps,
  7 detours + 4 buffers, 0 hold violations left, setup WNS 0.080 ns before and after, 144.51 MHz.
- Rollback: `build/rel51/rollback_0050/` (binary, build info, hashes); chipdbs are the pinned ones.

Reading of the rv_mul s1 case under the default guard: the failing pin (LUT-RAM write address, WHS -0.101 ns) is the
same pin that fails in the release build without the fix (-0.103 ns). The guard did not create a violation; with
guard 20 the fixer found no detour for that pin where the guard-0 run had, and nextpnr reports the build as failing.
Under the default guard 10 of the 20 bench runs fail the model after the fix (6 at guard 0). Follow-up: when no
detour reaches the guard, keep one that reaches zero slack.

Patch 0052 has no ofx key and stays unreachable from `ofx build` and `ofx dfx`.
