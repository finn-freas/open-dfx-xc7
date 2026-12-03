# Release candidate 0054 (opt-in): bounded exact detour search for the hold fix

2026-11-24, holdz worker. Scratch `build/holdz/` (NOTE.txt; holdz-results.txt ROUND 3 = the measurements, ROUND 4 =
the release form). nextpnr worktree `build/holdz/nextpnr` (branches `holdx`, `rel54n`), ofx worktree `build/holdz/wtx`
(branch `holdx-ofx` on `rel54` a48c51d). Review: build/check/NOTE.txt item 33 (MERGE AS OPT-IN (patch 0054) WITH
CHANGES). Nothing merged, installed or pushed; no default changed.

Release batch (rel55 worker, review item 37): ofx branch `rel55` (worktree `build/rel55/wt`) = master 93bb442 +
holdx-ofx 9532d2a (rebased by cherry-pick: 86cc881) + smallfix-ls 12fff16 + smallfix's seven commits (5aed655,
71b6692, 87a2a72, 71cc0a2, b08e44b, 36951cf, 5a642c8): the 0054 hold option and the build-key fixes ship together;
section "Batch: build key" and "Regression" below.

**Opt-in, not a hold sign-off.** "Clean" stays the hold model's verdict. hft_tick keeps model flags after the fix.
Its Vivado hold verdict is certified on all three seeds and setup on one (s1 by the composed import; s2 / s3 hold
+0.028 / +0.014 ns only with the threshold-grid composition bound of the import-tool branch fcomp-thr, review item
37, which is not part of this batch). Setup TNS can get worse: Vivado setup WNS was equal on all 15 measured bench
pairs, setup TNS worse on 8 of them.

## What the candidate adds

- nextpnr patch 0054 (`install/patches/nextpnr/0054-xilinx-hold-fix-opt-in-bounded-exact-detour-search-o.patch`):
  branch holdx e6e2184a..a966680c squashed on rel53 8eb6a748 (commit `rel54n` 9b24caba), tree `9052081b` =
  install/patches/nextpnr/TREE; `git am` of the patch on rel53 gives that tree. Files: hold_fix.cc, xilinx.cc (option
  text). New option `-o hold-fix-search[=N]`; it acts only under `-o hold-model -o hold-fix`.
- ofx: `[build] hold_fix = true` adds `-o hold-fix-search` when the install's nextpnr has it (`nextpnr_has`, needle
  `hold-fix-search`, as the other option probes); with an older nextpnr the arguments are those of 0053. A project
  without `hold_fix` is not touched. docs/ofx.md (hold_fix section), docs/install.md (row 0054).

## Behaviour (only with the option, under -o hold-model -o hold-fix)

Per pin flagged by the model, the 0053 detour walk aimed at the guard band still goes first and is kept as before
when it reaches the guard and binds. Otherwise a depth-first search looks for a loop-free path over free wires (never a
wire any net holds, never one wire twice) from the old branch point or one of its ancestors to the sink pin, inside the
0053 box, pruned by a free-wire distance bound, at most N expansions per window (default 20000). Windows: guard target
+ 20 ps; zero-slack target with the same top; then up to the room of the 0053 setup guard (arc setup slack - WNS -
50 ps), capped at guard target + 500 ps. The wires up to 3 pips above the sink pin may be used (the 0053 input-mux
filter judged by the CLB tile and so barred the pin's own entry; that is why the 0053 walks collided). A RAMB36 address
pin's two halves are detoured together, else buffered. A table of the violations left closes the log.

## Measurements (ran; build/holdz/holdz-results.txt ROUND 3; the release binary is byte-identical to the measured one)

`bin/nextpnr-x54` (built from rel54n) has sha256 2badabe0... = `bin/nextpnr-hx4`, the binary of every number below.

- Options off = the install: bram s1 1db343632b1e, rv_soc s1 bb4b11c63ad8, rv_mul s2 f44947f6d7e9 (runs/off54 with
  the release binary; also runs/offh), and the l1base product builds def_rv_soc_s2 22ccfb7af7dd, def_rv_mul_s1
  14eddd13adb7 (runs/offh).
- Bench, 20 runs (bram, rv_big, rv_mul, rv_soc x seeds 1-5, 5 ns, guard 20), 0053 fixer vs 0054 with the search:
  runs failing the model after the fix 8 -> 3, model flags below 0: 19 -> 1, buffers 331 -> 231, nextpnr setup WNS
  equal on all 20, no run with more flags. Left: bram s5 (+15 ps, LUT-RAM data-in), rv_big s2 (-5 ps, no free LUT bel
  for a buffer), rv_big s5 (+16 ps, no output mux free).
- Vivado (faithful full import, master Tcl md5 2e0b7a6c on both sides) on the 15 changed runs: hold equal on 14, and
  the one real failure of the 0053 fixer (rv_big s5, WHS -0.052 ns, one endpoint the model had flagged) is fixed
  (+0.109). Setup WNS equal on 15, setup TNS worse on 8 (largest bram s3 -310.6 -> -323.4 ns, rv_mul s1 -985.1 ->
  -1000.2), better on 5, equal on 2. The 3 runs 0054 still fails by the model are hold-clean in Vivado.
- The two product builds with Vivado hold failures under the 0053 defaults (l1base): rv_soc s2 WHS -0.030 -> +0.114,
  rv_mul s1 -0.034 -> +0.094 (composed pair), setup WNS equal, 0 model flags left (the 0053 fixer left 1 and 5).
- hft_tick s1-3 (4 ns): model flags left 410 / 571 / 325 (0053 fixer) -> 15 / 41 / 7; nextpnr setup WNS unchanged by
  the fix (the 0053 fixer lost 0.147 ns on s2). Vivado (composed pairs): s1 FAITHFUL_COMPOSED, WHS -0.083 (no fix)
  -> +0.112, WNS -4.999 -> -4.979; s2 and s3 INVALID_COMPOSED (the composition cannot bound the unlisted paths:
  hold in [-0.214, +0.028] and [-0.140, +0.014] ns), so no valid hold verdict there. 52 of the 63 flags left are
  LUT-RAM pins (40 of them read-address pins on the only routed arc of an FF -> LUT-RAM -> FF path), where the search
  finds no free path in the window and the fix makes no buffer.
- Bitstream equivalence (checker, item 33): bram s1 PROVEN 933 / 933 partitions, rv_soc s5 PROVEN 936 / 936, negative
  control detected in both. rv_big / rv_mul (DSP48E1) not checkable that way.
- Run time: hft_tick 685 / 849 / 578 s per run with the search vs 845 / 917 / 846 s with the 0053 fixer.

## Limits (ship as opt-in with these)

- Not a hold sign-off; the model's verdict, checked against Vivado at run level on 15 bench pairs, 2 product builds
  and hft_tick s1 (no endpoint-level comparison on the fixed builds yet).
- hft_tick: model flags left on all three seeds (the build fails the model verdict there); Vivado hold certified on
  three seeds (s2 / s3 only with fcomp-thr's bound, not part of this batch), setup on one.
- Setup TNS can get worse (8 of 15 pairs) while WNS stayed equal.
- One die / one clock buffer measured, as 0051. Not applied to `ofx dfx` builds (warned off as before).

## Batch: build key (smallfix, in the same release)

- `ofx build` and `ofx dfx build` now key a build on the contents of every file the HDL sources name: `include
  "..."` files, `$readmemh` / `$readmemb` files, and any string literal that names an existing file (so also a
  memory file named through a parameter, e.g. `parameter MEM_INIT = "main.hex"`), looked up in the source's
  directory, the RTL root, the repository and the include directories; paths under /proc, /sys, /dev and files a
  simulation writes (`$dumpfile`, `$writemem*`, `$fopen`) are skipped. Before, an edited memory or include file left
  the old netlist in place (stale bitstream).
- Consequence: **every project whose sources name a memory or include file rebuilds once after the install**, for
  `ofx build` and for `ofx dfx build` (in the DFX key a changed file rebuilds the static part and every module). On
  the bench this is rv_soc / rv_mul / rv_big (main.hex); of the examples rv_pr (flat and DFX). The netlist and FASM
  do not change by that rebuild. Projects without such files keep their key (blinky_a50, axi_xbar, vhdl_blinky).
- Not covered: `include <...>`; names built by concatenation, `$sformatf` or macros; a literal split over lines.
- Also in the batch: the MUL lockstep takes yosys, plugins and Icarus from `--prefix` and writes to `--out`
  (smallfix-ls); build_openxc7 names the yosys step that failed; dq_bench compares resolved paths; a DFX candidate
  selection regression case (flow/dfx_select_test.py, cli stage).

## Regression (rel55 worker; build/rel55/NOTE.txt, logs under build/rel55/logs/)

Branch `rel55` = master 93bb442 + the ten commits above by `git cherry-pick -x`, in the order holdx-ofx, smallfix-ls,
smallfix 5aed655 .. 5a642c8. No conflict; every file the smallfix / smallfix-ls commits touch is byte-identical to
the worker's own resolution on `smallfix-trial`, and flow/dsp_mul_lockstep.py keeps `defaults.auto_mapping` with
`--prefix` / `--out`.

Test install from this tree into the reused build/holdrel prefix / cache (install.sh --jobs 4, 338 s, rc 0): nextpnr
rebuilt with 54 patches (sha256 21b2d03a, contains `hold-fix-search`), chipdbs the pinned four (742df034, 333a4969,
3263315d, 795bcabe), yosys plugins cached (fee355fb / a25b0692 / fa6b1934 / f2c44071), BUILD-INFO lists 0050-0054.

`install/release_regress.sh --run`, all ten stages, fresh work directory (build/rel55/logs/regress_A.log; the log
head prints DSP_OLD_REV 617ab84, CTL2D_OLD_REV c2ae518 = parent of master's ctl2d commit, GATE_OLD_REV aae95d8 =
parent of master's gate commit): **10 / 10 stages PASS, 145 PASS / 0 FAIL**. The first nine stages ran with
`OFX_MAX_NEXTPNR=2`; stage revalidate was stopped while it starved in npwait (other workers held the machine-wide
nextpnr count) and re-run alone in the same work directory with `OFX_MAX_NEXTPNR=4`, for scheduling reasons only (no
code or prefix change; logs/regress_A_revalidate.log). rv_pr: first run exit 0 after 3641 s, re-run exit 0 after
264 s.

| stage | result | PASS | FAIL |
|---|---|---|---|
| series | PASS (nextpnr 54 patches -> tree 9052081b = TREE; yosys 1113fe7d unchanged) | 3 | 0 |
| noop | PASS | 1 | 0 |
| defaults | PASS: defaults_noop 48; ctl2d_regress 10 / 10, case (a) "yosys runs 0, key changes 0" (its project names no files, so the new build-key parts do not move it); synth_gate 6 / 6, case (iv) "key changed (1), netlist 5d8e88667a9b -> 5d8e88667a9b, mapping depth" | 64 | 0 |
| ofx | PASS | 7 | 0 |
| cli | PASS (48, incl. dfx_select_unit and the four DFX examples) | 48 | 0 |
| identity | PASS | 5 | 0 |
| dsp | PASS: 29 corner cases; MUL lockstep called with `--prefix .../holdrel/prefix --out .../dsp/lockstep`, why.txt on the dsp_pipeline-on side "timing mapping 4.96 ns, depth mapping 5.81 ns (rv_mul) / 5.84 ns (rv_big): the timing mapping is kept", 300000 cycles 0 mismatches, 1769 products = Python; rebuild test | 3 | 0 |
| smoke | PASS | 9 | 0 |
| smoke_rvpr | PASS | 5 | 0 |
| revalidate | PASS (re-run: rv_pr, rv_b, rv_c, rv2, rv_ppa, rv_ppt, rv_m exit 0) | 0 | 0 |

Pre-install checks with the TEST prefix (build/rel55/logs/post.log, repro.log; recipes of the rel54 identity table:
16 hex = sha256 of the whole FASM, 12 hex = sha256 of the FASM without `#` lines):

| check | expected | found |
|---|---|---|
| nextpnr options off, rv_soc s1 (release command line) | bb4b11c63ad8 | bb4b11c63ad8 |
| nextpnr options off, bram s1 | 1db343632b1e | 1db343632b1e |
| nextpnr options off, rv_mul s2 | f44947f6d7e9 | f44947f6d7e9 |
| bram s1, `-o hold-model -o hold-fix -o hold-fix-search` (x54 run) | b0e6d4790b5e, 0 left | b0e6d4790b5e, 0 left |
| `ofx build` rv_soc (timing kept) | 893e536b9aa574f8 | 893e536b9aa574f8 |
| `ofx build` bram (depth kept) | 7f56fd5adaa8 | 7f56fd5adaa8 |
| `ofx build` rv_mul (timing kept) | 41e9425d5bb7e5f1 | 41e9425d5bb7e5f1 |
| `ofx build` hft_tick (stock) | 3053d97f3857 | 3053d97f3857 |

- Rebuild once (rv_soc, one project directory): built by a master 93bb442 repo copy (2 yosys runs, FASM
  893e536b9aa574f8), then by rel55: "inputs changed since the last build: clean", 2 yosys runs, the same FASM; again
  with rel55: 0 yosys runs, the same FASM. (The netlist sha256 in synth_auto.txt differs between the two repo copies,
  08ff76d6 vs 84e29fe0; the FASM does not.)
- Build-key reproducers (copies of build/smallfix's scripts): memory file named through a parameter, `ofx build`:
  master leaves the bitstream STALE after a rom.hex edit and after an include edit (0 yosys runs, frames a1ea0492
  kept, fresh 44344e38 / 62a3462a); rel55 rebuilds ("inputs changed") to the fresh frames, REBUILT both.
  rv_pr `ofx dfx build` with main.hex (named through MEM_INIT) edited: master 0 yosys runs, frames b4dc603d kept
  (STALE); rel55 "inputs changed", 3 yosys runs, frames f8a8faba = a fresh build of the edited state. Keys with
  master's ofx/ vs rel55's ofx/ in one repo copy: blinky_a50, axi_xbar, vhdl_blinky SAME.
- hold_fix through ofx (TEST prefix): the nextpnr command line carries `-o hold-fix-search`; qor_bram at 7 ns rc 0,
  0 hold violations left; qor_rv_soc at 8 ns (timing mapping kept) rc 0, 0 left.
- The three DFX stages pass; rv_pr-type DFX projects (sources that name a memory file) rebuild once after the install.
- Every 5 ns / 4 ns identity build exits 1 for its missed clock only (no other ERROR line), as the references did.
- Not run here: Vivado; the live install (review item 37 i).

## Rollback

Remove `install/patches/nextpnr/0054-*.patch`, restore `install/patches/nextpnr/TREE` to e9baaecf and revert the
two lines in ofx/defaults.py (hold_fix_search_args / needle and their use in plan); rerun install/install.sh.

## INSTALLED 2026-11-24

Review item 49 = INSTALL. The branch was rebased onto 14cc4c3 (import tools only) before the merge; master is now
677ef1c (diff of the rebased branch = diff 93bb442..14cc4c3; TREE 9052081b). Live install by the coordinator, rc 0
(build/rel55/inst55.sh, log build/rel55/logs/install_live.log): nextpnr-himbaechel 4c9e310f2b34 -> bdc7e58065bd
(contains `hold-fix-search`; BUILD-INFO lists 0050-0054), bbasm unchanged, the four chipdbs and every yosys plugin
and marker byte-identical (build/rel55/sha_before.txt / sha_after.txt); options off at binary level rv_soc s1
bb4b11c63ad8, bram s1 1db343632b1e, rv_mul s2 f44947f6d7e9, all equal. Install window (live chipdbs regenerated;
their inodes were swapped first, so running jobs kept the old files): 08:34:59 - 08:43:15 (WSL clock). Rollback
copy build/rel55/rollback_0053/.

Post-install checks on the live setup (rel55 worker): `git archive master` tree linked to ~/ofx-test/prefix, plus a
`git archive 14cc4c3` tree for the previous master, install.sh not run, `OFX_MAX_NEXTPNR=4`
(build/rel55/scripts/live55.sh, log build/rel55/logs/live55.log; the hash recipes of the Regression section):

| check | expected | found |
|---|---|---|
| bram s1, release command line, `-o hold-model -o hold-fix -o hold-fix-search` | b0e6d4790b5e, 0 left | b0e6d4790b5e, `Hold-fix verdict: 0 hold violation(s) remain.` |
| `ofx build` rv_soc (timing kept) | 893e536b9aa574f8 | 893e536b9aa574f8 |
| `ofx build` bram (depth kept) | 7f56fd5adaa8 | 7f56fd5adaa8 |
| `ofx build` rv_mul (timing kept) | 41e9425d5bb7e5f1 | 41e9425d5bb7e5f1 |
| `ofx build` hft_tick (stock) | 3053d97f3857 | 3053d97f3857 |
| rv_soc from a build dir of the previous master 14cc4c3 | "inputs changed" once, then 0 yosys runs | first master build: "inputs changed since the last build", 2 yosys runs, same FASM; second: 0 yosys runs, same FASM |
| rv_mul from a build dir of 14cc4c3 | "inputs changed" once | "inputs changed since the last build", 2 yosys runs, same FASM |
| qor_bram at 7 ns, `hold_fix = true` | rc 0, 0 left, `-o hold-fix-search`, FASM bc15d1408028 | rc 0, 0 left, `-o hold-fix-search` on the nextpnr line, bc15d1408028 |
| examples/blinky_a50 | rc 0 | rc 0 |
| live prefix re-hash against sha_after.txt | identical | identical (13 files; build/rel55/sha_after_checks.txt) |

The 5 ns / 4 ns builds exit 1 for their missed clock only (no other ERROR line), as their references did.
