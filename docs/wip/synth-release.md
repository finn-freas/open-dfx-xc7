# WIP: synthesis correctness release (synrel agent, 2026-11-15)

Task (coordinator): land the DSP synthesis fixes as one release behind the full release regression. Scope, in order:
(1) the pre-adder miscompile of the SHIPPED default (case preadd_shared) + the DSP clock-polarity draft, (2) drafts
0004 / 0005 (dsp-init under dsp_pipeline, the two -pipeline guards), (3) the dsp_pipeline gate in ofx (the option
stays OFF by default), (4) docs/drafts/ofx-rtl-root.patch, (5) full release regression on fresh dirs. Out of scope:
synth_depth "timing" as default, dsp_pipeline on, placement / router changes. Coordinator change mid-task: do NOT
switch the installed toolchain; everything is built and tested on an own prefix; the install is one command (below),
run only after an independent review.

## State (keep current)
- [x] setup: worktree build/synrel/wt (branch `synrel` from master 5e88810; `build` -> the main build/,
  every other entry of the main toolchain/ linked the same way (openxc7, bambu, ...: the first regression attempt
  failed its noop stage without toolchain/openxc7 and was stopped and restarted on a fresh work dir); never
  `git add -A` there: `build` is an untracked symlink), own prefix
  build/synrel/prefix + cache build/synrel/cache (byte copies of ~/ofx-test/prefix and ~/ofx-test/cache, env.sh
  rewritten), yosys source build/synrel/yosys (clone of build/src/yosys-dq; branch `q` = 3718f7f13 + install series
  0001-0007, branch `d` = 3718f7f13 + yosys-dsp-init 0001-0003).
- [x] patches (section "What changes"); plugins built into the own prefix (`install.sh --steps yosys`, TREE check PASS)
- [x] reproducers BEFORE (installed plugins of release 0047): 6 of 30 cases FAIL (table below)
- [x] reproducers AFTER, the failing cases + the new clock-edge cases: 7 / 7 PASS (table below)
- [x] reproducers AFTER, all 30 cases: 29 PASS, wide_const FAIL by the check's own rule (strict proof undecided;
  simulation equal, no register moved any more, bmc clean for cycles 0-1 only); section "wide_const"
- [x] no-op, default path: yosys JSON old plugins = new plugins on 260 / 260 designs (20 with DSP48E1); dsp_pipeline
  path: old qor plugin (0001 only) = new (0001-0007) on 24 / 24 (20 with DSP48E1, incl. rv_mul, rv_big, fir)
- [x] first full regression (2026-11-15, worktree 219915d, log build/synrel/logs/regress_all.log): install, series,
  noop, defaults, ofx, smoke, smoke_rvpr, identity PASS; cli FAIL (vhdl_blinky_equiv_synth, the rtl-root bug fixed by
  the equiv commit below); revalidate cut off by the session end at its last design (rv_m). Not usable as the release
  verdict (the tree changed during the run). Its work dir moved to build/synrel/regress_cut1115.
- [x] rebase (2026-11-19): `synrel` rebased onto master d02d855, then again onto master 5fc4b7d (no file in common
  with master's new commits; trial merges of synrel into master in a scratch worktree were clean both times); the
  pre-rebase head is kept as branch `synrel-pre-rebase-90f9234`
- [x] release regression on the rebased head a671834: 2026-11-19 02:13-03:36, tmux, OFX_MAX_NEXTPNR=2, log
  build/synrel/logs/regress_rel1119b.log: all 10 stages PASS (cli 47 PASS / 0 FAIL); work dir moved to
  build/synrel/regress_rel1119b. (Attempt 01:07, log regress_rel1119.log, was killed in noop when the agent's shell
  was reaped: run regressions in tmux inside WSL.)
- [x] independent review (evidence build/review_synrel/): SAFE WITH LISTED FIXES; the fixes, 2026-11-19, section
  "Review fixes": d07c15c (rtl root keeps the old include / $readmemh resolution), 46c0339 (DFX builds use
  xilinx_dsp_init; warnings where the stock pass still runs), 07b0b04 (markers with sha256), f3aafaf (SIM-ONLY
  status), this note. Scratch and evidence: build/synrel/fix/.
- [ ] release regression on f3aafaf (fresh work dir build/synrel/regress). Run fix1119 (09:57, log
  build/synrel/logs/regress_fix1119.log): install PASS (markers written), series PASS, then stopped by hand in noop:
  a disk cleanup at ~10:04 (the coordinator's, not this branch) deleted the noop references (build/nextpnr-build/{ofx,
  stock,partpin3,timrep} binaries, *.json > 5 MB older than 7 days under build/patched and build/gap, e.g.
  build/patched/baseline/rv_soc_stock, build/patched/*_native); another agent restores them. A noop / identity /
  smoke / revalidate failure before that restore is the environment, not these fixes. Run fix1119b (10:06, log
  regress_fix1119b.log): stages defaults ofx cli only; result (10:06-10:22, rc 1): ofx PASS, cli PASS (47 PASS / 0 FAIL), defaults FAIL 32 / 40: every
  check of the fixes PASS (gate, init marker, DFX script, dsp_check 7 / 7, equiv self-test, yosys no-op and
  synth_depth checks on blinky / rv_soc / fir); the 8 FAIL are the nextpnr checks on blinky and rv_soc that place
  the recorded netlists build/patched/baseline/{blinky,rv_soc}_stock/*.json, deleted by the cleanup (fir, whose
  recorded netlist is under build/qor, PASS). Still owed after the restore: the
  full 10-stage run (noop, smoke, smoke_rvpr, identity, revalidate never ran on f3aafaf).
- [ ] master moved since the rebase (5fc4b7d -> 498e505: three docs/wip commits, critical-tail.md and
  slicem-density.md, no file of this branch): `git -C build/synrel/wt rebase master` before the install, else the
  install command's `--ff-only` refuses.

- [x] second independent review (evidence build/review_synrel2b/): HIGH stale cached build after the install, MEDIUM
  the same for DFX, three LOW; fixed on branch `synrel-fix2` (worktree build/synrel/fix2/wt, one commit per finding),
  section "Review fixes, round 2"; release note text corrected (projects rebuild by themselves after the install).
- [ ] release regression on the `synrel-fix2` head (coordinator)

### Resume (exact commands)
```bash
cd ~/open-dfx-xc7 && git log --oneline -1 master && git -C build/synrel/wt log --oneline -9
# if master moved: git -C build/synrel/wt rebase master   (check `git -C build/synrel/wt status` first)
cd ~/open-dfx-xc7/build/synrel && mv regress regress_<previous tag>
tmux new -d -s synfix 'OFX_MAX_NEXTPNR=2 bash /home/finnf/open-dfx-xc7/build/synrel/tools/regress.sh fix1119 "install series noop defaults ofx cli smoke smoke_rvpr identity revalidate"'
grep -E "^== [a-z_]+: |^FAIL|REGRESS_" ~/open-dfx-xc7/build/synrel/logs/regress_fix1119.log
```
OFX_MAX_NEXTPNR is a MACHINE-WIDE gate (ofx/npwait.sh, revalidate.sh count every nextpnr), so with other agents'
nextpnr running the stages wait. rel1119b (2 slots) took 1 h 23 min for all 10 stages.
regress_cut1115 (3.7 GB), regress_cut1119 and regress_rel1119b (4.0 GB) can be deleted once fix1119 passes.

## What changes
yosys (install/patches/yosys, TREE 45078a66 -> 277985f1; the plugin `xilinx_dsp_qor.so`, used only with
`[build] dsp_pipeline`):
- 0004 = docs/drafts/yosys-dsp-pipeline-default/0004 (the dsp-init fix in the qor source; line-neutral)
- 0005 = draft 0005 (-pipeline register move: no constant-1 leaf, no PREG packing into an IS_CLK_INVERTED DSP)
- 0006 = draft 0006 = docs/drafts/yosys-xilinx-dsp-preadd-reg.patch (pre-adder only when its AD register is private)
- 0007 = docs/drafts/yosys-xilinx-dsp-clk-polarity.patch rebased onto 0001-0006 (xilinx_dsp.pmg and
  xilinx_dsp_CREG.pmg as drafted; xilinx_dsp_cascade.pmg rewritten: the edge comparison is a match-time filter against
  the previous DSP of the chain, `std::get<0>(chain.back())`, and the index-time select stays as
  `param(ff, \CLK_POLARITY).is_fully_def()`, so no NEW_ID line of the generated matcher moves; a first version that
  dropped the select moved them by one line, checked on the generated `_pm.h` and redone)
0004-0006 are byte-identical to the drafts (`cmp`).

yosys, DEFAULT path (install/patches/yosys-dsp-init, the plugin `xilinx_dsp_init.so` every `ofx build` uses today):
- 0002 = the pre-adder fix (same text as 0006), 0003 = the clock-edge fix (same pmg text as 0007). Only .pmg files;
  xilinx_dsp.cc untouched, NEW_ID lines of both generated cascade matchers unchanged (grep -n NEW_ID, old vs new).
- install.sh: stamp key already hashes yosys-dsp-init, so both plugins rebuild; writes the markers
  `xilinx_dsp_qor.default-safe` and `xilinx_dsp_init.default-safe` (first word: the plugin's sha256; 07b0b04).

ofx: `[build] dsp_pipeline` stays `false`. `plan()` raises DefaultsError for `dsp_pipeline = true` unless
`xilinx_dsp_qor.default-safe` holds the sha256 of the `xilinx_dsp_qor.so` present (an older install: the old plugin
miscompiles). ofx/cli.py: docs/drafts/ofx-rtl-root.patch (`--rtl-root` = deepest directory holding every source),
with the fallback of d07c15c (section "Review fixes").

Checks: flow/dsp_pipeline_check.py uses this tree's ofx/defaults.py (was: the ee3c0c2 copy of flow/dq_bench.py),
`--prefix` / `--out`, four new cases (clkpol_inv, clkpol_neg_inv, clkpol_rise = docs/drafts/
yosys-xilinx-dsp-clk-polarity/dsp_clkpol.v with fixed parameters; xneg_inv = designs/xdc/x_neg_dsp without keep), and
an undecided strict proof is followed by ABC bmc3 (16 cycles), reported as `bounded<N>`; since f3aafaf such a case
is SIM-ONLY, never PASS (no bounded pass rule anywhere). install/defaults_noop.py (regression stage defaults):
`check_dsp_pipeline_gate` (dsp_pipeline refused without the marker and with a wrong sha256, accepted with the
install's, default off; xilinx_dsp_init warned without / with a wrong marker), `check_dfx_dsp_script` (DFX script =
ofx build's dsp_init script) and `dsp_check` (flow/dsp_pipeline_check.py on preadd_shared, xneg_inv, clkpol_inv,
clkpol_neg_inv, clkpol_rise, inv_dsp, init1_slice, every case one PASS line; SIM-ONLY counts as not passing); the
strict-equivalence self-test (flow/equiv_seq_check.py) was already in that stage.

## Reproducers, before (installed release-0047 plugins) and after (own prefix)
`python3 flow/dsp_pipeline_check.py --prefix ~/ofx-test/prefix --out build/synrel/check_before` (30 cases; "off" =
today's default path `xilinx_dsp_init`, "on" = dsp_pipeline). After: `--prefix build/synrel/prefix --out
build/synrel/check_after_key --cases <the 7>`.
| case | before | after |
|---|---|---|
| preadd_shared (DEFAULT path) | FAIL: RTL vs off differs (sample 12: 0001 vs 0000), RTL vs on differs | PASS: sim RTL = off = on, netlists identical |
| xneg_inv (DEFAULT path; x_neg_dsp without keep) | FAIL: RTL vs off differs (sample 10), RTL vs on differs | PASS |
| clkpol_inv (DEFAULT path) | FAIL: RTL vs off differs from the first edge (registers absorbed into IS_CLK_INVERTED DSPs) | PASS: no register absorbed |
| clkpol_neg_inv | PASS (nothing absorbed) | PASS, falling-edge A / C / P registers now absorbed into the inverted-clock DSPs (AREG, CREG, MREG), sim = RTL |
| clkpol_rise | PASS | PASS, same absorption as before (AREG, CREG, MREG) |
| inv_dsp (dsp_pipeline) | FAIL: sim off != on, RTL != on (moved register in PREG of an inverted DSP) | PASS: sim equal, strict proof PROVEN, register stays in the fabric |
| init1_slice (dsp_pipeline) | FAIL: on does not synthesize (assert) | PASS, netlists identical |
| wide_const (dsp_pipeline) | FAIL: sim off != on at power-up (sample -1), strict proof FAILED (cex cycle 0) | sim RTL = off = on (3001 samples incl. power-up), no register moved (`moved 0`), strict proof UNDECIDED, bmc3 clean cycles 0-1: SIM-ONLY, not a PASS (see "wide_const") |
The other 22 cases PASS before and after (identical netlists or PROVEN; full after run build/synrel/check_after,
`python3 flow/dsp_pipeline_check.py --prefix build/synrel/prefix --out build/synrel/check_after`).

## rtl-root and `ofx check equiv` (found by the regression)
Stage cli of the first full run: `vhdl_blinky_equiv_synth` FAIL (`equiv: yosys elab_gold failed`, `File
vhdl_vhdl_blinky_598acc4fca3b7ddb.v not found`): with --rtl-root the synthesis log holds source names relative to the
rtl root, and flow/equiv.py elaborated the gold side in the repository root (its `--cwd` default). Every
`ofx check equiv --from synth` (Verilog too) breaks the same way. Fix 90f9234: cmd_check_equiv passes the same rtl
root as `--cwd`. Before / after on a copy of the regression's cli tree with the very build of that run
(build/synrel/eqtest, log build/synrel/logs/eqtest.log): before = the regression's FAIL, after `equiv: 1 of 1 proven`,
power-up values 28 bits equal, negative control detected. The cli and ofx stages are run again on the fixed tree.
Not changed (left as drafted): the rtl root is not part of ofx's build key, so a project built before the upgrade keeps
its cached absolute-path netlist until an input changes.

## wide_const (not proven)
The bug (issue 2 of docs/wip/dsp-pipeline-default.md: a register moved behind an adder tree with a constant-1 leaf
powers up to the constant) is gone: 0005 refuses that move (`moved 0` in the after run), the simulations of RTL, off
and on are equal from power-up on (the power-up sample does not depend on the inputs, so sample -1 covers cycle 0
completely), and bmc3 on the strict miter is clean for cycles 0 and 1. The remaining off / on difference is the input
register merge (off: 96 FDRE, on: 64 FDRE + AREG/BREG = 1 on all 4 DSPs; slightly different sign-extension glue,
INV 8 vs 6, LUT2 47 vs 49), so the miter compares two 33x33 multiplier structures, which SAT does not close: dprove +
300 s pdr UNDECIDED, bmc3 stuck in frame 2 (900 s), and in build/synrel/wc_try (900 s each) `scorr -F 4` (126
latches left), `&scorr -F 4`, `lcorr` + dprove, `ind -F 12`: all undecided. The same status as the dq agent's
(simulation equal, strict proof undecided). It is not in the regression's DSP cases (install/defaults_noop.py) for that
reason; it is the only one of the 30 cases that does not pass flow/dsp_pipeline_check.py, which reports it as
SIM-ONLY (since f3aafaf; before, FAIL by the bounded rule). It concerns dsp_pipeline only (off by default).

## Review fixes (2026-11-19; review evidence build/review_synrel/, fix evidence build/synrel/fix/)
1. d07c15c, rtl root (MEDIUM). yosys looks up an `include or $readmemh / $readmemb file in its working directory
   first, so running it in the rtl root changed which file is found (reviewer's rr/sib: rtl/b/sub.v includes params.vh,
   rtl/params.vh and rtl/b/params.vh both exist: 6 flip-flops instead of 26; a $readmemh path relative to the
   repository, like designs/rv_soc's MEM_INIT, did not open). flow/build_openxc7.py now keeps the rtl root only when
   the frontend elaborates the same design there: no `include / $readmem in the sources = nothing looked up; else
   read + hierarchy run both ways (rtl root, relative names / old directory, absolute names) and the RTLIL must be
   equal with the source paths mapped (logs in <impl>/rtl_root_check). Otherwise yosys reads the absolute paths in the
   old directory and ofx prints `rtl root ...: ...; yosys reads the sources by their absolute paths in ... instead`.
   <impl>/yosys.cwd records the directory; `ofx check equiv` elaborates the gold side there. Cost: two frontend runs
   per yosys stage, only for sources with `include / $readmem. Proof (fix/cases.sh, master 498e505 / head a671834 /
   fix, same project path): sib 26 / 6 / 26 FF, JSON fix = master; memroot ($readmemh "designs/rv_soc/fw/main.hex")
   master builds, head fails, fix = master; sib_ok and incsub (include + memory file in sub directories) keep the rtl
   root, JSON fix = head; determinism (fix/det, two locations, incsub + sib_ok): JSON, fasm, frames identical; bench
   netlists (fix/bench_net.sh: flow/ofx_netlist.py, head vs fix): rv_big, rv_mul, hft_tick identical, rv_soc and bram
   identical but for the ofx checkout path in the src attribute of ofx/synth_depth/lut_flat200.v; rv_soc / rv_big /
   rv_mul ran the check ($readmemh) and kept the rtl root; `ofx check equiv --from synth` proven on sib (fallback),
   incsub, memroot.
2. 46c0339, DFX and the stock pass (MEDIUM). flow/build_pr_native.py ran plain synth_xilinx (stock xilinx_dsp) for the
   static design and every RM. With xilinx_dsp_init.so in the toolchain its synth_xilinx() now loads it and runs
   map_dsp with xilinx_dsp_init, the script of `ofx build` with dsp_init (defaults_noop check_dfx_dsp_script: equal);
   `ofx dfx build` keys on it. Proof: reviewer's plain.py cases through that script (fix/dfx_plain.py, static and RM
   flags): stock 4 / 4 RTL != netlist, with the plugin 8 / 8 EQUAL; rv_pr (router, xor andn) static + RM JSON and all
   .frames identical to head; DFX project with DSP RMs (fix/cases/dfxdsp2: plain multiplier RM, region with
   DSP48_X0Y40:X0Y59): dfx build PASS, dfx verify 10 PASS / 0 FAIL; fix/cases/dfxdsp (pre-adder multiplier RM): build
   PASS, verify 8 PASS / 2 FAIL, the same 2 FAIL with head's stock synthesis (region2v of that DSP: undriven=123), a
   region2v limit unrelated to the change. A WARNING line names the miscompile wherever the stock pass still runs:
   dsp_init = false, an install without xilinx_dsp_init.so, a non-release toolchain, a DFX build without the plugin.
3. 07b0b04, markers (LOW). install.sh writes xilinx_dsp_qor.default-safe and xilinx_dsp_init.default-safe with the
   plugin's sha256 (also on a cached plugin step); dsp_pipeline is refused unless the qor plugin matches its marker;
   an xilinx_dsp_init.so without a marker (release 0047) or with another sha256 gets a WARNING line (also in `ofx dfx
   build`). Proof: defaults_noop check_dsp_pipeline_gate on build/synrel/prefix after `install.sh --steps yosys`
   (fix/gate): refused without / with a wrong sha256, accepted with the install's; init warned without / wrong, not
   with the install's; the prefix's markers match.
4. f3aafaf, SIM-ONLY (LOW). flow/dsp_pipeline_check.py reports PASS / SIM-ONLY / FAIL per case and in its last line;
   an undecided strict proof (bounded<N> or not) is SIM-ONLY, exit 0 only when all PASS; defaults_noop counts only
   PASS. Proof: fix/chk_reg.log (the regression's 7 cases) 7 PASS; fix/chk_my.log (reviewer's 10 cases) 10 PASS;
   fix/chk_wc.log wide_const: SIM-ONLY (sim EQUAL, strict proof undecided, bmc3 clean 2 of 16 frames),
   last line "== dsp_pipeline_check: SIM-ONLY (0 PASS, 1 SIM-ONLY: wide_const, 0 FAIL)", exit 1.

## Review fixes, round 2 (2026-11-19; review evidence build/review_synrel2b/, fix evidence build/synrel/fix2/)
Branch `synrel-fix2` on f9a4400, worktree build/synrel/fix2/wt; scratch build/synrel/fix2 (scripts/, logs/, own
prefixes pfx_new = build/synrel/prefix with a copied plugin dir, pfx_old = release 0047 with a copied plugin dir, the
switchable link pfx; code copies repo_master, repo_base = f9a4400, code_fix = the tested snapshot of this branch).
1. HIGH, stale cached build after the install. defaults.plan() records `plugin_sha256` (file name -> sha256 of every
   plugin the synthesis script loads); the plan is part of `ofx build`'s key (cli.py extra["defaults"]), so a build
   made with other plugin bytes is cleaned and rebuilt (synthesis and everything downstream), once. Sufficient for this
   release: its install changes only the yosys plugins (no nextpnr / prjxray patch changes; the chipdbs regenerate with
   the same sha256, checked by the install stage). An unreadable plugin is a DefaultsError, not a crash. Proof
   scripts/high1.sh (high1/summary.txt): the reviewer's scenario A at one checkout path and one prefix path. BASE
   (f9a4400 after master + 0047): no "inputs changed", the redo rewrites top.json with the fixed netlist, nextpnr /
   fasm2frames / xc7frames2bit skipped on the old files (the finding reproduced). FIX: `inputs changed since the last
   build: clean`, yosys twice (depth + redo), the old implementation files gone, nextpnr started (its npwait command
   line in high1/FIX_A2_after_install.nextpnr_cmd); the netlist simulates EQUAL to the RTL (A1, master + 0047: DIFFERS
   at sample 12, ADREG=1). A2 waited 900 s at the machine-wide nextpnr gate (two other nextpnr runs) and was stopped,
   so its implementation outputs were stood in by placeholders, as in the reviewer's item5b: no real bitstream of the
   rebuilt design was made. A3 (nothing changed): the same key as A2, no yosys run, nextpnr / fasm2frames /
   xc7frames2bit skipped, every file byte-unchanged. Location: scripts/key_loc.py (logs/key_loc.log): plugin_sha256
   equal from two checkout locations; the plans differ only in the checkout path, which was in the key before (the
   script names the plugins by absolute path).
2. MEDIUM, DFX. `ofx dfx build`'s key holds {"xilinx_dsp_init": sha256} instead of the constant name. Proof
   scripts/dfx2.sh (dfx2/summary.txt, the reviewer's DFX project): BASE (f9a4400), 0047 plugin then new prefix: no
   "inputs changed", static + RM netlists reused byte-for-byte, simulation DIFFERS; FIX: "inputs changed: clean",
   resynthesized, rm_pre and static EQUAL to the RTL (AREG=1, ADREG=0); a third build: same key, nothing resynthesized.
3. The reviewer's "also" (the redo rewriting top.json under skipped implementation outputs): cmd_build keeps the
   netlist when the synth_depth "auto" redo would synthesize what the directory already holds. <impl>/synth_redo.sha256
   records the sha256 of the redo's netlist; on a build with the same key whose top.json still has it, the redo is
   skipped (`[skip] yosys: <top>.json is that synthesis`), so top.json stays the netlist the implementation outputs were
   made from, and an unchanged rebuild runs no yosys at all. A fresh build (no top.json) takes the old path; the only
   new file is synth_redo.sha256. Proof: high1 A3 above; noop below (fix_again: no yosys run on any of the six
   designs, four of them with the redo, same netlist and nextpnr arguments).
4. LOW, install cached path. The yosys-plugins stamp holds the sha256 of the four plugins it built
   (`<key> xilinx_dsp_qor.so=<sha> ...`): the cached path (and its markers) only while the files still match, else the
   plugins are built again (an old-format stamp too: one rebuild). plugin_markers refuses a missing DSP plugin;
   defaults.plugin_marker reads an unreadable marker or plugin (a directory) as "stale". Proof scripts/low3.sh
   (logs/low3.log; the step's functions taken from install.sh, the compiler stood in by a copy of the new plugins):
   fresh: built, stamp with the sha256s; normal cached run: `[cached]`, markers written, ok; the reviewer's item3 C (old
   plugins copied over the installed ones): built again, markers ok for the new plugins; old-format stamp, a removed
   plugin, a symlink to the old plugin, a replaced asyncreg: built again; markers as directories (item3 I): stale,
   dsp_pipeline refused, warnings, no crash.
5. LOW, rtl-root check bypass. The check runs when a source holds the word "include", "readmem" or the token-paste
   operator. Proof scripts/low4.sh (logs/low4.log, the reviewer's item1.py cases): evade (`RM($read, memh)`) now falls
   back, simulation = master's; all 11 cases same as master; f9a4400 on evade: no check, DIFFERS
   (logs/low4_base.log). Cost: scripts/scan_trigger.sh (logs/scan_trigger.log) over designs/, examples/ and the bench
   sources build/qor/src: no source set newly checked (a first version without word boundaries caught "included" in a
   licence text and was narrowed).
6. LOW, flow/dsp_pipeline_check.py. A side's netlist is reused only when <side>/synth.key matches (yosys path, both
   scripts, source, sha256 of every plugin .so of the plugin dir); seq/ only for the same two netlists; cells_sim_inv.v
   is made on every run. A case needs the RTL trace at its expected sample count (2 * cycles + 1, plus the clk2
   samples; formula checked on the 30 recorded cases of build/synrel/check_after, logs/samples_recorded.log) and every
   comparison its synthesized sides allow; an empty trace is an error. Proof scripts/low5.sh (logs/low5.log): the
   reviewer's stale_out scenario (old plugins into the out dir of a new-plugin run) now FAIL (rtl_vs_off, rtl_vs_on;
   ADREG=1), as with a fresh dir; old plugin bytes at the same plugin path: FAIL; mutants (scripts/low5_mut.py): empty
   traces, traces one sample short, each missing comparison key: FAIL; complete: PASS.
No-op: scripts/noop.sh + noop_cmp.py (noop/summary.txt; noop/cmp2.txt is the final comparison): `ofx build --run` of
blinky_p5, bram_p5, hft_tick_p4, rv_soc_p5, rv_big_p5, rv_mul_p5 (build/qor/src sources, arty-a7-35t, release
defaults, new prefix), f9a4400 then this branch then this branch again, one checkout path, one project directory,
each stopped when its nextpnr process starts: 6 / 6 PASS: synthesized netlist byte-identical, nextpnr arguments and the
build_openxc7 command identical, ofx_defaults.json differs only by the added plugin_sha256, the key differs from
f9a4400's and is the same on the second run. (The first noop_cmp.py run read rv_big as different: the capture saw the
npwait wrapper on one side and the nextpnr binary it had exec'd on the other, same arguments; the comparison now
compares the arguments.) No nextpnr ran to its end, so no .frames / bitstream were compared.
Stage-defaults checks that touch these files (scripts/selfcheck.py on pfx_new, logs/selfcheck.log): 14 PASS / 0 FAIL
(dsp_pipeline gate, init marker, DFX script, all-off, equivalence self-test 12 / 12, dsp_pipeline_check on the 7
regression cases: 7 PASS). The full release regression on this head is not run here (coordinator).
Open: the key holds paths, not contents, of the yosys binary, nextpnr and the chipdbs (older than this branch; this
release changes none of them). GT designs (GTPE2 / PCIE) without block RAM: flow/gt_json_defaults.py may rewrite
top.json after the redo; then synth_redo.sha256 no longer matches and the redo runs on every rebuild as before (not
checked). Merging changes the key of every release project (a new field in the plan): each rebuilds once after the
merge and once more after the install.

### Release note text (synthesis correctness release)
Fixed: the DSP48E1 pre-adder miscompile (an AD register that also feeds other logic) and the clock-edge bug (a
register of the other edge packed into a DSP) on the default path of `ofx build` (xilinx_dsp_init, release install
with dsp_init on, the default) and in every `ofx dfx build` / flow/build_pr_native.py build whose toolchain has
xilinx_dsp_init.so; the dsp-init abort, the constant-1 power-up move, the PREG move into an inverted-clock DSP and
both bugs above under `[build] dsp_pipeline` (still off by default; refused unless the plugin matches its sha256
marker); netlists of `ofx build` no longer depend on where the project lives (rtl-root naming), except where an
`include / $readmemh would then read another file, where the build keeps the old resolution and says so.
Not fixed (the stock xilinx_dsp still runs, with a WARNING line): `ofx build` with `[build] dsp_init = false`, an
install without xilinx_dsp_init.so, a toolchain that is no ofx release (plain openXC7 flow), DFX builds on a toolchain
without xilinx_dsp_init.so; flow scripts outside ofx that call synth_xilinx directly (flow/build_pr.py, the old DFX
flow, qor_bench / gap_build / synth_area and other bench scripts) get no warning. `[build] dsp_init = false` concerns
`ofx build` only: `ofx dfx build` maps multipliers with xilinx_dsp_init whenever the toolchain has it, whatever
`[build] dsp_init` says (the fixed plugin, so safe; no warning there, none needed).
Projects built before the install: nothing to do by hand. `ofx build` keys on the sha256 of every yosys plugin its
script loads, `ofx dfx build` on the sha256 of xilinx_dsp_init.so: the first build of each project after the install
prints `inputs changed since the last build: clean ...` and synthesizes and implements it again, once (every release
project, DSP or not: the install replaces all four plugin files). Touching a source would not do it (the key hashes
contents, not times); deleting <project>/build/impl is not needed.
Known items: the `.bit` header written by xc7frames2bit embeds the absolute path of the build (older than this
branch, reviewer LOW): bitstreams of two locations differ in their header only, .frames are identical. The rtl-root
netlist still holds the ofx checkout path in one src attribute (ofx/synth_depth/lut_flat200.v). wide_const under
dsp_pipeline: simulation-only (strict proof undecided).

## No-op on real designs (build/synrel/tools/noop_syn.py)
Every design directory of build/qor/src (*_p5, hft_tick_p4), designs/{qor,gap,power,xdc,drc,timing}, blinky, rv_soc:
ofx's default script (this tree, synth_depth "auto" with its redo), once with the release-0047 plugins
(~/ofx-test/prefix), once with the new ones, the same yosys binary, the same relative source names.
- default path: 260 / 260 yosys JSON identical (creator line aside), 20 of them with DSP48E1 (fir_p5 / qor_fir 32,
  rv_mul_p5, rv_big_p5, qor_rv_big, gap dsp*, power pw_dsp*, x_neg_dsp (has keep), drc_dsp_nopipe); designs/rv_soc
  fails stand-alone on both sides ($readmemh path; covered by the regression's defaults stage). Summary
  build/synrel/noop_default/summary.json.
- dsp_pipeline path (`--dsp-pipeline`, 24 designs incl. the 20 with DSP48E1): 24 / 24 identical, i.e. 0004-0007 leave
  rv_mul, rv_big, fir unchanged under dsp_pipeline and the dq agent's speed results (+33.6 % / +23.8 %) still describe
  the fixed plugin. build/synrel/noop_pipe/summary.json.
- Not covered: the QoR-suite designs of build/src/suite (bgm, or1200, stereovision1, raygentop, vexriscv, diffeq2):
  they need flow/qor_suite.py's wrappers, which are not built in this tree (build/qor_suite missing).

## Install step (NOT run; only after the review passes, and only while no other agent's nextpnr / yosys / Vivado job runs)
The commits are on branch `synrel` (worktree build/synrel/wt), master is untouched: merging also changes `ofx build`
for everyone using the main tree (rtl-root naming; dsp_pipeline = true refused until the install). The install
rewrites the plugin .so files in place (a running yosys that loaded them can crash) and regenerates the chipdbs
(same sha256, checked by the install stage), hence no other job may run. One command, from the main tree:
```bash
cd ~/open-dfx-xc7 && ! pgrep -af "[n]extpnr|[y]osys|[v]ivado" && git merge --ff-only synrel && OFX_MAX_NEXTPNR=8 bash install/release_regress.sh --run --stages "install series" > build/synrel/logs/regress_inst.log 2>&1; tail -20 build/synrel/logs/regress_inst.log
```
(it stops, printing them, while any nextpnr / yosys / Vivado process runs; `--ff-only` fails if master moved after
the last rebase: then `git -C build/synrel/wt rebase master` and rerun the full regression above first; master's
moves since 5fc4b7d are docs/wip only, see State). Expected: install PASS with the four chipdb sha256 lines as before,
series PASS with `yosys: 7 patches ... tree 277985f1... = TREE`, the install stage's log (<work>/logs/install.log)
with `markers: <sha16>... xilinx_dsp_qor.so, <sha16>... xilinx_dsp_init.so`, and
`~/ofx-test/prefix/share/ofx/yosys-plugins/` holding `xilinx_dsp_qor.default-safe` and `xilinx_dsp_init.default-safe`,
each starting with `sha256sum` of its plugin. After it: `python3 flow/dsp_pipeline_check.py --out
build/synrel/check_installed` (default prefix = the installed one) must give the after table (wide_const SIM-ONLY).
Projects built before the install rebuild by themselves at their next `ofx build` / `ofx dfx build` (release note text;
section "Review fixes, round 2"). If the round-2 fixes are adopted, the branch to merge is `synrel-fix2` (or `synrel`
after it is fast-forwarded to it), not the `synrel` head f9a4400 of the command above.
