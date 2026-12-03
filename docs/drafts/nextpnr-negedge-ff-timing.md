# nextpnr-negedge-ff-timing = release patch 0043: cells with an inverted clock are timed on the falling edge

Patch: `docs/drafts/nextpnr-negedge-ff-timing.patch` =
`install/patches/nextpnr/0043-xilinx-timing-cells-with-an-inverted-clock-launch-an.patch` (TREE c331c2c9), one commit
on the 0042 head (worktree `build/src/nextpnr-negedge`, branch `negedge`, 8a669cbb): 4 files, +77/-4
(`hardblock_timing.cc`, `pack.cc`, `xilinx.h`, `common/kernel/timing.cc`). No chipdb change.
Build: `bash build/nextpnr-build/xdc5_build.sh negedge`. Check: `bash flow/negedge_check.sh` (22 asserts).
Whether it is in the release: see docs/wip/xdc5.md (it goes in only after its own `install/release_regress.sh` run).

## The mis-timing
`XilinxImpl::getPortClockingInfo` took the clock edge of a cell's setup, hold and clock-to-out from the timing arc
(`himbaechel/arch.cc`, `result.edge = ClockEdge(arc.edge)`; the hard-block table sets `RISING_EDGE`), and every arc is
written for the rising edge. The cell's own clock inversion (`IS_C_INVERTED` and the like) was read by the packer,
the legality check and the FASM writer, but not by the timing lookup. So a cell that inverts its clock was a
rising-edge register to the timing analysis:
- a path between a rising-edge register and it was checked against the **whole period** instead of half of it;
- the design had no `negedge` domain, so the criticalities that drive placement and routing, the reports and the
  SDF all had the wrong edge.
A second form of the same error: an `INV` in front of a flip-flop's `C` was not folded into the register (only
`WCLK` and the block RAM clocks were). It stayed a LUT in the clock path, and its output net was a second clock,
timed as a rising-edge clock 0.2 ns behind the first.

## Vivado's behaviour (UG903: the setup requirement is the time from the launch edge to the next capture edge of the
waveforms; the hold check is against the capture edge before it)
10 ns clock, 50 % duty: rising -> falling 5 ns, falling -> falling 10 ns, falling -> rising 5 ns; hold -5 / 0 / -5 ns.
Measured, Vivado 2025.2 (`flow/xdc5_tools/vivado_ref.sh`, results `build/xdc5ref/<design>/` in the Vivado work
directory, `python3 flow/xdc5_tools/vivado_summary.py`):

| Design | Vivado: launch -> capture, requirement (hold) |
|---|---|
| x_neg_pairs (a rising, b falling, b2 falling, c rising) | `rise@0 -> fall@5` 5.000 (-5.000); `fall@5 -> fall@15` 10.000 (0.000); `fall@5 -> rise@10` 5.000 (-5.000); `rise -> rise` 10.000 |
| x_neg_bufg (the same behind an instantiated BUFG) | the same four |
| x_neg_inv (FDRE cells on an `INV` of the clock) | the same four, one clock `clk`: the inverter is the registers' inversion |
| x_neg_bram (RAMB18E1 with `IS_CLKARDCLK_INVERTED`) | `a_reg -> u_ram/ADDRARDADDR` 5.000; `u_ram/CLKARDCLK -> c_reg` 5.000 |
| x_neg_dsp (DSP48E1 with `IS_CLK_INVERTED`, P register) | `a_reg -> u_dsp/A, B` 5.000; `u_dsp/CLK -> c_reg` 5.000 |
| x_neg_half (earlier, a -> b -> c) | 5.000 / 5.000 |
| x_neg_srl (SRL16E with an inverted clock) | `a_reg -> srl/D` 5.000, `srl/CLK -> sr_reg[11]/D` 10.000, `sr_reg[11] -> c_reg` 5.000 |

## The patch
`XilinxImpl::clock_pin_is_inverted(cell, clock_port)`; `getPortClockingInfo` flips the arc's edge when it holds.

| Cell | Inversion read | State |
|---|---|---|
| flip-flop (FDRE / FDSE / FDCE / FDPE, `SLICE_FFX` after packing) | `IS_C_INVERTED` = 1: FD*_1 (set by the packer), an inverter folded into `C`, or the netlist's own | **covered** |
| LUT RAM write port, SRL shift (`SLICE_LUTX`) | `IS_WCLK_INVERTED` (the packer's name for `IS_CLK_INVERTED` too) | **covered for the arcs the chipdb has** (setup / hold of `WA*`, `WE`, `DI1`). The chipdb has no setup arc for an SRL16E's data pin (`DI2`) and no clock-to-out for any SRL / LUT RAM output, so those paths are not timed at all, on either edge (x_neg_srl; generator work, every chipdb changes) |
| block RAM (RAMB18E1, RAMB36E1) | `IS_CLKARDCLK_INVERTED`, `IS_CLKBWRCLK_INVERTED`, per port | **covered** (x_neg_bram) |
| DSP48E1 | `IS_CLK_INVERTED` | **covered** when the DSP is timed (`-o hardblock-timing`, a release default) (x_neg_dsp) |
| latch (LDCE / LDPE, `X_FF_AS_LATCH`) | `IS_G_INVERTED` | **left, with a warning** from packing: `N latch(es) with an inverted gate are timed like rising-edge registers on their gate net: a latch's gate polarity and transparency are not modelled` |
| IDDR, ODDR, ISERDESE2, OSERDESE2 | `IS_C_INVERTED`, `IS_CLK_INVERTED`, `IS_CLKDIV_INVERTED` | **left**: these cells have no timing arcs in the release tree (the `-o io-timing` draft adds them and must read the inversion there) |
| FIFO18E1 / FIFO36E1, MMCM / PLL, GT | - | not looked at |

Also in the patch:
- **Inverter folding** (`pack_inverters`): an `INV` driving a flip-flop's `C` is folded into the register
  (`IS_C_INVERTED` toggled; an FD*_1 becomes its FD* twin), as for `WCLK` and the block RAM clocks and as Vivado does.
  The existing step that moves a clock constraint from the inverted net to the source net (high and low swapped)
  then applies to it. x_neg_inv: before, two clocks (`clk_g` 364.70 MHz, `nclk` 410.34 MHz, `Clock net 'nclk' has no
  timing constraint`, cross-clock lines at the whole period); after, one clock, four edge pairs, 173.79 MHz.
- **Hold between the two edges of one clock** (`assign_pair_exceptions`): the pair gets the hold relationship -low
  (rising launch) or -high (falling launch), Vivado's -5.000 above; it had none and was not checked.
- **Reports and SDF** need no change: the path reports name the edge pair (`posedge -> negedge`) from the same
  lookup, and `common/kernel/sdf.cc` writes `posedge` / `negedge` from `clkInfo.edge`.
- **Not changed:** between opposite edges the requirement is half the period, also for a clock whose `-waveform`
  is not 50 % duty (high / low time would be exact).

## Before / after (same netlists, seed 1; 0042 binary against 0042 + 0043)

| Design | 0042: Fmax, edge pairs | 0043: Fmax, edge pairs | Vivado |
|---|---|---|---|
| x_neg_pairs | 345.42 MHz, `posedge -> posedge` only | 174.95 MHz, all four pairs | agrees |
| x_neg_bufg | 358.81 MHz | 185.32 MHz, all four pairs | agrees |
| x_neg_inv | `clk_g` 364.70, `nclk` 410.34 MHz, two clocks | `clk_g` 173.79 MHz, one clock, all four pairs | agrees (one clock) |
| x_neg_half | 367.65 MHz | 185.32 MHz | agrees |
| x_neg_bram (`-o hardblock-timing`) | 199.80 MHz | 99.80 MHz: `Critical path ... (negedge -> posedge)`, RAM clock-to-out 2.45 ns + route + carry in 5 ns | agrees (+0.815 ns slack on its placement) |
| x_neg_dsp (`-o hardblock-timing`) | 184.84 MHz | 92.42 MHz | agrees (+0.189 ns) |
| x_clk_redef, x_clk_redef_one (falling-edge capture of a port) | only `-> posedge rxc_g` port checks | also `posedge <pad> -> negedge rxc_g` 4.00 ns and `negedge -> negedge` 8.00 ns | `rise@0 -> fall@4` 4.000 |
| x_neg_none (control) | 350.88 MHz | identical (FASM too) | - |
| x_neg_srl | 450.25 MHz, 7 endpoints, none at the SRL | identical | Vivado times the SRL; not timed here |

## How many cells of the bench and example designs are affected: none
`python3 flow/negedge_count.py --affected @build/xdc5/count_list.txt` (`build/xdc5/count_all.sh` makes the list: the
newest netlist of each `build/qor/synth/*`, and one JSON per directory under build/openxc7, eth, eth_rgmii, ddr3,
lowlat (GT), hft, dfx*, patched, rel0040, gap*, dbg, hls, equiv, examples, ~/ofx-test/regress): **2306 netlist
modules in 2381 files, 0 with an inverted clock on a connected clock pin.**

| Design (netlist) | flip-flops (falling-edge, inverter on C) | SRL (inv) | LUT RAM (inv) | BRAM (inv) | DSP (inv) | I/O logic (inv) |
|---|---|---|---|---|---|---|
| rv_soc | 764 (0, 0) | 0 | 14 (0) | 2 (0) | 0 | 0 |
| bram | 494 (0, 0) | 1 (0) | 0 | 24 (0) | 0 | 0 |
| rv_big | 1108 (0, 0) | 0 | 14 (0) | 16 (0) | 4 (0) | 0 |
| rv_mul | 1011 (0, 0) | 0 | 14 (0) | 2 (0) | 4 (0) | 0 |
| hft_tick | 4678 (0, 0) | 0 | 736 (0) | 0 | 0 | 0 |
| fir | 1589 (0, 0) | 2 (0) | 0 | 0 | 32 (0) | 0 |
| DFX rv_pr static / rv_ppt linked configuration | 751 / 752 (0, 0) | 0 | 14 (0) | 2 (0) | 0 | 0 |
| LiteX arty_eth / arty_scope | 5358 / 5877 (0, 0) | 16 (0) | 155 / 169 (0) | 39 / 40 (0) | 4 (0) | 0 |
| LiteX DDR3 SoC | 3741 (0, 0) | 0 | 80 (0) | 40 (0) | 4 (0) | 61 (0) |
| LiteX RGMII SoC (nv_rgmii) | 2498 (0, 0) | 0 | 24 (0) | 39 (0) | 4 (0) | 11 (0) |
| GT examples (gtp_lbm, gtp_1000x_ll) | 33 / 35 (0, 0) | 0 | 0 | 0 | 0 | 0 |

So no bench or example Fmax moves; there is no "before / after" among them. The only hits of the count are four
*routed* dumps under `build/dfxfix/repro` (rv_soc after packing): the packer sets `IS_CLKBWRCLK_INVERTED` on the
block RAMs' unused, tied-off port B. No arc is clocked by a tied-off pin, and the rv_soc no-op run below (same
packing) is identical.

The mis-timing matters for RTL with `always @(negedge ...)` logic (SPI, JTAG, DDR glue), for imported netlists with
clock inverters, and for inverted-clock RAM / DSP instances.

## No-op proof (designs without an inverted clock pin)
Same netlist, tuned chipdb, release options (static placer, placer_tuning arguments, hardblock-timing), seed 1; the
0042 binary against 0042 + 0043 (`bash flow/xdc5_tools/noop43.sh`, `build/xdc5/noop43.out`):

| Design | FASM lines | differing after the version line | timing / hold report lines differing |
|---|---|---|---|
| blinky | 770 | 0 | 0 |
| rv_soc | 39201 | 0 | 0 |
| rv_mul | 52866 | 0 | 0 |
| hft_tick | 196593 | 0 | 0 |

All 89 `designs/xdc/*` (`python3 flow/xdc5_tools/compare.py new neg`, `build/xdc5/compare_neg.txt`): 82 identical in
FASM, final timing lines and warnings; the 7 that differ are the 7 whose netlist has an inverted clock on a timed
cell (x_neg_pairs, x_neg_bufg, x_neg_inv, x_neg_half, x_neg_bram, x_clk_redef, x_clk_redef_one). x_neg_dsp is
identical there because that run has no `-o hardblock-timing` (the DSP is untimed), x_neg_srl because the SRL is
untimed.

## Found while writing it, not fixed
- **SRL and LUT RAM are only partly timed** (above). Vivado times `a_reg -> srl/D` and `srl/CLK -> ...` on x_neg_srl.
- **yosys `xilinx_dsp` packs a rising-edge register into a DSP48E1 that has `IS_CLK_INVERTED = 1`** (first version
  of x_neg_dsp: the accumulator register became the DSP's AD register, which is clocked on the other edge). The
  reproducer keeps its registers out with `(* keep *)`. A synthesis bug to report upstream; an inferred multiplier
  never has an inverted DSP clock, so it needs an instantiated DSP to show.
- yosys does not infer a block RAM for a falling-edge read (it builds registers); x_neg_bram instantiates RAMB18E1.
