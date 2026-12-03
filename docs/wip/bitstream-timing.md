# Bitstream timing: Vivado's timer on a decoded bitstream (`flow/b2n_time.sh`)

A second Vivado yardstick that needs nothing but the finished bitstream: the decode the bits equivalence check uses
(`flow/bit2netlist.sh`: bit2fasm + fasm2bels) gives a structural netlist of placed primitives (`design.v`) and a Tcl
file (`design.xdc`) with every cell's LOC / BEL and every net's route as FIXED_ROUTE; Vivado reads both, applies the
design's own constraints and reports timing. It covers assembled DFX bitstreams (a module build's full `.bit`), which
the pip-level import of a nextpnr run (vivado/full_import.tcl) does not, and it times the routes the bitstream has.
Branch `dfxtime` (checker items 44, 57).

Status: NOT VERDICT-GRADE (checker items 67 B1 / 71); validated class: block RAM + logic only; absolute numbers are
quoted from the faithful pip-level import: the decode leaves out the delay of a LUT O6 leaving its slice through
the output mux (LUT note), so its paths through such an exit are optimistic until the decode is fixed. On block RAM + logic +
carry designs five of five bram builds agree
with the faithful pip-level imports to the picosecond, setup and hold, and the gate now compares the FASM's pips
with the decoded routes (a dropped branch fails it). Missing: a second design class. Every other FAITHFUL import has
DSP48E1 or LUT-RAM (decoder limits), BUFR (fasm2bels asserts) or MMCM / PLL, where the decode is gate-CLEAN but
times 5 ns off the reference (sk3, below): the gate does not cover clock-tile parameters. Designs with LUT-RAM
(rv_soc and everything with its register file): the decode leaves their write-enable nets as antennas, the gate
says NOT CLEAN and no number counts (see Limits).

## Use

    flow/bit2netlist.sh --setup            # once per checkout (fasm2bels venv, prjxray worktree)
    ICAP_SITES= flow/b2n_time.sh --run NAME path/to/top.bit TOP constraints.xdc [PART]
    flow/b2n_time.sh --run --list FILE     # lines "NAME BIT TOP XDC PART ICAP_SITES|-": one Vivado session

- Decode into `build/b2n_time/NAME/b2n` (connection database `build/b2n/conn_<part>.db`, built on first use as
  `ofx check equiv --from bits` does). `ICAP_SITES` is required: the ICAPE2 sites the design uses, empty (`-` in a
  list) for none. fasm2bels cannot see an ICAPE2; bit2netlist.sh adds one per listed site.
- Vivado (`vivado/vivado_slot.sh`, one session per call; Tcl staged per run with `flow/tcl_stage.sh`, `tcl_md5.txt`
  in every result) writes `$B2N_TIME_OUT/NAME` (default `C:\Users\finnf\open-dfx-xc7-vivado\build\b2n_time\NAME`):
  `gate.txt`, `slack.txt`, `paths_setup.tsv` / `paths_hold.tsv` (200 worst endpoints each with site / bel),
  `paths_noicap.rpt`, `timing.rpt`, `cells_loaded.txt`, `gate_vivado.txt`, `route_status*.rpt`. `PROBE=<file of
  endpoint pins>` (or `PROBE_DIR` with `NAME.txt`) adds a full report per pin and the pips of every net on it.
- Analysis settings are vivado/full_import.tcl's: the design's constraints read with `read_xdc` after the netlist,
  no other timing setting (Vivado's default clock uncertainty), noicap = paths between sequential cells other than
  ICAPE2, `-nworst 1`, 200 worst per check.

## Synthesis step

`b2n_time.tcl` runs `synth_design` on `design.v` with every restructuring switched off (`-flatten_hierarchy none
-no_lc -no_srlextract -keep_equivalent_registers -resource_sharing off -fsm_extraction off`, no inference) because a
plain `link_design` of the structural Verilog creates no `<const0>` / `<const1>` nets, whose routes `design.xdc` sets
(`set_property expects at least one object` on `<const0>`). The gate proves per build that it changes nothing: every
`design.v` instance is in Vivado's design with the same type and INIT, nothing else is there except the GND and VCC
drivers of the two constant nets (`flow/b2n_cells.py`).

## The decode-clean gate (`gate.txt`; its first line goes with every number)

A build gives a value only when its gate is `GATE CLEAN`:
- every signal net ROUTED / INTRASITE / NOLOADS on the decoded routes (no unrouted, partial or antenna net); Vivado
  places and routes nothing;
- every primitive placed (the GND / VCC pseudo cells excepted);
- the constant nets: no cell pin left unrouted except LUT inputs (the constant pins of unused LUT inputs);
- fasm2bels orphan sinks only on `bit2netlist.sh`'s `ORPHAN_OK` (block-RAM REGCLK / CLK pins, which the decode ties
  to VCC; they appear as unrouted nodes, not pins, of `<const1>`);
- the cell proof above;
- the pip proof (`flow/b2n_pips.py` on `pips_all.txt`): every configured INT_L / INT_R pip of the FASM is in a
  decoded route and no decoded route has one the FASM does not set (constant tie-offs from GND_WIRE / VCC_WIRE /
  GFAN excepted). A branch the decode drops fails the gate: rv_soc s1 now fails on 7 FASM pips on 3 nets (the
  dead-CARRY4 branch INT_L_X28Y17.NW2BEG1.LOGIC_OUTS_L23 ... INT_R_X25Y18.BYP_ALT1.WW2END0 and a second dead branch
  at X27Y17 / X28Y22); bram s1-s5, the negative control and sk3: pips SAME (dfxtime\b2nt4).

## Rule of use

- Both sides of a comparison on ONE yardstick (decode or pip-level import), never one side from each.
- Endpoints are matched to nextpnr (and to a pip-level import) by site, bel and pin, never by cell name: the decode
  names cells by site (`CLBLM_R_X33Y8_SLICE_X52Y8_C_FDRE`) and re-expresses every LUT as a LUT6_2 over its physical
  pins.
- Only builds whose gate is CLEAN; no DSP48E1 (fasm2bels has no DSP model).

## Validation (step 0, 2026-11-24)

Builds: the l1base timing-mapping builds tm_bram_s1..s5 and tm_rv_soc_s1/s2/s4/s5, bitstreams regenerated from their
FASM; references: their pip-level imports `build\fimp\l1_tm_<d>_s<n>_p5_l1fimpU` (full_import.tcl a90ab8b6).
Decode runs: `dfxtime\b2nt3` (b2n_time.tcl 862a3bcb; the committed version only adds `-show_all` to the constant-net
route report, none of these runs had an unrouted constant pin).

| build | gate | wns_noicap decode / ref | WHS decode / ref | worst-200 setup endpoints within 10 ps (ref-clean) | ref verdict |
|---|---|---|---|---|---|
| bram s1 | CLEAN | -1.986 / -1.986 | 0.096 / 0.096 | 200 / 200 | FAITHFUL |
| bram s2 | CLEAN | -1.719 / -1.719 | 0.132 / 0.132 | 200 / 200 | FAITHFUL_FMAX (2 split nets) |
| bram s3 | CLEAN | -1.924 / -1.924 | 0.153 / 0.153 | 200 / 200 | FAITHFUL |
| bram s4 | CLEAN | -1.844 / -1.844 | 0.131 / 0.131 | 200 / 200 | FAITHFUL_FMAX (1) |
| bram s5 | CLEAN | -1.693 / -1.693 | 0.092 / 0.092 | 199 / 199 (1 ref-unclean) | FAITHFUL_FMAX (1) |
| rv_soc s1 | NOT CLEAN (15 antenna nets) | (-1.610 / -1.626 composed) | -0.103 / -0.103 | 107 / 169 | INVALID_FMAX |
| rv_soc s2 | NOT CLEAN (21) | (-2.484 / -2.514) | -0.013 / 0.037 | 75 / 162 | FAITHFUL_FMAX (22) |
| rv_soc s4 | NOT CLEAN (14) | (-2.118 / -2.134) | -0.076 / -0.076 | 102 / 168 | FAITHFUL_FMAX (11) |
| rv_soc s5 | NOT CLEAN (14) | (-2.241 / -2.259) | 0.076 / 0.076 | 45 / 144 | FAITHFUL_FMAX (17) |

Hold endpoints: the references keep no hold path list, so they were re-run with their own Tcl version (full_import.tcl
of ce9de0d, a90ab8b6; sources by that version's fimp_src.py from the same exports) plus 200-worst hold and setup
lists with the reference's cleanliness rule (build/dfxtime/s/refhold.tcl, results dfxtime\refhold). Every re-run
reproduced its reference's verdict and wns_noicap exactly. Worst-200 HOLD endpoints within 10 ps on reference-clean
paths (s/s0d_hold.py): bram s1 200 / 200, s2 198 / 198 (2 at the list boundary not in the decode's 200), s3 200 / 200,
s4 200 / 200, s5 200 / 200; WHS identical. (rv_soc: 194 / 194, 196 / 196, 199 / 199 matched hold endpoints agree,
but the gate is NOT CLEAN, no value.)

Negative control (bram s1 with ONE route changed in the FASM: the branch of CLBLM_L_X32Y58 C_FDRE/Q to BRAM_R_X37Y55
takes EE2 + EE2 instead of EE4): gate CLEAN; of the 200 worst setup endpoints 196 identical and 4 changed (+2 ps), of
the 200 worst hold endpoints 198 identical and 2 changed (-2 / +49 ps), every changed endpoint on that net (start
CLBLM_L_X32Y58_SLICE_X50Y58_C_FDRE). The decode sees the route the bitstream has, and nothing else moves.

The rv_soc s1 differences, attributed (probe: the pips of every net on the path, decode vs nextpnr's route):
- 9 CE endpoints (-50..-66 ps): every net on these paths carries exactly nextpnr's pips in the decode (the CE net
  make_patterns_logic$7992: 77 / 77 pips); the reference import has that net SPLIT (Vivado rerouted part of it,
  34 of our pips missing). The decode has the true route; the reference's path-cleanliness check (verify_paths)
  only flags Vivado-routed sink pins, not a split net's changed topology, so it called these paths clean.
- 5 D / S endpoints (+15..+16 ps): all through the net CARRY4 O[3] -> LUT I4 at CLBLL_L_X28Y16. nextpnr's net has a
  second branch to the CYINIT (AX pin) of CARRY4 xr_514 at CLBLM_R_X25Y18, a carry cell whose only output drives
  nothing; fasm2bels drops a cell with no used output, and with it that branch, so the decode's net has one sink
  fewer and is 16 ps faster. The reference has the true route (one more load).
- the LUT-RAM WE endpoints (first run: 56 of them -5..+445 ps off): the decode's WE nets (below).

## Limits

- LUT-RAM: fasm2bels' SLICEM model (models/clb_models.py) picks one macro per site from the four LUT modes (RAM64M
  if all four are RAM and not all small, RAM32M if all small) and takes WE from the site's WE / CE pin through
  WEMUX; each site macro's WE gets its own net, so the shared route tree is split and stubs stay behind: ANTENNAS
  nets, LUT-RAM WE endpoints -5..+445 ps off. The gate catches it (rv_soc: NOT CLEAN). Same code as the equivalence
  check's LUT-RAM pairing failure (RAM64X1S returned as a site-named RAM64M), a different defect: the pairing is cell
  granularity, the timing defect is net connectivity. Owned by the b2nlut worker.
- Dead cells: a cell whose outputs drive nothing (left in the netlist by synthesis, placed and its inputs routed by
  nextpnr) is not in the decode, nor is the route branch to it; its driver nets are a load lighter (16 ps on rv_soc
  s1). The gate now catches it through the dropped route branch (pip proof).
- No DSP48E1. No BUFR (fasm2bels asserts on HCLK_IOI RCLK: sk1, sk2).
- MMCM / PLL: sk3 (bufrskew, MMCM with BUFG feedback + PLL with internal feedback, FAITHFUL import) decodes
  gate-CLEAN (cells, pips) but times wns 7.413 / WHS -0.967 against the reference's 2.149 / -7.234: the decoded
  MMCME2_ADV / PLLE2_ADV parameters are not the design's: the decode writes COMPENSATION "INTERNAL" on the MMCM
  (the design feeds it back through a BUFG) and "ZHOLD" on the PLL (internal feedback in the design), and
  CLKIN1_PERIOD 11.111 / 8.333 against the design's 10.000; the design's netlist has MMCME2_BASE / PLLE2_BASE, which
  carry no COMPENSATION parameter (s/sk3comp.sh). Neither the cell proof (INIT only) nor the pip proof sees it. Out
  of scope until the decode carries the clock-tile parameters and the gate compares them.
- ICAPE2: must be declared (`ICAP_SITES`). The earlier `bit2netlist.sh` exit 1 on the bram decodes (orphan sink
  CFG_CENTER_MID_*/CFG_CENTER_ICAP0_CLK) was not a decode bug: bit2netlist.sh's default `ICAP_SITES=ICAP_X0Y0` added an
  ICAPE2 the bram design does not have, and its clock spur had no source. With `ICAP_SITES` empty the decode exits 0
  (design.v was complete either way). The launcher now requires the variable, and the spur is not on the allow-list.

## Multi-root nets (cheap check for vivado/full_import.tcl)

A LUT output that leaves its site by both the direct pin (A) and the mux pin (AMUX) gives a net with two site
output pins; full_import.tcl imposes only one root and leaves the other subtree to Vivado (the split nets). The
decode writes such a route as ONE tree: the first root's node, the first subtree as a braced branch, then the
second root's nodes continuing at the top level:

    { CLBLL_L_X28Y14/CLBLL_LL_A { CLBLL_LOGIC_OUTS12 NN2BEG0 IMUX_L47 CLBLL_LL_D5 } CLBLL_LL_AMUX CLBLL_LOGIC_OUTS20 NW2BEG2 IMUX44 CLBLM_M_D4 }

Vivado joins the two by the CLB tile pip `CLBLL_LL_A->>CLBLL_LL_AMUX` (the output mux). Trial on the rv_soc s1 export
(net $abc$45296$aiger$o1111, the net full_import imposed only from CLBLL_LL_A; s/mr_trial.tcl, placement and
LOCK_PINS from the export, then `set_property ROUTE` and `FIXED_ROUTE`):
- full_import's form, two top-level groups `{ { A ... D5 } { AMUX ... D4 } }`: accepted, all 8 pips set, but
  ROUTE_STATUS = ANTENNAS (the AMUX tree is not connected to the driver);
- the decode's form above: ROUTE_STATUS = ROUTED, 9 pips (the 8 plus `CLBLL_LL_A->>CLBLL_LL_AMUX`), with ROUTE and
  with FIXED_ROUTE.
Port (checker item 67 B3, branch dfxtime on 875a03d): vivado/full_import.tcl `chain_string` imposes a multi-root net
as one chained tree (roots in build order, then reversed, both route-name styles); the pips Vivado adds between two
root nodes count as ours; a net the chained form does not route takes the earlier one-root path (`FIMP_CHAIN=0`
forces that path everywhere). A new Tcl class (flow/exact_mode.py TCL_CLASSES), not an equivalence entry. Evidence
(dfxtime\mrA = master 8cc58ea2, mrB / mrC = ported 99d24af5 / 13b32925, mrD = master on the same source):
- no split net: bram s1 and sk3 (FAITHFUL), every output byte-identical but the reports' Date / Command lines (the
  output directory) and the line order of net_delays.txt (same lines); verdicts FAITHFUL both.
- rv_soc s1: all 8 multi-root nets chained (join pip X->>XMUX each), split nets 0 (master on the same source: 8,
  INVALID_FMAX, wns_noicap -1.904), BUT one net that master imports as OURS ($u_cpu.cpuregs$rdreg[1]$q[2], 75 nodes,
  all ours) ends ROUTE_STATUS CONFLICTS -> verdict INVALID; no other net holds any of its nodes (verify_conflicts.txt
  empty), cause open. wns_noicap -1.724 (rank 1 through a chained net), outside the expected window: at the same
  endpoint the decode gives -1.519; the 205 ps are one LUT arc, the sink LUT at SLICE_X50Y21 (import: LUT5 I3,
  falling, 0.329 ns; decode: LUT6 I0 over the physical pin, rising, 0.124 ns); every net delay on the path is equal.
  The two yardsticks differ in the LUT model of a fractured LUT, not in routing.
- hft_tick tm s3: 58 multi-root nets, all chained; split nets 0 (master: 58, 911 Vivado-routed sinks); no split net
  of another kind remains; 7 nets CONFLICTS (same side effect) -> INVALID; wns_noicap -5.212, 147 / 200 worst paths
  clean, first clean rank 1.
CONFLICTS cause and fix (d8de6479): a fixed net can read ROUTE_STATUS CONFLICTS (DRC RTSTAT-6 "partial route
conflicts") until route_design has run once - on rv_soc s1 a register net routed through an empty slice's A LUT
(route-through A1 -> A in SLICE_X51Y7); none of the chained nets is involved (unrouting each one leaves the conflict,
no other net holds any of its nodes; s/cfdiag.tcl). full_import.tcl calls route_design only for split / pending
nets, so with every multi-root net chained it never ran. Now the nets reading CONFLICTS form the route_design call
when nothing else needs it (their routes stay fixed; verify_nets checks every pip after it). Runs dfxtime\mrF:
- bram s1, sk3: byte-identical to master 8cc58ea2 (report Date / Command lines and net_delays.txt line order
  excepted), FAITHFUL;
- rv_soc s1: FAITHFUL every net on our pips, 1730 / 1730 ours, 0 split, 0 diff, worst 200 paths all clean,
  wns_noicap -1.724 (master on the same source: INVALID_FMAX -1.904; the composed value -1.626 was 98 ps optimistic;
  the decode's -1.519 differs by one LUT arc model, see the LUT note);
- hft_tick s3: FAITHFUL, 7898 / 7898 nets ours, 0 split, 0 diff, worst 200 all clean, wns_noicap -5.212 (master:
  58 split, INVALID_FMAX); its 7 CONFLICTS nets had no LUT route-through and cleared the same way.

## LUT note: the two yardsticks' LUT arcs (rv_soc s1)

Every leaf LUT's input arcs dumped in both (s/arcs2.tcl, arcs3.tcl -> dfxtime\arcs2; s/fl5.py): of 4996 arcs on the
same physical bel pin on both sides, 226 differ, all with the FULL IMPORT slower, by +0.17..+0.24 ns (import ~0.30-0.36
ns where the decode has ~0.12); 83 of the full import's worst-200 paths (mrF) cross a cell with such an arc. The
worst path's case (SLICE_X50Y21 B6LUT, physical A1): same bel and pin on both sides, the import's LUT5 INIT through
its pin locks equals the decode's LUT6 INIT (A1 positive-unate on both), the B5LUT half unused on both; so it is NOT a
LUT on a wrong bel or pin. Ruled out as the cause: MANUAL_ROUTING left on a site (0 sites after the import; clearing
all and update_timing changes no arc, s/fl8.tcl), LUT5 vs LUT6 cell type (LUT6 cells are affected too), pin-lock
permutation (slow arcs ~5 % in every lock class, s/fl9.py).

Cause (s/fl10.py, fl11.py, checker item 71.3): every one of the 226 slower arcs is fed by a net whose driver leaves
its slice through the slice OUTPUT MUX with xOUTMUX = O6 (218 directly; the other 8 on nets with an O6-xMUX exit
too), and every arc fed through an xOUTMUX = O6 exit is slower (0 equal); arcs fed through an xMUX carrying O5,
x5Q or XOR are equal on both sides (162 / 676 / 224). So the delay of the O6 -> xMUX output mux (+0.17..+0.24 ns)
is booked by the full import (real cell, real site pip xOUTMUX:O6, the next LUT arc) and missing in the decode,
whose netlist represents that exit without the output-mux delay. The import is the one to trust; the decode needs
the fix (until then absolute numbers come from the import; decode values through an O6-xMUX exit are optimistic).
