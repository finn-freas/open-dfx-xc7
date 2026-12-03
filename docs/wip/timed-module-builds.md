# Timed module builds with automatic partition pins: a NEGATIVE result (closed)

Two pre-registered experiments failed (below); timed module builds in this form are closed. The code is NOT on
master: it stays on branch `dfxtime` (commit 92b7324 and the build_pr_native / partpin_assign / module_budgets
parts of 752776e). This page records what was tried and measured.

With automatic partition pins (build_pr_native designs with `"partpins": "auto"`, e.g. rv_ppt) a module is placed in
a proxy build (`<rm>_p`): the module plus a BEL-fixed LUT1 beside each partition pin standing in for the static
side, and only routed against the real static afterwards (`<rm>_n`, the module placement replayed). The LUT1 proxies
are constants, so the proxy build has no timed path ("No Fmax available") and a combinational module is placed by
wirelength alone; on rv_ppt-rot the boundary path through the module is the design's worst path on every seed
(dfxpath). The anchor flow (rv_pr) is not affected: its module build already places the module with the locked
static design present, every boundary path timed.

## Mechanism tried (branch dfxtime only)

- `flow/module_budgets.py FORM static_pp.json OUT.json --reports R... [--worst R] --clock CLK`: per partition pin
  the static side's measured delay from assembled builds of the same static (report.json with the paths of the
  timing-report patch: Fi = the static part of the worst reported path up to an input pin, Fo = from an output pin
  to the static endpoint; a crossing routing arc split by tile distance to the pin) and the module's budget:
  - `half`: every proxy path may take half the period;
  - `prop`: the module's share of the worst crossing path of `--worst` (static / module split) times the period;
  - `static` ("static-measured"): per pin, period - Fi(i) - Fo(j); nextpnr takes one exception per cell, so the side
    whose measured delays spread more gets per-pin values and the other side enters with its largest value.
  The proxy's own clock-to-out and setup (median of the reports) are added.
- `partpin_assign.py proxy ... --timed-budgets OUT.json`: the proxies become FDREs on the lane's flip-flop bel (same
  tile and lane as the LUT1) and every budget a `set_max_delay -from` / `-to [get_cells px_<port>_<bit>]`.
- build_pr_native: `CONFIG["timed_proxy"] = {"<rm>": "<budgets.json>"}` (per design dict): that module's proxy build
  uses `pp_proxy_timed_<rm>.v/.xdc` and `--timing-allow-fail` (a budget may be missed); every other module and every
  other step unchanged.

## Measurement (2026-11-24, pre-registered in build/dfxtime/PREREG.txt)

rv_ppt (the dfxpath recipe: build_pr_native rv_ppt + static_try_unfixed, the release variant of `ofx dfx build`),
nextpnr = release 0001-0053 + timing-report patch (`--report-paths 400`), seeds 1-3, the timed option on `rot` only,
budgets from the same seed's unchanged builds (xor_n, andn_n, add_n, rot_n). The unchanged flow rebuilt from scratch
is byte-identical to the dfxpath trees on all four module builds (deterministic), so the spread is the range over
seeds: 6.100 .. 7.369 ns = 1.269 ns.

Metric: module-side delay of the worst boundary-crossing path of rot_n (nextpnr timer, dfxpath analyze.py split).

| seed | unchanged | half | prop | static |
|---|---|---|---|---|
| 1 | 7.369 | 4.870 (-2.499) | 6.003 (-1.366) | 7.324 (-0.045) |
| 2 | 7.170 | 6.318 (-0.852) | 5.623 (-1.547) | 6.559 (-0.611) |
| 3 | 6.100 | 6.055 (-0.045) | 5.847 (-0.253) | 6.184 (+0.084) |

PASS needed a drop above 1.269 ns on every seed of rv_ppt-rot AND rv_pr-rot. No form passes: `prop` drops by more on
seeds 1 and 2, not on 3; `half` on seed 1 only; `static` on none. rv_pr-rot is not changed by the option (its module
build is not a proxy build), so its module-side delay cannot fall: the criterion as registered fails there for every
form. VERDICT: FAIL (all three forms). No default change.

Checks on every changed build: xor_n, andn_n, add_n byte-identical (.frames) to the unchanged flow (9 / 9 trees);
pr_check of every module pair passes (10 / 10 per tree), greybox pairs as in the unchanged flow; region2v check of
rot_n (the module recovered from the bitstream against the rot RTL, as `ofx dfx verify` runs it): PASS, 9 / 9.

Not the registered metric, recorded as an observation only: nextpnr's Fmax of the rot configuration rises on every
seed with every form (unchanged 112.68 / 100.62 / 111.82 MHz; half 117.18 / 116.86 / 113.03; prop 117.18 / 113.87 /
115.85; static 117.18 / 113.34 / 121.32) and the worst crossing path's slack improves on every seed and form: the
timed placement moves the module's long paths onto pin pairs with less static delay rather than shortening the
module part itself, which the registered metric does not see. A follow-up would have to pre-register Fmax (or the
crossing slack) as the metric before measuring it again, on fresh seeds.

## Second and last experiment: Fmax of the assembled design (build/dfxtime/PREREG2.txt)

Origin: a NEW hypothesis taken from the observation above, i.e. made after the first registration had failed; seeds
1-3 were the discovery set and excluded. Written before any build; the last experiment on this form (a fail closes
timed module builds in this form). Form prop only; rv_ppt-rot and rv_ppx-rot (rv_ppt with its partition pins from
designs/dfx_rv/partpin_example.xdc); seeds 4-8; metric: Fmax of u_bridge.clk of the assembled rot configuration
(rot_n, static + module routed, no budgets; the same replay.xdc in both arms), measured on our timer only. Rule:
paired on (design, seed), mean > 0, paired t >= 2 over the 10 pairs, no pair below 0.98 x its base; shallow modules
byte-identical; checks pass. Code pinned at the step-2 commit (worktree wt4).

| design | seed | base MHz | prop MHz | prop / base |
|---|---|---|---|---|
| rv_ppt | 4 | 111.22 | 115.67 | 1.040 |
| rv_ppt | 5 | 115.33 | 114.98 | 0.997 |
| rv_ppx | 4 | 110.36 | 106.24 | **0.963** |
| rv_ppx | 5 | 113.93 | 112.99 | 0.992 |

VERDICT: FAIL. rv_ppx seed 4 falls 3.7 % below its base, outside the registered 2 % bound, so no outcome of the other
six pairs could pass; they were not built (stopped to save machine time). Over the four pairs built: mean -0.24 MHz,
paired t -0.14. Checks on the four changed builds: shallow xor / andn / add byte-identical, pr_check 10 / 10,
region2v PASS. Timed module builds in this form are CLOSED; the option stays opt-in code on the branch, unmerged.
The seed 1-3 Fmax rise did not carry over to fresh seeds.
