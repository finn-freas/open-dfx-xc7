# WIP: faithful full import of hft_tick (agent hftimp, 2026-11-22)

Goal: the faithful full import (our placement AND our routing timed by Vivado, `flow/full_import.sh`,
`vivado/full_import.tcl`) valid on hft_tick, release 0049 s1-3 (naming a). Before: INVALID on every run (r49fimp1:
904 site-internal sinks estimated, 721 nets not on our pips, 908 unrouted, route_design failed).
Marks: [R] ran, [C] read in code, [I] inferred.

## Checker item 16 follow-up (2026-11-23): pip-level OURS
The node-set check (verify_nets) classed a two-root net OURS when Vivado's node set equalled ours. In Vivado such a net
has one output site pin. The sinks of the other subtree hang off the bound pin, often through ONE extra joining pip:
the nodes are equal, the pips are not (rv_big s3 re-import: "missing 0 extra 0 pips_extra 1") [R].

Fix (a9e2d68):
- OURS needs equal pips as well: Vivado's `get_pips` names are compared with ours as unordered tile/wire keys.
- A net with two roots is never OURS. At best it is SPLIT, and the sinks outside the bound root's subtree are
  Vivado-routed.
- Validation: bram s1 is FAITHFUL with 1459 / 1459 nets pip-identical [R].

Effect on existing imports (build/hftimp/scan/STEP2.txt) [R]:
- Two-root nets classed OURS are in most rv_* imports: 3-10 nets each.
- Four imports change class: rv_big s3 release in 3 copies (cal3, fimp49, holdres hrf9) and fimp49 rv_mul b s3. In
  both placements a mis-timed sink sits on the WNS path.
- The rv_big s3 release re-import with the pip check (rv_big_p5_r47_crr_s3_pipfimp2) is FAITHFUL_FMAX at WNS -5.169
  (98.34 MHz). The old import read -5.377 (96.37); the split switching now imposes the critical subtree.
- rgap g1 vs base with that base: rv_big s3 -0.49 %, rv_big below baseline, t 1.51 -> rule NOT MET
  (scan/verdict_g1_pip.txt).
- Hold: no mis-timed sink on any dumped hold path. The holdres matrix stands.
- Follow-ups:
  - 68598de checks the bound subtree of a split net at pip level too (checker LOW).
  - It also lists pip aliases (verify_alias.txt), one pip replaced by another between the same two nodes. hft_tick
    s1 has 3 such nets with fixed routes at the clock-region break row.
  - 15680a5 (end-state rule in every mode) is a separate commit. Its re-judged imports were made with the
    node-level check, so they must be re-imported before their numbers are used.
  - Imports made before and after a9e2d68 are not comparable as pairs.

## State
The LUT-RAM gap is fixed [R]. On s1-3 every leaf cell (14071) is on our bel, none is placed by Vivado and none
is missing. Every net is ours except the split nets: 0 DIFF, 0 unrouted signal nets, and all site pips are ours.
The 904 RAM output nets are now site-internal (all 7199 site-internal sinks are below 300 ps). What is left is the
split nets: one 6LUT output that nextpnr takes out through both the direct and the xMUX pin. Vivado cannot hold
both (probe below). With them the single import is INVALID_FMAX on all three seeds; the composed pair (below) is the
yardstick.

### Shipped bitstream, release 0049, period 4 ns (Fmax = 1000 / (4 - WNS)): FINAL, pip-level imports (68598de)
All six imports of the final pair (A = hftfimpr, default; B = hftfimps, xmux) were made with one Tcl version: the
pip-level check, pip aliases, and the bound subtree checked at pip level. Composition: `fimp_compose.py`
(1f89b9e) with the structural bound (`--json` / `--pinmap`).
| seed | FASM (= results.tsv) | own timer | A single import (no switching) | composed pair | lowest structural bound of unseen paths | xr: our placement, Vivado routes |
|---|---|---|---|---|---|---|
| s1 | 3053d97f3857 | 115.49 | INVALID_FMAX WNS -5.629 / WHS -0.083 | **FAITHFUL_COMPOSED WNS -4.999 = 111.12 MHz, WHS -0.083** | -4.833 / hold +0.301 | 115.75, WHS +0.026 |
| s2 | 2c4459f29ebe | 104.08 | INVALID_FMAX WNS -5.778 / WHS -0.160 | **FAITHFUL_COMPOSED WNS -5.778 = 102.27 MHz, WHS -0.160** | -4.984 / +0.342 | 113.30, WHS +0.013 |
| s3 | 8873ea29d7b0 | 116.36 | INVALID_FMAX WNS -5.615 / WHS -0.202 | **FAITHFUL_COMPOSED WNS -5.007 = 111.02 MHz, WHS -0.202** | -5.002 / +0.158 | 121.55, WHS +0.016 |
| mean | | 111.98 | | **108.14** | | 116.87 |

The structural bound comes from the netlist: every non-register cell is taken as combinational, so it
over-approximates.

Checks on the final pairs [R]:
- 0 sinks are ours in both imports with different delays, except 2 sinks on s2. Those 2 sit inside the driver's
  slice of a net split in both imports and differ by up to 15 ps; neither lies on a worst path within 15 ps of the
  value.
- 0 sinks are Vivado-routed in both imports.
- Pip aliases (same node pair, other pip name, clock-region break row): 3 / 1 / 2 nets.
- Hold: the same start/end pair composed from A and from B agrees within 1 ps (7256 / 5035 / 3422 pairs).
- Every leaf cell is on our bel (14071) and 0 nets are DIFF in all six imports.

s1 and s2 give the same values as the node-level pairs. s3 moves from -5.098 to -5.007: the node-level A import had
timed 25 two-root sinks over the bound pin.

Superseded: the node-level tables (tags hftfimp2, hftfimpc/g/b; compose_hft_tick_p4_r49_s*_g.txt).
Final outputs: build/hftimp/compose_r_hft_tick_p4_r49_s{1,2,3}.txt; FASM hashes in build/hftimp/runs.tsv.

Routing gap, from the same placements [R]:
- Composed vs xr: s1 -4.0 %, s2 -9.7 %, s3 -8.7 %; mean -7.5 %.
- Our timer vs composed: it reads +3.9 %, +1.8 % and +4.8 % optimistic.
- The single default import understates Fmax by up to 8.4 % (s3), because Vivado's re-route of the split sinks from
  the bound pin is slower than our route.
- The s1 single import (hftfimp2) ran before 4b5b723. Its verdict.txt reads INVALID ("route_design of the remaining
  nets failed", end state legal); re-judged by the new rule it is INVALID_FMAX, as are hftfimpc / hftfimpg for s1.
In every import, WNS from all paths = wns_noicap. WHS is the same in the single, composed and B imports [R].

### Hold
WHS is negative in every faithful import of every seed: s1 -0.083, s2 -0.160, s3 -0.202 [R]. These are
paths without split sinks (FF->FF, FF->RAM DI). They cross a clock-region row (s2: SLICE_X5Y98 -> X5Y100). Over
OUR clock route the capture clock arrives 0.947 ns after the source and the launch clock 0.590 ns (fast corner).
The clock nets are ours node for node (verify.txt OURS) [R]. In the xr imports, where Vivado routes the clock, WHS
is +0.013..+0.026 [R]. This is a hold risk of the shipped bitstream by Vivado's timer; whether it fails on the board
is not known [I]. Our own timer does not report hold.

## Diagnosis of the old import (hft_tick_p4_r49_s1_r49fimp1; build/hftimp/scripts/classify.py, classify_intra.py)
One cause [R][C]: full_import.tcl never placed the LUT-RAM macros. flow/fimp_src.py did not copy `macros_lr.txt`
(the xr export lists the 64-deep RAMs there) and the Tcl did not read it; `place_log.txt` says
`unplaced_before_place_design 749` = 736 macros (648 RAM64X1S + 88 RAM64M = 1000 leaf cells) + 10 refused LUT5
(placed by the retry) + 3, and Vivado's `place_design` placed the RAMs elsewhere. `verify_place.txt` checks only
place.txt, so the verdict line showed `cells_moved 0`.
| class | nets | how |
|---|---|---|
| RAM64X1S.D (data) | 644 | our route ends at the site pin of a RAM Vivado put elsewhere: ROUTE refused (ANTENNAS) |
| RAM64M.DIx | 32 | same |
| RAM64X1S.WE / RAM64M.WE | 12 / 2 | same |
| RAM64M.ADDR (+ RAM64X1S.A) | 30 | same (CONFLICTS / UNROUTED) |
| WCLK | 1 | same |
| **all 721 DIFF nets** | 721 | every one touches a LUT-RAM pin; 717 were refused by `set_property ROUTE` (ANTENNAS 676, UNROUTED 23, CONFLICTS 18) |
| RAM outputs (648 RAM64X1S.O + 256 RAM64M.DOx) | 904 | site-internal in nextpnr (RAM O6 to its own slice's flip-flop), so no routes.txt line; unrouted in Vivado = the "904 site-internal sinks with an estimated delay" |
| other unrouted | 4 | 3 UNROUTED + 1 PARTIAL of the DIFF set (908 = 904 + 4) |
| split nets (two output pins) | 39 | none touches a LUT-RAM |
| RAM256 / MUXF7/F8 in RAM256 / clock | 0 | hft_tick has no RAM256X1S; the clock net was ours |

## Fixes (branch `hftimp`, worktree build/hftimp/wt)
1. `fimp_src.py`: copies `macros_lr.txt` + `io_lr.txt` when macros_lr.txt lists a macro (auto-detected; empty for
   rv_*, absent in the r47 bram / rv_big exports). `full_import.tcl` places them with `lr_place_macros` (copied from
   build_rte.tcl's lr mode: RPM LOC for RAM64M, place_cell in D, A, B, C order for RAM64X1S) and checks every leaf cell
   (`verify_all.txt`, verdict reason when one is moved, placed by Vivado or missing). [R] 1000 / 1000 sub-cells placed,
   14071 leaf cells checked, 0 moved, 0 placed by Vivado, 0 missing on s1-3.
2. 8 RAM64M per seed have an undefined DIA (`1'x` in the netlist, the A port's data is never written); nextpnr
   leaves the A LUT's data mux unset, Vivado ties the pin and refuses the slice's SITE_PIPS ("ADI1MUX is not
   routable"); the slice then fell back to automatic site routing, its write enable came in on CE, and the two
   write-enable nets of those RAMs ended as antennas (s1 first run: 2 DIFF nets, the worst path ran through one of
   them at 9.4 ns). Fix: `xDI1MUX:xI` for a RAMD64E on A..C with an undriven data input [R]; `ram_free` names
   RAM64M sub-cells (DPR0..3) DIA..DID (it wrote RAM32M names, 96 "nopin") [R].
3. `verify_paths` looked nets up by the segment name a timing path reports; inside a LUT-RAM macro that is the
   inner segment, which has no entry, so a path through a non-imposed net was counted clean. Now the top segment
   (`fimp_top`) [R: s1 first run counted the 9.4 ns WE path clean].
4. LUT-RAM mode only (`::fimp_lr`): split switching looks nets up by top segment; the verdict judges the end state
   of the split-sink routing (a first `route_design` with 1 node overlap that the switching repairs is not a reason
   when no signal net is unrouted or in conflict at the end).
5. Opt-in, reads only: `FIMP_SWITCH=0` (no split switching), `FIMP_SPLIT_DUMP=1` (split_sinks.txt, split_paths.txt)
   and `flow/fimp_compose.py` (below).

## Split nets: the remaining limit and the composition
nextpnr takes some 6LUT outputs out through both the direct and the xMUX pin (hft_tick 42-49 nets). Probe
(build/hftimp/scripts/probe_split.tcl on bram s2) [R]: Vivado accepts a two-root ROUTE with all of our nodes, in an
automatic site and with both AUSED:0 and AOUTMUX:O6 in SITE_PIPS, but binds one output site pin per net and site;
the second subtree stays an antenna (ROUTE_STATUS ANTENNAS). So one subtree of a split net is always Vivado-routed.
The single-import rule (FAITHFUL_FMAX: no Vivado-routed sink on a path within 0.5 ns of WNS) fails on hft_tick:
- s1: rank 1 crosses a sink of `$techmap229763...o10296.A[3]` (fanout 65). Switching it to the xMUX subtree failed
  with CONFLICTS.
- s2: first such path at rank 34, 0.218 ns inside the margin.
- s3: rank 1.

The xmux import (FIMP_SPLIT=xmux) alone is worse: s1 has 0 of its 200 worst paths clean. `flow/fimp_merge.py`
(per endpoint, clean in A or B) gives no certified value on s1.

**Composition (`flow/fimp_compose.py`).** Two imports of one source:
- A: default, direct subtree ours.
- B: FIMP_SPLIT=xmux, xMUX subtree ours.
- Both run with FIMP_SWITCH=0 and FIMP_SPLIT_DUMP=1.

Every interconnect sink of a split net is ours in exactly one of them. A and B have the same placement, pins,
site pips and every other net. So a path of A over Vivado-routed sinks q is re-timed with the delay of our route
to q, taken from B:
- setup slack = slack_A - sum(d_B(q) - d_A(q)), slow max
- hold slack = slack_A + sum(d_B(q) - d_A(q)), fast min

All numbers are Vivado's. What A dumps:
- `split_sinks.txt`: per sink, OURS or VIVADO, slow max and fast min in ps.
- `split_paths.txt`:
  - the worst paths, 5 per endpoint, within 1.5 ns of WNS (0.5 ns of WHS);
  - the paths through such sinks, 10 per endpoint;
  - per sink, the worst path through it;
  - for endpoints whose 5 listed paths all cross a split sink, the worst path without one, among 200.
- `split_clean.txt`: the worst path over no such sink in the whole design. It is found by disabling the timing
  arcs of every such sink, and runs last, after the verdict.

Unseen paths are bounded, and the composition is certified only if no bound falls below the composed value.

Checks [R]:
- bram s2 pair: composed WNS -1.627 = 150.90 MHz, equal to the fimp49 FAITHFUL_FMAX value of the same FASM.
- Additivity, s3: the same start/end pair composed from A's side and from B's side agrees within 1 ps on 3422
  hold paths.
- Additivity, s2 setup: 254 of 519 common endpoints agree within 10 ps. The other 265 read higher from B's side,
  because B lists fewer paths. None reads lower.

Our routes to the Vivado-routed split sinks are mostly faster than Vivado's detour from the bound pin [R]: on s1 by
0.31 ns on average and up to 2.9 ns (o10296.A[3]). Assumption [I]: a path crosses at most the split sinks seen
together on listed paths (max 1 on s1, 2 on s2/s3).

Results [R]:
- s1: FAITHFUL_COMPOSED, WNS -4.999. The worst clean path is exact (`split_clean.txt`, all paths, 926 sinks
  disabled, 0 failed); no listed path over a split sink composes lower.
- s2: FAITHFUL_COMPOSED, WNS -5.778. The clean WNS path of A; the per-sink bounds hold, the lowest unseen bound is
  -4.936.
- s3: FAITHFUL_COMPOSED, WNS -5.098. The worst clean path equals the per-sink worst path; the lowest unseen bound is
  -4.950.
- WHS equals A's WHS on every seed. Those paths cross no split sink.

How to run (opt-in):
1. A: `FIMP_SWITCH=0 FIMP_SPLIT_DUMP=1 bash flow/full_import.sh -t fimpA NAME`
2. B: `FIMP_SPLIT=xmux FIMP_SWITCH=0 FIMP_SPLIT_DUMP=1 bash flow/full_import.sh -t fimpB NAME`
3. `python3 flow/fimp_compose.py <out>/A <out>/B --period P`

Costs: about 35 min per import on hft_tick (setroute ~900 s, split_dump 600-1100 s). The two imports can run in
parallel.

Dead ends, for the record:
- `fimp_merge.py` (per endpoint): s1 INVALID_MERGED.
- Switching (A only): s1 switch_failed CONFLICTS.
- `set_disable_timing -from/-to R` on an FDRE does not remove the C->R check. The clock-pin form does (8f99d66).

## Open
- **Hold:** WHS < 0 on all three seeds over our clock route (above). This is the first thing to look at for the
  hft_tick bitstream.
- The composition assumes that the split sinks seen together on listed paths cover all combinations [I]. It has
  been checked on hft_tick s1-3 and bram s2 only.
- rv_mul (split nets) and rv_big s2 (placement) can use the same pair; neither was run here.
- The same end-state rule (first `route_design` overlap repaired) is now applied only in LUT-RAM mode. It would
  change the verdict of rv_mul b s1 (r49fimp1: "route_design of the remaining nets failed" was its only reason),
  so that is left for a decision.

## Identity of the four working designs [R]
`build/hftimp/scripts/ident.sh`: bram s1 and rv_big s1 (0049 = r47_crr FASM 1db343632b1e / 5da237032135) - the fimp
source (every file full_import.tcl reads: routes.txt, sitepips*.txt, ram_free.txt, place.txt, ...) made by master's
and by the branch's fimp_src.py is byte-identical (16 files), and identical to the existing
designs/fimp/*_r47fimp1 sources. In the Tcl every new step is gated by `$src/macros_lr.txt` or an opt-in env;
the only ungated change is verify_paths' top-segment lookup (a check; nothing is sent to Vivado by it).
