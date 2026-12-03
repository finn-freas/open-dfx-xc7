# Low-latency and high-speed I/O capabilities (7-series, Artix-7 first)

The flow is a general open replacement for Vivado on the 7-series. This page tracks the capabilities that
latency-sensitive designs lean on hardest: transceivers and their low-latency modes, source-synchronous I/O,
clocking, per-path constraints and repeatable timing closure. In such a design the wire-to-wire latency is
(pipeline cycles x clock period) + transceiver datapath + line coding / MAC, and the last two often dominate, so
Fmax work alone (docs/RESUME.md "USER PRIORITY") does not cover it.

Section 1 is what the flow does today, with the evidence. Section 2 is the gap list. Section 3 is what was closed on
2026-11-10. Nothing here has run on silicon: no 7-series board with MGTs is available (docs/hardware-test-plan.md).

Builds in this page are the plain openXC7 flow of the repo prefix (`toolchain/openxc7`, nextpnr-xilinx), not the
ofx release stack; the release regression (`install/release_regress.sh`) has no GT, SERDES or RGMII design in it.

## 1. What works today

| item | state | evidence |
|---|---|---|
| GTPE2_COMMON / GTPE2_CHANNEL: synthesis, packing, placement | works | yosys keeps them as black boxes; nextpnr places the channel and the common block from the MGT pin LOCs (`Constraining 'u_ch' to site 'GTPE2_CHANNEL_X0Y0'`). Six designs build to a bitstream: gtp_b3, gtp_lbm, gtp_nv (xc7a200t), pcie_bare, and new gtp_1000x, gtp_1000x_ll (logs in `examples/*/build/impl/nextpnr.log`). The log line `'u_ch' takes its reference clock from pad 'led[1]' in another tile` names the wrong pad; the placement is right (cosmetic). |
| GT reference clock (IBUFDS_GTE2 -> GTREFCLK0 -> PLL0 -> channel) | works | dedicated pseudo-pips; FASM has `GTPE2_COMMON.GTREFCLK0_USED`, `IBUFDS_GTE2_Y0.IN_USE`. Only GTREFCLK0 of the same quad is exercised. Not covered: GTREFCLK1, a reference from the neighbouring quad (xc7a200t), GTGREFCLK (2 inversion attributes without database bits, docs/gtp.md section 6). |
| TXOUTCLK / RXOUTCLK -> BUFG -> TXUSRCLK / RXUSRCLK | works | nextpnr pins each BUFG `based on dedicated routing` and routes the nets as global clocks; gtp_1000x_ll uses two (TX and recovered RX clock). TXOUTCLK -> MMCM -> BUFG (needed for a 125 MHz user clock next to the 62.5 MHz one) is not tried. |
| GT FASM / bitstream attributes | works; GT tiles equal to Vivado 2025.2 on 3 designs (section 3) | prjxray-db has bits for all 238 GTPE2_CHANNEL attributes and 22 of 24 GTPE2_COMMON ones (`flow/gt_audit.py`). nextpnr's own defaults differ from UNISIM for 114 channel attributes; the flow fills UNISIM defaults into the netlist (`flow/gt_json_defaults.py`). Every GT bitstream decodes with 0 unknown bits. Vivado sets the inversion of unconnected GT clock pins; the flow now does the same (section 3.3). |
| GT low-latency attributes (TXBUF_EN / RXBUF_EN FALSE, *_XCLK_SEL, TXSYNC_OVRD, 8b/10b off) | written | gtp_1000x_ll FASM: `RX_XCLK_SEL.RXUSR`, `TX_XCLK_SEL.TXUSR`, `TXSYNC_OVRD[0]`, no `TXBUF_EN` / `RXBUF_EN` / `CLK_CORRECT_USE` feature; gtp_1000x has all three. |
| GT clock constraints | works since today (section 3) | before: `Clock net 'txusrclk' has no timing constraint and will be timed at the default 100.00 MHz`. Now `flow/gt_clocks.py` derives the period. Vivado 2025.2 does not derive them for GTPE2 either (its timing summary lists the user-clock registers under `no clock driven by root clock pin: u_ch/TXOUTCLK`); there the wizard's XDC constrains the pins by hand. |
| GT timing arcs (TXUSRCLK2 -> TXDATA setup, RXDATA clock-to-out) | opt-in draft (section 4) | release nextpnr has no arcs for GT pins: paths to and from the GT are untimed. Draft `-o gt-timing` times them with a 461-arc table taken from Vivado's timing-arc report. |
| GT simulation, startup / reset FSM, attribute calculator | missing | no open simulation model; the examples use a bare reset; analog attributes (RXCDR_CFG, PMA_RSV, ...) stay at UNISIM defaults unless copied from a wizard run (`examples/gtp_lb/gen_top.py <wizard dir>`, not run). |
| ISERDESE2 / OSERDESE2 / IDELAYE2 / IDELAYCTRL | works, untimed | LiteDRAM DDR3 PHY (45 OSERDESE2, 16 ISERDESE2, 16 IDELAYE2): IOI / IDELAY FASM equal to Vivado on the same Verilog, every difference explained (docs/ddr3-litedram.md). Constant ties on ISERDES cascade pins needed release patch 0010. nextpnr does not time SERDES pins (no data in prjxray-db; draft note `docs/drafts/prjxray-db-ioi-serdes-timing.md`). ODELAYE2 does not exist on Artix-7 HR banks (0 sites). |
| IDDR / ODDR, BUFIO / BUFR | works with limits | gap designs iddr_oddr, bufio_pin, bufr_pin build and compare (docs/gap-vivado.md). A clock pin that feeds both BUFIO/BUFR and fabric fails in the stock flow because yosys puts a BUFG first (G4, fixed in the gapfix variant). |
| RGMII (source-synchronous 1G) | builds; not compared | LiteX Nexys Video SoC with LiteEth RGMII (IDELAY + IDDR/ODDR) builds to a bitstream (`flow/eth_rgmii_build.py`, `nv_rgmii: synth=ok pnr=ok fasm=ok bitstream=ok`). The Vivado build, the IOI compare and the I/O timing check (`designs/eth_rgmii/rgmii_io.xdc`) never got a Vivado slot (docs/wip/breadth.md item 7). |
| MII 10/100 | works offline | docs/ethernet-debug.md: FASM vs Vivado explained, MAC loopback simulation, ping in litex_sim. |
| MMCM / PLL | works | `ofx ip clk` matches the Clocking Wizard's parameters (docs/ip.md); unused outputs and BASE ties as Vivado (patches 0021, 0025). Output jitter and phase error are not computed, so no automatic clock uncertainty. |
| BUFG / BUFH / BUFR / BUFIO insertion delay | partly | global clock delays are routed delays; `clock-tree: no clock delays measured for xc7a50t` (leaf was 0.72 ns short of Vivado, RESUME "Finding 13"). BUFH loads are kept in the region since patch 0022. |
| Per-path constraints | works in the release stack | set_max_delay (-datapath_only), set_min_delay, set_multicycle_path, set_false_path, set_clock_groups, set_clock_uncertainty, set_input_delay / set_output_delay are applied and checked against Vivado (docs/xdc-coverage.md, patches 0013 / 0014). Stock nextpnr-xilinx ignores most of them. `create_clock` takes ports and nets, not pins. |
| Deterministic builds | works | same inputs give byte-identical `.frames` (docs/ofx.md, docs/runtime.md); `seeds = "auto"` runs more seeds only when timing misses; `ofx build --incremental` replays placement and optionally routes of unchanged logic (docs/incremental.md; locked routes cost Fmax, weak-routes draft). No way yet to lock only a named hot path. |
| Kintex-7 / GTX | fabric only | xc7k70t chipdb builds blinky / DFX (roadmap row "Kintex-7"). prjxray-db kintex7 has GTX segbits (gtx_channel 1672 lines, gtx_common 229), but no GTX design has been built and the GT defaults pass covers GTPE2 only. |

## 2. Gap list

Latency figures: UG482 v1.9 (7 Series GTP user guide) was read for this page. It gives **no numeric datapath
latency table**; it only says that bypassing the TX buffer, the RX elastic buffer and the 8b/10b blocks lowers
latency and that buffer bypass makes it deterministic (table 3-12 "TX Buffering versus Phase Alignment"; the matching table in "RX Buffer Bypass";
`TX8B10BEN` / `RX8B10BEN` port text). Numbers per block for the GTP: not looked up (they are in AMD answer records,
not fetched). What can be said from the rate alone: at 1.25 Gb/s one UI is 0.8 ns, one 10-bit code group 8 ns, one
20-bit user-clock cycle 16 ns; the RX elastic buffer holds between CLK_COR_MIN_LAT and CLK_COR_MAX_LAT bytes
(8 to 10 here, so 64 to 80 ns of buffer alone at 8 ns per byte), which buffer bypass removes.

"Offline" = can be closed without a board.

| # | capability | state | what closes it | offline | latency / determinism effect |
|---|---|---|---|---|---|
| G1 | GTP bits equal to Vivado's for the common line rates | closed today for 3 designs on xc7a35t (section 3) | add the GT examples and `flow/gt_compare.py` to the release regression; xc7a200t MID tiles (gtp_nv), wizard attribute values (gtp_lb), GTREFCLK1 / PLL1 | yes | none by itself; precondition for trusting any GT build |
| G2 | GT low-latency modes: TX / RX buffer bypass, 8b/10b in fabric, RX on the recovered clock | builds, attributes written (section 3); alignment sequence unproven | hardware loopback; a reusable phase-alignment sequencer (the one in gtp_1000x_ll is minimal) | build yes, proof no | removes the RX elastic buffer (64 to 80 ns at the settings above) and the TX buffer; latency becomes fixed from reset to reset |
| G3 | GT output clocks constrained automatically | closed today (flow/gt_clocks.py) | extend through MMCM / PLL behind TXOUTCLK | yes | none on latency; without it the user-clock logic was timed at the wrong period |
| G4 | GT timing arcs (USRCLK2 setup / clock-to-out on TXDATA, RXDATA, control pins) | opt-in draft, works; worst boundary path 0.7 to 0.8 ns pessimistic against Vivado on the same placement (section 4.1) | arcs from Vivado's published timing reports of GT designs (report_timing on our placement) into the hard-block timing option (patch 0015 style), as an opt-in draft | yes | none directly; today the first and last fabric register next to the GT are placed without a timing target |
| G5 | GT attribute calculator + startup FSM (`ofx ip gt`: line rate, refclk, protocol -> dividers, CDR, comma, clock correction; reset and alignment sequencers) | `ofx ip gt` written and validated on 3 designs (section 5); analog attributes stay at defaults | derive from UG482 equations and tables; check each preset against a wizard run (`vivado/gtp_wizard.tcl`) | yes (silicon to prove links) | selects the low-latency preset per protocol instead of hand-set attributes |
| G6 | 1000BASE-X / SGMII PCS and MAC in fabric (open, original RTL) | missing; LiteEth covers MII and RGMII with a store-and-forward style MAC | 8b/10b encode / decode, comma alignment, optional auto-negotiation, cut-through MAC RX / TX, self-checking testbench with a stated latency in cycles | yes | fabric PCS adds a known number of 8 ns cycles in place of the GT's 8b/10b and buffers; cut-through removes the frame-length term |
| G7 | SERDES / IDELAY timing | opt-in draft `-o io-timing` for the pins with data (sections 4.2, 4.4); specimens for the rest not run | ISERDESE2 / OSERDESE2 / IDELAYE2 arcs into the chipdb (draft note exists); IDELAY tap delay as a timing arc | yes | none directly; needed to sign off RGMII and any LVDS source-synchronous input |
| G8 | RGMII checked against Vivado (IOI bits, input / output delay slack) | pin configuration equal except 33 known SR-default / unused-input features; DDR I/O slack not comparable yet (section 4.3) | `docs/wip/breadth.md` item 7 (two Vivado runs) | yes | RGMII has no line coding and no CDR, so a PHY-based 1G link through it has less FPGA-side latency than 1000BASE-X; the external PHY adds its own |
| G9 | Clock quality in the timer: MMCM / PLL output jitter and phase error as clock uncertainty; measured BUFG / BUFH / BUFR insertion delay | partly (uncertainty only when the XDC sets it; clock leaf 0.72 ns short) | jitter formula from the MMCM / PLL settings, checked against Vivado's report_clock_networks / timing summary; clock-tree calibration for every chipdb part | yes | tighter, honest margins: over-estimated uncertainty costs Fmax, under-estimated costs hold or setup on silicon |
| G10 | Clock-buffer choice per domain (BUFH / BUFR for a single-region domain instead of BUFG) | manual | report the insertion delay per buffer type; optional automatic BUFG -> BUFH when all loads fit a region | yes | shorter insertion delay lowers skew and jitter accumulation; no change in cycle count |
| G11 | Path-level constraints on GT and I/O paths | applied in the release stack only | make the release stack the default for the repo prefix; `create_clock` on pins; exceptions through GT pins once G4 exists | yes | lets the hot path carry its own max-delay target instead of the clock period |
| G12 | Repeatable closure: seed sweeps, placement lock of a named hot path, incremental reuse without Fmax loss | partly (`seeds`, `--incremental`) | `[lock]` list of cells / hierarchy whose placement and routes are replayed from a reference build; weak-route replay (draft) as default | yes | keeps the measured latency and slack of the hot path constant across rebuilds |
| G13 | Kintex-7 GTX and 10GBASE-R (64b/66b, 10.3125 Gb/s) | not started (user order: Artix-7 first) | GTXE2 defaults / audit / compare as done for GTPE2, kintex7 chipdb in the package, then gearbox + PCS | yes up to bitstream compare | 10G shortens the serialisation time per frame by 8x against 1G; GTX buffer bypass as G2 |
| G14 | Silicon proof of any GT link | missing | a board with MGTs wired (Arty A7 bonds none; e.g. a cpg236 / fgg484 board with SFP) | no | - |

Order by value: G1 and G3 (done today) -> G4 and G5 (the GT becomes usable without Vivado's wizard) -> G2 on
hardware (G14) -> G7 / G8 (source-synchronous sign-off) -> G6 -> G9 / G10 -> G12 -> G13.

## 3. Closed on 2026-11-10

Chosen: the flow-capability candidates (a) and (c), not an IP core: the fact table showed that the GT flow had never
been compared with Vivado on the GT tiles and that GT clocks were not constrained, and both block every later GT
row.

### 3.1 GTP at the 1000BASE-X line rate, standard and low-latency datapath (G1, G2)

`python3 examples/gtp_1000x/gen_top.py` writes two examples for xc7a35tcpg236-1, 1.25 Gb/s from a 125 MHz MGT
reference (PLL0 x20, OUT_DIV 4, 20-bit internal datapath, 62.5 MHz user clocks). Original RTL; only the rate,
width and datapath attributes are set, the rest are UNISIM defaults in both flows.

| example | datapath | fabric clocks |
|---|---|---|
| `examples/gtp_1000x` | 8b/10b in the GT, TX buffer, RX elastic buffer with clock correction on /I2/ | TXOUTCLK -> BUFG for TX and RX |
| `examples/gtp_1000x_ll` | 8b/10b off (10-bit code groups to the fabric, UG482 table 3-2), TX and RX buffers bypassed; TX phase alignment sequenced in fabric (TXSYNC_OVRD 1, TXOUTCLKSEL 100 = reference / 2), RX single-lane auto mode (RXSYNCMODE 1, RXDDIEN 1) | TXOUTCLK -> BUFG; recovered RXOUTCLK -> second BUFG |

Both send the idle ordered set /I2/ and flag anything else received. They are flow tests: the analog attributes are
not tuned for 1.25 Gb/s and the alignment sequences follow UG482's step lists without hardware confirmation.

Open flow: both build end to end to a bitstream (`ofx build --run`), 0 unknown bits on decode.

Vivado 2025.2 comparison (`vivado/build_gtp.tcl`, same Verilog and XDC, one Vivado invocation for the three
designs; `flow/gt_compare.py` on the GTP_CHANNEL / GTP_COMMON / GTP_INT_INTERFACE tiles, attributes grouped per
tile; reports in `build/trading/cmp_<design>/gt_compare.txt`):

| design | first build: equal / differ / only ours / only Vivado | with section 3.3 |
|---|---|---|
| gtp_1000x (standard) | 143 / 0 / 0 / 7 | 150 / 0 / 0 / 0 |
| gtp_1000x_ll (buffer bypass) | 142 / 0 / 0 / 7 | 149 / 0 / 0 / 0 |
| gtp_lbm (2.5 Gb/s loopback, docs/gtp.md) | 143 / 0 / 0 / 7 | 150 / 0 / 0 / 0 |

Unknown bits: 0 in all six bitstreams. Vivado raised no critical warning and no DRC error on either new design.
So for these three configurations the database, the UNISIM-default fill and nextpnr reproduce Vivado's GT tile
bits exactly, including the buffer-bypass and no-8b/10b attributes. This says nothing about the analog values
being right for a link, only that both tools program what the source says.

### 3.2 GT output clocks are constrained automatically (G3)

`flow/gt_clocks.py`, called from `flow/build_openxc7.py` after synthesis (`OFX_GT_CLOCKS=0` turns it off): for each
GTPE2_CHANNEL it derives the TXOUTCLK / RXOUTCLK period (what a hand-written wizard XDC would state) from the reference clock's `create_clock`, the PLL
dividers, OUT_DIV, the data width and the constant OUTCLKSEL value (UG482 equations 2-1, 2-2), follows the BUFG /
BUFH chain, and appends `create_clock -period P [get_nets N]` to a copy of the XDC (`<top>.gtclk.xdc` in the build
directory). Nets the XDC already constrains are left alone; a design without a GT is not touched. A
`create_clock` the XDC puts on a GT output pin (`[get_pins u_ch/RXOUTCLK]`, the form Vivado XDCs use and nextpnr
rejects) is moved to that net with the user's period (test: 15.500 ns on the pin gives `PASS at 64.52 MHz` on
rxusrclk, build/trading/xdc_t). If the pass fails, the build goes on with the unchanged XDC.

Release-track check: the same two netlists through a release-track nextpnr-himbaechel
(build/nextpnr-build/combo, chipdb-rcal-a6pd) place, route and write FASM; the GTP_CHANNEL / GTP_COMMON lines are
identical to the nextpnr-xilinx build (429 and 397 lines, 0 differ). `examples/gtp_1000x_ll/sim/tb_handshake.v`
runs the alignment sequencers against handshake stubs (PASS; RXDLYSRESET pulse 32 ns).

| design | derived | before |
|---|---|---|
| gtp_1000x_ll | txusrclk 16.000 ns, rxusrclk 16.000 ns; nextpnr: `PASS at 62.50 MHz` for both | both timed at the 100 MHz default with a warning |
| gtp_1000x | TXOUTCLK net 16.000 ns | warning, 100 MHz default |
| gtp_lbm (2.5 Gb/s) | usrclk 8.000 ns (125 MHz) | 100 MHz default, i.e. under-constrained |
| gtp_b3 | usrclk 5.120 ns | 100 MHz default, under-constrained |

The `.frames` of gtp_1000x and gtp_1000x_ll are byte-identical with and without the derived clocks (both clocks had
slack either way). Limits: constant selects only; no MMCM / PLL behind TXOUTCLK; RXOUTCLK is given the nominal
recovered-clock period.

### 3.3 Inversion of unconnected GT clock pins (defect found by the compare, fixed in the flow)

The 7 attributes only Vivado had were the same in all three designs: `INV_CLKRSVD0`, `INV_CLKRSVD1`,
`INV_DMONITORCLK`, `INV_SIGVALIDCLK`, `INV_TXPHDLYTSTCLK` on the channel and `INV_DRPCLK`, `INV_PLL1LOCKDETCLK` on
the common block: exactly the invertible clock pins the design leaves unconnected (the connected ones, DRPCLK of the
channel, PLL0LOCKDETCLK, the four USRCLK pins, are not inverted in either tool), and independent of the
`IS_*_INVERTED` value in the source (gtp_lbm sets them all to 0). `flow/gt_json_defaults.py` now sets
`IS_<pin>_INVERTED` on every GTPE2_CHANNEL / GTPE2_COMMON clock pin without a connection, and the three designs
then match Vivado with nothing left over. PCIE_2_1 is not touched (pcie_bare already matched). A pin tied to a
constant in the source is left as written: not observed in Vivado yet.

## 4. Round 2 (2026-11-10 evening): GT timing arcs, SERDES arc data, RGMII in Vivado

Vivado budget of this round: 3 invocations. One was lost to an argument-quoting mistake (cmd.exe splits batch-file
arguments at commas; the job list is a file now), and in the last one the placement-import half failed at
`read_edif` (fixed since). So the items marked "staged" below wait for one more invocation.

### 4.1 G4: `-o gt-timing` (draft, docs/drafts/nextpnr-gt-timing.md)

- Source of the numbers: `vivado/build_gt_timing.tcl` dumps every timing arc Vivado reports for the GT cells. A
  normal design shows almost none (constant-tied pins have disabled, value-less arcs), so
  `flow/gt_timing_specimen.py` writes a specimen with every GT data pin behind its own flip-flop: 461 arcs
  (GTPE2_CHANNEL 136 setup, 136 hold, 120 clock-to-out; GTPE2_COMMON 26 / 26 / 17). TXUSRCLK2 setup 0.645 to
  0.899 ns, RXUSRCLK2 clock-to-out 0.963 to 1.181 ns (slow corner, -1).
- The draft extends the hard-block timing mechanism of patch 0015 to GTPE2_CHANNEL / GTPE2_COMMON, per pin and per
  clock pin. Built in its own worktree and build directory; nothing in `install/patches` or the release changes.
- Result: the GT boundary is in our timing report. gtp_1000x_ll rxusrclk 353.98 -> 166.69 MHz, gtp_lbm usrclk
  299.13 -> 166.89 MHz; in both the critical path now starts at `u_ch.RXDATA*` with clock-to-out 1.127 ns, the value
  Vivado prints for the same pin. gtp_lbm gains 17 timed endpoints at TXDATA / TXCHARISK (setup 0.897 ns for
  TXDATA[12], as in Vivado's report). Option off against the unpatched base: FASM identical on gtp_1000x_ll and gtp_lbm (build/lowlat/np/*_base vs *_off2).
- Slack of one placement in both timers (run 2026-11-10 22:25, `flow/gt_xtime.py`, `flow/gt_timing_compare.py`,
  table in docs/drafts/nextpnr-gt-timing.md): the worst boundary path is the same endpoint in both tools;
  nextpnr 10.001 ns against Vivado 10.725 ns slack on gtp_1000x_ll (16 ns clock) and 2.008 against 2.816 ns on
  gtp_lbm (8 ns): ours is pessimistic by 0.72 and 0.81 ns. Over all 23 boundary endpoints the slack difference
  is -0.70 to +0.85 ns per path (fabric -> GT mean -0.35 ns, GT -> fabric mean +0.07 / +0.44 ns), which is
  routing and clock skew, not the GT arcs (those are equal). Fit for an opt-in; a default needs more designs.

### 4.2 G7: arc values for the I/O logic cells (data only, not yet in nextpnr)

From the same dump on four gap designs (xc7a35tcsg324-1, HR bank, slow-corner max, ns; `build/lowlat/viv/*/arcs.txt`):

| cell | arc | value |
|---|---|---|
| ISERDESE2 | D setup / hold against CLK | -0.035 / 0.166 |
| ISERDESE2 | CLKDIV -> Q1..Q4 | 0.653 |
| OSERDESE2 | D1..D4 setup against CLKDIV | 0.625 to 0.800 |
| OSERDESE2 | CLK -> OQ | 0.472 |
| IDELAYE2 | IDATAIN -> DATAOUT (the design's tap setting) | 1.295 |
| IDELAYE2 | CE / INC / LD setup against C | 0.375 / 0.152 / 0.097 |
| IDDR | D setup / hold, C -> Q1 / Q2 | 0.011 / 0.191, 0.517 / 0.508 |
| ODDR | D1 / D2 setup, C -> Q | 0.834 / 1.009, 0.472 |
| BUFIO / BUFR | I -> O | 1.532 / 0.982 |

Only the pins those designs drive from logic have values (same disabled-arc rule as for the GT). What closes G7: a
specimen per cell as for the GT (including the IDELAY tap sweep), then the same table mechanism for the
ILOGIC / OLOGIC / IDELAY bels.

### 4.3 G8: RGMII against Vivado (2026-11-10 23:00)

First attempt: the LiteX Nexys Video RGMII design that builds in the open flow did not get through Vivado 2025.2
with the same Verilog and XDC: `[Place 30-578] Found un-associated IO delay instances` for the five RX IDELAYE2 (one
IDELAYCTRL, REFCLK and RST connected, RDY open, no IODELAY_GROUP; the failure docs/gap-vivado.md records for the gap
design `idelay`). With `set_property LOC IDELAYCTRL_X0Y1 [get_cells IDELAYCTRL]` (the IDELAYCTRL of bank 13, where
the RX pins are) in the staged XDC it builds. The staged XDC also had `designs/eth_rgmii/rgmii_io.xdc` glued to the
last LiteX line without a newline (`-asynchronous# RGMII ...`); that copy under build/eth_rgmii/vsrc is not written
by any committed script, so the fix is in the staged file only.

Pin configuration (`flow/rgmii_compare.py`, both bitstreams decoded, per Ethernet pin the IOB / ILOGIC / OLOGIC /
IDELAY features of its site; `build/lowlat/rgmii/cmp/rgmii_compare.txt`; ours is the plain openXC7 build of
2026-11-06):

| | count |
|---|---|
| site features equal | 303 |
| only in ours | 33 |
| only in Vivado | 0 |
| unknown bits | 0 / 0 |

The 33 are three known classes of docs/gap-vivado.md G13, none RGMII-specific: `ILOGIC.IFF.ZSRVAL_Q1..Q4` on the five
IDDR pins (20), `OLOGIC.ODDR.SRUSED` / `ZSRVAL_OQ` on the six ODDR pins (11), and the input buffer of two pads the
design never reads (eth_int_n, eth_pme_n; Vivado drops them). Every IDELAY feature (fixed, 26 taps), the IDDR / ODDR
modes and the I/O standards are equal.

I/O timing in Vivado under `rgmii_io.xdc` (`build/lowlat/viv/nv_rgmii/io_*.rpt`): RX setup slack +0.622 to
+0.644 ns, RX hold +0.787 ns, TX setup +2.058 ns, TX hold -4.385 ns on the five TX pins. The TX hold figure comes
from the constraint set (min output delay against the same edge of the forwarded clock for a 90-degree shifted DDR
clock); it needs a review of rgmii_io.xdc, not of the design.

Our timer on the same constraints (draft binary, `-o io-timing`, build/lowlat/rgmii/np_on): the TX ports are not
timed (`clock 'eth_tx_fwd' of its output delay is none of this design's clocks`: a generated clock on an output
port is not supported), and the RX line reads `set_input_delay negedge eth_clocks_rx -> posedge eth_rx_clk ...
0.75 ns (FAIL at requirement 0.00 ns)`: the opposite-edge DDR relation gets a zero requirement and the pad-to-IDDR
path does not show the 26 IDELAY taps. So the source-synchronous DDR check is not usable yet; two concrete gaps for
the XDC / timer work, written up with reproducers in docs/xdc-coverage.md (`designs/xdc/x_fwdclk`,
`designs/xdc/x_ddr_in`): a generated clock on a forwarded-clock output port is not created, and an input delay
against the pad clock gets a zero requirement when the net behind the BUFG carries a second `create_clock` (the
DDR edge pair itself is handled: with one clock definition the requirement is the half period).

### 4.4 G7 continued: `-o io-timing` in the draft (offline)

The draft now carries a second table, `io_timing.inc` (37 rows, `gen/io_timing.py`), for ISERDESE2, OSERDESE2,
IDELAYE2, IDDR (ILOGICE3_IFF) and ODDR (OLOGICE3_OUTFF), from the five dumps on disk; same mechanism as the GT
(setup / hold / clock-to-out per pin and clock pin) plus combinational rows.

- Only pins that those designs drive from logic have rows (Vivado gives no values for constant-tied pins): ISERDESE2
  D against CLK and CLKDIV -> Q1..Q4; OSERDESE2 D1..D4 against CLKDIV and CLK -> OQ; IDELAYE2 IDATAIN -> DATAOUT,
  CE / INC / LD against C, C -> CNTVALUEOUT; IDDR D, Q1, Q2; ODDR D1, D2, Q. Missing until a per-cell specimen is
  run in Vivado (not run: no invocation left for it): BITSLIP, CE1/CE2, RST, DDLY, the T path, OCE / TCE, D5..D8,
  DATAIN, CNTVALUEIN, the cascade pins.
- IDELAY taps: the dumps have two settings, IDELAY_VALUE 5 (xc7a35t) and 26 (xc7a200t): 0.568 / 1.295 ns and
  1.932 / 3.310 ns (fast min / slow max). The fit gives tap 0 = 0.243 / 0.815 ns and 64.95 / 95.95 ps per tap, so
  Vivado's taps are corner-dependent around the nominal 78.125 ps of DS181 (1 / (32 x 2 x 200 MHz)). Two points
  from two devices: a sweep on one device should confirm the line. The cell's own IDELAY_VALUE and REFCLK_FREQUENCY
  are applied; a VARIABLE delay is timed at its initial value.
- Effect (xc7a35tcsg324-1 gap designs, option off -> on): iserdes_min 5 pins / arcs timed; oserdes_pin 5
  (cdiv 450.25 -> 443.85 MHz); idelay_loc 9 (556.17 -> 437.06 MHz); iddr_oddr 6 on 2 cells (607.53 -> 418.06 MHz).
  Option off: FASM identical on all four; `-o gt-timing` result on gtp_lbm unchanged by the extension.
- Limits: both edges of a DDR cell are timed as the rising edge; ILOGICE3_IFF / OLOGICE3_OUTFF also stand for a
  plain IOB flip-flop and get the IDDR / ODDR numbers when the option is on; HR bank and -1 only.

## 5. Round 4 (2026-11-10 night, offline): `ofx ip gt`, timer gaps, I/O specimens staged

- **G5 `ofx ip gt`** (`ofx/ip_gt.py`, docs/ip.md "GTP transceiver"): line rate + reference clock + datapath mode ->
  PLL dividers, OUT_DIV, widths, RXCDR_CFG (UG482 tables 4-13 to 4-15), buffer / bypass sets, comma and
  clock-correction attributes, and a wrapper with the reset and phase-alignment sequencers. `flow/gt_ip_check.py`:
  the attributes the three Vivado-checked examples chose are reproduced with 0 differences (9 / 32 / 25); the wrappers
  built end to end give the examples' GT FASM except RXCDR_CFG, which the examples left at its default.
- **Timer gaps** for source-synchronous I/O: two rows with reproducers in docs/xdc-coverage.md (not fixed).
- **I/O cell specimens + IDELAY tap sweep** (`flow/io_timing_specimen.py`): 11 small designs (ISERDESE2 / OSERDESE2
  SDR and DDR with every control pin live, IDDR / ODDR with CE and R live, IDELAYE2 VAR_LOAD_PIPE, IDELAYE2 FIXED at
  taps 0 / 8 / 16 / 24 / 31), staged and dry-run (yosys, stubbed Tcl, one open-flow place and route). Not run. One
  command: `flow/ip_vivado.sh --run vivado/build_gt_timing.tcl iospec @.`, then
  `gen/io_timing.py --arcs .../ip/iospec/out/*/arcs.txt` (with `:N` for the tap designs) regenerates io_timing.inc.
