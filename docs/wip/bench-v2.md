# Bench v2: no timed path to or from the ICAPE2 (merged: master 38327f0)

Bench v2 is the bench for every pair from 38327f0 on. **No pair mixes v1 and v2**: both sides of a pair, and every
identity reference it uses, come from the same bench version.

## What changed
Two lines at the end of the XDC of the two bench designs that instantiate an ICAPE2 (`u_icap` in `qor_rv_soc.v` and
`qor_rv_mul.v`): `designs/gap/qor_rv_soc/arty_a7_35t.xdc` and `designs/gap/qor_rv_mul/arty_a7_35t.xdc`.

    set_false_path -from [get_cells u_icap]
    set_false_path -to [get_cells u_icap]

`flow/qor_bench.py --prep` copies these XDCs into `build/qor/src/<design>_p<ns>/constraints.xdc`, rewriting only the
`-period`. The exporter copies the build's XDC into the import source, so both tools read the same two lines.

The other bench designs (bram, rv_big, hft_tick) and the nine breadth designs (eth, mkdelayworker, raygentop,
vexriscv, spree, or1200, bgm, diffeq2, fir) have no ICAPE2. Their XDC, and so their FASM, is unchanged. No other
constraint changes.

## Why
- Every verdict already leaves the path out. The full import judges `wns_noicap` (`-from` / `-to` sequential cells
  with `REF_NAME != ICAPE2`).
- Our slack-band passes still optimised against it, because they anchor on the worst slack, and on rv_soc / rv_mul
  that is the ICAPE2 path (own timer -2.43..-2.69 ns overall against -1.41..-2.51 ns without it). In particular:
  - the post-route pin swap (r6) had no candidate in its window;
  - the crp band on rv_mul held 35-52 cells against 65-172;
  - the critical re-route's logged worst slack never moved;
  - crit-bel-repair's worst slack read -2.5 ns.
- Of our worst-200 endpoints, 33-34 (16.5-17 %) per build sit on the ICAPE2 (1-2 ICAPE2 inputs, 32 paths from its
  O pins).

## What the constraint cuts (our side, checked on the v2 builds)
- The XDC reader logs, per build: `set_false_path: no path from 1 cell(s) is timed` and
  `set_false_path: no path to 1 cell(s) is timed`. A selector matching nothing would print "matches no cell ...
  NOT applied" instead.
- The cell is `u_icap` (bel type ICAP_ICAP).
  - Inputs cut by `-to`: 34 (I[31:0], CSIB, RDWRB).
  - Outputs cut by `-from`: 32 (O[31:0]).
  - CLK and constant pins are not paths.
- The reference tool reads `-from [get_cells u_icap]` as its CLK start point (every path from O) and
  `-to [get_cells u_icap]` as its 34 data inputs: the same set. Its count is checked at the first import (below).

## Planned re-base (everything that holds rv_soc / rv_mul numbers on v1)
- Baselines: the default-build baselines (BASELINE files of the bench workers) for rv_soc and rv_mul.
- The shipped-bitstream table (l1base) and the hold / audit default-build tables.
- Scoreboard rows for rv_soc and rv_mul (own-timer and the reference tool's figures).
- Identity references (FASM hashes of the default builds used for options-off identity) for rv_soc and rv_mul:
  v2 FASMs differ from v1 on every seed.
- The reference tool's own-flow runs (its placement and routing of our netlist, vref / l1vr style) with the v2 XDC.
bram, rv_big, hft_tick and the breadth designs keep their references.

## Checks at the first imports on v2
- The import log shows both `set_false_path` lines applied with no warning. The reference tool's
  `report_exceptions` / `get_timing_paths -to [get_pins u_icap/*]` shows no timed path to the 34 inputs and none from
  the 32 outputs.
- The reference tool's full WNS on v2 equals its `wns_noicap` on v2, and is compared with today's `wns_noicap` on v1
  for the same seed. The two differ only by what our tools did differently once the path was gone, not by the
  definition.
- `slack.txt` `wns` = `wns_noicap` (the ICAPE2 filter becomes a no-op).

## Measured (2026-11-25, l1base round 9)
Setup: nextpnr a4a266262ee39440 (the live 0055 build) for every v1 and v2 build; period 5 ns; seeds 1-5.
- Pip-level imports: `flow/full_import.sh` of fd4ee7d, Tcl staged per run, `full_import.tcl` af91f048 +
  `mux_group.tcl` 94ace6ae, net delays kept.
  - v2: 10 imports, tag l1fimpV, all FAITHFUL, `wns` = `wns_noicap` on every one.
  - v1: the 0055 shipped-table imports (pa10fimp), all FAITHFUL.
- xr imports (our placement, the reference tool's routing): `build_rte.tcl` 6d7e7dfa. All 20 are valid
  (0 cells moved, 0 unlisted, 0 missing).
- First-import check (rv_soc v2 s1): both exceptions are applied with no warning, and `report_exceptions -ignored` is
  empty. Per u_icap pin, the 34 inputs and 32 outputs all carry EXCEPTION "False Path" and 0 stay timed: the same
  sets as ours.

### Our flow, v1 -> v2 (same seed; v1 = `wns_noicap`, v2 = full WNS; positive = v2 faster)
Reading: **no gain detectable**. The v1 and v2 placements differ, so per-seed swings of up to 0.77 ns are seed noise.
This table is the cost of the old bench setup to our flow, not a gain of ours.

| design | level | s1 | s2 | s3 | s4 | s5 | mean | v2 faster | mean MHz v1 -> v2 |
|---|---|---|---|---|---|---|---|---|---|
| rv_soc | pip-level | -0.771 | -0.066 | +0.602 | -0.406 | -0.004 | -0.129 ns | 1 / 5 | 138.4 -> 135.9 |
| rv_soc | xr | -0.768 | -0.009 | +0.403 | -0.250 | +0.011 | -0.123 ns | 2 / 5 | 143.6 -> 141.1 |
| rv_mul | pip-level | -0.042 | -0.186 | -0.740 | -0.132 | +0.533 | -0.113 ns | 1 / 5 | 145.3 -> 143.0 |
| rv_mul | xr | +0.121 | -0.132 | -0.108 | +0.330 | +0.212 | +0.085 ns | 3 / 5 | 153.8 -> 155.9 |

v2 WNS per seed (ns, s1-s5):
- rv_soc pip-level: -2.495 -2.580 -1.946 -2.540 -2.263
- rv_soc xr: -2.202 -2.320 -1.596 -2.163 -2.210
- rv_mul pip-level: -2.023 -1.918 -2.435 -1.902 -1.735
- rv_mul xr: -1.425 -1.578 -1.530 -1.179 -1.378

### Routing gap on v2 (xr minus pip-level; positive = the reference routing of our placement is faster)

| design | s1 | s2 | s3 | s4 | s5 | mean v2 | mean v1 |
|---|---|---|---|---|---|---|---|
| rv_soc | +0.293 | +0.260 | +0.350 | +0.377 | +0.053 | +0.267 ns | +0.260 ns |
| rv_mul | +0.598 | +0.340 | +0.905 | +0.723 | +0.357 | +0.585 ns | +0.387 ns |

### The reference tool's own flow
Script: `vivado/build_gap.tcl` (md5 2f069cff, Default strategy), the flow behind the recorded 171.0 / 172.4 MHz. Tcl
staged per run; runs one after the other; Vivado 2025.2; Fmax from `worst_paths.txt`.

| design | v1 today (`wns_noicap`) | v2 (full WNS) | change |
|---|---|---|---|
| rv_soc | -0.848 ns = 171.0 MHz | -0.561 ns = 179.8 MHz (n = 1) | about +5 % |
| rv_mul | -0.802 ns = 172.4 MHz | -0.535 ns = 180.7 MHz (n = 1) | about +5 % |

- The gain is **about 5 %, n = 1 per design**: one run per design and bench version, so no spread is known.
- v1 today reproduces the 2026-11-11 figures exactly.

Our share of the own flow, mean of 5 seeds:

| design | v2 pip-level | v2 xr | v1 pip-level | v1 xr |
|---|---|---|---|---|
| rv_soc | 75.6 % | 78.5 % | 80.9 % | 84.0 % |
| rv_mul | 79.1 % | 86.3 % | 84.3 % | 89.2 % |

On v2 the share drops by about 5 points, because the reference flow gains and ours does not.

## Regression specimen kept on v1
v2 no longer times the ICAPE2 endpoints. The hold model's ICAPE2 endpoint class (the ICAP_ICAP branch of the final
hold judgement in `hold_fix.cc`) therefore has no bench case on v2.

One v1 build stays as its regression specimen:
- `pa_def_rv_mul_s5`: bench v1 rv_mul, seed 5, the 0055 default build;
- FASM e294decf938c (sha256 of the non-comment lines, first 12);
- import pa_def_rv_mul_s5_p5_pa10fimp;
- why rv_mul s5: it is the seed where the hold worker's tables found the thinnest ICAPE2 hold margin (u_icap I[20],
  on earlier builds), and its bench command is the one on which the ICAPE2 branch was exercised.

It is used only for that class, never as a side of a v2 pair.
