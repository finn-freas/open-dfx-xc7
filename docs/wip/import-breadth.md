# WIP: xr import breadth set (impbreadth worker, 2026-11-23)

## VERDICT
- **Every design that builds on the Arty A7-35T imports as valid xr on 3 seeds x 2 namings**: eth, vexriscv, spree,
  or1200, fir, boundtop, bgm, diffeq2 (48 / 48: `failed 0`, one `lr_placed N lr_failed 0`, verify_all `moved 0
  unlisted 0 missing 0`, `flow/exact_mode.py` = xr; 6 distinct FASMs per design). raygentop (6 / 6) and mkdelayworker
  (naming a 6 / 6; naming b never built) are synround's imports with the xrram importer.
- Three failure classes, three export fixes (master 95c845f, 7fc21a2, aae95d8), then the root cause of the first one
  (branch impbreadth2 5f32ec6). None of them fires on the five bench designs: their exports are byte-identical before
  and after, and their imports reproduce slack.txt / verify_all.txt of the existing results of the same FASM.
- No Fmax claims come from this work. The periods below are for later verdict runs.

## Table (`ofx build --run`, defaults, release 0053 prefix; naming a = ofx's `--rtl-root`, b = absolute paths)
| design | source | a s1 | a s2 | a s3 | b s1 | b s2 | b s3 | counts |
|---|---|---|---|---|---|---|---|---|
| eth | designs/eth/arty_eth (LiteX SoC, VexRiscv + LiteEth) | xr | xr | xr | xr | xr | xr | yes |
| vexriscv | qor_suite wrap | base: missing 1 (OBUF) -> xr | xr | xr | xr | xr | xr | yes |
| vexriscvt (named variant, 2 edits) | vexriscv + DAT_MOSI / mtvec_mode = 0 | xr | xr | xr | xr | xr | xr | yes |
| spree | VTR, wrap | xr | xr | xr | xr | xr | xr | yes |
| or1200 | VTR, wrap | xr | xr | xr | xr | xr | xr | yes |
| fir | designs/qor/qor_fir, 5 ns | base: place_design DRC 18-608 -> xr | xr | xr | xr | xr | xr | yes |
| boundtop | VTR, wrap | base: missing 4 (LUT1) -> xr | xr | xr | xr | xr | xr | yes |
| bgm | VTR, wrap | xr | xr | xr | xr | xr | xr | yes |
| diffeq2 | VTR, wrap | xr | xr | xr | xr | xr | xr | yes |
| stereovision1 | VTR, wrap | not buildable: 152 DSP48E1 > 90 (qor_suite targets the xc7a100t) | | | | | | no |
| raygentop | VTR, synround | xr | xr | xr | xr | xr | xr | yes (synround) |
| mkdelayworker | VTR, synround | xr (s1-s6) | | | not built | | | no |
"base" = export and import of xrram 8704011; every later point with the fixed export.

## The fixes
1. **SRL retyped by place_design (fir).** `ERROR: [Constraints 18-608] We cannot route the nets within the site
   SLICE_X14Y95. Reason: Element SLICE_X14Y95.A5LUT cannot be used as a route-through for net lfsr[0] tagged to
   A5LUT_O5 because a RAM or shift register is placed there`. place_design turned the SRLC32E at C6LUT (exported with
   A = 3, A[4] = 0, no Q31) into an SRL16E at A6LUT although its bel was fixed; its data input then took AX, which
   nextpnr had given to AFF. 95c845f: DONT_TOUCH on such SRLC32E (kept as a guard). Root cause, 5f32ec6: the export
   kept the yosys address while nextpnr had folded the Q31 cascade into O6 with LUT pins A2..A6 on VCC (the 32nd tap);
   the exported chain was 4 + 4 deep, the design's and the bitstream's 32 + 4. Constant SRL address bits now come from
   the pins nextpnr routed (bit i = LUT pin A(i+2)). fir's exported chain is 32 + 4 = 36, the guard no longer fires,
   the import is xr and its timing files equal those of the guarded import. The other SRL designs keep their export
  (s1 a re-exported with 5f32ec6: spree 1, eth 16, bgm 76 SRL16E, 0 bits changed, 0 files differ); fir's other five
  points were not re-exported.
2. **Inverter pushed into latches (boundtop).** link_design: `Pushed 4 inverter(s) to 4 load pin(s)`; four LUT1
   inverters that drive only LDCE / LDPE G pins vanish (IS_G_INVERTED), verify_all missing 4. 7fc21a2: DONT_TOUCH on
   LUT1 inverters whose every load is a latch G pin.
3. **OBUF with an undriven input (vexriscv).** The wrapped VexRiscv's `dout` is x in the yosys netlist; Vivado drops
   the OBUF when it reads the netlist; verify_all missing 1. aae95d8: such a buffer is not listed in io_lr.txt (only
   the check list changes). The design itself is fixed as **vexriscvt** (below).

## Standing set and periods (build/impbreadth/PERIODS.txt, FROZEN 2026-11-23)
Rule (set once): a design keeps its build period when reached / period lies in 1.3 .. 2.2; otherwise
period = reached / 1.5. reached = build period - wns_noicap of the seed-1 naming-a xr import of the default build.
(An earlier 1.15 x reached rule is withdrawn: a nearly met target takes the pressure off the tools.)
| design | build period ns | reached ns | reached / period | frozen period ns |
|---|---|---|---|---|
| eth (main_crg_clkout0 = LiteX sys_clk) | 10.0 | 16.03 | 1.60 | 10.0 (keep) |
| mkdelayworker (naming a only) | 5.0 | 8.33 | 1.67 | 5.0 (keep) |
| raygentop (extra) | 5.0 | 7.18 | 1.44 | 5.0 (keep) |
| vexriscvt | 5.0 | 10.21 | 2.04 | 5.0 (keep) |
| spree | 5.0 | 13.78 | 2.76 | 9.2 |
| or1200 | 5.0 | 15.93 | 3.19 | 10.6 |
| bgm | 5.0 | 23.49 | 4.70 | 15.7 |
| diffeq2 | 5.0 | 17.94 | 3.59 | 11.9 |
| fir | 5.0 | 5.29 | 1.06 | 3.5 |
The periods are in the suite's XDC (build/impbreadth/suite/D/src/constraints.xdc) and in ib.py (FROZEN_PERIOD ->
the project's `[clocks]`), so a default `ib.py build` uses them. The 48 imports of the table above were built at 5.0 ns
(eth 10.0) before the freeze and are not re-run; verdicts that need the frozen periods build again.

Conditions and caveats:
- eth: judged by the slack-derived Fmax of main_crg_clkout0 (the PLL output that clocks the SoC: 15649 of 16353 timed
  endpoints and every failing one); clk100 only feeds the CRG, the PHY clocks eth_rx_clk / eth_tx_clk (40 ns) and the
  crossings pass. The period stays 10.0 ns: no SoC regeneration (the PLL, not the XDC, sets it).
- fir: caveat CLOSED. With 5f32ec6 the exported SRL chain has the design's and the bitstream's function (32 + 4 = 36;
  before: 4 + 4 = 8); the import stays valid and its timing files are unchanged.
- vexriscvt (use it, never vexriscv; build/impbreadth/suite/vexriscvt/README.txt): a NAMED VARIANT, not "VexRiscv as
  generated", never to be mixed with vexriscv numbers. Two don't-cares get the value 0 in VexRiscv_Full.v:
  `assign iBusWishbone_DAT_MOSI = 32'bx` (the wrapper's XOR reduction made dout x) and the never-assigned reg
  `CsrPlugin_mtvec_mode` (now a wire 2'b00). Output OBUF driven, 4189 cells (vexriscv: 3895, output x).
  Import at 5.0 ns: 3 seeds x 2 namings valid xr (6 distinct FASMs; verify_all checked 4930 naming a, 5032 naming b,
  moved / unlisted / missing 0) - it COUNTS.
- boundtop: import-robustness case only (645 LDCE + 2 LDPE latches); not in the standing set.
- stereovision1: needs the a100t. mkdelayworker naming b: never built.

Per-design proof method, to be stated BEFORE a netlist-changing verdict on the design (not done here):
- raygentop (1356 LDCE + 12 LDPE latches): the register-correspondence / pcorr proof must handle latches (or the
  verdict must say how they are excluded); synround's prove.py states its handling of RAMB and DSP48E1, not of latches.
- eth (clk100, the PLL's main_crg_clkout0, eth_rx_clk, eth_tx_clk): a multi-clock netlist with clock-domain
  crossings; say which clock domains the proof covers and how the CDC flops are matched.
- fir (SRLs, DSP48E1): SRL chains as registers or as cut cells; say which.
- mkdelayworker (RAM32M, RAMB18): LUT-RAM and block RAM as cut cells (synround's prove.py does RAMB x-port drop).
- vexriscvt: the two source edits above are part of the design; any proof uses the variant's RTL.

## Not verified
- The DONT_TOUCH rules cover the forms seen: a LUT1 into a latch G pin and an SRLC32E with A[4] = 0. Other inverter
  pushes or retypes would show as verify_all missing / moved (the check stays strict).
- raygentop / mkdelayworker were not re-exported with the fixes (read only); whether a rule fires there is unknown.
- A yosys SRL implemented as several nextpnr cells is only warned about (1adc977, stderr); none of these designs has
  one (fir, bram checked: no warning).
- nextpnr's X_ORIG_PORT attributes of SRL address pins are off by one (A1 -> "A[1]"); rewire() skips constant pins,
  so this only matters for an SRL with a dynamic address. None of these designs has one.
- LUT-RAM types RAM64X1D, RAM32X1S/D, RAM128X1S/D, RAM256X1D, RAM16X1S: no design emits them.
- boundtop's failure under synth_depth = "timing" (export LUT2 with I1 unconnected in front of a latch D) never
  occurred with defaults; not fixed.

## How to run a design through build + xr import
Harness in build/impbreadth (ib.py, exp.py, pipe.sh, lane2.sh):
```
python3 build/impbreadth/ib.py wrap                 # qor_suite wrap into build/impbreadth/suite (+ fir, eth)
python3 build/impbreadth/ib.py build D a 1          # ofx build --run, defaults (naming b: D b 1)
python3 build/impbreadth/ib.py export D a 1 TAG     # flow/exact_src.py --mode xr -> .../build/impbreadth/src_TAG
python3 build/impbreadth/ib.py imp TAG TAG NAME     # flow/rte_dump_vivado.sh (vivado_slot.sh) -> .../out_TAG/NAME
python3 flow/exact_mode.py .../out_TAG/NAME         # xr = valid
```
Without the harness: `python3 flow/exact_src.py DESIGN VARIANT SEED --run --mode xr --name NAME --from <ofx impl dir>`
(the impl dir needs a status.json with `--json <synth json>` and `xdc=<stage xdc>`), then
`SRC=.../designs/exact RTE_OUT=<own dir> RTE_ROUTE_DUMP=0 bash flow/rte_dump_vivado.sh --run NAME`.
