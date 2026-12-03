# Formal equivalence checking (`ofx check equiv`)

`ofx check equiv` proves, with EQY (YosysHQ, in oss-cad-suite), that a built design still is the design that was
written:

| `--from` | gold | gate | answers |
|---|---|---|---|
| `synth` (default) | the RTL, read with the frontend commands of the synthesis run | the yosys netlist `build/impl/<top>.json` | did synthesis keep the function |
| `bits` | the yosys netlist | the netlist `flow/bit2netlist.sh` (bit2fasm + fasm2bels) decodes from `build/impl/<top>.bit` | did pack, place, route and bitstream generation keep the function |
| `all` | both, one after the other | | |

    ofx build --run
    ofx check equiv                         # dry run: prints the flow/equiv.py command
    ofx check equiv --from all --negctl --run

Options: `--gold auto|rtl|coarse` (synth, see "Hard blocks"), `--negctl` (negative control), `--seq` (always add the
sequential strategies), `--run`. Exit status 0 only when every requested check is PROVEN. Results are in
`build/equiv/<mode>/`: `summary.txt`, `equiv.json`, `eqy.log`, and the EQY work directory `eqy/` with one
counterexample trace (`strategies/<partition>/sat/trace.vcd`) per failed partition.
Environment: `OFX_EQUIV_TIMEOUT` (EQY time limit per check, default 3600 s), `OFX_EQUIV_JOBS` (default 4),
`OFX_EQUIV_PDR_TIMEOUT` (default 300 s). `bits` needs the bitstream decoder (`flow/bit2netlist.sh --setup`, once) and
builds a connection database per part on first use (xc7a100t: about 2.5 min, 5.7 GB).

## Result lines
- `PROVEN`: every partition proven, hard-cell names, types and parameters agree, power-up values agree, no hard-cell
  pin driven on one side only, and (with `--negctl`) the negative control was detected.
- `FAILED`: a counterexample, or one of those comparisons differs, or the negative control was not detected.
- `TIMEOUT`: EQY reached the time limit. `UNPROVEN`: neither proven nor refuted (a sequential partition left open, an
  EQY error). `NOT RUN`: `bits` on a design with DSP48E1 (fasm2bels has no DSP tile model).

## What exactly is proven
1. Both sides are flattened, the primitives with a model (LUT, CARRY4, MUXF7/8, FD*, LD*, SRL*, BUFG*, I/O buffers) are
   replaced by yosys' simulation models, enables and synchronous resets are folded into the flip-flop data input
   (`dffunmap`), asynchronous ones made synchronous the same way on both sides (`async2sync`).
2. **Register correspondence.** Flip-flop bits that carry a name both sides have form a class (aliases, duplicated and
   merged registers share one). In `synth` the names are the RTL register names; in `bits` every flip-flop of the
   netlist is found again in the decoded netlist through the placement nextpnr recorded. Each class is cut on both
   sides: its Q becomes an input, the D and the clock of each of its flip-flops become outputs, its power-up values
   are compared. EQY then proves purely combinational partitions: equal next-state functions, clocks and outputs for
   every value of the state and the inputs. Nothing rests on reachability or on an initial state. Every flip-flop of a
   class is compared with the first one of the other side (D and clock), so a class can only hold registers that are
   equal in every cycle. The port name the check gives a cut hard-cell pin (`hb_<cell>.<pin>`) is a label only for
   flip-flops that the design names leave without a counterpart (synth: a netlist register without its RTL name that
   drives a RAM address directly). Before 2026-11-24 these names were labels for every flip-flop and the members of
   a class were compared pairwise only, so a flip-flop driving a hard-cell pin was put in one class with whatever
   flip-flop drove that pin on the other side, and a RAM32M write enable moved to another flip-flop was PROVEN.
3. Registers that only one side has (synthesis removes constant, duplicate and unused ones) get proposals from yosys
   on a scratch copy of that side (`opt_merge`, `opt_dff -sat`, `abc`) and from a random simulation of both sides with
   the same stimulus: "constant c", "same as register X", "unused". A proposal is an assumption with a proof
   obligation in the same EQY run (constant: its D equals c for every state; same: all D of the class are equal;
   unused: the bit is replaced by a free input, so everything is proven for any value of it). A wrong proposal can
   only produce a counterexample, never a proof. The summary counts them.
4. What still has no counterpart stays in the designs as state and is proven by induction (`sat` depth 5, `seq` depth
   40, PDR). The summary lists it, and marks it `WEAK` when such gold registers have no initial value: EQY accepts
   any gate value where the gold value is undefined, so an induction over undefined gold state can be vacuous.
5. `--negctl` repeats the check with the INIT of one LUT inverted (in the netlist for `synth`, in the gold netlist
   for `bits`; a design without LUTs gets an inverter replaced by a buffer). It must end in a counterexample;
   otherwise the check is FAILED.

## Hard blocks
BRAM, LUTRAM, DSP48E1, FIFO, MMCM/PLL, ICAPE2/BSCANE2/STARTUPE2/XADC, I/O delay and serdes, differential buffers, GT
and PS7 have no model here. They are cut on both sides: their outputs become free inputs, their inputs become
outputs that must match, so all logic around them is proven; their names, types and parameters are compared
separately. `summary.txt` names every cut cell type with the reason.
- `--gold coarse` (chosen by `auto` when the netlist has inferred BRAM, LUTRAM or DSP): the gold side is the RTL after
  the run's own `synth_xilinx ... -run begin:fine`, so the inferred hard blocks exist on both sides under the same
  names. Those coarse passes (fsm, opt, wreduce, share, memory and DSP inference) are then **trusted, not proven**;
  everything after them (fine, map_cells, map_ffs, abc9, finalize) is proven. `--gold rtl` proves from the elaborated
  RTL and works when no hard block is inferred.
- Pins are compared as the primitive sees them: pin xor `IS_<pin>_INVERTED`. yosys ties an unused RAMB36E1 enable,
  reset or clock to 0; nextpnr ties it to 1 and sets the inversion bit; both are the same value.
- A hard-cell input pin that one side ties to constants and the other leaves unconnected is listed and not compared
  (the primitive's default for an open pin is not modelled). A pin the gold side leaves open and the gate side drives
  is listed and not compared (gold allows any value: RAM32M `DID` of an unused slot). A pin the gold side drives and
  the gate side lacks, or a width difference, is a mismatch (FAILED).
- Parameters are compared where both sides give them; a parameter only one side gives is not checked against the
  primitive's default.
- `bits`: a READ/WRITE_WIDTH the netlist gives as 0 (unused port) decodes as some width; these are counted, not
  compared.
- `bits`, LUT-RAM (`flow/b2n_lutram.py`): fasm2bels decodes a SLICEM's LUT-RAM as one primitive per slice from its
  mode bits (four RAM64X1S that nextpnr packed in a slice come back as one RAM64M, a RAM32X1D / RAM64X1D / RAM128X1D as
  two single-port cells), so both sides are first rewritten into B2N_LRAM memory copies with one read port each
  (RAM64M: four, RAM32M: eight, RAM64X1D: SP and DP), named by the LUT that holds them (netlist side: nextpnr's
  placement of the sub-cells; decoded side: the slice).  The decoded copies take the slice's write address (D LUT
  pins, CX, BX), as the hardware does; an address bit that is the same constant on write and read address is removed
  (a RAM32X1D decoded 64 deep with A5 tied), a copy whose output drives nothing is dropped.  Depth, INIT and
  IS_WCLK_INVERTED are compared, all inputs proven (one cut pin per copy: clock, write enable, data, write and
  read address).  The decoder sets IS_WCLK_INVERTED on LUT-RAM of slices with
  CLKINV (fasm2bels did not) and checks on the decoded routing every pin fasm2bels assumes but does not connect (A6
  high on 32-deep LUTs, read address of the second LUT of RAM128/RAM256, data of the partner LUT): a violation is
  FAILED.  Where the decoded primitive's write address is not the slice's (the DP half of RAM32X1D/RAM64X1D comes back
  as a RAM64X1S at its own pins) design.v itself is wrong for simulation; the summary counts these.
- `bits`, block RAM: a tile whose two halves the netlist placed as two RAMB18E1 is decoded as two RAMB18E1
  (fasm2bels merged them into a RAMB36E1 when their address and control pins had the same sources; a RAMB36 is the
  two halves with its pins routed so, `flow/b2n_bram.py`).  Address bit 15 of a RAMB36E1 port without cascade
  (RAM_EXTENSION NONE) is not used by the primitive and not compared (yosys ties it to 0, the tile default is 1);
  nor is the upper half of WEBWE of a block RAM in TDP mode (only SDP uses it; the bitstream leaves it 0).
  Sources: AMD UG473 (7 Series FPGAs Memory Resources), block RAM port descriptions: ADDRARDADDR / ADDRBWRADDR[15]
  are the cascade address bit, used only with RAM_EXTENSION_A/B = UPPER or LOWER; WEBWE[7:4] are the upper byte
  write enables of the 72-bit SDP write port, in TDP mode port B uses WEBWE[3:0] (RAMB18E1: WEBWE[1:0]).  The
  simulation model of the reference tool agrees (Vivado 2025.2 data/verilog/src/unisims/RAMB36E1.v: revision note
  11/24/09 "bitgen or map is going to tie off ADDR[15]" for non-cascade mode, ADDR[15] read only by the cascade
  logic ("Registering addr[15] for cascade mode"); the port-B data enable takes WEBWE[0] in TDP and WEBWE[4] in
  SDP).  Reproducer: build/b2nlut/repro/ramb36a15 (netlist ADDR[15] = 0, WEBWE[7:4] driven; master FAILED on
  those pins, the fixed check PROVEN with both negative controls).
- `--negctl` on a design with cut hard cells adds a second negative control: one hard-cell input pin that a
  flip-flop drives directly is moved to another flip-flop (gold netlist in `bits`, the netlist in `synth`). Before
  2026-11-24 the check could prove such a mutant (shown: build/b2nlut/pindemo); it must end in a counterexample.
  Mutants checked once by hand (build/b2nlut/mutants.py: a pin moved to another flip-flop, two pins of one hard cell
  exchanging their flip-flops) end FAILED in both modes.
- `bits`: the mux trees of the decoded LUTs are constant-folded first (`simplemap`, `opt_expr`, `opt_merge` on the
  decoded side): a fractured LUT6_2 whose O6 feeds an input that only its O5 half uses is otherwise a structural
  loop, which EQY refuses.

## Limits
- `bits` with DSP48E1: not run. `bits` with block RAM works when fasm2bels returns each RAMB36E1 as a RAMB36E1;
  when it returns one as two RAMB18E1 the RAMB36/RAMB18 pin mapping is not implemented and the check ends FAILED on
  the hard-cell comparison.  fasm2bels merges the halves only when their address, write-enable and control pins have
  the same sources; since 2026-11-20 (`flow/b2n_bram.py`) sources that differ only by LUTs whose decoded INIT is a
  buffer of one input (nextpnr LUT route-throughs) count as the same, and each such merge is listed in the summary
  notes and `b2n/fasm2bels.log` (docs/wip/brameq.md).  That was the cause of every qor_bram `bits` FAILED before.
- Memory contents and DSP arithmetic are not proven (cut); with `coarse` gold neither is the inference itself.
- Timing, I/O standards and configuration (IOSTANDARD, clock routing type, startup) are outside the check.
- The decoder is part of the `bits` check: a decoder error shows up as FAILED, an error common to bitstream writer
  and decoder (both use the Project X-Ray database) would not show.

- `bits` LUT-RAM results (2026-11-24, branch b2nlut): hft_tick s2 unfixed (736 LUT-RAM cells) PROVEN 5588/5588,
  2.7 h with the negative control; rv_soc s5 1170/1170, mkdelayworker (105 RAM32M, 30 RAMB18E1 of which 15 tiles were
  merged into RAMB36 by fasm2bels before) 8220/8220, qor_bram s1 933/933, all with the negative control detected.

## Benchmark (`flow/equiv_bench.py --negctl --run`)
2026-11-10, Yosys 0.70+186 / EQY from oss-cad-suite, WSL with other jobs running (times are wall clock and include the negative-control run). `examples/*` are the ofx example projects, the others the QoR designs (`designs/gap`, `designs/qor`) as ofx projects on the Arty A7-35T preset. Every column right of the result says what the result does not cover.

| design | mode | result | time s | partitions proven | register bits cut | blackboxed (cut) | not compared / weaker | negative control |
|---|---|---|---|---|---|---|---|---|
| blinky100 | synth | PROVEN | 11.3 | 6/6 | 28 | none | none | detected |
| blinky100 | bits | PROVEN | 18.8 | 33/33 | 28 | none | none | detected |
| vhdl_blinky | synth | PROVEN | 8.1 | 6/6 | 28 | none | none | detected |
| vhdl_blinky | bits | PROVEN | 9.8 | 33/33 | 28 | none | none | detected |
| vhdl_mixed | synth | UNPROVEN | 403.1 | - | - | - | stopped by hand after 400 s in the sequential strategies: 48 gold register bits (acc, crc, _05_) have no name in the netlist made from the GHDL-converted Verilog; 29 partitions proven, 1 open | - |
| vhdl_mixed | bits | NOT RUN | 1.2 | - | - | - | fasm2bels has no DSP_L/DSP_R tile model; the netlist has 1 DSP48E1 (docs/qor-vivado.md) | - |
| hls_isqrt | synth | PROVEN | 56.8 | 17/17 | 152 (+4 const, 28 free, 0 by sim) | none | 13 register bits unmatched (induction) | detected |
| hls_isqrt | bits | PROVEN | 91.6 | 157/157 | 152 | none | 2 register bits unmatched (induction) | detected |
| axi_xbar | synth | PROVEN | 419.6 | 547/547 | 1259 (+117 const, 0 free, 0 by sim) | 4 RAMB36E1 | gold = RTL after synth_xilinx begin:fine (coarse passes trusted); 20 register bits unmatched (induction) | detected |
| axi_xbar | bits | PROVEN | 1110.1 | 1335/1335 | 1258 (+0 const, 13 free, 0 by sim) | 4 RAMB36E1 | 8 BRAM widths of unused ports; 6 register bits unmatched (induction) | detected |
| blinky | synth | PROVEN | 6.2 | 6/6 | 28 | none | none | detected |
| blinky | bits | PROVEN | 10.8 | 33/33 | 28 | none | none | detected |
| bram | synth | PROVEN | 195.3 | 479/479 | 518 (+7 const, 0 free, 46 by sim) | 24 RAMB36E1 | gold = RTL after synth_xilinx begin:fine (coarse passes trusted) | detected |
| bram | bits | FAILED | 467.5 | 858/860, 2 cex | 494 (+0 const, 8 free, 0 by sim) | 8 RAMB18E1, 20 RAMB36E1 | 144 hard-cell pins constant on one side, open on the other; 48 hard-cell pins open on gold, driven on gate; 40 BRAM widths of unused ports; 48 register bits unmatched (induction); MISMATCH: pins 24, hard cells differ, init 0 | detected |
| rv_soc | synth | PROVEN | 75.7 | 324/324 | 754 (+1 const, 18 free, 0 by sim) | 1 ICAPE2, 14 RAM32M, 2 RAMB36E1 | gold = RTL after synth_xilinx begin:fine (coarse passes trusted) | detected |
| rv_soc | bits | PROVEN | 178.1 | 936/936 | 761 | 1 ICAPE2, 14 RAM32M, 2 RAMB36E1 | 14 hard-cell pins open on gold, driven on gate; 4 BRAM widths of unused ports | detected |
| fir | synth | PROVEN | 246.3 | 891/891 | 1486 (+0 const, 0 free, 556 by sim) | 32 DSP48E1 | gold = RTL after synth_xilinx begin:fine (coarse passes trusted) | detected |
| fir | bits | NOT RUN | 0.3 | - | - | - | fasm2bels has no DSP_L/DSP_R tile model; the netlist has 32 DSP48E1 (docs/qor-vivado.md) | - |
| rv_mul | synth | PROVEN | 91.0 | 404/404 | 1063 (+1 const, 67 free, 0 by sim) | 4 DSP48E1, 1 ICAPE2, 14 RAM32M, 2 RAMB36E1 | gold = RTL after synth_xilinx begin:fine (coarse passes trusted); 26 hard-cell pins constant on one side, open on the other | detected |
| rv_mul | bits | NOT RUN | 0.3 | - | - | - | fasm2bels has no DSP_L/DSP_R tile model; the netlist has 4 DSP48E1 (docs/qor-vivado.md) | - |

- qor_bram `bits`: 858 of 860 partitions proven; FAILED because fasm2bels returns 4 of the 24 RAMB36E1 as two RAMB18E1 each (names, pins and parameters then do not line up). The `DIADI`/`DIPADIP` counterexample of `bank[0]` follows from that (its data input is the output of the split `big` memories), not from bits above a write width. With the 2026-11-20 decoder fix the same bitstream is PROVEN, 933/933 partitions (docs/wip/brameq.md).
- vhdl_mixed `synth`: see the row; `bits` of the three designs with DSP48E1 is not run.
- qor_rv_big is not in the table (not built for it).
- Before the register cut was introduced the same tool reported blinky100 PROVEN while its negative control went undetected; every PROVEN row above has a detected negative control.
