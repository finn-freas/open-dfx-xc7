# IP generators and ILA debug (`ofx ip`, `ofx debug`)

Open equivalents of the Vivado IP wizards people use most (Clocking Wizard, FIFO Generator, Block Memory
Generator) and of the ILA / MARK_DEBUG flow. Each one is usable from the `ofx` CLI and from `ofx.toml`, and each is
checked against what Vivado 2025.2 itself generates (Artix-7 parts only; that is all the installed Vivado has).
Nothing here ran on hardware.

| Vivado | ofx | Code | Check against Vivado |
|---|---|---|---|
| Clocking Wizard (clk_wiz 6.0) | `ofx ip clk`, `[[ip.clk]]` | `ofx/ip_clk.py` | `flow/ip_compare.py clk` (parameters, achieved frequencies, simulation with Vivado's MMCME2_ADV/PLLE2_ADV unisim models) |
| FIFO Generator (13.2) | `ofx ip fifo`, `[[ip.fifo]]` | `ofx/ip_fifo.py` | `flow/ip_compare.py fifo` (cycle compare against fifo_generator's behavioural model) |
| Block Memory Generator (8.4) | `ofx ip bram`, `[[ip.bram]]` | `ofx/ip_bram.py` | `flow/ip_compare.py bram-sim` (unisim RAMB read-back) and `bram-bits` (INIT in both bitstreams) |
| ILA + MARK_DEBUG, Hardware Manager | `ofx debug insert`, `ofx debug capture`, `[debug]` | `ofx/debug.py`, `flow/dbg_capture.py` | simulated capture of the whole synthesized design with open models only (Yosys cell models, ofx's own TAP / BSCANE2 / block RAM models) |

Vivado references are made in batch mode with `create_ip` / `generate_target` (`vivado/ip_clk_ref.tcl`,
`vivado/ip_fb_ref.tcl`) through `flow/ip_vivado.sh`, which takes the machine-wide Vivado lock.
The simulators read Vivado's own primitive models (`data/verilog/src/unisims`) and fifo_generator's behavioural
model from the Vivado install at run time; nothing from Vivado is copied into the repository.

## Project file

```toml
[[ip.clk]]
name = "clk_gen"            # module name; ports clk_in1, clk_out1.., reset, locked (as clk_wiz)
input_mhz = 100
outputs = [148.5, {freq = 74.25, phase = 90, duty = 50}]
primitive = "MMCM"          # MMCM | PLL | auto
# in_buf = "ibuf"           # default none: the flow adds the pad buffer

[[ip.fifo]]
name = "fifo0"              # ports as fifo_generator: clk/srst or wr_clk/rd_clk/rst, din, wr_en, rd_en, dout, full, empty, ...
impl = "Common_Clock_Block_RAM"   # or Vivado's other Fifo_Implementation names
width = 32
depth = 1024
fwft = true
data_count = true
prog_full = 1000

[[ip.bram]]
name = "rom0"               # ports as blk_mem_gen: clka, wea, addra, dina, douta (+ port B)
type = "Single_Port_ROM"    # Single_Port_RAM | Simple_Dual_Port_RAM | True_Dual_Port_RAM | Single_Port_ROM | Dual_Port_ROM
width = 8
depth = 4096
init = "src/rom.coe"        # .coe or .mem
reg_a = true                # primitive output register (read latency 2)

[debug]
insert = true               # ofx build builds the design with the analyzer
probes = ["u_core.state"]   # optional; MARK_DEBUG nets in the XDC and (* mark_debug *) in the RTL are added
clock = "clk"               # default: connect_debug_port .../clk or the first create_clock port
depth = 1024                # default: C_DATA_DEPTH from the XDC, else 1024
bridge = "jtag"             # jtag (BSCANE2, USER1) or uart
```

`ofx build` generates every `[[ip.*]]` into `build/ip/` and adds it to the sources; `ofx ip gen` does only that.

## Results (2026-11-06, offline)

### ILA / MARK_DEBUG (`ofx debug`)

How it works:
1. `ofx debug insert` (also run by `ofx build` when `[debug] insert = true`) synthesizes the user design with
   yosys (`synth_xilinx -flatten -noiopad -noclkbuf`) after setting `keep` on every debug net, so the nets are
   taken from the *synthesized* netlist as Vivado's Set Up Debug does. The nets are exposed as ports of that
   netlist (`yosys expose`), and a wrapper with the original top's name connects them to a LiteScope analyzer.
2. The analyzer core comes from `flow/scope_core_gen.py` (LiteX/LiteScope). Its host bridge is JTAGBone on a
   BSCANE2 (USER1), so no UART pins are needed. A UARTBone bridge is the other option.
3. `ofx debug capture` arms a trigger, waits, uploads and writes a VCD with LiteScope's own driver.
   - The byte stream runs over USER1 DR scans in the wire format of openocd's `jtagstream`.
   - `--via sim` drives those scans through a JTAG TAP in iverilog. The TAP and its BSCANE2 are ofx's own
     model (`ofx/sim/ofx_jtag.v`: IEEE 1149.1 state machine, USER1..4 instructions, bypass otherwise). They
     are connected to the **synthesized netlist of the whole design**: user logic, analyzer and IO/clock
     buffers, i.e. what `ofx build` places.
   - The other cells use Yosys's `share/yosys/xilinx/cells_sim.v`. Cells that Yosys declares without behaviour
     use ofx's own models, written from the public user guides (UG471, UG472, UG953) with Yosys's port
     declarations (notice in `ofx/sim/LICENSE.yosys`):
     - `ofx_bram.v`: RAMB18E1 / RAMB36E1 (TDP and SDP, widths 1 to 72, byte write enables, the three write
       modes, output register; no cascade, no ECC);
     - `ofx_clkbuf.v`: BUFGCE / BUFGCE_1 / BUFMRCE (glitch-free enable), BUFGMUX / BUFGMUX_1 / BUFGMUX_CTRL
       (glitch-free switch, CLK_SEL_TYPE SYNC / ASYNC), BUFR (BYPASS, divide 1 to 8, CE, CLR), BUFIO, BUFMR, BUFH;
     - `ofx_ddr.v`: IDDR (OPPOSITE_EDGE, SAME_EDGE, SAME_EDGE_PIPELINED), IDDR_2CLK, ODDR (OPPOSITE_EDGE,
       SAME_EDGE), with INIT, SRTYPE SYNC / ASYNC, set / reset, clock enable and the pin inversions;
     - `ofx_diffio.v`: IBUFDS, IBUFGDS, IBUFDS_DIFF_OUT, IBUFGDS_DIFF_OUT, OBUFDS, OBUFTDS, IOBUFDS,
       IOBUFDS_DIFF_OUT. The testbench drives the N pin of a differential clock or data input as the inverse
       of the P pin;
     - `ofx_clkgen.v`: MMCME2_ADV / MMCME2_BASE, PLLE2_ADV / PLLE2_BASE, a basic behavioural model (limits
       below).
     Parameter bits that synthesis left undefined (flip-flop INIT, block RAM contents) are set to 0, as the
     bitstream has them. Real parameters (CLKIN1_PERIOD, CLKFBOUT_MULT_F, ...) come out of the JSON netlist as
     strings and are written back as reals for the four clock management cells.
   - Every clock input named in `[debug] clock` or the design's `create_clock` constraints is driven at its
     period, so a design clocked from an MMCM / PLL runs with its generated clocks.
   - No vendor library is read. A cell that no open model covers stops the capture with its name
     (`ofx debug capture: --via sim: no open simulation model for ...`); so does a clock management cell
     that uses a feature the model does not simulate (`--via sim: not modelled by the open simulation models:
     MMCME2_ADV u_clk: dynamic reconfiguration (DRP: DEN connected)`). The model used per cell type is
     listed in `build/debug/sim/sim_models.json`. Model warnings (for example a CLKIN1 period more than 1 %
     away from CLKIN1_PERIOD) are printed as `ofx debug capture: simulation model: WARNING: ...`.
   - `flow/dbg_sim_models_test.py` (cli stage of the release regression) checks the block RAM model:
     - against RTL on 18 synthesized memories: TDP 18, SDP 36 / 72, widths 1 / 2 / 4 / 9 / 18 / 36, write-first,
       NO_CHANGE, byte enables (18 and 36), sync reset to SRVAL with and without enable (RSTRAM), output INIT,
       a negative-edge clock, two independent clocks. The inputs change between clock edges, so no case races;
     - directly against a reference model (`flow/dbg_sim_models_ref.v`, 5 RAMB18E1 / RAMB36E1 instances with
       two independent port clocks) for what synth_xilinx never emits: output register (DOA_REG / DOB_REG = 1,
       REGCE, RSTREG, both RSTREG_PRIORITY values), RSTRAM / SRVAL, INIT_A / INIT_B, the three write modes and
       the IS_*_INVERTED pin inversions (clock, enable, RSTRAM, RSTREG);
     - negative control: 8 broken copies of `ofx_bram.v` (parity write, data write, read address, WRITE_FIRST,
       NO_CHANGE, output register priority, enable inversion, RSTRAM), each must give mismatches;
     - refusals: a cell with no open model, an unknown WRITE_MODE.
   - `flow/dbg_sim_cells_test.py` (cli stage too) checks the clock buffer, DDR, differential I/O and MMCM / PLL
     models (`flow/dbg_sim_cells_test.v`):
     - 20 directed self-checking simulations (about 43 000 checks; the stimulus changes between clock edges):
       BUFGCE enable timing, BUFGMUX switching (a directed waveform, a glitch check over random select changes,
       ASYNC), BUFR for every BUFR_DIVIDE with CE and CLR, IDDR in its three modes, IDDR_2CLK and ODDR in both
       modes against a reference model with random D / CE / R / S, the differential buffers' truth tables, and
       the MMCM / PLL period, phase, high time and LOCKED time of every output on 7 parameter sets (fractional
       multiply and CLKOUT0 divide, DIVCLK_DIVIDE 2, CLKFBOUT_PHASE, negative phases, duty cycles, a measured
       CLKIN1_PERIOD 0), RST / PWRDWN, missing or wrong feedback, a stopped input clock and a 2 % input period
       mismatch (WARNING); x on a BUFGMUX / BUFGMUX_1 / BUFGMUX_CTRL select, on a BUFR CLR and on an MMCM RST;
       every accepted value of the switch-like parameters;
     - 35 refusals: each must stop with an ERROR naming the cell and the feature or parameter (DRP, PSEN,
       CLKINSEL, fine phase shift, spread spectrum, cascade, multiplier and VCO range, fractional duty, BUFR_DIVIDE 9,
       invalid DDR_CLK_EDGE / SRTYPE / CE_TYPE / CLK_SEL_TYPE / BANDWIDTH / COMPENSATION / *_USE_FINE_PS /
       CLKOUT4_CASCADE / SS_EN values, a non-integer multiplier or divider where it must be an integer, a
       fraction that is not a multiple of 0.125, x on DEN / PSEN / CLKINSEL); `sim_features` must name the same
       parameter and feature problems from a netlist before the simulation;
     - netlist binding: a design with MMCME2_ADV (fractional), ODDR, IDDR, BUFGMUX, BUFR, OBUFDS and IBUFDS through
       synth_xilinx and the JSON round trip, simulated next to its RTL: every output agrees;
     - negative control: 23 broken copies of the four model files (glitchy enable, immediate mux switch, BUFR
       period and CLR, IDDR / ODDR edge modes, CE, sync reset, IBUFDS / OBUFTDS, MMCM feedback phase sign, duty,
       DIVCLK_DIVIDE, phase, lock time, reset, feedback check, input warning, input stop, x on S, BUFR CLR and
       RST), each caught by a failed check.
   - `flow/dbg_sim_cells2_test.py` (cli stage too) checks the FIFO, I/O delay, SERDES and configuration-block models
     (`flow/dbg_sim_cells2_test.v`): FIFO18E1 / FIFO36E1 against a scoreboard (sync and async, standard and
     first-word-fall-through, widths 4 to 72, flags, errors, resets), exact async flag latency, delay times and
     controls, OSERDESE2 / ISERDESE2 bit order, BITSLIP and the loop back with a BITSLIP search, the XADC DRP port,
     DNA_PORT, ICAPE2 and STARTUPE2; refusals (ERROR naming cell and parameter); netlist binding of one cell of each
     family through synth_xilinx and the JSON round trip (the real parameters REFCLK_FREQUENCY and SIM_CCLK_FREQ are
     restored as for the clock cells); broken copies of the four model files, each caught by a failed check.
   - `examples/dbg_mmcm` (an `ofx ip clk` MMCM making 80 MHz from 100 MHz, ODDR clock forwarding, an IDDR, a
     debug core on the MMCM clock) is captured over `--via sim` in the cli stage with the vendor paths hidden.
   - `--via jtag` uses a running `litex_server --jtag`, which is LiteX's openocd jtagstream, on a board. It
     has not been run on hardware.

Known limitations of `ofx debug` (open gaps):
- **Cells `--via sim` refuses.** Only cells with an open model simulate: Yosys's `cells_sim.v` (LUTs, flip-flops,
  carry, LUT RAM / SRL, DSP48E1, BUFG / BUFGCTRL / BUFHCE, IBUF / OBUF / OBUFT / IOBUF) and ofx's own models
  (BSCANE2, block RAM, the clock buffers, IDDR / ODDR, differential I/O, MMCM / PLL, FIFO18E1 / FIFO36E1,
  IDELAYE2 / ODELAYE2 / IDELAYCTRL, ISERDESE2 / OSERDESE2, STARTUPE2, DNA_PORT, ICAPE2, XADC; limits below). Every
  other 7-series primitive (GT transceivers, PCIe, PS7, ...) stops the capture by name, by the `ofx/debug.py`
  refusal check (`sim_cells` against Yosys `cells_sim.v` + `ofx/sim/*.v`). A mode of a modelled cell that the model
  does not simulate stops the simulation at time 0 with `ERROR: <cell> <instance>: <parameter and value>`:
  - FIFO18E1 / FIFO36E1 (`ofx/sim/ofx_fifo.v`): ECC; EN_SYN TRUE with first-word-fall-through or DO_REG 1;
    dual-clock FIFOs (EN_SYN FALSE) with DO_REG 0 and first-word-fall-through with DO_REG 0; almost-flag offsets
    outside the documented ranges (dual-clock standard AE 5 to depth - 6, first-word-fall-through AE 6 to depth - 5,
    AF 4 to depth - 7, synchronous 1 to depth - 2); non-zero INIT / SRVAL. In the dual-clock FIFO the output
    register is always in the path (DO_REG 1 required): DO changes on the read edge and REGCE / RSTREG have no
    effect, so an open REGCE is accepted. First-word-fall-through is the standard FIFO plus an output register: the
    capacity is depth + 1, EMPTY falls on the 4th RDCLK edge after a write (3rd in standard mode) and RDCOUNT counts
    the fetched words. EMPTY / FULL assert at the edge of the operation and deassert on the 3rd edge of the other
    clock; ALMOSTEMPTY / ALMOSTFULL assert one cycle after the operation and deassert on the 4th edge; the
    synchronous FIFO has no flag latency. Reset follows the guide (UG473): a WARNING, once per instance and kind,
    for WREN / RDEN before the first complete reset, a reset shorter than five edges of either clock, WREN / RDEN
    high in reset and an x reset (the FIFO is held in reset). Limits: the pointer synchronisers are idealised, so a
    flag can come one cycle later on the device; EN_SYN TRUE with an asynchronous reset is unpredictable on the
    device and not modelled as such;
  - IDELAYE2 / ODELAYE2 (`ofx_delay.v`): VAR_LOAD_PIPE, PIPE_SEL TRUE, CINVCTRL_SEL TRUE, values outside 0 to 31,
    REFCLK_FREQUENCY outside 190 to 210 / 290 to 310 MHz, SIM_DELAY_D other than 0, ODELAYE2 DELAY_SRC CLKIN. Tap
    time is 1 / (64 * REFCLK_FREQUENCY) with no fixed insertion delay. VAR_LOAD starts at tap 0 (not VALUE); the
    tap counter wraps at 0 / 31 as documented. CE / INC / LD or CNTVALUEIN at x at a C edge gives a WARNING and
    x on CNTVALUEOUT / DATAOUT until a valid LD. IDELAYCTRL: RDY needs a RST pulse (else one WARNING), rises after
    16 REFCLK edges (the count is the model's own) and falls 3 periods after REFCLK stops, staying low until the
    next RST pulse (one WARNING when REFCLK returns). The RST pulse limit is the 50 ns of UG953 (a NOTE per
    instance: the data-sheet value was not verified). The simulation does not check that an IDELAYCTRL is
    present; the delay elements work without it;
  - ISERDESE2 / OSERDESE2 (`ofx_serdes.v`): NETWORKING only (MEMORY / OVERSAMPLE refused), no cascade (10 / 14
    bits, SLAVE), no TBYTE, OFB_USED, dynamic clock inversion, non-zero INIT / SRVAL of the ISERDESE2, CE1 / CE2
    low (an ERROR), IS_D_INVERTED with IOBDELAY other than NONE, CLKB that is not the inverse of CLK (an ERROR,
    checked also when CLKB is open), OCE low (an ERROR), TRISTATE_WIDTH other than
    1 or 4 (4 only with DATA_RATE_OQ DDR, DATA_RATE_TQ DDR and DATA_WIDTH 4, then T1 to T4 serialise like D1 to D4). OSERDESE2
    latency is the documented one (UG471 table 3-11: SDR n:1 n - 1 CLK cycles, DDR 4 / 6 / 8 2 / 3 / 4); the
    ISERDESE2 word shows two CLKDIV cycles after its last bit. BITSLIP rotates the word left by one in SDR; in DDR it
    alternates right by one and left by three (UG471); two BITSLIP pulses on consecutive CLKDIV edges warn and the
    effect shows on Q one CLKDIV edge after the capture (UG471: two CLKDIV cycles to the user logic). TCE low with a
    registered TQ gives TQ / TFB x with one WARNING. Warnings: RST x, a word taken before any RST pulse, a CLKDIV
    whose period is not DATA_WIDTH bit times, OCE / TCE open. The sample alignment at coincident CLK / CLKDIV edges
    is the model's own choice (a NOTE line per ISERDESE2);
  - STARTUPE2 (GSR / GTS high at any time is an ERROR, PROG_USR TRUE refused; CFGMCLK is a nominal 65 MHz
    placeholder), DNA_PORT (57 bits, most significant first: a NOTE at the first READ, not verified), ICAPE2 (O is
    x, the unused bits of X8 / X16 are 0; one WARNING for the first write and one for the first read: configuration
    is not simulated), XADC (DRP port only, fixed nominal status values, DRDY after 4 DCLK edges: not verified; a
    WARNING per instance that EOC / EOS / BUSY / ALM / OT never change; INIT_40 bit 9 (event-driven sampling) and
    SIM_MONITOR_FILE other than design.txt refused, the event bit not being verified; no conversion runs, so a
    design that waits for EOC / EOS / BUSY hangs in the simulation).
  A design with such a mode can still be captured over `--via jtag` / `--via uart` on a board. BUFR with an odd
  BUFR_DIVIDE is high for N / 2 (rounded down) input periods and low for the rest (divide 3: 1 high, 2 low).
- **MMCM / PLL model limits.** Ideal clocks at the frequency, phase and duty cycle of the static parameters
  (CLKIN1_PERIOD, CLKFBOUT_MULT(_F), DIVCLK_DIVIDE, CLKOUTn_DIVIDE(_F), CLKOUTn_PHASE, CLKOUTn_DUTY_CYCLE,
  CLKFBOUT_PHASE), anchored to a rising edge of CLKIN1; no jitter, no loop dynamics, no feedback or insertion
  delay (COMPENSATION, BANDWIDTH, STARTUP_WAIT have no effect), exact parameter values instead of the hardware's
  phase / duty resolution. LOCKED rises 64 CLKIN1 cycles after the start (plusarg `+ofx_pll_lock_cycles=N`) once
  CLKFBIN carries the CLKFBOUT period (within 1 %); RST / PWRDWN stop the outputs and drop LOCKED at once.
  CLKIN1 is measured: more than 1 % away from CLKIN1_PERIOD gives a warning (timing stays that of
  CLKIN1_PERIOD); CLKIN1_PERIOD 0 uses the measured period; a stopped CLKIN1 sets CLKINSTOPPED and stops the
  outputs until RST. Refused by name, before and during the simulation: DRP in use (DEN connected), dynamic
  phase shift (PSEN connected), fine phase shift (*_USE_FINE_PS TRUE), CLKINSEL not tied high (CLKIN2),
  CLKOUT4_CASCADE, spread spectrum (SS_EN), a fractional CLKOUT0_DIVIDE_F with a duty cycle other than 0.5,
  and parameters outside the documented ranges (multiplier, dividers, phase, duty, input / PFD / VCO
  frequency). DO / DRDY / PSDONE are driven 0.
  A parameter that must be an integer (CLKFBOUT_MULT of the PLL, DIVCLK_DIVIDE, every CLKOUTn_DIVIDE except
  the MMCM's CLKOUT0_DIVIDE_F) with a fractional value is refused by name (10.5 is not run as 11); only the
  MMCM's CLKFBOUT_MULT_F and CLKOUT0_DIVIDE_F may be fractional, in steps of 0.125. A switch-like string
  parameter (CE_TYPE, CLK_SEL_TYPE, BUFR_DIVIDE, DDR_CLK_EDGE, SRTYPE, BANDWIDTH, COMPENSATION,
  *_USE_FINE_PS, CLKOUT4_CASCADE, SS_EN) outside its documented set (exact upper case) is refused by name, not
  run with a default.
  The range limits are those of the fastest speed grade: the models have no speed grade input, so a part of a
  slower grade accepts a VCO / PFD / input frequency that the part's data sheet does not allow (the _ADV cells
  take narrower limits from their VCOCLK_FREQ_* / CLKIN_FREQ_* / CLKPFD_FREQ_* parameters, the _BASE cells use
  the widest: MMCM VCO 600-1600 MHz, PLL 800-2133 MHz). The duty cycle and phase are checked against their
  range (0.01-0.99, +-360 degrees) but not against what the divider can produce (duty 0.2 at divide 1 runs as
  0.2). The outputs are generated once, anchored to the first CLKIN1 edge after RST (or at the second edge when
  CLKIN1_PERIOD is 0) and keep that timing: a CLKIN1 that is not exactly CLKIN1_PERIOD (within 1 %) drifts
  against the outputs with one warning and no other message. The outputs run at full frequency from that first
  edge, before LOCKED, with no frequency or phase wander, so a design that uses the clock before LOCKED looks
  cleaner than on the board. The buffers have no insertion delay either (input and output edges coincide).
- **x and z on control pins.** BUFGMUX / BUFGMUX_1 / BUFGMUX_CTRL with S x or z (unconnected): O is x until S
  is 0 or 1 again, then the switch continues from its state (a clock mux has no safe default). BUFGCE / BUFMRCE
  with CE x: O is x once the enable is sampled. BUFR with CLR x: the output is x until CLR is 0 / 1; an
  unconnected CLR is 0. MMCM / PLL with DEN, PSEN or CLKINSEL x: ERROR naming the pin, the simulation ends
  (z counts as DEN low, PSEN low, CLKINSEL high, the unconnected levels); RST or PWRDWN x: treated as
  asserted (outputs and LOCKED held low) until it is 0, with one warning printed when the x is seen at 1 ps
  of simulated time or later (the nets of a legal design are still x during the first picosecond, which is not
  judged), at most once per cell, as the clock outputs of a cell in
  reset are held low.
- **Yosys's BUFGCTRL and BUFHCE models are combinational** (not glitch-free): a select or enable change in the
  middle of a high pulse cuts it in the simulation.
- **Unverified behaviours of the own models** (the public guides leave them open; the conservative choice is
  modelled, none is checked on hardware):
  - BUFR: the output held during CE low, the first edge on the first enabled input edge after CLR (the
    odd divides are documented, see above);
  - BUFGMUX: I0 selected at time 0; BUFGMUX_CTRL modelled as BUFGMUX;
  - IDDR / ODDR: R and S both high give x (with a warning); a clock that settles at time 0 is not an edge (INIT
    holds until the first real edge);
  - differential inputs: equal or undriven P / N give x; DQS_BIAS, DIFF_TERM and IBUF_LOW_PWR have no effect;
  - MMCM / PLL: the outputs run before LOCKED rises (the hardware lock time is up to the data sheet's
    maximum, here 64 input cycles); the outputs are held low during RST / PWRDWN; recovery after a stopped
    input only through RST; an undriven (z) RST / PWRDWN counts as low.
- **Checked against the public documentation** (no longer listed as unverified): IDDR / ODDR synchronous set /
  reset acts independently of CE (reset over enable, as the device flip-flops document).
- **Block RAM model limits.** No cascade (RAM_EXTENSION_*), no ECC, no INIT_FILE (refused at time 0). Cross-port
  collisions read the old data. X on EN or address counts as 0. RDADDR_COLLISION_HWCONFIG and RAMB36 address
  bit 15 are accepted and ignored.
- **BSCANE2 DRCK when the chain is idle.** The model drives DRCK = TCK while SEL and Capture-DR or Shift-DR, and
  holds it high otherwise. The public library guide's BSCANE2 table (UG953) says only "Gated TCK output. When SEL
  is asserted, DRCK toggles when CAPTURE or SHIFT are asserted"; it does not give the level outside those states,
  so the idle level is unverified (not checked on hardware). ofx's debug core does not use DRCK.
- **LiteX is not shipped (product gap).** `ofx debug insert` and `ofx debug capture` need the repo's
  `toolchain/litex` (LiteX / LiteScope venv, `CONFIG["litex_python"]` in `ofx/debug.py`). `install/install.sh`
  does not install LiteX, so `ofx debug` works only in a checkout where `toolchain/litex` was set up by hand; the
  release regression's cli stage SKIPs the debug steps without it. yosys / iverilog are read from the repo's
  `toolchain/oss-cad-suite`, which `install/link_repo.sh` points at the installed prefix.

The capture check (`ofx/debug.py` `check_trace`) works as follows:
- The testbench records the probe bus at every clock edge.
- The arming CSR writes are bracketed with simulation cycle counts.
- A capture passes when the uploaded samples are a contiguous window of that recording that starts after arming.
- With a trigger, the sample at `offset` must meet the condition, and no sample between arming and it may meet it.

| design | probes | build (open flow) | capture (`--via sim`) |
|---|---|---|---|
| `examples/dbg_ila` (XDC `MARK_DEBUG` on `dq[*]`, depth 256) | dq[16] | bitstream: 1241 LUT, 773 FF, 1 RAMB18, 1 BSCAN (FASM `CFG_CENTER_MID_X46Y32.BSCAN.JTAG_CHAIN_1`), sys clock 250.7 MHz (nextpnr timer, PASS at 100) | no trigger: 252 samples, PASS; trigger `dq=0b1111xxxxxxxx0000` offset 32: PASS (trigger sample = first match after arming, cycle 16392); 117 DR scans, 21,008 TCK cycles, ~45 s wall each |
| `examples/dbg_rtl` (RTL `(* mark_debug = "true" *)` on two regs of a submodule, depth 128) | u_core.cnt[8], u_core.state[3] | insert only | trigger `u_core.state=0x2` offset 4: PASS, 124 samples |

Findings:
- **LiteScope stores the trigger sample 2 samples before `offset`.** In the first triggered run the condition was
  first met at `data[offset-2]`. ofx asks the analyzer for `offset + 2` (`CONFIG["trigger_latency"]`), so the
  trigger sample lands at the requested index, as in Vivado's ILA.
- **LiteScope returns depth − 4 samples.** It keeps 4 samples in its 4-deep clock-crossing FIFO, and `upload()`
  reads only `mem_level`. 252 of 256 and 124 of 128 are LiteScope's behaviour, not a transport loss.
- **No tx byte was refused.** No target-not-ready bit was seen on any tx word after the first scan.
- **The JTAG TCK domain has no create_clock.** Vivado's ILA flow constrains it; this is a gap.

Not done:
- hardware;
- ILA advanced trigger state machines;
- a waveform GUI (the output is VCD);
- capture in a simulation of the bitstream-decoded netlist.

### Block Memory Generator (`ofx ip bram`)

Primitive read-back (`flow/ip_compare.py bram-sim`):
- Each of the 7 configurations of `designs/ip/bram_configs.txt` was generated.
- The generated memory was simulated with Vivado's RAMB36E1/RAMB18E1 unisim models.
- Every address was read back against the `.coe`, on both ports for true dual port. For RAMs, a 64-word write and
  read-back followed.
- Result: **13,568 reads, 0 mismatches.**

| config | memory | ofx tiling |
|---|---|---|
| b01 | Single_Port_RAM 32x1024 | 1 RAMB36E1 TDP 36x1024 |
| b02 | Single_Port_ROM 8x4096, output register | 1 RAMB36E1 TDP 9x4096 |
| b03 | True_Dual_Port_RAM 16x2048 | 1 RAMB36E1 TDP 18x2048 |
| b04 | Simple_Dual_Port_RAM 36x512, output register | 1 RAMB18E1 SDP 36x512 |
| b05 | Single_Port_ROM 18x1024 | 1 RAMB18E1 TDP 18x1024 |
| b06 | Single_Port_ROM 64x2048 | 4 RAMB36E1 TDP 18x2048 (4 columns) |
| b07 | Single_Port_RAM 72x512 | 2 RAMB36E1 TDP 36x1024 |

Bit mapping, as blk_mem_gen: the low data bits go to DI and the top bits to DIP. An 18-bit word is
{DIP[1:0], DI[15:0]}.

All 7 test tops (`designs/ip/bram/<n>_top.v`) build to bitstreams with `ofx build` from a project file with
`[[ip.bram]]` (`build/ip_compare/bram_bits/<n>/ofx.toml`).

### Clocking Wizard (`ofx ip clk`)

Simulation (`flow/ip_compare.py clk`):
- Each of the 26 requests of `designs/ip/clk_requests.txt` was solved and its Verilog generated.
- The Verilog was simulated with Vivado's MMCME2_ADV / PLLE2_ADV unisim models.
- Checks on every output:
  - frequency within 200 ppm of the request (all achieved frequencies are exact or within 10 ppm by construction);
  - duty within 0.2 %;
  - phase relative to CLKOUT0 within 60 ps.
- Result: **26 of 26 pass**:
  - MMCM: 18 requests on -1, 2 on -2 and 1 on -3 parts;
  - PLL: 5 requests (one on -3);
  - up to 7 outputs;
  - phases 45/90/180/270°;
  - duties 25 % and 40 %.
- The MMCM outputs are aligned to the input edge (offset 0 to 2 ps).
- The PLL model puts every output 0.25 to 0.33 ns before the input edge, the same for all outputs of a PLL.
  This is recorded, not hidden; it will be checked on Vivado's own clk_wiz output in the same testbench.

### FIFO Generator (`ofx ip fifo`)

Scoreboard check (`flow/ip_compare.py fifo-self`):
- All 10 configurations of `designs/ip/fifo_configs.txt` were simulated:
  - built-in FIFO18E1 with Vivado's unisim models: common clock standard, common clock FWFT, independent clocks;
  - block and distributed RAM, common and independent clocks, standard and FWFT;
  - prog_full/prog_empty, counts and flags.
- Stimulus: 6000 cycles of random writes and reads in fill-heavy, drain-heavy and balanced phases. The independent
  clocks were 10 ns and 13.7 ns.
- Every word was read back in order: **0 mismatches**. Each FIFO accepted 3170 to 4578 words.
- The primitive model found one ofx bug, now fixed: FWFT is not allowed with EN_SYN = TRUE. A common-clock FWFT
  built-in FIFO now runs the primitive with EN_SYN = FALSE and DO_REG = 1.

Not yet compared with Vivado. The cycle-by-cycle comparison with fifo_generator's behavioural model (`fifo`
subcommand) is written but has no Vivado references yet, so flag timing (empty/full latency, prog thresholds,
counts) is unchecked against Vivado.

### GTP transceiver (`ofx ip gt`, 2026-11-10)

`ofx/ip_gt.py`: an attribute calculator and wrapper generator for one GTPE2_CHANNEL + GTPE2_COMMON, in place of the
7 Series Transceivers Wizard for the attributes that follow from the public user guide (UG482 v1.9).

```
ofx ip gt --preset 1000base-x-ll --name gt_ll --dir ip --run       # presets: 1000base-x, 1000base-x-ll, sgmii, 2g5-8b10b
ofx ip gt --rate 3.125 --refclk 125 --encoding 8b10b --clk-cor K28.5,D16.2 --cc-min-lat 8 --cc-max-lat 10
```

| derived | from |
|---|---|
| PLLx_FBDIV, PLLx_FBDIV_45, PLLx_REFCLK_DIV, TXOUT_DIV, RXOUT_DIV | equations 2-1 / 2-2, table 2-7, PLL range 1.6 to 3.3 GHz; exact solutions only; N1 = 5 for a 20-bit datapath, then smallest M, then smallest D |
| TX_DATA_WIDTH, RX_DATA_WIDTH; TX8B10BEN / RX8B10BEN | table 3-1 (20 for 8b/10b or raw 10-bit code groups, 16 for raw bytes) |
| RXCDR_CFG | tables 4-13 (scrambled / PRBS), 4-14 (SSC), 4-15 (8b/10b), by RXOUT_DIV and reference tolerance |
| TXBUF_EN, TX_XCLK_SEL, TXSYNC_OVRD, TXOUTCLKSEL; RXBUF_EN, RX_XCLK_SEL, RXSYNC_*, RXOUTCLKSEL | "TX Buffer Bypass", "RX Buffer Bypass" |
| ALIGN_COMMA_*, ALIGN_M/PCOMMA_*, DEC_*COMMA_* | K28.5 in both disparities |
| CLK_CORRECT_USE, CLK_COR_SEQ_* | the ordered set given (`--clk-cor K28.5,D16.2`) |
| TX_CLK25_DIV, RX_CLK25_DIV | ceil(reference / 25 MHz): GT convention, not stated in UG482 |

Not derivable from public text; they stay at the UNISIM default: PMA_RSV*, RXLPM_*, RX_BIAS_CFG, RX_CM_*, RX_OS_CFG,
RXPI_* / TXPI_*, CFOK_*, PLLx_CFG / PLLx_LOCK_CFG, BIAS_CFG, the TX drive and emphasis settings, ES_*, TERM_RCAL_*,
the phase-alignment tuning words (TXPH_CFG, *DLY_CFG). CLK_COR_MIN_LAT / CLK_COR_MAX_LAT are inputs: UG482 says the
wizard chooses them. A link on real hardware needs the analog values from a wizard run or a characterization report.

The wrapper has the reference buffer, both primitives, the BUFG(s), a reset counter, and for buffer bypass the TX
phase-alignment sequencer and the RX delay-alignment pulse of `examples/gtp_1000x_ll`; user ports are 16-bit data +
K flags (8b/10b) or 20-bit code groups (raw), `tx_usrclk` / `rx_usrclk`, `pll_lock`, `tx_ready`, `rx_ready`,
`rx_aligned`. The flow constrains the user clocks itself (flow/gt_clocks.py).

Validation (`python3 flow/gt_ip_check.py`, RESULT PASS): the calculator is given the specification of each of the
three examples whose GT tile bits equal Vivado's and compared with the attributes in their sources.

| example | attributes the example chose | equal | differ | example at default, calculator derives |
|---|---|---|---|---|
| gtp_lbm (2.5 Gb/s, 8b/10b) | 9 (rate, width, dividers) | 9 | 0 | RXCDR_CFG (RXOUT_DIV 2 row), TX_XCLK_SEL TXOUT, CLK_CORRECT_USE FALSE, DEC_VALID_COMMA_ONLY FALSE |
| gtp_1000x (1.25 Gb/s, 8b/10b, buffers, /I2/) | 32 | 32 (30 derived, 2 latency inputs) | 0 | RXCDR_CFG (RXOUT_DIV 4 row) |
| gtp_1000x_ll (1.25 Gb/s, raw, buffer bypass) | 25 | 25 | 0 | RXCDR_CFG (RXOUT_DIV 4 row) |

The port selects (TXOUTCLKSEL, RXOUTCLKSEL, 8b/10b enables) are equal in all three. The three generated wrappers
elaborate in yosys; the 1000BASE-X and low-latency wrappers were built end to end under a small top: every
GTP_CHANNEL / GTP_COMMON FASM line equals the example's except RXCDR_CFG (404 and 436 lines, 2 differ), i.e. the
calculator reproduces the Vivado-checked configuration and adds the CDR setting of table 4-15. That added value has
not been compared with a wizard run. Not covered: PLL1 sharing, multi-lane, 64b/66b gearbox, line rates that need a
fractional ratio.

## Pending: Vivado references

The clk_wiz, fifo_generator and blk_mem_gen references have not been generated. After about 2.5 hours behind the
placer/router Vivado jobs, the low-priority queue was stopped.

Restart it with `bash flow/ip_vivado_queue.sh`. It runs 4 batches of under 20 minutes each, releases the lock
between them, and yields to other waiters. Then run:

```
python3 flow/ip_compare.py clk --run
python3 flow/ip_compare.py fifo --run
python3 flow/ip_compare.py bram-bits --run
```

The open-flow bitstreams for `bram-bits` are already built and cached.
