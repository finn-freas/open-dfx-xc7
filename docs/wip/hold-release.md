# WIP: hold-correct release candidate (hold agent, 2026-11-20)

> Release state: docs/wip/release-0050.md (holdrel). Two statements below were not true of the candidate d66d921c
> and are true only from nextpnr hold c8aed31b: the setup guard never fired (its WNS was -2147483 ns, fixed in
> 7a8e59bb), and a build with model residuals did not fail (nextpnr exited 0 after any fix, fixed in c8aed31b).

Scratch: `build/hold/` (NOTE.txt, hold-results.txt, scripts/, runs/, dump/, fimp/). nextpnr branch `hold` in
`build/hold/nextpnr` (base 6964d6a7 = release 0049), ofx branch `hold` in `build/hold/wt` (base master ee9c7c9).
Nothing installed, no default changed, `install/patches/` untouched.

## VERDICT (keep current)
NOT ready as a default; ready as an opt-in. On the four designs with valid faithful imports (bram, rv_big,
rv_mul, rv_soc x seeds 1-3) the model + fix makes every run hold-clean in Vivado (WHS +0.046..+0.098 ns, 0 failing
endpoints; release: 7 of 12 failing, down to -0.135) with Vivado Fmax unchanged to the ps on all 12 (WNS identical;
=12, +0, -0), faithful verdicts as the baselines (rv_mul s2 INVALID_FMAX in both, a Vivado-routed split sink on the
WNS path). But (1) nextpnr's own verdict still has 1-5 model-flagged residuals on 7 of the 12 runs (Vivado clean
there): with `hold_fix` an `ofx build` of those would FAIL; (2) hft_tick has no valid faithful import and the model
flags 2598 of its 15197 endpoints (mostly LUT-RAM write addresses, many across region rows: a skew row never
measured), which the fix cannot close (>2000 left after two passes) -- an hft_tick build with `hold_fix` fails. The
model is safe where measured: 0 of 102 Vivado violators missed (calibration), 0 violators in the 12 held-out fixed
imports, model slack below Vivado's on all 14149 held-out endpoints but one (+1 ps, rv_soc s3).

## The problem (diagnosis, hold-results.txt)
- Faithful imports (our placement AND routes, our clock routes) of the release FASM fail Vivado's hold check on 5 of
  9 r47fimp1 runs (-3 .. -135 ps); Vivado routing the same placement is clean. Every violator crosses a clock region
  (skew after pessimism removal 0.26 ns across the spine, 0.35-0.40 ns across a region row); the main class is the
  LUT-RAM write address fed straight from a flip-flop on the other side of the spine.
- Our timer cannot see any of it: the route minimum is the slow maximum (himbaechel `getPipDelay` returns one value),
  no clock skew on xc7a (clock_tree.cc has rates for xc7vx485t only), stub hold times. nextpnr's worst hold slack on
  these runs is +115..+264 ps where Vivado has -3..-135.

## What the candidate contains
### nextpnr (branch `hold`, all opt-in; default byte-identical)
1. `-o hold-model[=FILE]` (hold_model.cc, timing.h `HoldModelHook`, timing.cc): Vivado's fast-corner hold check on one
   BUFG of the xc7a50t die (xc7a35t is the same die):
   - route minimum per sink class: `max(0, r * min(max, 1500) - b)` from the arc's calibrated slow maximum;
   - skew per capture kind (flip-flop, LUT-RAM, block RAM, DSP, other) and region relation (same region, across the
     spine, across a region row): the largest value measured + 10 ps;
   - Vivado's fast hold times (largest measured + 5 ps) for flip-flop D / SR, LUT-RAM write address per bit and data,
     block RAM address and data; other classes keep the chipdb's (all larger than Vivado's, see the table below);
   - every startpoint within 4 cells of the endpoint is checked with its own skew (the timer's single shortest path
     is not enough: the skew depends on the pair), incl. a LUT-RAM's clock-to-out (0.37 ns, an arc the chipdb lacks);
   - LUT-RAM / SRL16 data input DI2 is timed (as DI1) after routing; the chipdb leaves it untimed (placement and
     routing unchanged by the option alone: FASM identical on all five release designs);
   - the 35 ps system-jitter term the timer adds to hold is cancelled (Vivado puts none on a same-clock hold check);
   - **unmodelled** checks are reported as violations (`hold not modelled for ...` warning) and never fixed: another
     die than xc7a50t, a capture clock that is not driven by a BUFG (BUFR / BUFH / BUFIO / BUFMR / fabric), launch
     and capture on two clock nets (two BUFGs, also from one MMCM), paths from an input port or a clockless start.
     So a design outside the measured scope fails rather than passing on a guess.
2. `-o hold-fix` under the model: the delay goes on the short path's arc with the most setup slack (never one inside a
   site; never where the arc would come within 50 ps of the design's WNS), detours sized in the model's corner and
   bound strong (locked detours made router2 assert, `bindWire` on a bound wire), no detour through an input-mux wire
   of another tile, RAMB36 L/U pin halves and slice pins shared by two LUTs get one buffer (one pin of the netlist /
   one slice pin), no buffer into a LUT-RAM (detours only: the netlist's RAM32M pins cannot carry a buffer the slice
   shares), LUT-RAM cells whose output nothing reads are exempt, partitioned builds (pblocks, prerouted, partition
   pins, preplaced) are not fixed (report only), and a closing line `Info: Hold-fix verdict: N hold violation(s)
   remain.`. Without the model, `-o hold-fix` behaves as before.
3. `-o hold-report=FILE[,MARGIN]` and two columns more in `-o arc-dump` (sink class, pip fast minimum): diagnostics.

Commits on `hold` (after 6964d6a7): f51d3093 (report), 573f7e7c (first model), 3da4c3f8 (model in hold_model.cc,
L/U pairing, verdict line), b0bb23f6 (fitted model), 2786198f (detour rate), 1aa87599 (short-path arc choice, setup
guard, entry wires), 9873a158 (unread LUT-RAM exempt), d66d921c (strong detours, no LUT-RAM buffers) = the verdict
binary `build/hold/bin/nextpnr-hm15`.

### ofx (branch `hold`)
- `[build] hold_fix = true` (opt-in, kept outside `defaults` so no existing build key changes): `-o hold-model -o
  hold-fix`; refused with a nextpnr that lacks `hold-model` (an explicit opt-in must not silently do nothing) and on
  parts other than xc7a35t-1 / xc7a50t-1. NOT applied to `ofx dfx` builds (hold-fix is not region-aware; passing it
  made rv_pr's anchor build fail on 139 reported, unfixed violations); DFX hold stays a Vivado check.
- `flow/build_pr_native.py`: `timing_misses` / `failed_timing` read the hold-fix verdict line: the hold lines before
  it are the pre-fix analyses; with N > 0 one line "Hold/min time violation: N remain after hold-fix". Unit cases:
  `python3 flow/hold_verdict_test.py` (9 cases, pass).

## Calibration (build/hold/calib_*.txt, model2.txt; scripts/calib.py)
Source: four faithful imports with checkpoint of the release FASM, seed 1 of bram, rv_big, rv_mul, rv_soc (tag
`holdfimp2`, `build/hold/fimp/*_holdrel_s1_holdfimp2`), dumped with `scripts/holddump.tcl` (get_net_delays FAST_MIN
per sink, every hold path below 0.6 ns). 28482 sinks on our own routes matched to our arcs (pinmap).

| sink class | arcs | fitted bound r, b (ps) | gap median / p5 (ps) | arcs below bound | ratio fast/our max: min, p1, median |
|---|---|---|---|---|---|
| lut (LUT inputs) | 21299 | 0.30, 53 | 126 / 51 | 0 | 0.190, 0.269, 0.389 |
| ff_d | 1171 | 0.31, 47 | 80 / 37 | 0 | 0.237, 0.272, 0.405 |
| ff_ce | 1924 | 0.39, 129 | 138 / 48 | 0 | 0.217, 0.252, 0.404 |
| ff_sr | 849 | 0.40, 128 | 158 / 52 | 0 | 0.266, 0.278, 0.446 |
| lutram_wa (write address) | 1224 | 0.33, 30 | 80 / 15 | 0 | 0.311, 0.315, 0.408 |
| lutram_di | 216 | 0.32, 71 | 87 / 23 | 0 | 0.152, 0.188, 0.346 |
| lutram_we | 336 | 0.32, 53 | 69 / 14 | 0 | 0.214, 0.214, 0.355 |
| bram_addr | 869 | 0.38, 51 | 92 / 25 | 0 | 0.142 (one 4.1 ns arc; cap), 0.349, 0.398 |
| bram_di | 416 | 0.33, 47 | 117 / 25 | 0 | 0.271, 0.275, 0.425 |
| bram_ctrl (WE/EN, non-zero) | 58 | 0.40, 60 | 146 / 33 | 0 | - |
| carry | 27 | 0.35, 12 | 28 / 12 | 0 | 0.346, 0.346, 0.380 |
| other (I/O buffers) | 93 | 0.40, 79 | 36 / 16 | 0 | 0.280, 0.280, 0.348 |
| all arcs (used for dsp and any other class) | 28482 | 0.32, 77 | 132 / 61 | 0 | - |

The bound is `r * min(max, 1500) - b`: a plain ratio would have to sit at the lowest ratio measured (0.19 on short LUT
arcs), which flags most of the design; the affine bound follows the arcs (short arcs carry a fixed part) and every
arc is at least 10 ps above it (the fit's margin). A flat 33 % (the first prototype) is NOT conservative: the 5th
percentile of the ratio is 0.30 on LUT inputs, ff_d and ff_sr, 0.29 on ff_ce, 0.24 on lutram_di (calib_route_table.txt).

Hold arcs (Vivado fast, max over all paths): FDRE/FDSE D 0.134, R/S 0.009, CE -0.016 (chipdb 0, kept); RAMD32 WADR0
0.310, WADR1 0.309, WADR2 0.254, WADR3 0.240, WADR4 0.200, I 0.147, WE 0.048 (chipdb 0.100, kept); RAMB36 ADDR
0.183, DI 0.155, WEA 0.089 (chipdb 0.197, kept); DSP A 0.066 / B 0.082 / CE 0.022 (chipdb hardblock 0.139 / 0.178 /
0.035-0.102, kept); SRL D 0.117 (model 0.152); ICAPE2 0 (chipdb 0).
Skew after CPR (max): ff same 0.071 / col 0.272 / row 0.372; lutram same 0.071 / col 0.269 (row not seen: 0.410 used);
bram same 0.088 / col 0.315 / row 0.398; dsp same 0.141 (col / row not seen: bram's). Logic: LUT 0.042 fast vs our
0.069 (30 ps per cell off); CARRY4 0.039.

Endpoint agreement on the four calibration runs (scripts/calib.py ends): 4762 endpoints with Vivado hold slack below
0.6 ns, the model's slack is below Vivado's on every one (closest 33 ps, median 200 ps below); all 102 failing Vivado
endpoints flagged; the model flags 231 endpoints (nextpnr ports, L/U halves and LUT-RAM halves counted per port)
against Vivado's 102. Held-out check: the fixed builds' imports (seeds 1-3, model fitted on seed-1 release only).

## Verdict run
Binary `build/hold/bin/nextpnr-hm15` (branch head d66d921c), release command line (`build/qor/oxc7/r47_crr*`) plus
`-o hold-model -o hold-fix`; faithful imports tag `holdfimp2` with checkpoint (`build/hold/fimp/*_holdfix5_*`,
Windows `open-dfx-xc7-vivado/build/hold/fimp`). Release baselines: r47fimp1 (r49fimp1 for rv_mul s2/s3, rv_soc s2).
Fmax = 1000 / (period - WNS). npr = nextpnr's own Fmax and total run seconds (release seconds from the qor
status.json, other load). det / buf = hold-fix detours / LUT1 buffers, resid = nextpnr hold-fix verdict.
Script `build/hold/scripts/verdict.py fix5 holdfix5` -> `build/hold/verdict_fix5.txt`.

| run | release: verdict, WHS, THS, failing | release Fmax wns / noicap | fixed: verdict, WHS, THS, failing | fixed Fmax wns / noicap | npr Fmax rel / fix | secs rel / fix | det / buf / resid |
|---|---|---|---|---|---|---|---|
| bram s1 | FAITHFUL -0.021 -0.060 4 | 149.03 / 149.03 | FAITHFUL +0.096 0 0 | 149.03 / 149.03 | 150.76 / 150.76 | 59 / 76 | 49 / 28 / 2 |
| bram s2 | FAITHFUL_FMAX -0.003 -0.004 2 | 150.90 / 150.90 | FAITHFUL_FMAX +0.073 0 0 | 150.90 / 150.90 | 149.90 / 149.90 | 55 / 69 | 87 / 22 / 3 |
| bram s3 | FAITHFUL +0.014 0 0 | 146.56 / 146.56 | FAITHFUL +0.073 0 0 | 146.56 / 146.56 | 145.35 / 145.35 | 56 / 56 | 39 / 15 / 0 |
| rv_big s1 | FAITHFUL_FMAX -0.046 -1.052 25 | 102.62 / 102.62 | FAITHFUL_FMAX +0.076 0 0 | 102.62 / 102.62 | 101.22 / 101.22 | 65 / 54 | 50 / 0 / 1 |
| rv_big s2 | FAITHFUL_FMAX +0.010 0 0 | 102.29 / 102.29 | FAITHFUL_FMAX +0.081 0 0 | 102.29 / 102.29 | 101.83 / 101.83 | 74 / 78 | 111 / 25 / 5 |
| rv_big s3 | FAITHFUL_FMAX +0.037 0 0 | 96.37 / 96.37 | FAITHFUL_FMAX +0.066 0 0 | 96.37 / 96.37 | 95.36 / 95.36 | 64 / 57 | 12 / 1 / 0 |
| rv_mul s1 | FAITHFUL_FMAX -0.103 -3.332 48 | 118.86 / 118.86 | FAITHFUL_FMAX +0.062 0 0 | 118.86 / 118.86 | 118.12 / 118.12 | 93 / 68 | 38 / 2 / 0 |
| rv_mul s2 | INVALID_FMAX +0.049 0 0 | 130.29 / 130.29 | INVALID_FMAX +0.098 0 0 | 130.29 / 130.29 | 129.07 / 129.07 | 89 / 59 | 13 / 4 / 1 |
| rv_mul s3 | FAITHFUL_FMAX -0.135 -5.318 64 | 127.94 / 127.94 | FAITHFUL_FMAX +0.046 0 0 | 127.94 / 127.94 | 126.97 / 126.97 | 64 / 65 | 42 / 2 / 1 |
| rv_soc s1 | FAITHFUL_FMAX -0.087 -1.354 25 | 127.49 / 129.23 | FAITHFUL_FMAX +0.086 0 0 | 127.49 / 129.23 | 126.97 / 126.97 | 53 / 40 | 24 / 1 / 2 |
| rv_soc s2 | FAITHFUL_FMAX +0.079 0 0 | 123.09 / 123.09 | FAITHFUL_FMAX +0.089 0 0 | 123.09 / 123.09 | 124.15 / 124.15 | 68 / 45 | 9 / 0 / 0 |
| rv_soc s3 | FAITHFUL_FMAX +0.048 0 0 | 123.52 / 123.52 | FAITHFUL_FMAX +0.091 0 0 | 123.52 / 123.52 | 121.43 / 121.43 | 71 / 51 | 21 / 2 / 0 |
| hft_tick s1-3 | INVALID (raw WHS -0.083 / -0.160 / -0.078) | - | not imported (no valid import possible) | - | - | - | model flags 2598 (s1); fix: >2000 left after 2 passes, run stopped |

Per design, Vivado Fmax (noicap) fixed vs release: bram, rv_big, rv_mul, rv_soc each +0.00 % mean, =3 of 3.
Pass condition: hold-clean under Vivado with a faithful verdict -- 12 of 12 hold-clean, 11 faithful + rv_mul s2
INVALID_FMAX (the baseline's own verdict); no design slower -- met (all equal). nextpnr's own hold verdict: clean on
5 of 12 only (residuals 1-5 on 7). hft_tick: not met / not measurable.

hft_tick import cause (r49fimp1 logs, `build/fimp49`): 717 nets refused as "ANTENNAS" when their ROUTE is imposed
(they feed LUT-RAM data inputs through the SLICEM BI / CI / DI site pins, e.g. cfg_data[31] -> CLBLM_M_BI), `nopin
...thb_ram.0.0/DID[1]` in the RAM-input edit, and LUT5 placements refused ("Routing contention at pips element
BOUTMUX"); route_design of the rest then fails, leaving 908 nets unrouted.

Other verified items:
- default byte-identical with the options off: hm15 FASM = release on bram s1, rv_mul s1, rv_soc s1 (and hm4..hm14
  on bram s1); `-o hold-model` alone (no fix) leaves the FASM identical on all five designs (seed 1).
- L/U pair fix: every bram import with buffers on RAMB36 address pairs is FAITHFUL (holdfix/holdfix2/holdfix4/holdfix5
  bram s1, holdfix5 s3), against INVALID (92 Vivado-routed buffer nets) before it.
- `ofx build` with `[build] hold_fix = true` (repo copy build/hold/cli, flat qor_rv_soc on Arty, 100 MHz): 16 detours
  + 1 buffer, `Hold-fix verdict: 0`, bitstream written; `ofx check equiv --from bits --run`: 1 of 1 proven.
- `ofx dfx build` + `ofx dfx verify` rv_pr (copy rv_pr_hold with hold_fix = true): with hold_fix passed into DFX the
  anchor build xor_a reported 139 model violations (not fixed: partitioned) and the DFX build failed; with the
  decision below (hold_fix not applied to DFX) build rc 0, verify 10 PASS 0 FAIL.
- `flow/hold_verdict_test.py`: 9 cases pass (a fixed run whose log keeps the pre-fix ERROR lines is not a miss).

## Scope and safety of the skew table
- What it is: one number per (capture site kind) x (same region / across the spine / across a region row), measured
  on xc7a35t-1 (= xc7a50t die, 3 region rows x 2 columns) on one BUFG net driven from the centre BUFG column.
- Other parts: xc7a35t / a50t share the die and use it. xc7a100t / a200t (more rows, same 2 columns), Kintex,
  Zynq: the model refuses the "clean" verdict (every check unmodelled, the build fails) until measured; the larger
  dies need at least a per-row-distance term (rows 2+ away were never seen).
- Regional / other clocks: BUFR, BUFH, BUFIO, BUFMR, fabric clocks and two-BUFG pairs are unmodelled. The iotime
  agent's BUFR -> BUFG case (Vivado skew +1.6 ns, io-timing-refs.md item 4) is exactly what this refuses to call
  clean.

## Default path, when the timer reports a hold violation (decision)
- Today (option off): unchanged; nextpnr sees no hold violation on xc7a, `ofx build` never fails on hold, and
  `ofx timing --hold` shows nextpnr's own (optimistic) hold slack. That report misleads and should say so until the
  model is the default.
- Proposed order: (1) ship `hold_fix` opt-in (this branch) with the regression additions; (2) make it the default on
  xc7a35t/a50t once the verdict passes on all designs; a residual or unmodelled hold violation then FAILS `ofx build`
  (nextpnr exit 1 without --timing-allow-fail) with the endpoint list -- a bitstream that fails hold must not be
  produced silently, and the user can opt out per project; (3) `ofx timing --hold` reads the model's numbers.
  A model-only default (report, no fix) is not proposed: it would fail plain `ofx build` on designs that build today
  (every bench design has model-flagged endpoints).
- Blockers before (2): the fix leaves 1-5 model residuals on 7 of 12 bench runs that Vivado passes (the model is
  20-70 ps pessimistic at its closest, ~200 ps at the median), so a default build would fail falsely; and hft_tick
  (2598 flagged, mostly LUT-RAM write addresses across region rows) cannot be fixed or measured. Ways forward: a
  measured LUT-RAM row skew and a same-region skew per HCLK-row distance (the 80 ps same-region value is the worst
  case of a 0-71 ps spread), more fix passes / detours on the next arc when the first fails, and a faithful import
  that handles LUT-RAM data pins (for hft_tick).

## Release proof list (checklist)
- [~] (i) 5 designs x 3 seeds faithful imports with checkpoint, release vs model + fix: 4 designs x 3 seeds done, WHS
      >= 0 on 12/12, Fmax equal on 12/12; hft_tick cannot be imported; nextpnr residuals on 7/12 (see verdict)
- [x] (ii) per-endpoint agreement per design: calibration 102/102 violators flagged; held-out 12 fixed imports 0
      violators, model below Vivado on 14148 of 14149 endpoints (one +1 ps)
- [x] (iii) skew table scope: measured die only; non-BUFG / two-clock / input-port checks unmodelled (code, warning)
- [x] (iv) DFX build + verify with hold_fix set (not applied to DFX: rc 0, 10 PASS); `timing_misses` on the post-fix
      verdict (unit cases)
- [~] (v) equivalence from the bitstream on a hold-fixed build (proven); L/U pair fix (FAITHFUL imports); default
      byte-identical with the option off (FASM checks); the release regression: NOT run
- Regression additions: a design that violates hold on purpose (FF -> LUT-RAM write address across the spine of
  rv_soc, seed 1, or a two-flop shift register LOC-ed across row Y99/Y100), checked for "Hold-fix verdict: 0" and a
  faithful import WHS >= 0; a BUFR design that must report "hold not modelled" and fail; `hold_verdict_test.py`.
- Install step: the nextpnr patch series from branch `hold` (5 commits after 6964d6a7) appended to
  install/patches/nextpnr; no chipdb change (the model reads the existing chipdb; its table is in hold_model.cc).

## What a reviewer should attack
- The route bound is fitted on four seed-1 runs of the same four designs; other logic (wide carry chains, DSP-heavy,
  I/O registers) has few or no arcs in the fit (carry 27 arcs, dsp 0: DSP uses the global 0.32/77 bound).
- The skew rows for LUT-RAM and DSP across rows/columns were never observed (filled with block RAM's values).
- The startpoint walk stops at 4 cells; a deeper short path with a larger skew would be judged on the timer's path.
- hold_fix.cc limits: an arc whose source slice has no free output mux and whose detour fails stays a violation;
  buffers need an empty tile within 12; the setup guard leaves a violation rather than slow a near-critical arc.
- I/O registers (ILOGIC/OLOGIC) and paths from input ports: not modelled (reported unmodelled when constrained).
- hft_tick has no valid faithful import (importer limits, see the verdict section): its hold status is the model's only.
