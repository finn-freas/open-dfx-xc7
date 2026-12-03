# Release candidate 0055 batch: hold fix by default (warnings only), clock-crossing checks, DFX fixes

2026-11-24 / 25. Hold work: holdz worker (scratch `build/holdz/`, holdz-results.txt ROUND 5-10). Assembly and
regression: release worker, scratch `build/rel56/` (NOTE.txt), branch `rel56` on master 875a03d. Review:
build/check/NOTE.txt items 37, 39, 70 and 73. INSTALLED on 2026-11-25 (section INSTALLED below); not pushed.

## In one paragraph

This is NOT a speed release: no placer or router change, no Fmax gain is claimed. It turns the hold model and the
hold fix on by default in a warning-only form on xc7a35t-1 / xc7a50t-1, so the bitstream of every flat build on those
parts changes (hold buffers and detours; a project rebuilds once because its build key changes). Clock crossings
the timer cannot sign off are now reported (nextpnr log, `ofx report`, `ofx timing`). Two timer fixes: the hold
relationship of related clocks whose periods divide one another, and a `set_multicycle_path -setup N` without
`-hold N-1` is warned about. Two DFX fixes (a constant flip-flop CE / SR pin no route can reach; HeAP with a tile
whose flip-flops are all locked). xc7a50t-1 projects get the calibrated release plan of xc7a35t-1 ones. The
installer no longer rewrites a file a running nextpnr has mapped.

## nextpnr patches (TREE 5fc1a2e7 = rel54n + 0055-0060; source batch55r 82cc18f2 + dfxfix54)

| patch | what | source commits |
|---|---|---|
| 0055 | a constant flip-flop CE / SR pin that no route can reach is left unconnected (DFX) | 2f898b2 |
| 0056 | HeAP: no control-set slots in a tile whose flip-flop bels are all locked (DFX) | 042f4e9 |
| 0057 | hold verdict rule (fail below 0, guard band on ICAPE2; `-o hold-strict`), `-o hold-warn`, SRL / LUT-RAM clocked starts, clock-buffer insertion table | c1bc51d4 b683387c 970d4cfd 77ca0db3 9f724d1b df55938a |
| 0058 | clock-crossing checks (buffer paths, I/O-logic launches, declared-asynchronous crossings, MMCM / PLL derived clocks), XDC reader query forms | 6af32169 c0b2ca13 203118a3 d913d385 7f4a28df a89655f3 d7dd72fe a87ce01b aaf83ea3 ebc21b23 3ac92845 556ef45e 06a1dd3e 0f584f40 8f63a23d |
| 0059 | hold fix: a pass that worsens setup is undone (per clock and all paths, 20 ps), buffers inside the sink pblock, `-o hold-fix-budget`, counts and names | 2d8c2180 c7df6687 204f071a 60134aee 955dc8d1 |
| 0060 | hold relationship of related clocks when one period divides the other; `-setup` multicycle without `-hold` warns (NOT SIGNED OFF) | 58039023 82cc18f2 |

ofx side, cherry-picked in this order: installer fix (inst56 7a728e1), b2nlut (50a3334..03ff121, then 6f10a32 and
666cb70 = b2nlut head 666cb70), split-net rule 954650d, holdv-ofx (55fd12f..7a4ddc5), bufrskew-ofx (a395052..5852567),
dfxfix (d5a61f5 3e8721f cc067cb a107f76), scoreboard (ac30bb3 b27dbf4). One conflict: ofx/reports.py (hold fix
summary line and clock-crossing lines both added after the per-clock Fmax line; both kept, hold fix first).
**For the checker:** 6f10a32 ("equiv: the coarse gold replays the synthesis script up to fine") is a cherry-pick of
braminf de36fea; the braminf branch itself is not in this batch. It changes only flow/equiv.py (no
release_regress.sh hunk; braminf's rv_mul regression case is df45559, not taken).

## What changes for a user

- **Default (no `hold_fix` key), on xc7a35t-1 / xc7a50t-1, with an install whose nextpnr has `-o hold-warn`:** the
  hold model and the fix run (`-o hold-model -o hold-fix -o hold-fix-search -o hold-warn`). What the model leaves
  after the fix is printed as warnings: the number of endpoints below the guard band (and how many below 0) with the
  five worst, and separately the hold checks the model cannot bound. Hold never fails the build.
- On other parts, with an older nextpnr, and in `ofx dfx` builds the default is off with a note.
- `hold_fix = "warn"`: the same, set explicitly (refused with a nextpnr that lacks `-o hold-warn`).
- `hold_fix = true`: unchanged meaning, the failing verdict: the build fails on an endpoint the model leaves below
  0 slack, or below the guard band on an ICAPE2 pin, and on a check the model cannot bound; other endpoints inside
  the band are warnings. `hold_strict = true` (with `hold_fix = true`) fails below the band everywhere.
- `hold_fix = false`: no hold options; the FASM is that of a build without the fix.
- The default changes the build key of every default build on the two parts: such projects rebuild once.

## Cost (nextpnr time, default netlists of master 93bb442, 5 seeds each, one nextpnr at a time)

| design | without the fix (median) | with the default form (median) | added |
|---|---|---|---|
| bram | 40 s | 47 s | +3..+11 s |
| rv_soc | 38 s | 45 s | -2..+9 s |
| rv_mul | 47 s | 56 s | +1..+12 s |
| rv_big | 53 s | 66 s | +6..+28 s |
| hft_tick | 193 s | 598 s | +307..+479 s |

The small designs add 0-28 s. hft_tick (many LUT-RAMs, 1,500-3,100 detours per seed) adds 5-8 minutes: its whole
`ofx build` goes from about 3.6 to about 9-11 minutes. Accepted for the warn-only default (coordinator, round 6).
nextpnr's setup WNS before and after the fix and the final Fmax were equal on all 25 pairs.

## Hold model changes in this candidate

- A flip-flop fed only by an SRL or LUT-RAM read at a constant address now has a hold check (the output of such a
  clocked LUT is a clocked start in the model's final analysis). No FASM changed on the 20 bench runs, hft_tick s1-s3
  and mkdelayworker. The start carries a clock-to-out of 370 ps for min and max: it exists for the hold check; the
  setup report (report.json fmax and critical paths) was unchanged on all 21 measured runs, but nextpnr has no
  measured setup clock-to-out for such an SRL, so a setup path launched there would be timed optimistically.
- A route class `lutram_a` for the read address of a clocked LUT is available to a model table (`route lutram_a A B`
  in a `-o hold-model=FILE`); the built-in table has no entry, so nothing changes by default. Not proposed for the
  table: the endpoint-level room does not grow with route distance (holdz-results.txt ROUND 7 item 3).

## How the default form behaves (nextpnr -o hold-warn)

- The model is held back until routing is done: every timing report printed before the hold fix is the timer's own,
  as in a build without the model (same ERROR lines, same exit status). After routing the model's analysis, the fix
  and its re-analyses log no error and leave the exit status as routing left it.
- A partitioned build is not fixed: -o prerouted / preplaced / partition-pins, --router2-region-keep-out, a pblock
  with partition pins, held routing (CONTAIN_ROUTING) or EXCLUDE_PLACEMENT. Under -o hold-warn its model flags are
  warnings; under `hold_fix = true` they stay violations, as before. A pblock that only places its cells (a
  clock-region constraint for a BUFR, a floorplan) does not stop the fix; the buffers it adds belong to no pblock.
- With `hold_fix = true` the fix's re-analysis restores the error flag as it was before routing (a non-timing error
  raised earlier is kept) instead of clearing it.
- Setup check per pass (both modes): a pass is undone, and the fix stops, when a clock that met its constraint at the
  start of the fix misses it, a clock that missed it loses more than 20 ps of period, or the setup WNS over all paths
  (between clocks, set_max_delay, I/O) goes from >= 0 to < 0 or falls by more than 20 ps. An undone build equals the
  unfixed one as netlist and routing, and as frames (mkdelayworker: frames identical); its FASM lines may be in
  another order, so identity checks on it compare sorted lines or frames.
- No default time cap. The fix prints its seconds and counts ("Hold-fix summary:", also in the `ofx build` report);
  `[build] hold_fix_budget = S` is an opt-in cap. The aim stays at the 20 ps guard band.
- A buffer for a sink inside a pblock is placed inside it or not at all.
- Documented limit: a cross-clock-buffer violation that the timer reports without a data path (BUFR to BUFG) cannot
  be fixed and stays a flag (warning under the default form).

## Measurements (ran; build/holdz/holdz-results.txt ROUND 5 and 6)

- No hold options on the release binary (bin/nextpnr-hv5): bram s1 1db343632b1e, rv_soc s1 bb4b11c63ad8, rv_mul s2
  f44947f6d7e9 (the no-fix hashes).
- Verdict rule (ROUND 5): FASM equal to 0054 on 20/20 bench runs; failing runs 3 -> 1; `-o hold-strict` reproduces
  0054's verdicts.
- ICAPE2 branch (ROUND 6 step 6, rv_mul s5 with no fix passes, guard 120 ps): the 9 ICAPE2 pins in the band fail,
  the 195 other endpoints in the band are warnings; `-o hold-strict` fails all 247; `-o hold-warn` fails none.
- Model against Vivado hold reports of faithful imports: 31,900 endpoint pins matched on 21 runs, none where the
  model is above Vivado's slack, thinnest margin 5 ps (an ICAPE2 pin); held-out hft_tick s2 / s3: 4,708 / 4,635
  endpoints, none above, thinnest 32 / 28 ps.

- Vivado no-harm pairs before install (holdz-results.txt ROUND 9 item 6; build/holdz/PREREG_noharm.txt, registered
  before the imports): bram, rv_soc, rv_mul, rv_big, hft_tick (bench, seed 1) and fir (3.5 ns), default form against
  `hold_fix = false`, pip-level faithful imports (full_import 8cc58ea2 + mux_group 94ace6ae): no pair lower in
  wns_noicap (bram +0.204, hft_tick +0.020, the others +0.000 ns), every fixed side WHS 0.073 .. 0.112 ns (every
  unfixed side -0.021 .. -0.149 ns). The handling of FAITHFUL_FMAX sides (WNS certified by the class, WHS by a check of
  the worst hold path) and of composed sides was decided after the registration.
- hft_tick no-harm pair, current state: re-imported as two single fully faithful imports in the chained class
  (wns_noicap -4.999 -> -4.979 ns unfixed -> fixed, WHS -0.083 -> +0.112 ns); no composed value is left in this pair.
- Function: every buffer is a one-input identity LUT and removing the buffers gives back the unfixed netlist
  (scripts/fncheck.py, with a negative control), on 12 breadth builds and the no-harm builds.

## Post-install audit (written before it runs; trigger and rule fixed here)

Trigger: the first install that carries this default (the `hold_fix` default on, `-o hold-warn` in the live nextpnr).
Run it on that install, before any other change to the hold code.

1. The other 8 no-harm pairs on PRODUCT default builds: `ofx build` with the release defaults against the same
   project with `[build] hold_fix = false`, the four bench designs (bram, rv_soc, rv_mul, rv_big) x seeds 2 and 3, 5 ns;
   pip-level faithful imports through master's flow/full_import.sh (tcl_md5.txt recorded; the composed pair where a
   single import is INVALID_FMAX). Rule, as before install: a pair fails when its fixed side is lower than the unfixed
   side by more than 20 ps in wns_noicap, or when a fixed side has Vivado hold slack (WHS) below 0. A side without a
   certified value is reported as such, not as a pass. Any failure puts the `hold_fix` default back to off in a point
   release (`hold_fix = true` / `"warn"` stay available as opt-in).
2. A breadth table on the installed binary, no Vivado: the nine breadth designs at their frozen periods, sk1 and the
   rv_soc pblock case, default form against `hold_fix = false`: exit code and ERROR lines (must be equal), FASM, nextpnr
   seconds, the fixer's seconds, detours, buffers, how often a pass is undone and which clock or path undid it, the
   flags left (below 0, unbounded), the function check. It is a record, not a gate: an undone pass or flags left are
   allowed; unequal ERROR lines or exit codes, or a failed function check, are a defect and count as a failure above.

## Regression (install/release_regress.sh, test prefix build/holdrel, OFX_MAX_NEXTPNR=4)

Test prefix installed from branch rel56 with its own installer (rc 0, 364 s): nextpnr-himbaechel sha256
161d723286c738c4 ("hold-warn" 7 times, "hold-strict" / "hold-fix-search" / "hold-fix-budget" twice each), bbasm
788186d1d6bdcf7c, chipdbs 742df034 (stock) / 333a4969 (cal) / 3263315d (ofx) / 795bcabe (tuned) and plugins f2c44071
fa6b1934 a25b0692 fee355fb unchanged from 0054; BUILD-INFO lists 0055-0060. Old revisions: DSP_OLD_REV 617ab84,
CTL2D_OLD_REV c2ae518, GATE_OLD_REV aae95d8.

Changes to the regression for the hold_fix default: `hold_fix = false` on blinky_off (every option off), eth_xc and
eth_xc_undecl (the crossing check alone; eth_xc_hold keeps covering the model) and ctl2d case (a) (the ctl2d key
alone). Case (a) was tried on the candidate prefix first: without the pin it fails ("yosys runs 2, key changes 1", the
default changes the build key once), with it it passes. The cli block-RAM case now links the repo's fasm2bels into the
work copy (bits mode needs it; the install does not ship it), prints a counted SKIP where it is missing, and requires
per mode "PROVEN" with the INIT and the hard-cell pin controls detected.

Run A, all ten stages, rel56 at b2nlut 03ff121 (2026-11-24 23:29 - 11-25 02:46):

| stage | result |
|---|---|
| series | PASS: nextpnr 60 patches -> 5fc1a2e7 = TREE; yosys 1113fe7d; openFPGALoader 7694eafd |
| noop | PASS (stock chipdb without 0040 = the nightly's; release nextpnr on it no-op) |
| defaults | PASS: defaults_noop 48, ctl2d 10/10 incl. (a) "yosys runs 0, key changes 0", synth gate 6/6, cal_parts 11 |
| ofx | PASS: blinky / blinky_off ("all options off: plain flow") / seeds / miss, eth_xc_undecl 6, eth_xc 3, eth_xc_hold 2, hls_isqrt |
| cli | FAIL, 60 PASS / 2 FAIL: `FAIL axi_xbar_equiv_all exit 1, 470s` and `FAIL axi_xbar_bits_pin_negctl: no detected hard-cell pin control in .../bits/summary.txt` - bits mode could not decode: `.../cli/toolchain/fasm2bels/venv/bin/python: No such file or directory` (work-copy gap, fixed above); synth mode PROVEN 547/547 with both controls. All flat and DFX examples incl. dfx_rvm, dfxppt_a50, dfx_a50 seed 3 PASS |
| identity | PASS 5 |
| dsp | PASS: 29 corner cases, MUL lockstep, rebuild |
| smoke / smoke_rvpr | PASS 9 / 5 |
| revalidate | PASS: rv_pr, rv_b, rv_c, rv2, rv_ppa, rv_ppt, rv_m exit 0 |

Run E, the stages that call flow/equiv.py (only cli: vhdl_blinky and the block-RAM example axi_xbar; defaults and dsp
use flow/ctl2d_equiv.py / synth_timing_equiv.py, not flow/equiv.py), rel56 at b2nlut 666cb70 (11-25 02:56 - 03:41):
cli PASS 16 / 0 FAIL / 0 SKIP. axi_xbar built with the release defaults, hold-fixed (`-o hold-model -o hold-fix -o
hold-fix-search -o hold-warn`; 47 detours, 2 buffers, 0 flags left):

| mode | result | INIT control | hard-cell pin control |
|---|---|---|---|
| synth | PROVEN 547/547 partitions (530 s) | detected | detected (ADDRARDADDR[5] of a RAMB36E1 moved between flip-flops) |
| bits | PROVEN 1335/1335 partitions (1859 s) | detected | detected |

vhdl_blinky `check equiv --from synth --negctl` PASS. The ofx python files of 666cb70 are not installed in the prefix
(flow/equiv.py runs from the repo), so nothing was reinstalled.

## Identity (test prefix, after the regression; build/rel56/logs/id56.log)

fasm12 = sha256 of the FASM without '#' lines, fasm16 = of the whole file, sorted12 = of the sorted non-'#' lines.

Options off, release command line (must equal 0049..0054): rv_soc s1 bb4b11c63ad8, bram s1 1db343632b1e, rv_mul s2
f44947f6d7e9, rv_big s1 5da237032135 - all equal.

Warn form direct (`-o hold-model -o hold-fix -o hold-fix-search -o hold-warn`), 0 flags left on every run:

| run | fasm12 | sorted12 | hold fix |
|---|---|---|---|
| bram s1 | b0e6d4790b5e (= reference binary nextpnr-b55r) | ebb7ab6932fa | 36 detours, 59 buffers |
| rv_soc s1 | f2f9733eaa8f (= nextpnr-b55r) | 68d2d4eab1f2 | 19 detours, 1 buffer |
| rv_mul s2 | dff00ab95d35 | 8a743857cbfc | 21 detours |
| rv_big s1 | 8c1905dcdb0a | 186108ce5844 | 73 detours |

`hold_fix = true` direct, bram s1: b0e6d4790b5e = the 0054 reference (x54), verdict 0 left.

`ofx build` product projects (arty-a7-35t, seed 1): the default is the new 0055 value; `hold_fix = false` must give
the 0054 value; "master" is master 875a03d's ofx (the 0054 plan) on the same prefix. Every default build ran the
hold fix ("Hold-fix verdict: 0 hold violation(s) remain"); every build's rc and other ERROR lines are equal between
the three (rc 1 = the clock misses its target, as in 0054; 0 other ERROR lines); Fmax equal in each row.

| project | 0055 default fasm12 / fasm16 / sorted12 | hold_fix = false | master (0054 plan) | 0054 recorded |
|---|---|---|---|---|
| rv_soc 5 ns | 91ab2240419f / 21335ecb525d9650 / a894d211c786 | 893e536b9aa574f8 (fasm16) | 893e536b9aa574f8 | 893e536b9aa574f8 |
| bram 5 ns | 523d3620cc43 / 47ba99ae66adca1c / c3551c83e87f | 7f56fd5adaa8 (fasm12) | 7f56fd5adaa8 | 7f56fd5adaa8 |
| rv_mul 5 ns | 4d52409d8feb / b8278951c5f81265 / 589fe939d08a | 41e9425d5bb7e5f1 (fasm16) | 41e9425d5bb7e5f1 | 41e9425d5bb7e5f1 |
| rv_big 5 ns | b5623dd8e3c5 / c48bfab9c4c282f5 / df2ce837c9ae | 5d08a0ba2d5e (fasm12) | 5d08a0ba2d5e | (not a 0054 reference) |
| rv_soc synth_depth = true | a79656c7881f / fb319c3b5ec942be / a2e13856dedf | 64469bfaf940 (fasm12) | 64469bfaf940 | 64469bfaf940 |
| hft_tick 4 ns | 102491889c0f / a027951d8e764181 / b5ea99cb880c | 3053d97f3857 (fasm12) | 3053d97f3857 | 3053d97f3857 |

hft_tick default build: 669 s (231 s with `hold_fix = false`). `hold_fix = true` through ofx: bram 7 ns fasm12
bc15d1408028 (= 0054), rv_soc 8 ns 45bc987e6e44, both rc 0, 0 left. 50T flat (examples/blinky_a50): master plan
default chipdb, fasm12 6ea08fc1deb1; 0055 plan tuned chipdb (cal_parts) + hold-warn, fasm12 1e7469ff155c (both rc 0,
383 / 386 MHz at 100 MHz). The identity runs used the ofx tree before 6f10a32 / 666cb70, which change only
flow/equiv.py and docs/equiv.md (no build input).

## Not verified

- No Vivado run for this batch's default builds beyond the holdz worker's pre-install no-harm pairs; the
  post-install audit above is the next step.
- The bitstream-mode equivalence check needs fasm2bels (toolchain/fasm2bels with its venv), which the install does
  not ship: on a machine without it the regression's bits case is a counted SKIP (and `ofx check equiv --from bits`
  cannot run). It ran and passed here only because the repo has it.
- Regression A (all ten stages) ran on the earlier assembly (rel56-a, b2nlut 03ff121); on the final head only
  regression E ran (stage cli: vhdl_blinky and axi_xbar, the stages that call flow/equiv.py). The commits between
  the two change flow/equiv.py, docs/equiv.md and the cli block-RAM case only.
- Equivalence on hold-fixed builds was shown on axi_xbar (both modes) and vhdl_blinky (synth). The hft_tick
  bitstream-equivalence re-runs on the final checker (hold-fixed and unfixed) were still running at this note; they
  are the first lines of the post-install audit. Trigger: a counterexample that is not a decode artefact turns the
  `hold_fix` default off in a point release.
- No 50T timing comparison was made (the 35T vs 50T bitstream identity is stated by name only). 50T flat builds now
  get the tuned chipdb and the hold fix; only blinky_a50 was built here.
- hft_tick: 5-8 minutes more per default build (669 s here); no default time cap.
- mkdelayworker: its import was not faithful (clock net and LUT-RAM read-address nets not on our pips), so it gives
  no hold evidence.
- The all-paths setup undo was shown only with a test binary that left the per-clock check out (that switch does not
  ship); a pass that breaks only a path between clocks or a set_max_delay path, with every clock still meeting its
  constraint, was not produced.

## Follow-ups

- Add a DSP design to the regression's cli equivalence case (today: vhdl_blinky and the block-RAM axi_xbar).
- A regression case for "default builds rebuild once": a default project built by the previous release, then by
  this one (one "inputs changed", the new plan), then again (no rebuild).

## INSTALLED (2026-11-25, live prefix ~/ofx-test/prefix)

- Installed by build/rel56/inst56_live.sh (checker item 73), rc 0; master fast-forwarded to 80c2e09 (later master
  6ffe0ec only adds import tooling, docs and vivado/full_import.tcl: no ofx/ or install/ file, so the checks below on
  the 80c2e09 tree stand). Window 03:49:20 - 03:55:15 (WSL clock), 0 nextpnr running at its start; no `.ofx-tmp`
  file left. Log build/rel56/logs/install_live.log.
- Live files (sha256, first 16): nextpnr-himbaechel bdc7e58065bd24fc -> a4a266262ee39440 ("hold-warn" 7 times,
  "hold-strict" / "hold-fix-search" / "hold-fix-budget" twice each); bbasm 793a49288a8fa62e, chipdbs 742df034 /
  333a4969 / 3263315d / 795bcabe and every plugin file byte-identical to before. Re-hashed after all checks below:
  identical (build/rel56/sha_after_checks.txt).
- Binary level after the install: options off rv_soc s1 bb4b11c63ad8, bram s1 1db343632b1e, rv_mul s2 f44947f6d7e9;
  warn form bram s1 b0e6d4790b5e, rv_soc s1 f2f9733eaa8f - all as expected.
- `ofx build` on the live prefix, master's tree (build/rel56/logs/live56.log), every value equal to the test-prefix
  table above:

| project | default (fasm12) | `hold_fix = false` (= 0054) |
|---|---|---|
| rv_soc 5 ns | 91ab2240419f | fasm16 893e536b9aa574f8 |
| bram 5 ns | 523d3620cc43 | 7f56fd5adaa8 |
| rv_mul 5 ns | 4d52409d8feb | fasm16 41e9425d5bb7e5f1 |
| rv_big 5 ns | b5623dd8e3c5 | 5d08a0ba2d5e |
| rv_soc synth_depth = true | a79656c7881f | 64469bfaf940 |
| hft_tick 4 ns | 102491889c0f (704 s; 2441 detours, 25 buffers, 15 flags left as warnings) | 3053d97f3857 (250 s) |

  `hold_fix = true`: bram 7 ns bc15d1408028 and rv_soc 8 ns 45bc987e6e44, rc 0, 0 left. blinky (`ofx new`) rc 0
  74984843775d; blinky_a50 rc 0 1e7469ff155c (tuned chipdb + hold fix). rv_pr `ofx dfx build`, master 875a03d's
  plan against master: every FASM identical, every bitstream identical from the sync word on (only the header time
  differs); the build prints the note that the default hold fix is not applied to `ofx dfx` builds.
- Rebuild once: rv_soc at 8 ns (timing met, no [build] key) built with the 0054 plan, then with master: "inputs
  changed since the last build: clean" once, the default hold fix ran (fasm12 45bc987e6e44); built again: 0 yosys and 0
  nextpnr runs. (rv_soc at 5 ns misses its clock, so ofx redoes its nextpnr run on every build, as with 0054.)

What users see:
- Every flat project on xc7a35t-1 / xc7a50t-1 rebuilds once (build key changed) and gets a different bitstream: the
  hold fix adds detours and buffers. Opt out per project with `[build] hold_fix = false` (gives the 0054 bitstream).
- xc7a50t-1 projects also get the calibrated release plan (tuned chipdb): their bitstreams change for that reason too.
- Warnings, never errors, by kind: endpoints the model leaves below the guard band (count, how many below 0, the five
  worst); hold checks the model cannot bound; clock crossings through an MMCM / PLL or between buffers of one source
  that the timer cannot sign off (their slack lines and `ofx timing` say NOT SIGNED OFF); `set_multicycle_path -setup`
  without `-hold`. `ofx report` / the build summary print the hold-fix summary line and the crossings.
- `ofx dfx` builds are unchanged (the default hold fix is not applied there; a note says so).
- Build time: small designs +0-30 s; designs of hft_tick's size (many LUT-RAMs) +5-8 minutes per build.
- Rollback: one revert commit of 875a03d..80c2e09 on master, and the rollback copy build/rel56/rollback_0054 put
  back by temporary name + mv (inst56_live.sh header).
