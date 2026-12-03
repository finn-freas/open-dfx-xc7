# WIP: routing loss on the real bitstream and a post-route critical re-route pass (router agent, 2026-11-10/11)

Question: for the same placement and LUT pins our own routing is slower under Vivado's timer than Vivado's routing
(full import below exact import, docs/wip/packing-decomposition.md "Evaluation"). How much, where does it sit, and
does a post-route re-route of the critical connections in router2 recover it.

## State (2026-11-11 02:10) - read this first
- **The full import is not a faithful timer yet, in any form.** The existing one (flow/pk_full.sh +
  vivado/build_rte.tcl) leaves 8-15 % of the nets unrouted and Vivado ESTIMATES them (about 400 ps per connection
  optimistic). My completed import (vivado/build_rrt.tcl, flow/rrt_vq.sh) gets most of them onto our pips, but
  7-10 % of the nets still end up on routes Vivado made itself around our fixed nets (often long detours), about one
  hop per worst path on the CPUs. Fmax of a whole import therefore carries an error of several percent in either
  direction, and base and variant do not share it (rv_soc: a net with identical pips in both is 1043 ps in one
  import and 1388 ps in the other). See "Measurement".
- What can be measured cleanly: per connection, and per path over paths whose every hop is verified to be on our
  pips (flow/rrt_verify.py, flow/rrt_clean.py). On that basis the pass is positive on all three designs measured
  (bram, rv_big, rv_soc), no design negative; see "Results".
- Prototype: opt-in, `--router2-opt critReroute=3` (+ `-o reroute-outmux-delay=285`), worktree
  build/src/nextpnr-rrt (9c382b6e + docs/drafts/nextpnr-router-reroute.patch), binaries
  build/nextpnr-build/rrt-run{,2,3} (3 = current). No-op FASM identical to cb_all2 on rv_soc, rv_mul, bram, rv_big s1
  and to cb2_cdi on rv_soc, bram, rv_mul s1. rv_soc s1 bitstream decode + firmware bench 11/11 for rrt_c3,
  rrtc_c3o, rrtc_g3o.
- **Verdict: not adoptable yet, promising.** Not because of a loss but because the acceptance rule (mean gain on
  the full import, no design below base, seeds) cannot be evaluated until the import times our routes on every net.
- Still queued when this was written (one Vivado run each, restartable, see "Unfinished"): exact imports with
  route dumps of rv_big / rv_soc / bram cb2_cdi s1 (tag b8, for flow/rrt_wires.py).

## Measurement

### 1. The existing full import estimates 8-15 % of the nets
`flow/pk_full.sh` + `vivado/build_rte.tcl` set ROUTE on every net and fix the nets Vivado reports as ROUTED. On the
cb_all2 seed-1 runs 120-334 nets are NOT accepted (route_log.txt "partial"): 97 % of them leave their slice through
an xMUX output (5LUT, x5FF, carry, or a 6LUT's O6 taken out through xMUX), whose site routing Vivado has not set
up at that point, so the route is an antenna. `route_design -preserve` should complete them but aborts on every
design (Route 35-341: 9-13 of our fixed routes block a pin Vivado wants for a LUT-RAM WE or a GND tie), so those
nets stay unrouted and the timer estimates them. rv_soc s1 (cb_all2), connections on those nets: 777 ps in the old
full import, 1171 ps once pips are imposed, 1078 ps in Vivado's own routing; the 7778 connections on accepted nets
are identical (780 ps). Every full-import number measured with it (the packing note's table, Finding 16's
"nextpnr's pips imposed") is too high by a design-dependent amount: rv_soc s1 114.8 MHz there, 112.3 MHz completed.

### 2. The completed import (vivado/build_rrt.tcl, a copy of build_rte.tcl; runner flow/rrt_vq.sh)
Pass 1 as before. Pass 2: Vivado routes the not-accepted nets once (`route_design -nets`, which sets the site
routing), then our ROUTE is imposed again, in sweeps (v3, build/rrt/mk_tcl3.py; v2 in build/rrt/build_rrt_v2.tcl
gave the same numbers). A route_design that stops on Route 35-341 is repeated with the blocking nets unfixed (they
are then Vivado-routed, "unfixed NET" in route_log.txt). The exact import through it reproduces the old number
(rv_mul s1 -3.012 ns both). What is left (rv_soc cb2_cdi s1, 1734 nets):
- 85 nets "vivado ... ANTENNAS set": a 6LUT's O6 that we take out through the xMUX pin; Vivado routes it through
  the direct pin, so our tree does not start where its site routing ends;
- 24 nets "vivado ... refused": set_property ROUTE refuses our string in every sweep;
- 12 nets unfixed for Route 35-341;
- about 50 more nets that are reported ROUTED and fixed, but whose dumped route is not ours (e.g. a CE net with 71
  loads: most of our tree plus branches of Vivado's own; pass 1 status CONFLICTS). Not understood.
`flow/rrt_verify.py NAME_full_exact --root rrt2` compares the export with Vivado's route dump (RRT_DUMP=1) net by
net: rv_soc cb2_cdi 1527 of 1689 nets exactly ours (1546 with a one-node tolerance for aliases), 1.16 hops per
worst-50 path on the others; bram 1317 of 1454, 0.58 hops; rv_big 2262 of 2444, 0.94; rv_mul 3.56 hops.
Consequence: the columns "full" below are indicative only. Not tried: MANUAL_ROUTING / SITE_PIPS on the driver's
site to force the xMUX site pip before pass 1 (the likely real fix), or routing the whole design first.

## Step 1: the routing loss and where it sits
Base: cb_all2 on the chipdb with the CARRY4 DI arcs (place_bench `cb2_cdi`, build/chipdb-rcal-a6pd-cdi, the
release-0040 candidate; reason below), seed 1, plus cb_all2 itself (ua_dxy) on rv_soc. Vivado timer, MHz excl. ICAPE2.
| design s1 | exact (Vivado routes) | old full import | completed import (contaminated) | on verified-ours hops of the 50 worst paths: ours - Vivado per path | share of that path | where |
|---|---|---|---|---|---|---|
| rv_soc cb_all2 | 115.2 | 114.8 (-0.4 %) | 112.3 (-2.6 %) | +324 ps (all hops, 0.12 declared not ours) | 3.9 % | 9 of 97 connections carry 48 %; 28 are > +100 ps |
| rv_soc cb2_cdi | 110.7 | - | 104.4 (-5.8 %) | +310 ps | 3.3 % | 9 of 88 carry 73 %; 9 > +100 ps |
| bram cb2_cdi | 151.3 | (cb_all2: -5.5 %) | 140.3 (-7.3 %) | +391 ps | 5.6 % | 6 of 60 carry 91 %: the block RAM output -> first LUT connection of each path (+598, +337, +261, +205, +181 ps) |
| rv_big cb2_cdi | 104.5 | (cb_all2: -5.1 %) | 97.2 (-7.0 %) | +311 ps | 3.0 % | 7 of 66 carry 70 % |
| rv_mul cb2_cdi | 114.2 | (cb_all2: -3.8 %) | 104.4 (-8.6 %) | +415 ps over only 19 verified connections (3.56 hops per path not ours) | not measurable | - |
(`python3 flow/rrt_loss.py <name>_exact --full-root rrt2`; verified-ours form build/rrt/loss_clean.py.)
- The loss is NOT spread: over all connections our routes are faster than Vivado's on average (-13 to -54 ps), and
  on the worst paths most connections are equal; a few carry it. Per distance (rv_soc cb_all2): 0 tiles +0, 1-2
  tiles +81 ps mean, 3-5 +112, 6-10 +66. Per slack rank: about the same per hop for ranks 1-10, 11-25, 26-50.
- So it is a matter of single bad routes (detours, pin choice, branching), not of the delay model's average. A lower
  bound of the Fmax loss is 3-6 % (verified hops only); the hops not on our pips cannot be judged.

### Mechanisms, with examples
1. **Branching off the net's tree.** route_arc() (common/route/router2.cc) seeds the forward search with every wire
   the net already holds within 3 tiles of the sink at cost 0, whatever that wire's delay from the source, and stops
   where the two wavefronts first meet. rv_mul cb_all2: a CE net, sinks 1-3 tiles from the driver, 1982 ps against
   808 ps in Vivado's routing: served from a hex of the tree and back (NE6END -> NR1 -> FAN). bram: block RAM output
   to a LUT one column away over SS6 + SS2 + SW2, another sink over two bounces in a row (BYP_ALT2 -> BYP_BOUNCE2 ->
   BYP_ALT7 -> BYP_BOUNCE7), 1765 ps against 1167.
2. **Slice output pin.** An xMUX output costs about 200 ps more net delay than a direct output and our chipdb does
   not know. Vivado's own routing of our placements (old dumps build/rte_arcs/<d>_own_rcal_s1_vr,
   build/rrt/outcls.py): arcs leaving through LOGIC_OUTS16-23 are 215 ps (rv_soc, 103 wire shapes with both kinds) /
   192 ps (rv_big, 134 shapes) slower than arcs with the same wire sequence from a direct pin; the logic delay of
   paths with the same pins is identical in both imports, so it is in the net delay. Our chipdb times every slice
   output alike (route-timing class clb_site_out, -56 ps) and the site pip xOUTMUX.O6 at 20 ps. For a 6LUT, whose
   O6 can leave through either pin, the router picks by first-hop convenience: rv_soc cb_all2 one such net is +285
   ps on every sink; rv_soc cb2_cdi path 1 has one at 1043 ps against 616. For 5LUT, x5FF and carry outputs there
   is no direct pin: the same 200 ps is missing from the placer's and packer's view (packing agent: xmux-avoid).
3. **Control-set sinks.** The CE / SR pins of a slice's flip-flops are one physical pin with several logical sinks;
   the worst single losses are such nets (rv_big 2136 ps against 1069, rv_mul 2264 against 1010; partly on nets
   that are not verified ours).
4. **LUT route-throughs** are still used (bram: a block RAM output continues through a D LUT); the chipdb times
   them at 20 ps.
5. **Criticality.** cb_all2's chipdb has no CARRY4 DI arcs: on rv_soc cb_all2 the first four connections of the
   worst Vivado path (FF -> LUT -> CARRY4 -> LUT -> LUT -> CARRY4) are not in nextpnr's worst 5 % at all. This is why
   the evaluation uses cb2_cdi.
Wire by wire, ours against Vivado's route of the same connection (`python3 flow/rrt_wires.py
rv_big_p5_cb2_cdi_s1_exact --full-root rrt2 --exact-root rrt`; verified-ours nets only, the tool skips the others;
rv_soc and bram exact dumps are queued, tag b8). rv_big cb2_cdi s1, 44 connections on the 50 worst paths: ours 703
ps, Vivado 670 ps; 22 use identical wires (+1 ps), 17 the same shape on other wires (+32 ps each), the rest:
| ours - Vivado | ours | Vivado | what |
|---|---|---|---|
| +326 ps | D -> OUTS11 -> SR1 -> BYP_ALT1 -> BYP_BOUNCE1 -> GFAN1 -> IMUX36 | D -> OUTS11 -> FAN_ALT1 -> FAN_BOUNCE1 -> IMUX36 | two wires more to re-enter the own tile |
| +252 ps | OUTS11 -> ER1 -> LV18 -> SS6 -> SW6 -> SS2 -> WW2 -> IMUX | OUTS11 -> WR1 -> LV18 -> SW6 -> SS6 -> SS2 -> IMUX | one double more after the long line (fanout 137) |
| +239 ps (two connections) | B -> BMUX -> OUTS21 -> EL1 (-> NR1) -> IMUX | B -> OUTS13 -> ER1 (-> NR1) -> IMUX | same shape, the 6LUT leaves through xMUX: the xMUX charge measured directly, 239 ps |
| +193 ps | BQ -> EE2 -> WR1 -> NN2 -> BYP_ALT5 -> BYP_BOUNCE5 -> IMUX (DSP A13) | BQ -> NN2 -> NL1 -> EL1 -> IMUX | east and back, plus a bounce |
| +187 ps | CMUX -> NW2 -> EL1 -> IMUX | CMUX -> NL1 -> IMUX | a double and a single for one single |
So `reroute-outmux-delay=285` is too high; 240 fits this and the shape statistics (190-215) better.

## Step 2: the prototype (`--router2-opt critReroute=ROUNDS`, off by default)
Published basis: timing-driven negotiated congestion (PathFinder; VPR: cost = crit x delay + (1 - crit) x
congestion) charges a critical connection its delay from the source; connection-based rip-up (CRoute). The pass
(crit_reroute() in router2.cc, after routing is legal and after the optional smoothing pass):
- timing analysis on the routed delays; the connections with the worst setup slack are taken (critRerouteFrac =
  0.05 of the timed sink pins, at most critRerouteMax = 400), most critical first;
- each is ripped up alone and routed again by a shortest-DELAY search from the source wire (Dijkstra on pip + wire
  delay, box of source and sink + critRerouteMargin = 6 tiles) over wires that no other net holds or that the net's
  own tree holds (then only through the pip the tree uses, so the tree stays a tree and other sinks keep their
  pips); LUT route-throughs are closed to the search (critRerouteThru=1 opens them); the LUT input permutation pips
  with their per-pin delays are part of the search, so the connection may arrive on another physical pin;
- kept only if the delay is lower, otherwise the old pips are bound back exactly; the result is legal without
  negotiation; rounds repeat while a connection improves;
- several logical sinks on one physical pin (CE / SR) are re-routed through the one arc router2 binds them by, with
  the group's worst slack (binary 3, build/rrt/edit_groups.py);
- `-o reroute-outmux-delay=PS` (xilinx): the pass charges PS on the site pip xOUTMUX.O6
  (Context::crit_reroute_pip_extra) in the search, in keep-or-restore and in its own slack ranking, so a critical
  6LUT output is moved to the direct pin; the timing report after routing is unchanged (nextpnr's own Fmax can go
  down with it, rv_soc 94.2 -> 92.6 MHz, while Vivado's goes up);
- critRerouteVictims=N (default 0): a second search may pass over wires of nets whose every sink keeps
  critRerouteVictimSlack (0.5 ns); the up to N connections holding those wires are ripped up and routed again over
  free wires; if one cannot, the move is undone. Works (rv_soc: 15 displacing moves), not Vivado-timed;
- if the arch refuses to bind the result, or the worst slack got worse, the routing from before the pass is restored
  (never happened).
Because the first route is untouched, base and variant share every pip except those of the re-routed connections:
no router-draw noise in the routes (a second full router2 run is a new random draw). The noise that remains is the
import's (above).
Checked and not built: router2's criticality exponent / delay weight. The release tree has them hard-coded
(crit_weight = max(0.05, 1 - crit^2)); the earlier draft (docs/drafts/nextpnr-router-timing.patch, rte tree) made
them options (critExp, critFloor, critEstWeight) and screened cexp8 and ew1 on nextpnr's timer only ("within
noise", rv_soc 96.3 against 99.1 MHz for cexp8); they were never Vivado-timed. Its critSeedDelay + critRipupIters
(the same idea as this pass, done by re-negotiating whole nets) was Vivado-timed at +1.9 % mean on the old import.
LUT input pins: router2 already arrives on any interchangeable pin by cost (LUT_PERMUTATION pseudo pips with the
per-pin delays of the chipdb), and so does this pass; nothing to add (packing agent's finding, confirmed).

nextpnr side, seed 1 (own timer; machine at load 12-20, router2 alone takes 6-23 s in the base runs):
| variant | rv_soc | rv_mul | bram | rv_big |
|---|---|---|---|---|
| rrt_c3 on cb_all2: faster in rounds 1/2/3, pass time | 69/12/2, 48 s | 84/6/2, 95 s | 30/12/1, 38 s | 53/./., 124 s |
| rrtc_g3o on cb2_cdi | 87/21/7, 57 s | 167/32/14, 93 s | 50/21/7, 35 s | 119/11/0, 53 s |
| pnr seconds base -> rrtc_g3o | 33 -> 133 | 50 -> 220 | 35 -> 124 | 37 -> 130 |
The search is a plain bounded Dijkstra; margin 2-3 instead of 6 and an A* bound would cut it several times (not done).

## Step 3: results (Vivado timer, seed 1 only)
Variants (flow/rrt_bench.py): rrt_c3 / rrt_c3d = cb_all2 + critReroute=3; rrt2_c3o = + reroute-outmux-delay=285;
rrtc_c3o = the same on cb2_cdi; rrtc_g3o = + CE / SR groups (binary 3).

### Per connection (nets verified ours; build/rrt/gain.py)
| run | re-routed | nextpnr expected | Vivado measured | faster / slower under Vivado | r | Vivado's own route of the same connections |
|---|---|---|---|---|---|---|
| rv_soc cb_all2, rrt_c3d | 77 | -177 ps | 1008 -> 903 (-106 ps) | 52 / 15 | 0.54 | 849 |
| rv_soc cb_all2, rrt2_c3o | 102 | -222 | 1004 -> 867 (-137) | 73 / 10 | 0.57 | 885 |
| bram cb2_cdi, rrtc_c3o | 51 | -214 | 1499 -> 1304 (-195) | 49 / 1 | 0.90 | 1264 |
| rv_big cb2_cdi, rrtc_c3o | 84 | -152 | 842 -> 808 (-35) | 17 / 7 | 0.09 | 799 |
The candidates that were not re-routed are unchanged (rv_soc 601 -> 601 ps, bram 1101 -> 1102): the pair is clean
at connection level. The pass closes about two thirds of the distance to Vivado's routing on the connections it
moves.

### Per path, paths whose every hop is on verified-ours nets in both runs (`python3 flow/rrt_clean.py BASE_full_exact VARIANT_full_exact --root rrt2`)
| design (cb2_cdi -> rrtc_g3o) | endpoints clean in both | slack change mean / median | better / worse | worst of them |
|---|---|---|---|---|
| bram | 125 | +170 / +147 ps | 123 / 1 | -1.773 -> -1.683 ns (147.6 -> 149.6 MHz, +1.3 %) |
| rv_big | 61 | +110 / +120 ps | 37 / 2 | -4.457 -> -4.285 ns (105.7 -> 107.7 MHz, +1.9 %) |
| rv_soc | 6 (too few) | +163 / +24 ps | 4 / 0 | -2.424 -> -2.401 ns |
| rv_mul | 0 (1-2 clean paths of 200 per run: a net that is not ours sits on nearly every path) | - | - | - |

### Whole import (contaminated, indicative only; `python3 flow/rrt_cmp.py rrtc_c3o rrtc_g3o --base cb2_cdi --seeds 1`)
| design s1 | base exact | base full | rrtc_c3o | rrtc_g3o |
|---|---|---|---|---|
| rv_soc cb2_cdi | 110.7 | 104.4 | - | 101.3 (-2.9 %): artifact, the hop that moved has identical pips in both runs and is Vivado-routed differently |
| bram cb2_cdi | 151.3 | 140.3 | 145.1 (+3.4 %) | 145.1 (+3.4 %) |
| rv_big cb2_cdi | 104.5 | 97.2 | 101.8 (+4.8 %) | 101.8 (+4.8 %) |
| rv_mul cb2_cdi | 114.2 | 104.4 | - | 111.0 (+6.3 %) |
| rv_soc cb_all2 (ua_dxy) | 115.2 | 112.3 | rrt_c3d 112.5 (+0.2 %) | rrt2_c3o 113.4 (+1.0 %) |
rrtc_g3o on cb2_cdi over the four designs: -2.9 / +3.4 / +4.8 / +6.3 %, mean +2.9 % (t 1.4, n 4), which is not a
valid sample (see the rv_soc row). 8 variant runs + 5 base runs under the completed import.

### Verdict
- The pass does what it is built for: the connections it re-routes get 100-200 ps faster under Vivado on bram and
  rv_soc, the clean paths gain 110-170 ps on bram and rv_big (+1.3 / +1.9 % on their worst clean path), nothing
  clean gets worse, the bitstream works.
- It cannot be adopted on this evidence: one seed, three designs, and the acceptance metric (full-import Fmax) is
  not trustworthy yet. Its cost is 35-95 s per build (unoptimised), which the user's priority allows.
- Larger and cheaper than the pass itself may be the two model gaps it exposed: the xMUX output charge in the chipdb
  (router, timer and placer would all see it) and the CE / SR shared-pin handling in router2's own cost.

## Unfinished, with resume commands
1. **A faithful full import** (blocks every verdict, also the packing agent's lut-pin-sort full-import numbers):
   set the driver site's xOUTMUX site pip before imposing ROUTE (MANUAL_ROUTING / SITE_PIPS, or route everything
   once and sweep), then require `python3 flow/rrt_verify.py <name>_full_exact --root <root>` to report every net
   on our pips. Find out why ROUTED + fixed nets come out with other routes (rv_soc cb2_cdi s1: net
   `$abc$72565$aiger$o1906`, pass 1 status CONFLICTS).
2. Queued Vivado runs (each waits for a slot; check with `cat build/rrt/vq_b8.res`):
   `bash build/rrt/chain6.sh b8 xd:rv_big_p5_cb2_cdi_s1_exact xd:rv_soc_p5_cb2_cdi_s1_exact xd:bram_p5_cb2_cdi_s1_exact`;
   then `python3 flow/rrt_wires.py rv_big_p5_cb2_cdi_s1_exact rv_soc_p5_cb2_cdi_s1_exact bram_p5_cb2_cdi_s1_exact`
   (wire by wire, ours against Vivado's route of the same connection).
3. Seeds 2-3 (base cb2_cdi exact imports exist; nextpnr runs of rrtc_g3o s2/s3 were started and stopped):
   `DESIGNS="rv_soc rv_mul bram rv_big" SEEDS="2 3" bash build/rrt/np1.sh rrtc_g3o`, then
   `bash build/rrt/chain6.sh s2 rv_soc:cb2_cdi:2 rv_soc:rrtc_g3o:2 bram:cb2_cdi:2 bram:rrtc_g3o:2 rv_big:cb2_cdi:2 rv_big:rrtc_g3o:2 rv_mul:cb2_cdi:2 rv_mul:rrtc_g3o:2`
   (bram cb2_cdi s2 base is already in build/rrt2).
4. Not Vivado-timed: critRerouteVictims (rrtc_g3ov8), the reroute-outmux-delay value (285 from one net; 190-215
   from the shape statistics), margin / window variants (rrt_c3m2, rrt_c3m3, rrt_c3w), cb_all2 (ua_dxy) on bram,
   rv_big, rv_mul.
5. The chipdb form of the xMUX charge (generator: a timing class for the xMUX site exit or the xOUTMUX.O6 site pip)
   and a source-rooted seed / CE-group cost inside route_arc(): both change every route, so they need the
   "route again, no change" control and seeds.

## Resume commands (tools)
- loss tables: `python3 flow/rrt_loss.py rv_soc_p5_cb2_cdi_s1_exact --full-root rrt2`; verified-ours form
  `python3 build/rrt/loss_clean.py rrt2 rv_soc_p5_cb2_cdi_s1_full_exact`
- a completed full import of an exported run: `bash flow/pk_full.sh <name>_exact; RRT_OUT=rrt2 RRT_DUMP=1 bash
  flow/rrt_vq.sh <logtag> <name>_full_exact` (results C:\Users\finnf\open-dfx-xc7-vivado\build\rrt2\<name>, one line
  per run in build/rrt/vq_<logtag>.res); whole chain per item `bash build/rrt/chain6.sh <tag> design:variant[:seed] ...`
- build: `bash build/rrt/rrt_build.sh`; source edits build/rrt/patch_rrt.py + crit_reroute.inc (idempotent) =
  docs/drafts/nextpnr-router-reroute.patch; after a build copy the binary to a NEW rrt-run<N> directory and
  register it in flow/rrt_bench.py (runs queued on an old binary keep it)
- nextpnr runs: `python3 flow/rrt_bench.py --designs rv_soc --variants rrtc_g3o --seeds 1 --run` (rv_mul: `rrtc_g3o_dq`);
  nextpnr-side table `python3 build/rrt/nptab.py 1 cb2_cdi rrtc_g3o`
- tables: `python3 flow/rrt_cmp.py rrtc_g3o --base cb2_cdi --seeds 1`; `python3 build/rrt/gain.py BASE_exact VAR_exact
  build/qor/src/<design>_p5/crit_reroute_g.txt rrt2` (the dump file is overwritten by every run of that design)
- functional check: `bash flow/dpl_check.sh build/qor/oxc7/rrtc_g3o/rv_soc_p5/s1 qor_rv_soc rrtc_g3o_rv_soc_s1`
- scratch (build/rrt, ignored by git): patch_rrt.py, crit_reroute.inc, edit_groups.py, mk_tcl.py, mk_tcl3.py, chain*.sh,
  np1.sh, poll.sh, gain.py, path1.py, vset.py, outcls.py, omux*.py, loss_clean.py, nptab.py
