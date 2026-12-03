# I/O timing against the staged Vivado references (tag iotime, 2026-11-15)

Input: docs/wip/staged-vivado-runs.md (commit 9772d67). Scratch build/iotime/. Worktrees: build/src/nextpnr-iotime
(branch iotime of upstream/openXC7_nextpnr, from the 0047 release commit d493c819), build/iotime/wt (branch iotime of
this repo, flow changes), build/iotime/wt_head (detached HEAD, the "without" side of equality proofs).

## Item 4: hold-fix Vivado validation (bufr_p10_hold_{rel,up,msfix}_s1)

### Bug 1: EDIF defines BUFR twice (flow export, reference comparisons only)
- Cause: yosys `write_edif` (0.70+186, and upstream 3718f7f13 backends/edif/edif.cc line 197) lists every module of
  the design as a cell of the external library LIB, the top included. EDIF names are case-insensitive; the gap design's
  top is `bufr`, so LIB holds `bufr` (the top's unused copy) and `BUFR` (the primitive), and Vivado stops at
  `[EDIF 20-93] Cell 'BUFR' ... has been defined before`. Any top or module whose name equals a primitive's in another
  case hits it (bufr, fdre, carry4, ...). The product path (ofx build -> nextpnr JSON) writes no EDIF.
- Reproducer: `read_json` of designs/rte/bufr_p10_hold_rel_s1/netlist.json, `write_edif -pvector bra t.edf`:
  `(cell bufr` at line 77 and `(cell BUFR` at line 110 of the external LIB (build/iotime/edif/before.edf).
- Fix: flow/edif_lib_fix.py removes the LIB copy of a module that the DESIGN library defines, that no instance takes
  from LIB, and whose name collides ignoring case with another LIB cell; nothing else changes. Called after every
  `write_edif` in flow/qor_xtime.py (write_netlist), flow/xroute.py (export) and flow/route_xtime.py (vref).
  flow/synth_area.py has the same yosys call and is left alone (another agent's file).
- Before/after: bufr netlist.edf before: Vivado read fails (EDIF 20-93, status rc 1 step read, all three names);
  after: read passes (next failure below). bram_vref netlist.edf: `fix()` removes nothing, file byte-identical.

### Bug 2: BUFR output unmapped in the xroute export (flow/xroute.py)
- Cause: nextpnr packs BUFR as BUFR_BUFR without X_ORIG_PORT_* attributes, so `Netlist.canon_of` cannot map the
  BUFR's O net back to the yosys netlist (`driver_unmapped 1`): the 8 flip-flops of the g0 domain got a new, undriven
  clock net, and Vivado stopped at place_design with `[DRC NDRV-1] ... json_import$16 are undriven`.
- Fix: `bufg_ports` gains `"BUFR": {"I": "I", "O": "O", "CE": "CE", "CLR": "CLR"}` (identity map, as for BUFG).
  BUFIO / BUFH probably need the same; not tested (no design at hand).
- Before/after (export stats of iot_bufr_hold_rel): before `driver_unmapped 1, pin_rewire_to_new 8, pin_same 30`;
  after `pin_same 39`, no undriven used net in netlist.json.

### Equality proof for designs without a BUFR (requested by the coordinator after the change sat uncommitted in the
shared tree from 03:57 to 04:15; it was then restored to HEAD there)
- No exact export was made by anyone in that window: no netlist.edf / export.json newer than 03:57 in build/exact/src,
  build/exact/xr, designs/exact (Windows); the only EDIFs written were my own (designs/rte/bufr_p10_hold_* and iot_bufr_*).
- `python3 -I build/iotime/proof_export.py <flowdir> <flowdir>/../proofout NAME` exports a measured name in xr mode
  exactly as flow/exact_src.py does (lutram_full, the run's routed.json), once with the changed flow (build/iotime/wt)
  and once with HEAD (build/iotime/wt_head), into scratch. Names: syn3_rv_soc_c10_s1_exact,
  syn3_hft_tick_bbase_s1_exact, syn3_rv_big_bbase_s1_exact. All 16 files each: const_routes.txt constraints.xdc
  export.json export_lr.json io_lr.txt lockpins.txt macros.txt macros_lr.txt names.json netlist.edf netlist.json
  pinmap.json pinmap_lr.json place.txt routes.txt top.txt. `diff -rq` with vs without: only export.json differs, in
  its `"npr"` provenance line (the scratch path); every other file, netlist.edf included, byte-identical, for all
  three. Against syn3's measured export in build/exact/src: the same (only the `"npr"` line).

### Result: Vivado's timer on nextpnr's placement and routing (mode fixed, route import ok 17 partial 0)
`python3 build/iotime/bufr_export.py` (re-export as iot_bufr_hold_<v>), then
`python3 flow/route_xtime.py vivado --names iot_bufr_hold_rel iot_bufr_hold_up iot_bufr_hold_msfix --run`.
Outputs /mnt/c/Users/finnf/open-dfx-xc7-vivado/build/rte/iot_bufr_hold_<v>/.

| variant | nextpnr's final hold (its own timer) | Vivado WHS | THS / failing | Vivado worst hold path |
|---|---|---|---|---|
| hold_rel (release, no fix) | -0.05 ns FAIL (g0 -> sys clock) | -1.061 | -3.720 / 4 of 12 | g0 -> sys_clk, datapath 0.825, clock skew +1.598 |
| hold_up (-o hold-fix -o hold-fix-upstream) | +0.06 PASS | -1.061 | -3.720 / 4 | same path, same numbers |
| hold_msfix (+ route-min-scale 0.39) | +0.02 PASS | -0.900 | -2.651 / 4 | g0 -> sys_clk, datapath 0.966, skew +1.598 |

- Inside g0 (BUFR domain) Vivado's hold is +0.317 (all variants); every failure is the g0 -> sys_clk crossing.
- Why: Vivado's clock skew on that crossing is +1.598 ns: sys_clk reaches the capture flop through pad -> BUFG
  (route 1.967, BUFG 0.096, leaf 1.624 = DCD 5.175) while g0 goes pad -> BUFR (0.459 + 0.918 + 0.712 = 3.507).
  nextpnr's hold analysis sees almost none of that skew (its slack -0.05 vs Vivado's -1.061): the hold fix repaired a
  violation that is 1 ns smaller than the real one. This is a clock-path (insertion delay) gap of the timer (roadmap
  G9: BUFG / BUFR insertion delay), not a hold-fix bug; hold-fix-upstream changes nothing on the worst Vivado path,
  route-min-scale gains 0.16 ns.
- Not verified: nextpnr's own per-endpoint hold numbers for these runs (only the summary lines above).

## Item 6a: yosys $print cells in the netlist (axi_xbar)
- `$display` in user RTL becomes yosys `$print` cells (axi_crossbar_addr.v line 178: 8 cells, an initial-time message).
  Product path: they ARE in the nextpnr input (examples/axi_xbar/build/impl/axi_xbar.json: 8 `$print` cells, written
  by flow/build_openxc7.py `{synth}; write_json`); nextpnr drops them (axi_xbar_routed.json: 0). The slang frontend
  writes none. The EDIF for Vivado carried them (`[DRC INBB-3] Black Box ... '$print'` at opt_design in mode free).
- Reference fix (master): the three EDIF writers (flow/qor_xtime.py, flow/xroute.py, flow/route_xtime.py) run
  `delete t:$scopeinfo t:$print`. Before/after: axi_xbar EDIF 1 `$print` line -> 0; qor_rv_soc EDIF byte-identical.
  Exact exports syn3_rv_soc_c10_s1 / syn3_hft_tick_bbase_s1 / syn3_rv_big_bbase_s1 re-made with the change against
  HEAD: identical except the "npr" provenance line of export.json (build/iotime/proof_print_with vs
  proof_old_without).
- Product fix: draft only, docs/drafts/ofx-drop-print-cells.patch (`delete t:$print` before `write_json` in
  flow/build_openxc7.py, both frontends). Not verified that the nextpnr result is unchanged with the cells removed.

## Item 6b: GTP wizard output without gtp_w_common.v
- Cause: vivado/gtp_wizard.tcl left `CONFIG.gt0_usesharedlogic=0` (the Vivado 2025.2 default: shared logic in the
  example design), so the core has no GTPE2_COMMON (PLL0OUTCLK is a core input, gtp_w_multi_gt.v line 145) and only
  the example design would hold gtp_w_common.v. The wizard output is right for that setting; the script asked for
  the wrong one.
- Fix (master): `CONFIG.gt0_usesharedlogic 1` in the wizard set list. Rerun (`bash flow/ip_vivado.sh --run
  vivado/gtp_wizard.tcl iot_gtp @out`, 04:33, rc 0): set_log `ok CONFIG.gt0_usesharedlogic=1`; the output now has
  gtp_w_common.v (GTPE2_COMMON at line 120), gtp_w_common_reset.v, gtp_w_support.v; gtp_w_gt.v byte-identical to
  the earlier run. `python3 examples/gtp_lb/gen_top.py <out>` (run in build/iotime/wt) wrote gtp_lb.v: channel 232
  wizard attributes + 10 defaults, common 23 + 5. The gtp_lb build and its Vivado compare were not run.
