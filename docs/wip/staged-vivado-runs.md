# Staged Vivado reference runs (runner log, 2026-11-15)

Toolchain at start (toolchain/openxc7/bin/nextpnr-xilinx sha256 22e80d05b895..., oss-cad-suite/bin/yosys 7c3e3396b38c...,
libexec/yosys f59c9e5cabb0...; full list build/staged/hashes_start.txt). No nextpnr or yosys was run by these items.
All runs through vivado/vivado_slot.sh. Scratch: build/staged/.

## 1. SERDES / IDELAY / IDDR / ODDR specimens (G7)
- Command: `flow/ip_vivado.sh --run vivado/build_gt_timing.tcl iospec @.`
  (first launch from a detached shell printed rc=1 within 1 s without starting Vivado, log build/staged/item1.log; the same
  command from a normal shell ran.)
- Run: 02:19 - 02:45 (about 26 min), one Vivado invocation, exit status 0 (BUILD_GT_TIMING_DONE).
- All 11 specimens GTT_END rc 0 (sp_iserdes_sdr/ddr, sp_oserdes_sdr/ddr, sp_iddr_oddr, sp_idelay_var, sp_idelay_t0/8/16/24/31).
- Outputs: /mnt/c/Users/finnf/open-dfx-xc7-vivado/ip/iospec/out/<design>/{arcs.txt,arcs_synth.txt,io_in.rpt,io_out.rpt,paths_*.txt,*.bit,...},
  vivado.log, stdout.txt in ip/iospec.
- Table: `python3 build/src/nextpnr-gtt/himbaechel/uarch/xilinx/gen/io_timing.py --arcs <the 11 arcs.txt, :N for tap designs 0/8/16/24/31> --out build/staged/io_timing.inc`
  -> build/staged/io_timing.inc (94 arcs: IDELAYE2 22, ILOGICE3_IFF 8, ISERDESE2 21, OLOGICE3_OUTFF 9, OSERDESE2 34).
  IDELAYE2 IDATAIN->DATAOUT: tap 0 = 243 / 815 ps, per tap 64.97 / 95.97 ps (fast min / slow max), fitted through IDELAY_VALUE 0 and 31.

## 2. Pad-arc table, other I/O standards (vivado/build_xdc4.tcl, x_pad_a, x_pad_b)
- Command: `bash vivado/slot_run.sh stg_xdc4 build_xdc4.tcl designs/xdc x_pad_a x_pad_b x_lat_src x_lat_net x_lat_early x_lat_xsrc` (items 2 and 3 in one queue; one Vivado per name).
- x_pad_a 02:57-03:02 (352 s), x_pad_b 03:05-03:11 (367 s), both rc 0. (First launch from a detached shell died silently; relaunched 02:48 with setsid.)
- Outputs: /mnt/c/Users/finnf/open-dfx-xc7-vivado/build/stg_xdc4/<name>/ (pad_arcs.txt, in_paths.rpt, out_paths.rpt, pairs.txt, ...; the .bit files are still there).
- Table: `flow/xdc_pads.py` main() with CONFIG["vivado"] pointed at build/stg_xdc4 (no file changed) -> build/staged/pads_table.txt (Slow-corner max delay in ns per key).
  Inputs: LVCMOS33 1.489, LVTTL 1.508, LVCMOS25 1.378, LVCMOS18 0.975, LVCMOS15 1.036, LVCMOS12 1.150, HSTL_I 0.916, HSTL_I_18 0.878, HSUL_12 0.894, SSTL15 0.849, SSTL135 0.868, SSTL18_I 0.877, DIFF_SSTL15/135 0.900, LVDS_25 0.960.
  Outputs (STD/DRIVE/SLEW) e.g. LVCMOS12/4/SLOW 3.065, LVCMOS18/12/FAST 2.132, LVCMOS25/4/SLOW 3.607, HSTL_I/12/SLOW 2.090; full list in the file.
- Timing: x_pad_a worst out slack -2.474 ns (q_reg[0]/C -> o[0], datapath 6.262), worst in +5.765; x_pad_b out -1.872 (datapath 5.673), in +6.130.

## 3. Clock latency / uncertainty / jitter references (x_lat_*)
- Same queue as item 2; x_lat_src 03:15-03:19, x_lat_net 03:24-03:29, x_lat_early 03:30-03:34, x_lat_xsrc 03:42-03:48; all rc 0.
- Outputs: build/stg_xdc4/x_lat_*/ (pairs.txt, paths.rpt, timing.rpt, hold_paths.rpt ...). Raw pairs.txt numbers (setup, worst path):
  - x_lat_src: clk->clk slack -7.764 (req 10.000, datapath 5.554); inputs +2.607
  - x_lat_net: clk->clk slack -2.590 (req 10.000, datapath 5.554); inputs +0.597
  - x_lat_early: clk->clk slack -8.364 (req 10.000); inputs +2.007
  - x_lat_xsrc: clk_a->clk_a +5.140 (req 10), clk_a->clk_b -9.873 (req 2.000, datapath 12.123), clk_b->clk_b +5.330 (req 8)
  - every paths.rpt shows Clock Uncertainty 0.035 ns (Vivado's default system-jitter term).
  What each design's latency constraint is: designs/xdc/x_lat_* and docs/xdc-coverage.md "set_clock_latency"; not interpreted here.

## 4. Hard-block pin timing, Vivado-timer replay of a hardblock-timing placement
- Not run. No staged command exists in the notes (docs/wip/release.md item 5 only says "Vivado-timer check of the hardblock-timing placements").
  Chosen route: exact import of build/qor/oxc7/rel_off/rv_soc_p5/s1 (cmd = `-o hardblock-timing --placer static`, nextpnr 94.93 MHz).
  `python3 flow/exact_src.py rv_soc rel_off 1 --name stg_hb_rv_soc_s1_exact --run` -> FileNotFoundError:
  /home/finnf/open-dfx-xc7/build/exact/npr/stg_hb_rv_soc_s1_exact/routed.json (that run dir only holds nextpnr.log and status.json; the routed json is gone).
  Regenerating the placement with the recorded command (binary build/nextpnr-build/rel04/nextpnr-himbaechel via ofx/npwait.sh, log build/staged/hb_rv_soc_s1/nextpnr_run.log) failed (rc 125):
  `ERROR: LUT '$techmap73627$abc$72565$lut$aiger$o3773.A[2]$LUT$$auto$alumacc.cc:578:replace_alu$8428.genblk1.slice[0].genblk1.carry4$split$muxcy0$PACKED_CARRY4$$S[0]': X_ORIG_PORT_A6 names logical input '', which this cell does not have`
  No Vivado run was started.

## 5. Hold fixing: hold-fix-upstream and route-min-scale (bufr_p10_hold_{rel,up,msfix}_s1)
- Command: `python3 flow/route_xtime.py vivado --names bufr_p10_hold_rel_s1 bufr_p10_hold_up_s1 bufr_p10_hold_msfix_s1 --run` (vivado_slot.sh, slot 1); two Vivado invocations 02:48 and 02:59, script rc 0.
- Result: all three FAILED inside Vivado at read: `ERROR: [EDIF 20-93] Cell 'BUFR' view 'VIEW_NETLIST' library 'LIB' has been defined before. [C:/Users/finnf/open-dfx-xc7-vivado/build/rte/bufr_p10_hold_<n>_s1/bufr.edf:109]` (status.txt rc 1, step read). No timing numbers.
- Outputs: /mnt/c/Users/finnf/open-dfx-xc7-vivado/build/rte/bufr_p10_hold_*_s1/status.txt; logs build/rte/vivado_20261115_024832.log, vivado_20261115_025927.log.

## 6. AXI interconnect (axi_xbar)
- `bash vivado/slot_run.sh stg_axi build_rtl.tcl build/axi_xbar/vsrc axi_xbar_10ns axi_xbar_5ns` (03:01-03:16, rc 0 both) and
  `bash vivado/slot_run.sh stg_axi_xtime build_xtime.tcl build/axi_xbar/xtime/src axi_xbar_10ns_placed axi_xbar_10ns_free`.
- Vivado's own flow (build/stg_axi/<name>/{timing.rpt,util.rpt,*_routed.dcp}): 10 ns WNS +3.810, WHS 0.066, 1132 LUT / 1211 FF, synth 99 s impl 89 s; 5 ns WNS -0.020 (2 failing endpoints, TNS -0.039), WHS 0.069, 1169 LUT / 1211 FF, synth 101 s impl 131 s.
- Vivado timer on nextpnr's placement (axi_xbar_10ns_placed, rc 0): setup worst slack 1.827 ns (0 failing), hold 0.079, pulse width 4.020; place 21.58 s, route 40.99 s; place_missed.txt has 651 lines.
  Files build/stg_axi_xtime/axi_xbar_10ns_placed/{timing.rpt,paths_vivado.txt,worst_paths.txt,place_missed.txt,status.txt}.
- axi_xbar_10ns_free FAILED: status rc 1 step opt, `ERROR: [Common 17-39] 'opt_design' failed due to earlier errors.`; cause in vivado_axi_xbar_10ns_free.log: `ERROR: [DRC INBB-3] Black Box Instances: Cell '$flatten...u_xbar.axi_crossbar_rd_inst.s_ifaces[0].addr_inst.$/home/finnf/open-dfx-xc7/examples/axi_xbar/src/axi_crossbar_addr.v:178$display$59161' of type '$print' has undefined contents and is considered a black box.` (yosys $print cells left in the EDIF).

## 7. GTP compares
- Steps of flow/gt_vivado_queue.sh run through flow/ip_vivado.sh (not the polite wrapper): wizard (vivado/gtp_wizard.tcl, ip/gtp), gtp_b3 (ip/gtpb), gtp_nv (ip/gtpn, xc7a200tsbg484-1); all rc 0 (log build/staged/lane2.log, 03:31-03:40). pcie_ip, fuzz, gtp_lbm not asked.
- Our side rebuilt in build/staged/gtp_b3 and build/staged/gtp_nv with `ofx build --run` (installed toolchain, nextpnr-xilinx seed 1; the existing examples/*/build had no .bit).
- `flow/gt_compare.py <part> ours.bit vivado.bit build/staged/cmp_<d>`:
  - gtp_b3 (xc7a35tcpg236-1): unknown bits 0 / 0; attributes equal 151, differ 0, only ours 0, only vivado 0.
  - gtp_nv (xc7a200tsbg484-1): unknown bits 0 / 0; attributes equal 153, differ 0, only ours 0, only vivado 0.
  Vivado bits: ip/gtpb/out/gtp_b3/gtp_b3.bit, ip/gtpn/out/gtp_nv/gtp_nv.bit.
- Wizard-attribute compare (gtp_lb): wizard sources generated (ip/gtp/out/ip/gtp_w/*, props_default.txt and props_set.txt, 596 lines each). NOT completed:
  `python3 gen_top.py <wizard dir>` (run on a copy in build/staged/ex) -> FileNotFoundError: .../ip/gtp/out/ip/gtp_w/gtp_w_common.v
  (the wizard output has no gtp_w_common.v and no GTPE2_COMMON instance, so gtp_lb.v cannot be generated). No gtp_lb build was started.

## Toolchain hashes at the end
Unchanged (nextpnr-xilinx 22e80d05b895..., yosys 7c3e3396b38c..., libexec/yosys f59c9e5cabb0...): no run straddled a change.
Derived bulk (stg_xdc4 *.bit, stg_axi *.dcp, build/staged/gtp_*/build) was left in place; a removal was refused by the sandbox. Disk free after all runs: 229 GB.

## 8. sv-tests Vivado column
- Not run: it was already run on 2026-11-07 (docs/wip/breadth.md stage 5). Logs
  /mnt/c/Users/finnf/open-dfx-xc7-vivado/svtests/vivado_{0,60,...,600}.log hold 622 SVT_END lines, 473 with rc 0 (raw count,
  `grep ^SVT_END | $3==0`). The table in docs/sv-frontend.md still says "pending" because `svtests_run.py vivado-ingest` was
  never applied; not ingested here (it rewrites build/svtests/results.json, outside build/staged).
