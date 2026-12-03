# WIP: a faithful full import (full-import agent, 2026-11-11)

Goal: Vivado times OUR bitstream: our placement, our LUT pins, our site routing AND our routes on every net, proven
per net. flow/pk_full.sh / vivado/build_rrt.tcl numbers are NOT the bitstream's timing (estimated nets, Vivado-routed
nets, mis-timed slices; below).

## State (2026-11-11 ~07:55) - read this first
- **Tool:** `bash flow/full_import.sh -t <tag containing fimp> <exact name>...` (source flow/fimp_src.py ->
  designs/fimp/<name>_<tag>; Vivado vivado/full_import.tcl; results C:\Users\finnf\open-dfx-xc7-vivado\build\fimp\
  <name>_<tag>\, one line per run in build/fimp/results.txt). Never reuse a tag for a name. First line of
  `verdict.txt`: FAITHFUL (every net ours) / FAITHFUL_FMAX (split nets only, none on a path within 0.5 ns of WNS) /
  INVALID_FMAX / INVALID <reasons>. Quote Fmax only for FAITHFUL / FAITHFUL_FMAX (`flow/fimp_cmp.py` re-judges two
  false positives of older runs and picks the first valid import per run: tags fimp3, fimp2, fimp1, fimpa1).
- Two complementary imports of one source can be merged (`python3 flow/fimp_merge.py A B`, B with FIMP_SPLIT=xmux,
  or A = first import, B = a later one where split nets were switched): per endpoint the clean value. Caveat: per
  endpoint only the worst path of each import is seen (a path that is worst in neither import is not checked).
- Placement-faithful exact import (the routing-loss yardstick): `FIMP_ROUTES=free bash flow/full_import.sh -t fimpfN
  <exact>` (our placement and pins, Vivado routes and picks the 6LUT output pins); `FIMP_ROUTES=0` keeps our output
  pins (direct / xMUX) and lets Vivado route the interconnect only.
- **Exact imports refuse cells too:** 904 of 993 runs in build/exact have 1-21 cells refused by place_cell
  (`python3 flow/place_check.py`); Vivado's place_design puts them elsewhere. The free-pin placement-faithful exact
  import agrees with the old exact import within 0.5 % on rv_soc / rv_big s1 and differs by 1.3 % on bram s1, so old
  exact numbers are usable but not exact.

## What made nets unfaithful, and the fix for each
1. **Site routing.** The export carried only interconnect pips; Vivado's site router chose its own site routing, so
   every net leaving through an xMUX pin (5LUT, x5FF, carry, a 6LUT's O6 on the xMUX pin) was an antenna. nextpnr's
   ROUTING attribute has every site pip (SITEWIRE entries); flow/fimp_src.py maps them to Vivado site pips
   (`get_site_pips` names, FROM/TO pins): xOUTMUX:{O6,O5,x5Q,XOR,CY,F7}, xFFMUX, x5FFMUX:{IN_A,IN_B}, xCY0:{O5,xX},
   xUSED:0 (direct output pin of O6), COUTUSED:0, PRECYINIT:{AX,0,1,CIN}, CEUSEDMUX:{IN,1}, SRUSEDMUX:{IN,0},
   CLKINV:CLK, WEMUX:{CE,WE}, xDI1MUX. They are set with `MANUAL_ROUTING <site type>` + `SITE_PIPS` (SITE_PIPS is
   refused without MANUAL_ROUTING) on every slice that uses an xOUTMUX or WEMUX:WE. The list must be complete:
   missing xUSED:0 leaves direct outputs unrouted, a cascaded CARRY4 needs PRECYINIT:CIN, a constant CE / SR / CYINIT
   must be the internal tie (CEUSEDMUX:1, SRUSEDMUX:0, PRECYINIT:0/1: nextpnr routes the constant to the pin).
2. **Vivado's timer mis-times MANUAL slices** (found after 1): with MANUAL_ROUTING set, the A/B/C flip-flops' D from
   their own slice reads 0.86-0.98 ns instead of 0.08-0.11 ns and inputs into the slice ~0.2 ns more than the same
   route into an automatic slice (rv_soc s1 read 93.5 MHz). Fix: clear MANUAL_ROUTING once the routes are imposed and
   fixed. Routes, output-pin binding and used site pips stay (verified: node sets, `get_site_pips -filter IS_USED`);
   the delays are then Vivado's normal ones (O6 -> AFF.D 109 ps, as in its own routed designs). rv_soc s1: 104.0 MHz.
3. **One output site pin per net and site (inherent).** nextpnr takes some 6LUT outputs out through BOTH the direct
   and the xMUX pin (rv_soc 38, bram 2, rv_big 32, rv_mul 50 nets). Vivado binds one output pin per net and site
   (the last applied site pip wins). The subtree of the bound pin is imposed and fixed, the other subtree's sinks are
   routed by Vivado (verify_pins.txt VIVADO; the worst paths through them are "not clean"). When such a sink lies on a
   path within 0.5 ns of WNS, switch_splits imposes the other subtree instead (site made MANUAL again with the other
   pin bound; reverted if Vivado cannot route the first subtree's sinks around the rest). A net with critical sinks in
   both subtrees cannot be clean in one import: then two imports are merged (flow/fimp_merge.py).
4. **LUT-RAM data inputs.** nextpnr leaves the data inputs of a RAM32M's D port and of ports whose output is never
   read undriven and may put a flip-flop on DX of that slice. Vivado ties undriven LUT-RAM data pins to GND (even
   disconnected: it creates ZERO_n nets) and routes GND into DX / DI: the flip-flop on DX is refused ("DFFMUX is not
   routable", placed elsewhere in every earlier import) and the GND route is blocked by our fixed nets ("Route 35-341
   ... GNDTerm", 6-12 nets per design unfixed in the completed import). Fix (ram_free.txt): where nextpnr has a net
   on that pin the RAM input is connected to it (that is the hardware), else it is disconnected; constants are not
   routed at all (no route_design -preserve; only `route_design -nets` for what is not imposed). Constants are not
   timed.
5. **"ROUTED and fixed but another route"** (~50 nets per design in the completed import) does not occur: every net
   whose ROUTE was accepted is ours node for node. It came from re-imposing ROUTE over Vivado's interim routes, from
   unfixing nets for Route 35-341, and from flow/rrt_verify.py comparing wire names with node names (a long line's
   node is named by one tap).
6. **Placement.** Cells refused by place_cell (xOUTMUX contention, DFFMUX) are placed again after the site pips are
   set (retry_failed_placements); every cell is checked on its bel (verify_place.txt). Still open: rv_big seed 2
   (base and variant) - a D5FF refused with DFFMUX not routable plus a CARRY4 chain, 4 SITE_PIPS sets refused (DFFMUX),
   a replicated register's net then starts elsewhere: INVALID. Next step: set the site pips before placing.
7. Split-net bookkeeping on a run made before a fix gives "INVALID ... sites with other site pips" for a LUT
   route-through's xUSED:0 in an automatic slice (a pseudo pip of the ROUTE, verified with the net) or for a switched
   site; fixed in the Tcl, re-judged in flow/fimp_cmp.py.

## Verification in vivado/full_import.tcl (files in the run directory)
verify.txt (per imported net OURS / SPLIT / DIFF by node set), verify_pins.txt (per sink OURS / VIVADO),
verify_paths.txt (200 worst paths; clean = no non-ours net or sink), verify_sitepips.txt (all slices with site routing:
used site pips include ours), verify_place.txt, verify_intrasite.txt (site-internal sinks above 300 ps = estimate),
verdict.txt, fimp.dcp (FIMP_DCP=0 skips).

## Results
### Task 1: verification table (seed 1 + bram seed 2), cb2_cdi (carry-DI chipdb = release 0040 timing)
| run | verdict | nets ours / split / diff | Vivado-routed sinks | worst 200 clean | WNS | Fmax |
|---|---|---|---|---|---|---|
| rv_soc s1 (fimp1) | FAITHFUL_FMAX | 1705 / 29 / 0 | 163 | 179 | -4.613 | 104.0 |
| bram s1 (fimp1) | FAITHFUL_FMAX | 1453 / 2 / 0 | 4 | 200 | -2.148 | 139.9 |
| bram s2 (fimp1) | FAITHFUL_FMAX | 1453 / 2 / 0 | 64 | 200 | -2.128 | 140.3 |
| rv_big s1 (fimpa1, xMUX subtrees) | FAITHFUL_FMAX | 2615 / 32 / 0 | 312 | 185 | -4.966 | 100.3 |
| rv_big s1 (fimp1 + fimpa1 merged) | FAITHFUL_MERGED | - | - | 186 of 220 endpoints | -4.966 | 100.3 |
| rv_mul s1 | see "Open" | | | | | |
All: 0 cells moved, 0 unrouted signal nets, all site pips in use, 0 estimated site-internal sinks.
Determinism: rv_soc s1 imported three times (probe q1, probe q2, fimp1): WNS -4.613 each, all 10401 sink delays and
the 200 worst paths identical.

### Route again, change nothing (cb_all2 = ua_dxy vs pk_ps23: same placement, second full router2 draw), seed 1
| design | ua_dxy | pk_ps23 | difference |
|---|---|---|---|
| rv_soc | 108.9 (fimp3) | 107.7 (fimp2) | -1.1 % |
| bram | 138.2 (fimp1, FAITHFUL) | 142.7 (fimp2) | +3.2 % |
RMS of the two differences 2.4 % (per draw ~1.7 %). A change that re-routes everything needs ~20+ pairs to show
1 % at t = 2; the re-route pass below shares the first route, so its pairs carry much less of this noise.

### Task 2a: routing loss on the faithful import (seed 1)
| design | exact, free pins (Vivado routes + chooses pins) | exact, our pins (Vivado interconnect) | faithful (ours) | loss |
|---|---|---|---|---|
| rv_soc | 110.9 | 105.3 | 104.0 | -6.2 % (pins -5.0, interconnect -1.2) |
| bram | 149.3 | 148.0 | 139.9 | -6.3 % (pins -0.9, interconnect -5.5) |
| rv_big | 104.7 | 100.5 | 100.3 | -4.2 % (pins -4.0, interconnect -0.2) |
| rv_mul | 114.4 | 113.0 | (open) | |

### Task 2b: the re-route pass on the faithful import
Variant rrtc_g3o24 = cb2_cdi + `--router2-opt critReroute=3 -o reroute-outmux-delay=240` (binary rrt-run3, chipdb
build/chipdb-rcal-a6pd-cdi = the carry-DI timing of release 0040), base cb2_cdi, same seed. MHz; "merged" = two
imports of the same source combined (flow/fimp_merge.py), "<=" = only an upper bound is certified (the worst clean
path; the worst path crosses a Vivado-routed split sink in every import).
| design | s1 base / var | s2 base / var | s3 base / var | gain |
|---|---|---|---|---|
| rv_soc | 104.0 / 104.7 (+0.6 %) | 112.2 m / 114.5 m (+2.1 %) | 110.4 / 108.7 (-1.5 %) | +0.4 % |
| bram | 139.9 / 145.1 (+3.7 %) | 140.3 / 148.5 (+5.9 %) | 143.6 / 149.0 (+3.8 %) | +4.4 % |
| rv_big | 100.3 / 104.3 m (+4.0 %) | INVALID (placement, both) | 102.1 / <= 104.7 | +4.0 % (s1) |
| rv_mul | <= 103.1 / <= 111.5 | no clean path / <= 118.0 | queued (q_task2.sh b) | (not certified) |
Certified pairs (rv_soc, bram, rv_big s1; 7): mean +2.7 %, t 2.9; no design below its base on its seed mean
(rv_soc +0.4 %, bram +4.4 %, rv_big +4.0 % on one seed). rv_mul: every import has a split-net sink on its worst
path; the clean-path bounds move by +8 % on s1. Verdict: passes on the certified runs (mean gain with t 2.9, no
design below base on its mean), but only 7 of 12 pairs are certified and rv_mul (the design with the most to gain)
cannot be certified with one-pin-per-net imports. Adoption needs: the draft docs/drafts/nextpnr-router-reroute.patch
rebased onto the release head (TREE c331c2c9 + 0044 when merged) as its own patch behind the release regression; the
xMUX charge as a pass option or chipdb value (240 here); a bounded run time - the pass costs 35-95 s per build
(router2 6-23 s): bound it by critRerouteMargin 2-3 tiles instead of 6, an A* lower bound (Manhattan distance x the
fastest wire delay) instead of plain Dijkstra, and a total time budget; the CE / SR group handling of binary 3.

### hft_tick (one try, as asked)
INVALID: 725 of 7834 nets not imposed (665 antennas), 904 site-internal sinks estimated, Route 35-19 in LUT-RAM
slices (RAM64X1D-style SP/DP cells: ram_free.txt handles only RAM32M-type data pins, and those slices' site routing
breaks). Needs the 64-deep LUT-RAM site pips (WA7USED, F7 muxes, DI routing) before it can be faithful.

### Timer vs Vivado on identical routes (flow/fimp_timer.py; nextpnr replays build/tmr/replay/{rel,cal2})
| run | Vivado | nextpnr rel | nextpnr cal2 | per data sink, cal2 - Vivado | worst clean paths, endpoint, rel / cal2 - Vivado |
|---|---|---|---|---|---|
| rv_soc s1 | 104.0 | 94.2 | 108.0 | -25 ps (sd 104, n 6757) | +993 / -371 ps (sd 575 / 270) |
| bram s1 | 139.9 | 122.4 | 138.9 | -76 ps (sd 371)* | +815 / +24 ps (sd 184 / 87) |
| bram s2 | 140.3 | 123.8 | 139.6 | +12 ps (sd 110, n 4109) | +842 / +2 ps (sd 168 / 141) |
| rv_big s1 | 100.3 | 88.5 | 102.6 | -11 ps (sd 144, n 9132) | +1023 / -186 ps (sd 470 / 259) |
(* bram s1 before the clock sinks were separated.) cal2 matches Vivado per net to ~±25 ps on average; on the CPUs it
is optimistic per path by 0.2-0.4 ns: Vivado puts the xMUX exit of a 6LUT into the LUT's cell delay (0.124 ->
0.33-0.36 ns on rv_soc's worst path, three such LUTs), which nextpnr charges 20 ps. rel is ~0.8-1.0 ns pessimistic per
path.

## Resume commands
- queues (restartable): build/fimp/q_task2.sh a|b (task 2), build/fimp/q_fix.sh (reruns of invalid runs with the next
  free tag), build/fimp/q_xmux.sh (complementary imports), build/fimp/q_last.sh (q_fix, then hft_tick s1 once)
- tables: `python3 flow/fimp_cmp.py rrtc_g3o24`; merge: `python3 flow/fimp_merge.py A B`; timer:
  `python3 flow/fimp_timer.py <import> [--exact <exact name>]`; placement check: `python3 flow/place_check.py`
- probe session: `bash build/fimp/srv_run.sh <tag>`, Tcl files into ...\build\fimp\srv\in\NNN.tcl, results ...\out;
  `touch ...\srv\in\quit`. Library: `set ::FIMP_LIB_ONLY 1; source .../srv/fi.tcl; fimp_one $src $out <top>`.
- variant runs: rrtc_g3o24 (rrt-run3 binary, critReroute=3, reroute-outmux-delay=240), seeds 1-3 x 4 designs on
  build/chipdb-rcal-a6pd-cdi, exported.

## F7 / F8 mux groups (branch fimpmux, 2026-11-23, agent l1base)
`vivado/full_import.tcl` placed cells one by one; a MUXF7 / MUXF8 placed after the 6LUTs of its shape is refused
("Shape is trying to block loc SLICE_..A6LUT, however cell .. is already placed"). On the dsp_pipeline rv_big (LUT8
tree, two MUXF7 inputs through export-made LUT1 pass-throughs) the three muxes went elsewhere, the leftover cells sent
the import into `place_design`, and its Physical Synthesis In Placer replicated `u_cpu.reg_op2[*]` (nets into the
DSP48E1 inputs): every rv_big seed INVALID. The xr import had the fix since 10ca76c.
- `vivado/mux_group.tcl` now holds `xf_class`, `xf_mux_members`, `xf_place_group` (moved from build_rte.tcl, one copy;
  `xf_place_group` also returns how the group was placed). Both scripts source it from their own directory; every
  launcher that copies build_rte.tcl / full_import.tcl copies mux_group.tcl next to it.
- `place_fixed` places each mux group first (one `place_cell`, fallback muxes first then LUTs); the rest as before.
  verdict.txt line 2 ends with `mux_groups_placed N mux_groups_fallback N mux_groups_failed N`.
Checks [R]:
- build_rte.tcl, master vs branch, same sources, fresh runs: xr_dd_on_rv_big_na_s1_p5_exact (one group,
  `xf_group SLICE_X0Y75 7 together`) and xr_l1_def_bram_s1_p5_exact (no mux): slack.txt, paths_noicap.txt,
  place_log.txt, route_log.txt, route_status.rpt, verify_all.txt, verify_place.txt, status.txt, import_mode.txt and
  the .edf byte-identical; timing.rpt / paths_*.rpt differ only in the Date and Command header lines; times.txt
  (run times) differ.
- full_import.tcl: bram s1 (no mux) re-import l1fimpG vs l1fimp1 (master, md5 2e0b7a6c): slack.txt, verify.txt and
  every other output identical apart from report headers, run times and the new verdict fields (0 / 0 / 0). The
  branch Tcl (md5 5c3ea710, mux_group.tcl md5 0496b981) is equivalent to 2e0b7a6c for designs without F7/F8 muxes
  (no group: the same commands in the same order). rv_big s1 l1fimpG = l1fimpM (the earlier one-file patch):
  slack.txt identical (WNS -3.201, FAITHFUL_FMAX), mux_groups_placed 1.

## Composed pair by default, ICAP paths in the composition (branch fimpmux, 2026-11-23, agent l1base)
- `flow/full_import.sh`: a single import that ends INVALID_FMAX (a Vivado-routed split sink near WNS) runs the pair
  itself: `<tag>a` (FIMP_SWITCH=0 FIMP_SPLIT_DUMP=1 FIMP_CLEAN_DEPTH=200) and `<tag>b` (+ FIMP_SPLIT=xmux), then
  `flow/fimp_compose.py` with `--json build/exact/npr/<name>/routed.json --pinmap build/exact/src/<name>/pinmap.json`
  into `<single>/compose.txt` and a COMPOSED line in build/fimp/results.txt. FIMP_AUTO_PAIR=0 turns it off.
- `split_dump` also lists the paths from and to the ICAPE2 (i-lines, up to 10 per endpoint within 1.5 ns of the full
  WNS / 0.5 ns of the full WHS). `fimp_compose.py` composes them and prints the full WNS / WHS with its own bound
  (window edge or 10th path of an endpoint, minus the largest loss a path can take: per sink its loss plus its
  structural co-loss); line "full WNS / WHS certified" or "... not certified" before the verdict line.
- `fimp_compose.py` composes the B side with the netlist structure too, so its per-sink worst paths are bounds and are
  no longer printed as values (rv_mul s1: "B-side worst -3.009" was such a bound; now -2.584 = the A-side value).
Checks [R]: the A-side output of fimp_compose (every line but the B-side and full lines) is unchanged on the eight
existing pairs (rv_mul s1 / s3, rv_soc s1, rv_big s2 / s3, hft_tick s1-3), apart from the "(per-sink path)" note
the B side printed on rv_mul s1 and hft_tick s1 / s3. rv_mul s1 single (l1fimpH) INVALID_FMAX -> auto pair
l1fimpHa / Hb -> FAITHFUL_COMPOSED -2.584 (= the hand-run pair), full WNS -2.642 certified (66 ICAP paths, lowest
unseen-ICAP bound -1.349), full WHS -0.034 certified; Ha's split_sinks.txt and slack.txt equal the old A import's,
its split_paths.txt the same lines (order aside) plus the i-lines. bram s1 single with this Tcl (md5 3175db84):
slack.txt identical to l1fimp1 (single imports do not run split_dump).

## Multi-root nets chained: the default class (branch fimp-mr, checker items 67 / 71, 2026-11-25)
- A net whose 6LUT O6 leaves its site by the direct pin AND the xMUX pin has two roots. The old class imposed one root
  and let Vivado route the other subtree (a split net). `set_routes` now imposes such a net as ONE chained tree
  (`chain_string`: each root but the last with its subtree in braces, the next root at the top level, the form the
  bitstream decode writes); Vivado joins the roots by the tile pip between them (CLBLL_LL_A->>CLBLL_LL_AMUX), which
  counts as ours. A net the chained form does not route falls back to the old one-root path.
- A fixed net can read ROUTE_STATUS CONFLICTS (DRC RTSTAT-6) until route_design has run once (rv_soc s1: a net routed
  through an empty slice's LUT); the old class always ran route_design for its split nets, so with every multi-root
  net chained such nets now form the route_design call when nothing else needs it (routes stay fixed; verify_nets
  checks every pip after it). verdict.txt line 2 ends with `chained_nets N conflicts_to_route_design M` (information).
- This is the DEFAULT class for new full imports (full_import.tcl af91f048 + mux_group 94ace6ae; flow/exact_mode.py
  TCL_CLASSES). It is not an equivalence of the old class: it changes results on split-net designs on purpose, so a
  pair compared in a table comes from ONE class. `FIMP_CHAIN=0` gives the old class's behaviour (with the same md5:
  such a run is recognised by chained_nets 0 with nets_split > 0; do not pair it with a default-class run).
- The split-net rule (every path through a split net is unclean) applies to old-class results; the new class leaves
  no split net where every multi-root net chains.
- Composed values (`FAITHFUL_COMPOSED`, fimp_compose.py): "composed; one measured case 98 ps optimistic; superseded".
  rv_soc s1 (l1_tm): composed -1.626, the faithful import in the new class -1.724.
- Evidence (build/dfxtime, results C:\Users\finnf\open-dfx-xc7-vivado\dfxtime\mrF): bram s1 and sk3 (no split net)
  equal to 8cc58ea2 in every output but the report Date / Command header lines and the line order of net_delays.txt;
  rv_soc s1 l1_tm: FAITHFUL, 1730 / 1730 nets ours, 8 chained, 0 split, wns_noicap -1.724 (old class INVALID_FMAX
  -1.904); hft_tick s3 l1_tm: FAITHFUL, 7898 / 7898 ours, 58 chained, 0 split, wns_noicap -5.212 (old class 58 split,
  INVALID_FMAX). Those runs used d8de6479 = this class without the two verdict information fields (TCL_EQUIV).

## Per-run Tcl directories and Tcl provenance (branch rtecopy)
Until rtecopy every launcher copied build_rte.tcl / full_import.tcl / mux_group.tcl into the shared result directory
($RTE_OUT, Windows build/exact, build/fimp, ...), so a run could source another checkout's Tcl that a concurrent run had
copied there (seen 2026-11-24: build_rte.tcl of branch xrcarry in build/exact). Now the nine launchers (rte_dump_vivado,
depth_vivado_slot3, dfx_exact_vivado, dpf_vivado, place_vivado, sa_xqueue, viv_strategy_run, full_import, route_xtime)
stage the scripts per run (flow/tcl_stage.sh: <out>/tcl_runs/<name>.<time>.<pid>.<rand>/ with tcl_md5.txt), and
build_rte.tcl / full_import.tcl copy that tcl_md5.txt into every result directory. full_import.sh now runs from its own
checkout (it always changed to ~/open-dfx-xc7 before). flow/exact_mode.py: `--tcl DIR...` prints the versions;
seen() refuses a table whose results sourced different versions, after TCL_EQUIV:
| canonical | equal to | evidence |
|---|---|---|
| build_rte.tcl e7419b1c + mux_group.tcl 0496b981 | build_rte.tcl 63bedc0d (before the split) | the moved procs are verbatim; outputs byte-identical (l1base round 2, step 1a) |
| build_rte.tcl e7419b1c + mux_group.tcl 0496b981 | build_rte.tcl 3db2bf90 + mux_group.tcl 0496b981 (rtecopy) | xr import cdbx_A_rv_soc_na_s1: slack / verify_all / verify_place / place_log byte-identical to the 63bedc0d import |
| full_import.tcl a90ab8b6 + mux_group.tcl 0496b981 | full_import.tcl 8cc58ea2 + mux_group.tcl 0496b981 (rtecopy) | full import l1_tm_bram_s1: slack, verify*, place_log byte-identical to l1fimpU |
| build_rte.tcl e7419b1c + mux_group.tcl 0496b981 | build_rte.tcl 6d7e7dfa + mux_group.tcl 94ace6ae (xrcarry: carry-slice groups) | default build (no carry-di-bypass: no group forms): xr import cdbn_A_rv_soc_na_s1 (Windows build/cdbp1x vs build/cdbp1m, master b249672) slack / verify_all / verify_place / place_log byte-identical; also = round-1 xr_cdb_A (63bedc0d); earlier 5 / 5 A designs (build/cdb NOTE) |
| full_import.tcl a90ab8b6 + mux_group.tcl 0496b981 | full_import.tcl 8cc58ea2 + mux_group.tcl 94ace6ae (xrcarry) | full import l1_tm_bram_s1_p5_cdbxcfimp: slack, verify, verify_place / pins / paths / sitepips / intrasite / alias, place_log byte-identical to l1_tm_bram_s1_p5_cdbe2efimp (master Tcl); FAITHFUL |
Rule for a new TCL_EQUIV entry: only when the diff between the two versions is exactly the rtecopy hunk (the
tcl_md5.txt copy), or when outputs are shown byte-identical (slack, verify*, place_log) on one xr import AND one full
import; the evidence goes into the table above. The same check is in flow/fimp_compose.py (A / B of a pair) and
flow/fimp_cmp.py (variant against base): both read tcl_md5.txt and refuse mixed versions outside TCL_EQUIV (same
override, printed as a NOTE line).
full_import.sh: claims are `$OUT/claims/<name>` (Windows mkdir, atomic), and results.txt / queue.log are `$OUT/results.txt`
and `$OUT/queue.log`, next to the shared result directories (Windows build/fimp), for every checkout.

Not covered yet (same hole class, follow-up): place_vivado.sh copies build_xtime.tcl to a shared run.tcl in its work
directory (the reference tool's own-flow numbers come from it); viv_strategy_run.sh copies viv_strategy.tcl to a shared
run.tcl; dpl_vivado.sh copies dpl_dump.tcl. These scripts write no tcl_md5.txt.

Procedure for running workers: switch a launcher copy to rtecopy only at a pair boundary (never between the two sides
of a pair); label old results with `flow/tcl_fingerprint.py --write RESULT_DIR LOG` (refused when the log does not name
the result or when more than one version of a file matches); EXACT_TCL_UNRECORDED=1 only for a result whose log
matches no known version, and say so in the table.

Results made before rtecopy are "unrecorded" (EXACT_TCL_UNRECORDED=1 lets them pair with recorded ones);
flow/tcl_fingerprint.py identifies the Tcl of an old run from the script echo in its Vivado log and can write an
inferred tcl_md5.txt (`--write RESULT_DIR LOG`).

## Split-net rule (2026-11-24, check item 67; branch splitrule)
Finding (build/dfxtime, build/check item 67): verify_paths flagged a path only when one of its sink pins was routed by
the reference tool; a path through a SPLIT net (a net with two output pins in one site, whose other subtree the
reference tool routed) was called clean when its own sink kept our pips, although the split changes the net's
topology and so its delay (rv_soc s1: 9 CE endpoints called clean were 50-66 ps off against the bitstream decode).
RULE: every path through a split net is UNCLEAN. Applied in Python on the stored files (no Tcl change, so no new Tcl
class): flow/fimp_splitrule.py reads verify.txt (SPLIT nets), verify_pins.txt (their sink pins), paths_noicap.txt and
verify_paths.txt (the 200 worst paths, one per endpoint) and verdict.txt.
- flow/fimp_cmp.py verdict(): a FAITHFUL_FMAX becomes INVALID_FMAX when its first path through a split net lies within
  0.5 ns of WNS; UNKNOWN_SPLIT when the files are missing (never certified).
- flow/fimp_compose.py: the composed setup value is certified only when no path of A through a split net lies within
  0.5 ns of it (hold paths are not stored with their pins: the rule covers setup only).
- Figure under the rule when a value loses certification: the worst listed path through no split net; because the
  lists hold one path per endpoint, the clean WNS lies in [WNS of the import, that figure]. That figure leaves out
  the paths through split nets, which still exist: it is not the design's WNS.
Not done (follow-up): the same rule inside full_import.tcl verify_paths (would change verdict.txt and make a new Tcl
class; needs one xr and one full import first).
Audit of the stored certified values: build/cdb/splitaudit (audit.py, out_tm_v2.tsv, out_rest.tsv, AUDIT.txt).
