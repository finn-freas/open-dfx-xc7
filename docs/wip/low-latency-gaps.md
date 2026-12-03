# WIP: low-latency capabilities (GT, source-synchronous I/O, clocking, constraints, determinism)

Agent note, started 2026-11-10 evening. Deliverable: docs/low-latency-roadmap.md (fact table + gap list).
Scope (user, 2026-11-10): the tool stays a general open Vivado replacement; this workstream makes it strong at what
latency-sensitive designs need. No application IP here.

## State
- Step 1 (facts): done, table in docs/low-latency-roadmap.md section 1.
- Step 2 (gap list): docs/low-latency-roadmap.md section 2.
- Step 3 (closed 2026-11-10): G1 (GT tiles equal to Vivado on 3 designs), G3 (GT output clocks derived), G2 as far
  as it goes offline (buffer-bypass example builds, bits equal, handshake sim PASS). See "Results" below.
- Nothing of this agent is running. Last commit 7aec9aa + this note.

## Files
- examples/gtp_1000x/gen_top.py writes examples/gtp_1000x (standard: GT 8b/10b + buffers) and examples/gtp_1000x_ll
  (8b/10b off, TX/RX buffer bypass, RX on the recovered clock).
- Logs: build/trading/ (build_*.log open builds, viv_*.log Vivado runs, cmp_*/gt_compare.txt tile compares).
- Vivado outputs: /mnt/c/Users/finnf/open-dfx-xc7-vivado/ip/gtpl/out (gtp_lbm), .../ip/gtpx/out (gtp_1000x, _ll).

## Resume commands
```
python3 examples/gtp_1000x/gen_top.py
(cd examples/gtp_1000x && ../../bin/ofx build --run)
(cd examples/gtp_1000x_ll && ../../bin/ofx build --run)
# Vivado reference, one invocation for both (vivado/vivado_slot.sh through flow/ip_vivado.sh):
W=/mnt/c/Users/finnf/open-dfx-xc7-vivado/ip/gtpx
for d in gtp_1000x gtp_1000x_ll; do mkdir -p $W/designs/$d; cp examples/$d/src/$d.v examples/$d/constraints/$d.xdc $W/designs/$d/; done
flow/ip_vivado.sh --run vivado/build_gtp.tcl gtpx @designs @out gtp_1000x:gtp_1000x:xc7a35tcpg236-1 gtp_1000x_ll:gtp_1000x_ll:xc7a35tcpg236-1
for d in gtp_1000x gtp_1000x_ll; do python3 flow/gt_compare.py xc7a35tcpg236-1 examples/$d/build/impl/$d.bit $W/out/$d/$d.bit build/trading/cmp_$d; done
python3 flow/gt_compare.py xc7a35tcpg236-1 examples/gtp_lbm/build/impl/gtp_lbm.bit /mnt/c/Users/finnf/open-dfx-xc7-vivado/ip/gtpl/out/gtp_lbm/gtp_lbm.bit build/trading/cmp_gtp_lbm
```

## Results
- 2026-11-10 20:40, commit ca281a9: roadmap page, both examples, flow/gt_clocks.py + hook in flow/build_openxc7.py.
- Open builds (plain openXC7 flow of the repo prefix): gtp_1000x and gtp_1000x_ll build to bitstreams, 0 unknown
  bits on decode (344 / 343 GT features), logs build/trading/build_gtp_1000x*.log.
- Derived clocks: txusrclk / rxusrclk 16.000 ns, nextpnr reports PASS at 62.50 MHz; .frames identical with and
  without (build/trading/frames_before_gtclk.md5). User create_clock on a net wins (build/trading/xdc_t).
  nextpnr-xilinx rejects create_clock on get_pins ("targets other than get_ports or get_nets").
- Release-track nextpnr-himbaechel (build/nextpnr-build/combo + build/chipdb-rcal-a6pd, through ofx/npwait.sh):
  both examples place, route and write FASM; the GTP_CHANNEL / GTP_COMMON FASM lines are identical to the
  nextpnr-xilinx build (429 and 397 lines, 0 differ; build/trading/himb/).
- UG482 v1.9 read (public PDF): no numeric GTP latency table. GTP TX buffer bypass is NOT an auto mode: TXSYNC_OVRD
  must be 1, TXSYNCMODE / TXSYNCALLIN / TXSYNCIN are reserved (GND), TXOUTCLKSEL must be 011 or 100, sequence
  DLYSRESET -> PHINIT -> PHALIGN -> DLYEN. RX single-lane auto mode: RXSYNCMODE 1, RXSYNCALLIN = RXPHALIGNDONE,
  RXDDIEN 1, RXOUTCLKSEL 010, RXDLYSRESET pulse under 50 ns after CDR lock.
- Vivado (one invocation used of the two allowed, 20:49-20:55, slot 2): gtp_lbm, gtp_1000x, gtp_1000x_ll all JOB_OK,
  no critical warning. Outputs /mnt/c/Users/finnf/open-dfx-xc7-vivado/ip/gtpx/out/<design>/ (bit, dcp, cells.txt,
  timing.txt). Earlier waiters (17:45, 20:31) died without taking a slot (PC sleep; a setsid job does not outlive
  the wsl.exe call: run Vivado waits as a background task of the session).
- GT tile compare (build/trading/cmp_<design>/gt_compare.txt; cmp_*_before = first builds): first builds
  143 / 142 / 143 attributes equal, 0 differ, 7 only in Vivado (INV_* of unconnected clock pins); after
  flow/gt_json_defaults.py sets those inversions: 150 / 149 / 150 equal, nothing else (commit 10d5bc3).
  Note: flow/gt_compare.py reuses a decoded ours.fasm in the output directory; delete the directory after a rebuild.
- Vivado 2025.2 does not derive TXOUTCLK / RXOUTCLK for GTPE2 (timing.txt: "no clock driven by root clock pin:
  u_ch/TXOUTCLK"), so gt_clocks.py is more than Vivado does without a wizard XDC.
- Incident: the gt_clocks hook (ca281a9) raised KeyError on build_pr_native's proxy netlists and stopped another
  agent's partition-pin builds until their fix 6c18d2b; eef7673 overwrote that fix by mistake (hook was already
  non-fatal by then), restored in 7aec9aa. flow/gt_clocks.py was also syntactically broken for under a minute
  around 20:42 while the hook was still fatal. Builds that failed in 20:37-20:43 should be rerun.

## Open items (in value order)
1. G4 GT timing arcs: none in nextpnr. Source: report_timing from the Vivado checkpoints above
   (ip/gtpx/out/*/ *.dcp, e.g. setup of TXDATA to TXUSRCLK2, clock-to-out of RXDATA), then the hard-block timing
   option. Needs one Vivado run (open_checkpoint + report_timing -from/-to the GT pins).
2. G1 rest: gtp_b3 and gtp_nv (xc7a200t MID tiles) compares, wizard attribute design gtp_lb, GTGREFCLK fuzz:
   `flow/gt_vivado_queue.sh gtp_b3 gtp_nv wizard fuzz`, then flow/gt_compare.py as in the resume commands.
3. Add gtp_1000x, gtp_1000x_ll, gtp_lbm (+ a stored Vivado GT-tile reference) to install/release_regress.sh: that
   file has the release agent's uncommitted hunks, so not done here.
4. G5 `ofx ip gt` attribute calculator + reusable reset / alignment sequencers; G6 fabric 1000BASE-X PCS + MAC
   (not started; the roadmap prefers flow capability first).
5. G8 RGMII Vivado compare (docs/wip/breadth.md item 7), G7 SERDES timing.
6. A constant-tied (not unconnected) invertible GT clock pin: Vivado's bits not observed.
7. TXOUTCLK -> MMCM -> BUFG is not followed by gt_clocks.py.

## Round 2 (2026-11-10 21:00 on): G4 GT timing arcs, then G7 / G8
Rules for this round (coordinator): shared flow files only through a scratch copy, tested with one flat and one
build_pr_native build, then moved into place; install/release_regress.sh is the release agent's; at most 3 Vivado
invocations.
- Vivado budget: invocation 1 of 3 was WASTED (21:05, ran 20 s): the job list was passed as comma-separated
  arguments and cmd.exe splits batch-file arguments at commas. vivado/build_gt_timing.tcl now reads
  <workroot>/jobs.txt; dry-run it first with `yosys -q -c` and stubbed Vivado commands (scratch stub.tcl).
- Invocation 2 of 3 (queued 21:10, log build/lowlat/viv_gtt_a2.log, work dir
  /mnt/c/Users/finnf/open-dfx-xc7-vivado/ip/gtt): gtp_1000x_ll checkpoint with clocks on u_ch/TXOUTCLK and RXOUTCLK
  (arcs.txt = every timing arc of the GTPE2 cells, paths_*.txt / rpt_*.txt = boundary paths), four SERDES / IDELAY /
  IDDR gap designs (arcs for G7), nv_rgmii on xc7a200t (bitstream + io_in / io_out reports for G8).
- Invocation 2 result (21:24-21:38): gtp_1000x_ll arcs OK (copy in build/lowlat/viv/): 295 channel arcs, but Vivado
  DISABLES and zeroes the setup / hold arcs of pins tied to constants, so only the 23 clock-to-out arcs carry values
  (RXDATA 0.472 / 1.127 ns fast-min / slow-max against RXUSRCLK2). SERDES designs OK (G7 data: ISERDESE2 D setup
  -0.035 / hold 0.166 vs CLK, CLKDIV -> Q 0.653; OSERDESE2 D1-4 setup 0.625-0.800 vs CLKDIV, CLK -> OQ 0.472;
  IDELAYE2 IDATAIN -> DATAOUT 1.295, C setup / hold; IDDR, ODDR, BUFIO 1.532, BUFR 0.982; slow-max values).
  nv_rgmii FAILED in Vivado: `[Place 30-578] Found un-associated IO delay instances` (IDELAYE2 x5; the LiteX
  IDELAYCTRL has RDY unconnected and no IODELAY_GROUP: the same unexplained failure as gap design "idelay", which
  builds once the IDELAYCTRL has a LOC). Also the staged constraints.xdc line 165 is glued to the next comment
  (`-asynchronous# RGMII ...`, flow/eth_rgmii_build.py appends rgmii_io.xdc without a newline). G8 stays open.
- Invocation 3 of 3 (queued 21:36, work dir .../ip/gtt2, log build/lowlat/viv_gtt_b.log): gt_spec (flow/
  gt_timing_specimen.py: every GT data pin behind its own flip-flop, so all arcs are live), gtp_lbm checkpoint,
  and mode xtime for gtp_1000x_ll and gtp_lbm (flow/gt_xtime.py: our netlist + the placement of the draft build
  build/lowlat/np/<design>_on1). The Vivado budget is then used up.
- First draft result (table with the 23 clock-to-out arcs only): gt-timing times the RX boundary; rxusrclk of
  gtp_1000x_ll goes from 353.98 MHz (GT pins untimed) to 166.69 MHz, critical path u_ch.RXDATA1 clk-to-q 1.127 ns ->
  LUTs -> err flip-flop; gtp_lbm usrclk 299.13 -> 150.94 MHz (target 125).
- nextpnr draft: worktree build/src/nextpnr-gtt (release head 9c382b6e), build dir build/nextpnr-build/gtt
  (build/nextpnr-build/gtt_build.sh, ninja -j4), patch script build/lowlat/gtt_patch.py: `-o gt-timing`, table
  gt_timing.inc (SETUP / HOLD rows = pin, clock pin; CLKQ rows = clock pin, output pin; exact pin names).
- Invocation 3 result (21:42-21:50): gt_spec OK (it even routes; 463 live arcs), gtp_lbm checkpoint OK, both xtime
  jobs FAILED at read_edif (`No files found to match top module`: the EDIF must be named after the top; the Tcl now
  copies it to <top>.edf as vivado/build_xtime.tcl does, dry-run with stubs). Vivado budget used: 3 of 3.
- Draft built and measured with the full table (commit 5774c0d): docs/drafts/nextpnr-gt-timing.{md,patch}.
  gtp_1000x_ll rxusrclk 353.98 -> 166.69 MHz, gtp_lbm usrclk 299.13 -> 166.89 MHz, critical path = GT boundary,
  arc values equal to Vivado's report; option off = unpatched base (FASM identical, both designs).
  Runs: build/lowlat/np/<design>_{base,off2,on2}/ (script build/lowlat/run_gtt.sh <design> <tag> [-o gt-timing]).

## State at hand-back (2026-11-10 22:10): nothing running, no lock held
G4 decided as far as offline evidence goes: the opt-in draft works and is a no-op when off. NOT yet shown: slack of
one placement in both timers. One Vivado invocation closes it (needs the coordinator's go-ahead, budget is spent):
```
flow/ip_vivado.sh --run vivado/build_gt_timing.tcl gtt3 @.      # staged: our netlist + on2 placement, both designs
# then per design: /mnt/c/Users/finnf/open-dfx-xc7-vivado/ip/gtt3/out/<d>/paths_setup_{from,to}.txt (Vivado) against
# build/lowlat/np/<d>_on2/report.json (critical_paths, detailed_net_timings); place_missed.txt lists cells Vivado
# did not take at our BEL.
```
Rebuild the table / draft from scratch:
```
python3 flow/gt_timing_specimen.py build/lowlat/spec        # specimen for mode synth of build_gt_timing.tcl
git -C upstream/openXC7_nextpnr worktree add --detach $PWD/build/src/nextpnr-gtt 9c382b6e   # if the worktree is gone
git -C build/src/nextpnr-gtt apply $PWD/docs/drafts/nextpnr-gt-timing.patch
python3 build/src/nextpnr-gtt/himbaechel/uarch/xilinx/gen/gt_timing.py --arcs build/lowlat/viv/gt_spec/arcs.txt \
  build/lowlat/viv/gtp_lbm_dcp/arcs.txt build/lowlat/viv/gtp_1000x_ll/arcs.txt \
  --out build/src/nextpnr-gtt/himbaechel/uarch/xilinx/gt_timing.inc
bash build/nextpnr-build/gtt_build.sh
```
Open, in order: (1) the staged same-placement run; (2) G8: LOC or IODELAY_GROUP for the LiteX IDELAYCTRL in the
staged RGMII XDC and the missing newline in flow/eth_rgmii_build.py's XDC append, then mode synth of
build_gt_timing.tcl on nv_rgmii (job line in /mnt/c/Users/finnf/open-dfx-xc7-vivado/ip/gtt/jobs.txt) and an IOI
compare; (3) G7: specimens for ISERDESE2 / OSERDESE2 / IDELAYE2 / IDDR / ODDR like gt_spec, then the table mechanism
for the I/O logic bels; (4) GT examples into the release regression (release agent's file); (5) a row for
nextpnr-gt-timing in docs/drafts/README.md.

## Round 3 (2026-11-10 22:10-23:20): same-placement slack, RGMII in Vivado, io-timing
Two more Vivado invocations (coordinator), both used and both good.
- (1) gtt3, 22:21-22:23: xtime for gtp_1000x_ll and gtp_lbm, all cells placed at our BELs. Compare:
  `python3 flow/gt_timing_compare.py build/lowlat/np/<d>_on2s/<d>.sdf build/lowlat/viv/xt_<d> <period> build/lowlat/cmp_xt_<d>.txt`.
  Worst boundary path, nextpnr timer vs Vivado: slack 10.001 vs 10.725 ns (gtp_1000x_ll), 2.008 vs 2.816 ns
  (gtp_lbm): ours pessimistic by 0.72 / 0.81 ns. All 23 endpoints: slack difference -0.70 .. +0.85 ns.
  (on2s = on2 rerun with --sdf, FASM identical; nextpnr's SDF net delays are shorter than the timer's own, so the
  per-endpoint table is SDF-based and the two worst paths are from the timer's report.)
- (2) gtt4, 22:52-23:02: nv_rgmii builds in Vivado with LOC IDELAYCTRL_X0Y1 + the newline fix in the staged XDC.
  `python3 flow/rgmii_compare.py xc7a200tsbg484-1 <staged xdc> build/lowlat/rgmii/ours.bit <vivado bit> build/lowlat/rgmii/cmp`:
  303 equal, 33 only ours (known ZSRVAL / SRUSED / unused input buffer classes), 0 only Vivado.
  Correction to round 2: flow/eth_rgmii_build.py does NOT append rgmii_io.xdc; the glued line was only in the staged
  copy, so no flow file was changed.
- G7: `-o io-timing` added to the draft (build/lowlat/io_patch.py, io_patch2.py on top of gtt_patch.py; the exported
  docs/drafts/nextpnr-gt-timing.patch has all three). Runs build/lowlat/g7/<design>_{off,off2,on,on2}/,
  build/lowlat/rgmii/np_{off,on}/ (the 200T SoC on the draft binary with the stock himbaechel chipdb).
- Found for the XDC / timer owners: a generated clock on a forwarded-clock output port is not supported (TX ports
  untimed), and DDR set_input_delay edge pairs get a zero requirement.
- NOT started: G5 (`ofx ip gt`). Specimens for the I/O cells (flow script not written; would need Vivado).
- Nothing running, no lock held.

## Round 4 (2026-11-10 23:30 on, offline)
- G5 done: ofx/ip_gt.py + `ofx ip gt` in ofx/cli_ip.py (edited in a scratch package tree build/lowlat/ofxpkg; a
  flat build (blinky_b3, frames identical to the existing build) and a native DFX build (dfx_b3, rc 0) ran through
  it before the file was moved into place). Validation `python3 flow/gt_ip_check.py` -> RESULT PASS; end-to-end
  wrapper builds build/lowlat/ipgt/b_gtp_1000x{,_ll}.
- Timer gaps: designs/xdc/x_fwdclk, designs/xdc/x_ddr_in, rows in docs/xdc-coverage.md; `bash flow/xdc_srcsync_repro.sh
  [-o io-timing]`. Correction: the RGMII "requirement 0.00" is the two-clock-definition case, not the DDR edge pair.
- I/O specimens staged, NOT run: `flow/ip_vivado.sh --run vivado/build_gt_timing.tcl iospec @.`
  (regenerate the staging with `python3 flow/io_timing_specimen.py /mnt/c/Users/finnf/open-dfx-xc7-vivado/ip/iospec`).
- Nothing running, no lock held.

