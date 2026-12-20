# XDC coverage of the open flow, against Vivado 2025.2 (xc7a35tcsg324-1)

Date: 2026-11-06. No hardware was used. Every number below comes from a run whose log is named.

## What was run

- **Test designs:** `flow/xdc_designs.py` writes the small designs (34 at the first audit, 13 more with xdc5b) to `designs/xdc/<name>/`, each one `.v` and one `.xdc`. Both flows get the same RTL and the same XDC.
- **Open flow:** `flow/xdc_audit.py` (CONFIG block, DRY_RUN, `--run`) runs yosys, then nextpnr through `ofx/npwait.sh`, then fasm2frames and xc7frames2bit. It uses `--timing-allow-fail`, so failing timing still gives a full report.
  - `base` is `build/nextpnr-build/router` (router-region stack e62fafd1; its XDC reader is upstream ce3f7c18 plus pblocks).
  - `xdc` is the same stack plus `docs/drafts/nextpnr-xdc-timing.patch`.
  - Logs: `build/xdc/<name>/<variant>/{yosys,nextpnr}.log` and `status.json`. Parsed summary: `build/xdc/summary.json` (`summary_base.json` holds the base run).
- **Vivado:** `vivado/run_xdc.ps1 -Run` runs `vivado/build_xdc.tcl` (synth, opt, place, route, bitstream). Outputs are in `C:\Users\user\open-dfx-xc7-vivado\build\xdc\<name>\`:
  - `timing.rpt`, `clock_interaction.rpt`, `exceptions.rpt`, `check_timing.rpt`, `io.rpt`;
  - `pairs.txt`: the worst setup path per clock pair, with Vivado's EXCEPTION, REQUIREMENT and DATAPATH_DELAY;
  - `synth_cells.txt`, `placed_cells.txt`, and the `.bit` file.
- **Bitstream decode:** `flow/xdc_compare.py --fasm --run` decodes all bitstreams with prjxray (`flow/bit2fasm.py`) into `build/xdc/<name>/{vivado.fasm,<variant>/decoded.fasm}`, so features are compared under one naming. It writes `build/xdc/compare.json`.
- **Timers:** nextpnr's timer and Vivado's timer are different models. Only the effect of a constraint (fail to pass, path removed, feature changed) is compared across the tools, never absolute delays. Same-path delay agreement belongs to the QoR work (docs/qor-vivado.md).

Legend:
- **accepted:** the base reader takes the line without an error.
- **effective:** the line changes timing analysis or the bitstream as it should.
- **silent:** accepted and ignored with no message. This is the worst case.

## Coverage table

Abbreviations:
- **V** = Vivado's result. Its directory is `C:\Users\user\open-dfx-xc7-vivado\build\xdc\<design>\`; x_syn_cont and x_loc2 are in `...\build\xdc2\`.
- **base / xdc** = nextpnr's log, `build/xdc/<design>/{base,xdc}/nextpnr.log`.
- **Frames** = configuration frames that differ between the base and xdc bitstreams of the same design (`bitparse`).

### Clocks and timing exceptions
| Command | Accepted (base) | Effective (base) | With xdc draft | Verified vs Vivado (design: evidence) |
|---|---|---|---|---|
| create_clock -period on a port | yes | yes | same | all designs |
| create_clock -name / -waveform | yes, warns "ignoring" | no | applied: name used by get_clocks; waveform sets high time and offset | Not exercised by an exception test. The default name (the port, clk_a/clk_b) is verified in x_cdc_groups; `-name` on create_generated_clock is verified in x_gen_div |
| create_clock without a target (virtual clock) | warns | no | warns NOT supported | not built |
| create_generated_clock -divide_by on [get_pins div_reg/Q] | warns "ignoring" | no: clk_div timed at --freq 100 MHz, 79.0 MHz FAIL | applied: clk_div 20 ns, 79.0 MHz **PASS at 50** | x_gen_div: V clk_div requirement 20 ns, slack +0.834. x_gen_none: V reports 20 endpoints `no_clock` (unconstrained); nextpnr times them at the default and FAILs. Frames 0 (only the check changes) |
| create_generated_clock on a register yosys renamed (`div_reg/Q` of a register that clocks other cells, `cnt_reg[3]/Q`, `u0/cnt_reg[3]/Q`, `sclk_reg/Q` of an output reg) | n/a | release 0084: `target ... matched nothing, so the clock is NOT created`, only in nextpnr.log; the divided domain timed at the --freq default | **release 0085:** yosys moves the register net name to the BUFG (clkbufmap) or OBUF (iopadmap) it inserts behind the register; such a flip-flop now also answers to the name made from the buffer output. cdiv 20 ns, ccnt / cu0 (-multiply_by 2 -divide_by 32) 160 ns, csclk 20 ns; `-source` a port, a register C pin, a buffer O pin, a net; `get_clocks cdiv` resolves after the BUFG | x_gen_reg (flow/xdc5_check.sh), not built in Vivado |
| MMCM/PLL outputs: periods | automatic | yes (c1 100 MHz, c2 200 MHz) | same | x_mmcm_*: V the same periods |
| MMCM outputs: paths between them | automatic | **no**: c1 to c2 only listed as cross-domain, never checked | checked: `Max delay for posedge c1 -> posedge c2: 5.84 ns (FAIL at requirement 5.00 ns, slack -0.84 ns)` | x_mmcm_none: V requirement 5.000, slack -1.806, 4 failing endpoints. Frames 0 |
| set_clock_groups -asynchronous | warns "ignoring" | no | applied after packing, both directions; no criticality, no cross-domain report | x_cdc_groups: V `Asynchronous Clock Groups`, WNS -8.099 to +5.544. x_mmcm_groups (generated clock names c1_mmcm/c2_mmcm): V same. Frames 211 / 233 (placement no longer weighs the path) |
| set_false_path -from [get_clocks] -to [get_clocks] | warns "ignoring" | no | applied | x_cdc_fpclk: V `False Path`, WNS +5.544 |
| set_false_path -to [get_cells {bq_reg[*]}] | warns "ignoring" | no | applied to 16 cells (Vivado names resolved) | x_cdc_fpcell: V `False Path` |
| set_false_path -from cells -to cells, or -through | warns "ignoring" | no | warns NOT applied | not built |
| set_multicycle_path N -setup -to [get_cells] | yes | **no**: `-to list matches no cells` (yosys names flops `$auto$ff...`) | applied to 4 cells: 68.8 MHz FAIL to **140.5 MHz PASS** | x_mcp_to: V `MultiCycle Path Setup -end 2`, requirement 20 ns. Frames 227 |
| set_multicycle_path between MMCM clocks | as above | no | requirement 10 ns, PASS, slack +4.12 | x_mmcm_mcp: V requirement 10.000, slack +1.629 |
| set_multicycle_path -hold | info | hold stays on the launch edge | same; **xdc5c: moves the hold check, see the xdc5c section** | V: -hold 1 is the matching Vivado form |
| set_multicycle_path -from | warns "ignoring" | no | same (gap); **xdc2: applied** (x_mcp_fromto requirement 20 ns, as V) | x_mcp_fromto: V applies it (requirement 20 ns) |
| set_max_delay -datapath_only, set_min_delay | warns "ignoring" | no | warns NOT applied (gap); **xdc2: applied** (x_cdc_maxdly FAIL at 5.00 ns, slack -2.42) | x_cdc_maxdly: V `MaxDelay Path 5.000ns -datapath_only`, slack -4.730 |
| set_input_delay / set_output_delay | warns "ignoring" | no: nextpnr does not time port paths | warns NOT applied (gap); **xdc2: timed** (x_iodly output slack -7.82 ns, V -7.764) | x_iodly: V WNS -7.764 at ja[*], 8 failing endpoints. x_iodly_none: V +5.200 |
| create_generated_clock on an output port from a clock pin (`-source [get_pins u_ck/C] [get_ports ck_out]`, the forwarded clock of a source-synchronous output) | warns "ignoring" | no | **gap** (release timer, 2026-11-10): `create_generated_clock: the source [get_pins u_ck/C] is not one net with a clock ..., so the clock is NOT created`, then `port 'd_out': clock 'ck_fwd' of its output delay is none of this design's clocks, so the port is not timed`. Reproducer `designs/xdc/x_fwdclk` (ODDR clock + ODDR data, 4 set_output_delay lines); run `bash flow/xdc_srcsync_repro.sh`. **xdc5 draft: taken** (a clock forwarded one to one; section "xdc5"): `set_output_delay posedge clk_g -> posedge clk_g (worst at d_out, against forwarded clock 'ck_fwd', ...): 1.90 ns (PASS at requirement 8.00 ns, slack 6.10 ns)` on `designs/xdc/x_fwdclk_comb` (BUFG -> OBUF, release timer); x_fwdclk itself needs the ODDR arcs of `-o io-timing` and then reads `PASS at requirement 8.00 ns` / `4.00 ns` | not built in Vivado as a reproducer; Vivado times the same construct in the RGMII SoC (docs/low-latency-roadmap.md 4.3: TX setup +2.058 ns against `eth_tx_fwd`) |
| set_input_delay against the pad clock when the net behind the BUFG has its own create_clock (`create_clock [get_ports rxc]` + `create_clock [get_nets rxc_g]`, as LiteX XDCs do) | n/a | n/a | **gap** (release timer + draft `-o io-timing`, 2026-11-10): the two clocks are unrelated to the timer, so the port check reads `set_input_delay negedge <pad clock> -> posedge rxc_g ...: 2.67 ns (FAIL at requirement 0.00 ns, slack -2.67 ns)`. With the pad clock alone the same design gives `(PASS at requirement 4.00 ns, slack 3.19 ns)`, the right half-period relation for a DDR input. Reproducer `designs/xdc/x_ddr_in` (IDDR, both-edge input delays); delete the `rxc_buf` line to see the correct result. Without `-o io-timing` the IDDR has no timing and the port gets no check at all. **xdc5 draft: fixed** (section "xdc5"): the second definition is related to the first by its waveform and counts its delay from its own net, as Vivado does: `negedge <pad clock> -> posedge rxc_g ... (FAIL at requirement 4.00 ns, slack -1.82 ns)` and `posedge -> posedge ... (PASS at requirement 8.00 ns, slack 2.18 ns)` on `designs/xdc/x_clk_redef` (fabric registers, release timer); x_ddr_in with `-o io-timing`: `requirement 4.00 ns, slack -0.16 ns` | not built in Vivado as a reproducer; in the RGMII SoC Vivado times the pair as two related primary clocks: `Requirement 4.000ns (eth_rx_clk rise@8.000ns - eth_clocks_rx fall@4.000ns)`, source clock delay 0, destination clock delay from `BUFG_5/O` only (`build/lowlat/viv/nv_rgmii/io_in.rpt`; RX setup +0.62 ns) |
| create_clock on a pin (`[get_pins u_bufg/O]`, `[get_pins {a_reg[0]/C}]`) | n/a | n/a | release: the clock goes on the pin's whole net; for one register's clock pin that **silently replaces the net's clock** (x_clk_pin: `clk_g ... FAIL at 500.00 MHz` for a 2 ns clock meant for one register). **xdc5 draft:** driver pin, every load of a net, or a clock buffer's input: on the net, with an info line; some of a net's loads: warning `names 1 of the 8 load pin(s) of net 'clk_g' ... the clock is NOT created`, the net keeps its clock | not built in Vivado; Vivado starts the clock at the pin (UG903 "Primary Clocks") and clocks that one register with it. A per-pin clock is not supported here |
| set_input_delay / set_output_delay `-add_delay` (the other clock edge of a DDR port) | n/a | n/a | release: the later delay **silently replaces** the one against the other clock edge. **xdc5 draft:** one entry per reference clock edge; x_clk_redef_one gets `posedge -> posedge ... requirement 8.00 ns` next to `negedge -> posedge ... requirement 4.00 ns` | not built in Vivado; the documented meaning of `-add_delay` (a delay without it replaces the port's earlier ones) |
| path exceptions `-from` / `-to [get_ports]` (set_max_delay, set_multicycle_path, set_false_path) | n/a | n/a | release: `NOT applied: only clocks, cells and pins are taken`; set_false_path on a port alone `changes nothing` although the port is timed. **xdc5 draft: applied** to the paths the port's I/O delay times (x_port_exc: `set_max_delay (line 14) ... PASS at requirement 4.00 ns`, `(line 16) ... (worst at led[1]) ... FAIL at requirement 9.00 ns`, `no path from 1 port(s) is timed`); a port without an I/O delay warns | not built in Vivado |
| `-through [get_nets]` | n/a | n/a | release: applied through the netlist's pins, all lost when the net feeds a carry input (`some of its cells or pins are gone after packing`). **xdc5 draft:** the net's loads after packing (x_gen_names line 16: `requirement 30.00 ns`) | not built in Vivado |
| group_path | n/a | n/a | release: `unsupported XDC command`. **xdc5 draft:** warning that says it names a report group and a placement weight and changes no requirement. Not applied | - |
| set_clock_uncertainty | warns "ignoring" | no | warns NOT applied (gap); **xdc2: applied** (x_uncert +1.00 ns on the path) | x_uncert: V clock uncertainty 1.035 ns (user 1.000) against 0.035 ns in x_mcp_none |
| get_clocks -include_generated_clocks | n/a | n/a | applied (a clock made from a match) | not built separately |

### Object queries and file syntax
| Form | Base | With xdc | Evidence |
|---|---|---|---|
| `[get_ports {a b c}]` brace list | **crash**: `Assertion failure: str.back() == '}'` (xdc.cc:57) | resolved | x_syn_list: xdc gives DRIVE.I4 on ja[0..5], as V does (8/8 ports match V) |
| `[get_ports {ja[*]}]` glob | no match and no message. It ended in `port ja[7] has no IOSTANDARD`; a DRIVE-only glob would be silently lost | resolved; a glob with no match warns | x_syn_glob: 8/8 ports DRIVE.I4, same as V |
| Line ending in `\` | error `expected at least four arguments` | joined | x_syn_cont: G13 DRIVE.I4 in xdc and in V (xdc2) |
| `get_cells` with Vivado register names (`q_reg[0]`, `s1_reg`, `dq_reg[*]`) | **silent no match** (LOC, ASYNC_REG, KEEP) or warned no match (multicycle) | resolved through the register's Q net. A miss warns `matches no cell, so it is NOT applied` | x_loc, x_mcp_to, x_keep_cell. x_async_xdc: still no match, because yosys made an SRL16E of s1..s3, and it now says so |
| `get_cells -hier`, `-filter {NAME =~ ...}` | in multicycle only | everywhere | x_mcp_* |
| `get_cells` / `get_pins` with Vivado's name of a register in a generate scope (`ch[0].u_core/d_r_reg[0]`) | n/a | release: `matches no cell, so it is NOT applied` (the names here have `/` at every level). **xdc5:** a name that matches nothing as written is tried with `.` as `/`, with a note in the log. The RTL name without `_reg` is not taken, as in Vivado (`No cells matched`); the warning names the register | x_gen_names: 4 + 4 cells for `ch[0].u_core/d_r_reg[*]` -> `q_reg[*]`, V `MaxDelay Path 3.000ns` on the same 4 endpoints. Not fixable in nextpnr: a register whose net name yosys replaced by an alias |
| A query (or one pattern of several) that matches nothing | warned per command, except `set_property` on `[get_ports X]` (silent, `--verbose` only: board pins), on `[get_nets]` / `[get_pins]`, and one pattern of several (`{a_reg[*] typo_reg}`): silent | **release 0085:** every case warned: one pattern of several `XDC: get_cells: no cells matched ...; the command takes the others only` (`-quiet` silences it, as V), set_property net / pin `matches no net / pin`, the port targets named in one closing warning. `ofx build`, `ofx report` and `ofx timing` print these nextpnr warnings (CRITICAL WARNING when a constraint or clock is dropped) | x_xdc_nomatch: 15 lines, each warned |
| `get_nets` / `get_pins` as a set_property target | **fatal** `targets other than 'get_ports' or 'get_cells' are not supported` | accepted, warns NOT applied | x_dbg_net, x_cdr build with xdc |
| Repeated property with a new value | non-fatal error | later value wins, with a warning (as in V) | x_syn_cont (before the generator fix): warning on ja[0] |

### Pad and cell properties (bitstream decoded with prjxray for both flows)
| Property | Base | With xdc | Verified vs Vivado |
|---|---|---|---|
| PACKAGE_PIN, IOSTANDARD | effective | same | all designs |
| DRIVE 4/8/12/16, LVTTL 24 | effective | same | x_io_drive: 8/8 ports match V (I4, I12_I8, I12_I16, I16, LVTTL I24) |
| SLEW FAST | effective | same | x_io_drive ja[4], ja[5] match V |
| PULLTYPE PULLUP | effective | same | x_io_pull btn[3] matches V |
| PULLUP TRUE / PULLDOWN TRUE / KEEPER TRUE | **silent: PULLTYPE.NONE** | PULLTYPE.PULLUP / PULLDOWN / KEEPER | x_io_pull btn[0..2] match V. Frames 2 |
| IN_TERM UNTUNED_SPLIT_50 (SSTL135) | effective | same | x_interm: IN_TERM.UNTUNED_SPLIT_50 matches V. Seen alongside: without IN_TERM, nextpnr still writes `STEPDOWN` on the SSTL135 pad and V does not (x_interm_none) |
| INTERNAL_VREF on [get_iobanks] | warns "isn't supported" | same | nextpnr always writes HCLK_IOI3 VREF.V_675_MV for SSTL; this is right for 0.675 V only |
| DIFF_TERM | silent | warns NOT applied | earlier evidence: gap-vivado.md G2 (6 Vivado-only bits) |
| IOB TRUE | silent | warns NOT applied; **xdc2: packed** into ILOGIC/OLOGIC (x_io_iob: same 2 registers as V, 105/109 IOI FASM lines identical) | x_io_iob: V packs the input flops into ILOGIC (IFF.SRTYPE.SYNC, IFF.ZINV_C, IFF.ZINIT_Q1 at LIOI3_X0Y127 and LIOI3_TBYTETERM_X0Y137); both nextpnr builds keep them in slices |
| LOC SLICE / site BEL (CFF) on a flop | silent: no match | applied: SLICE_X10Y20/CFF; x_loc2 SLICE_X10Y120/CFF | x_loc2: V SLICE_X10Y120 SLICEM.CFF, BUFGCTRL_X0Y20 (same as xdc) |
| LOC on a BUFG instance | effective | same | x_loc: **V refuses** BUFGCTRL_X0Y5 for a clock pin in the top half (Place 30-574), and nextpnr accepts it: there is no dedicated-clock-placement DRC. **xdc2 refuses it** with the same rule (rule_gclkio_bufg) |
| ASYNC_REG (XDC or RTL) | silent | warns NOT applied; **xdc2: 3 FDRE in one slice** (yosys plugin + nextpnr cluster) | x_async_*: V 3 FDRE in one slice (AFF/BFF/CFF or AFF/A5FF/B5FF). Yosys 0.70+186 makes one **SRL16E** in all three variants, even with `(* ASYNC_REG = "TRUE" *)`; `(* keep *)` on the registers gives 3 FDRE |
| KEEP / DONT_TOUCH (XDC) | silent | warns NOT applied (synthesis is over) | x_keep_cell |
| MARK_DEBUG on nets | fatal | warns NOT applied | x_dbg_net. V also warns `'set_property' expects at least one object`, because the net does not exist when the XDC is read for synthesis |
| CLOCK_DEDICATED_ROUTE FALSE on a net | fatal | warns NOT applied | x_cdr |

### Design and bitstream properties
| Property | Base | With xdc | Vivado |
|---|---|---|---|
| CFGBVS, CONFIG_VOLTAGE | warns "[current_design] isn't supported" | info: nothing to do | x_cfg against x_cfg_none: no configuration (CFG tile) feature differs. The decoded FASM differs only in LUT/routing of the two separate implementations |
| BITSTREAM.GENERAL.COMPRESS | warns | warns NOT applied (gap); **flow/bitstream_props.py**: MFWR compression, frames identical (strict model), 206036 bytes | V writes MFWR and multi-frame FDRI bursts; file 251335 against 2192134 bytes |
| BITSTREAM.CONFIG.CONFIGRATE 33 | warns | warns NOT applied (gap); **bitstream_props: COR0 0x02423fe5, as V** | V COR0 0x02003fe5 to 0x02423fe5 |
| BITSTREAM.CONFIG.SPI_BUSWIDTH 4 | warns | warns NOT applied (gap); **bitstream_props: BSPI + BSPI_READ, as V** | V adds BSPI 0x0000026b and CMD 0x12 (BSPI_READ) |
| BITSTREAM.CONFIG.USR_ACCESS | warns | warns NOT applied (gap); **bitstream_props: AXSS, as V** | V AXSS 0x12345678 |
| Pblock commands | existing pblock draft | unchanged | docs/phase8 |

## No-op check: existing designs are frame-identical when their XDC uses nothing new

`flow/xdc_noop.py` (results: `build/xdc_noop/noop.json`):

| Design | Comparison | Frames differing |
|---|---|---|
| blinky | router variant against xdc variant, same yosys JSON | 0 |
| rv_soc | the same | 0 |
| rv_pr native (static xor_a, xor_n, andn_n, add_n, rot_n, popc_n_taf, minmax_n_taf) | xdc variant (`build/xdc_noop/rv_pr/xdc/xdc/`) against `build/patched/rv_pr_native/router` | 0 in 7/7 |
| 20 test designs with no new or no effective constraint | base against xdc (x_mmcm_none, x_gen_div, x_cdc_none, x_cdc_maxdly, x_cfg*, x_io_drive, x_io_iob, x_iodly*, x_mcp_none, x_mcp_fromto, x_uncert, x_interm*, x_keep_cell, x_async_*) | 0 |

The new checks (MMCM cross-clock check, generated-clock period) change only the pass/fail report, not placement. This is also why x_mmcm_none and x_gen_div are frame-identical.

## xdc2: the seven gaps (2026-11-06)

`xdc2` is nextpnr variant `build/nextpnr-build/xdc2`. It consists of nextpnr-xdc-timing.patch plus docs/drafts/nextpnr-xdc2-constraints.patch. Yosys runs with the plugin of docs/drafts/yosys-xilinx-asyncreg.patch.

**How it ran:**
- `flow/xdc_audit.py --variant xdc2 --run` built 57 designs. 22 are new in `flow/xdc_designs.py`:
  - x_io_oiob, x_io_onoiob, x_io_iiob;
  - x_iodly_minmax, x_iodly_fall;
  - x_mcp_from, x_mcp_thru, x_fp_thru;
  - x_maxdly_cells, x_maxdly_dp;
  - x_clk_noncc, x_clk_nside, x_clk_noncc_cdr;
  - x_cfg_compress, _rate, _spi4, _usr, _startclk, _cycles, _spifall, _extclk, _nocrc.
- **Logs:** `build/xdc/<design>/xdc2/{yosys,nextpnr}.log`. The per-design summary of the final analysis is in `build/xdc/xdc2_results.txt`.
- **Vivado:** the references for the new designs ran on 2026-11-06 (Vivado 2025.2, `vivado/run_xdc.ps1`); comparison in `build/xdc2_scratch/postviv.out` and in "Remaining gaps" item 1.
- **Slack is not compared exactly:** as before, nextpnr's and Vivado's timers and placements differ, so slacks agree only roughly.

### 1. ASYNC_REG synchronizers
| | yosys | placement | Vivado |
|---|---|---|---|
| x_async_rtl (`(* ASYNC_REG = "TRUE" *)`) | base 1 SRL16E; xdc2 3 FDRE, ASYNC_REG + keep on the cells (`yosys_stat.txt`, `ASYNC_REG on 3 wire(s) (0 from the XDC), 3 flip-flop cell(s) kept.`) | `Constrained 1 ASYNC_REG chain(s) of 3 flip-flops to one slice each.` s1/s2/s3 at SLICE_X54Y90 A5FF/B5FF/C5FF (`x_async_rtl_routed.json`) | 3 FDRE ASYNC_REG=1 at SLICE_X34Y88 AFF/A5FF/B5FF |
| x_async_xdc (`set_property ASYNC_REG TRUE [get_cells s1_reg]` ...) | 3 FDRE (`3 from the XDC`) | same: one slice, SLICE_X54Y90 | same as above |
| x_async_none | 1 SRL16E in both (the pass is not run: no ASYNC_REG in the sources) | frames identical to base | 3 FDRE |

The XDC case works because the plugin reads the XDC (`xilinx_asyncreg -xdc`), as Vivado's synthesis does. nextpnr has no retiming, so nothing moves across the chain.

### 2. set_input_delay / set_output_delay
Final analysis, worst port (`build/xdc/<d>/xdc2/nextpnr.log`):

| Design | xdc2 input | xdc2 output | Vivado |
|---|---|---|---|
| x_iodly (in 7, out 7) | +3.92 ns (sw[2]) | **-7.82 ns** (ja[7]) | from_ports +2.607 (sw[3]); **to_ports -7.764** (ja[1]) |
| x_iodly_minmax (in max 4 / min 1, out max 3 / min -1) | +6.73 (sw[1]) | -3.82 (ja[7]) | from_ports +3.493 (sw[2], datapath 7.266); **to_ports -3.764** (ja[1]); 8 failing endpoints |
| x_iodly_fall (in -clock_fall 2, out 2) | +4.17 ns against the 5 ns half period (negedge -> posedge) | -2.82 | from_ports +2.826 against 5.000 (sw[1]); **to_ports -2.764** |
| x_iodly_none | no port line; frames identical to base | | +5.200 (reg to reg) |

**Breakdown of x_iodly's output path:**
- **Vivado:** clock latency 5.174, made of IBUF 1.489, route 1.967, BUFG 0.096 and route 1.623. Then FDRE clk-to-q 0.456, route 1.530 and OBUF 3.569. Against these, the output delay of 7 and an uncertainty of 0.035.
- **nextpnr:** the clock delay to the BUFG output is 3.35..3.42 ns, against Vivado's 3.551 at the same point. The per-register clock net comes on top with `with_clock_skew`.
- **Pad buffer delays:** they are not in the chipdb, so they come from a table of Vivado's values. Only LVCMOS33 input and LVCMOS33 12 mA SLOW output are filled in; other standards warn and get none.
- **Placement:** port paths now take part in placement: x_iodly differs from base in 179 frames.

### 3. IOB TRUE
| Design | xdc2 | Vivado |
|---|---|---|
| x_io_iob (IOB TRUE on led[0], led[1], btn[0]) | `IOB TRUE: 2 input and 0 output register(s) in the I/O logic`: q[0] and q[1] in ILOGIC, as Vivado. q[1] goes in because its Q drives led[1] (IOB TRUE) and its D comes from btn[1] | q_reg[0] ILOGIC_X0Y137, q_reg[1] ILOGIC_X0Y128 |
| x_io_iob decoded ILOGIC/OLOGIC features (`build/xdc/x_io_iob/{vivado.fasm,xdc2/decoded.fasm}`) | 105 of 109 lines identical. The 4 others are the clock leaf track: IOI_LEAF_GCLK0 here, GCLK5 in Vivado (a routing choice) | IDDR.IN_USE, IFF.DDR_CLK_EDGE.OPPOSITE_EDGE, SRTYPE.SYNC, ZINIT_Q1, ZINV_C, ZSRVAL_Q1: the same |
| x_io_iiob (btn[*]) | 4 input registers in ILOGIC | 4 input registers in ILOGIC (ILOGIC_X0Y137/128/127/126) as here; decoded IOI features 115 of 123 lines identical, the 8 others are the clock leaf track (GCLK0 here, GCLK5 in Vivado, a routing choice) |
| x_io_oiob (led[*], D from fabric) | 4 output registers in OLOGIC (ODDR SAME_EDGE, D1 = D2) | 4 output registers in OLOGIC (OUTFF). xdc2: decoded 119 of 123 lines identical; the 4 others were a bug, `OSERDES.DATA_RATE_OQ.DDR` where Vivado writes `.SDR` (same logic value, D1 = D2). **xdc3 (docs/drafts/nextpnr-ologic-iob-sdr): 123 of 123 identical** |
| x_io_noiob, x_io_onoiob | nothing moved; x_io_noiob frames identical to base | no packing without IOB TRUE (x_io_noiob) |

### 4. set_max_delay, set_min_delay, set_multicycle_path -from/-through, set_false_path -through
| Design | xdc2 (final analysis) | Vivado |
|---|---|---|
| x_mcp_fromto (`-setup 2 -from s_reg -to dq_reg`) | applied: requirement 20.00 ns, slack +5.34. In xdc this `-from` was "ignoring" | MultiCycle Path Setup -end 2, requirement 20.000 |
| x_mcp_from (`-from s_reg[*]` only) | requirement 20.00, slack +4.99; every register path starts at s, so no Fmax line remains | requirement 20.000 (MultiCycle Setup -end 2) as here; slack -1.209, datapath 21.225 on Vivado's placement |
| x_mcp_thru (`-through dq_reg[*]/D`) | requirement 20.00, slack +5.35 | requirement 20.000 as here; slack -1.209 |
| x_fp_thru (`set_false_path -from s_reg -through dq_reg/D`) | the s -> dq paths are gone: Fmax 436.68 MHz, the same as x_mcp_thru without the exception pair | the s -> dq paths are gone as here; worst path s_reg -> s_reg, slack +7.409 |
| x_cdc_maxdly (`-datapath_only 5 -from clk_a -to clk_b`) | `Max delay for set_max_delay -datapath_only (line 13) ...: 7.42 ns (FAIL at requirement 5.00 ns, slack -2.42 ns)`. Before, this pair was only listed | MaxDelay 5.000 -datapath_only, slack -4.730 (datapath 9.792) |
| x_maxdly_cells (the same on `-from a_reg[*] -to bq_reg[*]`) | 7.42 ns, FAIL at 5.00, slack -2.42 | FAIL at 5.000 (`-datapath_only`) as here; slack -4.730, datapath 9.792, 16 failing endpoints |
| x_maxdly_dp (`set_max_delay 6 -to dq_reg[*]`) | FAIL at 6.00, slack -9.23 | FAIL at 6.000 as here; slack -15.203, datapath 21.203 |

All exception designs build and route.

### 5. Hold between related clocks, uncertainty, jitter
| Design | xdc2 | Vivado |
|---|---|---|
| x_mmcm_none (c1 100 MHz -> c2 200 MHz, one MMCM) | `Min delay (hold) for posedge c1 -> posedge c2 ...: 1.32 ns (PASS at requirement 0.00 ns, slack 1.32 ns)`. Before, this pair had no hold check. Frames identical to base | inter-clock WHS c1_mmcm -> c2_mmcm +0.311 |
| x_mmcm_mcp | hold slack +1.38 | +0.224 |
| x_uncert (`set_clock_uncertainty 1.000`) | Fmax 64.41 MHz, against 68.85 for the same placement without it. 1000/64.41 - 1000/68.85 = 1.00 ns, the uncertainty. Frames identical to base, because it is report only | uncertainty 1.035 (user 1.000 + jitter 0.035); WNS -12.227 against -10.739 in x_mcp_none |

The jitter model (sqrt(TSJ² + TIJ²)/2) is applied only when the XDC has set_input_jitter or set_system_jitter. No test design sets them, so it is not checked against Vivado.

### 6. BITSTREAM.* (flow/bitstream_props.py, a post-pass on xc7frames2bit's .bit)
- **x_cfg** (COMPRESS + CONFIGRATE 33 + SPI_BUSWIDTH 4 + USR_ACCESS) against Vivado's x_cfg.bit, register writes other than frames and CRC values (`--vivado`):
  - COR0 0x02423fe5, BSPI 0x0000026b + CMD BSPI_READ, AXSS 0x12345678, and the CRC words in place of RCRC: as Vivado.
  - MASK/CTL1 0x00001000 before the frames and CTL1 cleared after LFRM: x_cfg_compress shows it belongs to COMPRESS; written since 2026-11-06.
- **CRC alone, on x_cfg_none:** the packet sequence is identical to Vivado's x_cfg_none (546/546 packets). The second CRC word matches Vivado's value, 0xe3ad7ea5.
- **Compression:** in a row, the zero frames are written once and copied with MFWR. A frame that recurs later ends its FDRI burst and is copied too. A burst not followed by MFW gets one pad frame. This is the packet vocabulary of Vivado's own stream.
  - **Check:** bitparse in the strict (frame-buffer) model gives 0 frames differing from the uncompressed bitstream (x_cfg_none, x_cfg). The non-strict model gives 2; on Vivado's own compressed x_cfg.bit the two models also differ by 2 frames.
  - **Size:** 238,779 bytes for x_cfg_compress since the BRAM NOOP fix (206,036 before), against 2,192,170 uncompressed and Vivado's 251,335 for its own placement. On Vivado's frames the stream is word-identical to Vivado's (below).
  - **prjxray cannot decode it:** `bitread` cannot check a compressed bitstream. It decodes only the 90 FDRI-written frames and ignores MFWR (x_cfg_none_c.bit). This also applies to Vivado's compressed bitstreams.
- **Which values are implemented:** CONFIGRATE 33, SPI_BUSWIDTH 4 and USR_ACCESS are measured (x_cfg). The STARTUP cycle fields and STARTUPCLK are coded from UG470's COR0 layout; the per-setting designs x_cfg_* give register writes identical to Vivado's for rate, spi4, usr, startclk, cycles and nocrc (2026-11-06).
- **Fixed 2026-11-06 measured on Vivado's x_cfg_* bitstreams:**
  - COMPRESS: `MASK 0x00001000 / CTL1 0x00001000` in place of the MASK/CTL1 0 pair before the frames, and `MASK 0x00001000 / CTL1 0x00000000` right after `CMD LFRM`.
  - EXTMASTERCCLK_EN DIV-1: COR0 ECLK_EN (bit 26) set and OSCFSEL = 0x30, so 0x02003fe5 -> 0x06603fe5. Only DIV-1 is measured; other dividers are reported as unsupported.
  - SPI_FALL_EDGE YES: `CMD 0x13` is FALL_EDGE (UG470 command table, "switch to negative-edge clocking"); Vivado writes it between IDCODE and `CMD SWITCH`, and so does bitstream_props now.
  - Length: Vivado takes the words a setting adds (BSPI + BSPI_READ + NOOP, AXSS, FALL_EDGE) off the trailing NOOPs, so the file keeps its size; bitstream_props does the same.
  - Compression: block-RAM MFWR copies get 8 NOOPs after `MFWR x8` and after each `MFWR x4` (the check for a BRAM row compared a block name with a number and never matched), and no extra 8 NOOPs at the end when the last copy already has them. Frames are taken from the strict (frame-buffer) model.
- **Word-identical check (`--vivado`, key `compare.on_vivado_frames`):** the same settings applied to the xc7frames2bit template, with Vivado's own frames (its FDRI data, or for COMPRESS its frames read in the strict model and compressed by bitstream_props), give Vivado's bitstream word for word, CRC words included: 547990/547990 words for x_cfg_rate, _spi4, _usr, _startclk, _cycles, _spifall, _extclk, _nocrc and 62788/62788 for x_cfg_compress and x_cfg (results `build/xdc2_bitprops_v2/<d>.json`; re-run after the WIP checkpoint on the xdc3 bitstreams, same result: `build/xdc_bitprops_v3/<d>.json`). On our own frames the register writes of the 8 uncompressed designs are identical to Vivado's (packets identical too); for the 2 compressed ones the MASK/CTL1 writes now match (`only_vivado` and `only_open` empty), and the number of WCFG/MFW commands differs only because the frames (our placement) differ. Strict frames differ from the uncompressed input: 0 in all 10.

### 7. Clock placement DRC (rule_gclkio_bufg)
| Design | xdc2 | Vivado |
|---|---|---|
| x_loc (E3, BUFGCTRL_X0Y5 LOC) | ERROR `... the BUFGCTRL is in the bottom half of the device and the pin in the top half` | Place 30-574, same rule, same reason |
| x_loc2 (BUFGCTRL_X0Y20) | accepted | accepted |
| all designs with E3/D15 clocks (MRCC) | accepted | accepted |
| x_clk_noncc (B11, IO_L4P_T0_15) | ERROR, not clock capable | ERROR at place_design (Placer could not place all instances), as here |
| x_clk_nside (A8, IO_L12N_T1_MRCC_16) | ERROR; the N-side pad does not reach the clock wire, so it reports "not clock capable" | ERROR at place_design, as here |
| x_clk_noncc_cdr (B11 + CLOCK_DEDICATED_ROUTE FALSE [get_nets clk_ibuf]) | warning, builds | builds (rc 0), as here |

### No-op check for xdc2
| Check | Result |
|---|---|
| blinky, rv_soc: router variant against xdc2, same JSON (`flow/xdc_noop.py`) | 0 frames differ |
| rv_pr native, 7 statics: xdc2 (`build/xdc_noop/rv_pr/xdc2/`) against `build/patched/rv_pr_native/router` | 0 in 7/7 |
| yosys: blinky and rv_soc, plain `synth_xilinx` against the flow's script, against the split `-run :coarse; xilinx_asyncreg; -run coarse:`, and against the split alone (`flow/xdc_noop.py --yosys`, `build/xdc_noop/yosys/`) | JSON byte-identical in all three |
| xdc against xdc2 frames on the 34 earlier test designs | identical on 28 |

- **Where xdc and xdc2 differ:** the other 6 are exactly those where xdc2 applies something xdc did not: x_async_rtl/xdc 82, x_cdc_maxdly 196, x_io_iob 187, x_iodly 179 and x_mcp_fromto 224 frames.
- **The pass interned names in a first version:** that version changed rv_soc's netlist even when it found nothing. It now interns nothing unless it sets an attribute. The flow also runs it only when "ASYNC_REG" appears in the RTL or the XDC (`flow/gap_build.py`).

## Vivado's timer on our placement (2026-11-06)

`flow/xdc_xtime.py --run` writes three things for each design to `build/xdc_xtime/src/<d>_xdc3/`: the yosys netlist as EDIF with Vivado register names, the XDC, and nextpnr's placement (xdc3 variant).

`vivado/build_xdctime.tcl` reads them. Run it with `vivado/run_qor.ps1 -Tag xdc_xtime -Script build_xdctime.tcl -SrcRel build\xdc_xtime\src -Run`. It:
- places every netlist cell where nextpnr put it, with LOC and BEL fixed;
- lets place_design add only the cells nextpnr's netlist does not have;
- routes with Vivado's router.

**Outputs:** `C:\Users\user\open-dfx-xc7-vivado\build\xdc_xtime\<d>_xdc3\`, holding `pairs.txt`, `in_setup*.rpt`, `in_hold*.rpt`, `out_setup*.rpt` and `place_missed.txt`. `flow/xdc_xtime.py --collect` compares them with nextpnr's results.

**What is ours and what is Vivado's:**
- Every flip-flop, LUT and CARRY4 of the netlist got our site and BEL.
- The only cells not placed from our placement:
  - the pass-through LUTs that nextpnr's packer adds in front of carry inputs. They are named `...$LUT$...`, are not in the netlist, and number 24 to 122 per design;
  - in the x_iodly designs, 4 INV cells.
- The routing is Vivado's.

### Exceptions on one placement
Which timer is behind each column:
- **nextpnr:** nextpnr's own timer, final analysis in `build/xdc/<d>/xdc3/nextpnr.log`.
- **Vivado on ours:** Vivado 2025.2's timer on our placement.
- **Vivado own:** Vivado's timer on its own implementation.

| Design | Requirement (all three) | nextpnr | Vivado on ours (datapath) | Vivado own (datapath) |
|---|---|---|---|---|
| x_mcp_from | 20.000 (MultiCycle -end 2) | +4.99 | +2.711 (17.284) | -1.209 (21.225) |
| x_mcp_thru | 20.000 (MultiCycle -end 2) | +5.35 | +2.499 (17.511) | -1.209 (21.225) |
| x_maxdly_cells | 5.000 (-datapath_only) | -2.42 | -3.534 (8.643) | -4.730 (9.792) |
| x_maxdly_dp | 6.000 (MaxDelay) | -9.23 | -11.173 (17.161) | -15.203 (21.203) |

**Findings:**
- **Same exception handling:** on the same placement, both timers apply each exception with the same requirement and cut the same paths.
- **The slack gap has two parts:**
  - **Placement:** Vivado's own build is 1.2 to 4.0 ns worse than Vivado's timer on our placement.
  - **Timer:** on the same cells, nextpnr is 1.1 to 2.9 ns more optimistic than Vivado. The paths are carry chains with 8.6 to 17.5 ns of data path. This is nextpnr's general delay under-estimate (route-timing calibration), not an exception bug.

### Port paths on one placement: why our input slack looked optimistic
Which timer is behind each column:
- **nextpnr:** the xdc3 final analysis (`build/xdc_iodly_dbg/<d>/report.json`, a rerun with `--report-paths 12` whose FASM is identical to `build/xdc/<d>/xdc3`).
- **Vivado on ours:** Vivado 2025.2 on that placement.
- **Vivado own:** Vivado's timer on its own implementation.

| Design | Check | nextpnr | Vivado on ours | Vivado own |
|---|---|---|---|---|
| x_iodly (in 7, out 7) | input setup | +3.92 (sw[2]) | +3.354 (sw[2], **Fast corner**, datapath 1.187) | +2.607 |
| | output setup | -7.82 | -8.852 (Slow) | -7.764 |
| x_iodly_minmax (in max 4 / min 1) | input setup | +6.73 (sw[1]); sw[2] +6.92 | +3.969 (sw[2], Slow, datapath 6.989 = IBUF 1.515 + **route 5.474**) | +3.493 |
| | input hold | **-0.10 to -0.63 on all 4 inputs (FAIL)** | +1.028 | |
| | output setup | -3.82 | -4.852 (Slow) | -3.764 |
| x_iodly_fall (in -clock_fall 2) | input setup | +4.17 | +3.310 (sw[0], **Fast corner**, datapath 1.236) | +2.826 |
| | output setup | -2.82 | -3.852 (Slow) | -2.764 |

The input gap has three causes, measured on the same cells:
1. **Vivado fixes hold in the router, and the open flow does not.**
   - In x_iodly_minmax, `-min 1` makes all four input registers fail hold in nextpnr's own analysis (-0.10 to -0.63 ns). nextpnr reports this but does not repair it.
   - Vivado's router repairs it with a detour on the input net: sw[2] to r_reg[2] takes 5.474 ns of route at the Slow corner. In x_iodly, the same pad to the neighbouring SLICE_X1Y106 takes 0.716 ns at the Fast corner.
   - That detour is the 6.989 ns data path, and Vivado pays for it in setup slack.
   - So the +6.73 was not wrong for the routing we have. Our build fails input hold, and Vivado's build does not.
2. **Vivado checks setup at both process corners. nextpnr checks one.**
   - For x_iodly and x_iodly_fall, Vivado's worst input setup path is at the Fast corner. The capture clock's insertion delay shrinks from 5.05 to 1.59 ns, more than the short data path does (IBUF 1.515 to 0.471).
   - nextpnr has a single corner. Its routing delays have min = max (the hold reports use the same route values).
   - prjxray-db has fast_min/fast_max/slow_min/slow_max for every pip (`tile_type_*.json`). A Fast-corner check of port paths needs those values carried into the chipdb.
3. **The clock insertion delay is too short at the Slow corner.**
   - Breakdown of the x_iodly_minmax output path on the same cells (Vivado, then nextpnr):

     | Element | Vivado | nextpnr |
     |---|---|---|
     | clock pad to BUFG output | 3.551 | 3.424 |
     | BUFG to register (clock leaf route) | 1.620 | 0.896 |
     | clk-to-q | 0.456 | 0.35 |
     | data route | 2.683 | 2.585 |
     | OBUF at K16 | 3.506 | 3.569 (table value) |
     | uncertainty (system jitter) | 0.035 | 0 |

   - Sum: nextpnr is 1.03 ns optimistic on outputs, mostly from the clock leaf route.
   - That missing 0.72 ns of clock delay makes inputs about 0.7 ns *pessimistic* at the Slow corner, which hides part of causes 1 and 2.
   - The earlier "outputs agree within 0.06 ns" came from comparing two different placements. On one placement, outputs are 1.03 ns optimistic.

**Check with one corner at a time.** `vivado/build_xdctime.tcl` sets `config_timing_corners -delay_type none` on the other corner and writes `in_setup_{slow,fast}.rpt`, `in_hold_*` and `out_setup_*`.

At the Slow corner alone, which is the corner nextpnr models, Vivado's input setup slack on our placement is:
- x_iodly: +4.891 (IBUF 1.515, route 1.552), against nextpnr's +3.92 (IBUF 1.489, route 1.742).
- x_iodly_fall: +4.873, against nextpnr's +4.17.

So at one corner nextpnr is 0.70 to 0.97 ns *pessimistic* on inputs, as cause 3 predicts. What made it look optimistic was only cause 2: Vivado's Fast corner gives +3.354 and +3.310.

In x_iodly_minmax both corners carry the hold-repair detour:

| Corner | Input setup slack | Route | Input hold slack |
|---|---|---|---|
| Slow | +3.969 | 5.474 | +1.028 |
| Fast | +4.520 | 2.550 | +1.098 |

## xdc4: latency, jitter, KEEP/DONT_TOUCH/MARK_DEBUG, DIFF_TERM, pad delays (2026-11-06, in progress)

`xdc4` is nextpnr variant `build/nextpnr-build/xdc4`: the xdc3 tree (router stack + xdc-timing + xdc2 +
ologic-iob-sdr) plus `docs/drafts/nextpnr-diff-term.patch` plus `docs/drafts/nextpnr-xdc4-constraints.patch`
(draft). In `flow/xdc_audit.py` the variant also runs `flow/xdc_keep.py` in yosys. 14 new designs in
`flow/xdc_designs.py`: x_lat_src, x_lat_net, x_lat_early, x_lat_xsrc, x_jit_in, x_jit_sys, x_jit_both, x_jit_two,
x_keep_none, x_keep_dt, x_keep_k, x_dbg_rtl, x_pad_a, x_pad_b. Vivado script `vivado/build_xdc4.tcl`
(build_xdc.tcl plus `pad_arcs.txt`, the Slow/Fast min/max rise/fall delay of every pad buffer's timing arc, and
per-port path reports), run in batches of at most ~20 min through `vivado/run_polite.sh`.

**Status of the Vivado references:** not run yet (the Vivado slot was not available). Every "vs Vivado" cell below that says *pending* is unmeasured.

### KEEP / DONT_TOUCH / MARK_DEBUG
Vivado reads the XDC before synthesis; nextpnr reads it after. `flow/xdc_keep.py` turns
`set_property KEEP|DONT_TOUCH|MARK_DEBUG true [get_cells|get_nets ...]` (Vivado names: `a/b/q_reg[3]` is the
flattened yosys wire `a.b.q`) and RTL `(* mark_debug = "true" *)` / `(* dont_touch = "true" *)` into yosys
`setattr -set keep 1` on the wire and the cells driving it, run on the flattened design before synth_xilinx's
optimisation (`synth_xilinx -run :prepare; proc; flatten; <keep>; synth_xilinx -run prepare:`). Only when the
XDC or RTL asks for one of them; otherwise the yosys script is unchanged. nextpnr's warning now says the flow
applied it.

| Design | xdc3 (no pass) | xdc4 | Vivado |
|---|---|---|---|
| x_keep_cell (DONT_TOUCH + KEEP on dq_reg[*], only dq[15:12] used) | 20 FDRE | **32 FDRE** | 32 FDRE (`build\xdc\x_keep_cell\synth_cells.txt`) |
| x_keep_dt (DONT_TOUCH on dq_reg[*]; dd_reg is a duplicate of dq_reg) | 0 FDRE (LEDs constant, all optimised away) | 32 FDRE | pending |
| x_keep_k (KEEP on dd_reg[*]) | 0 FDRE | 32 FDRE | pending |
| x_dbg_rtl (`(* mark_debug *)` on dq) | 0 FDRE | 32 FDRE | pending |

(`build/xdc/<d>/xdc4/yosys_stat.txt`.) x_keep_none's LEDs are a constant (dq ^ dd of two equal registers), so
it has no flip-flop left in either flow; it is the control. MARK_DEBUG here only keeps the net, which is what
Vivado's synthesis does with it; inserting a debug core is `flow/mark_debug.py` (LiteScope), not yet called by
`ofx build`.

### DIFF_TERM
With `nextpnr-diff-term.patch` in the stack, the XDC reader now counts DIFF_TERM as applied (no "NOT applied"
warning). gap design dt_xdc (`build/xdc4_dt/dt_xdc/`): the IOB FASM lines are identical to the `ofx-prim`
build's (diff empty), including `LVDS_25.IN_ONLY_DIFF_TERM` on both terminated receivers, and ofx-prim's
dt_xdc was 0 / 0 against Vivado's decoded bitstream (gap-vivado.md G2). Frames need the db segbits of
`docs/drafts/prjxray-db-diff-term.segbits` (as for ofx-prim).

### set_clock_latency
The draft implements Vivado's documented rules; whether Vivado's numbers agree is pending (x_lat_*):
- network latency (no `-source`): no effect, with an info line, since every clock is propagated after placement
  and Vivado ignores network latency on a propagated clock;
- `-source` with one value: on the clock's own paths (registers and the ports timed against it) it is on both the
  launch and the capture side and cancels, so slack does not change;
- `-source -early/-late` (or `-min/-max`): the spread late - early is charged to setup (late launch, early
  capture) and to hold (early launch, late capture), like an uncertainty;
- between two clocks of one primary (MMCM outputs, generated clocks), the clock's edges move by the latency (its
  waveform offset), and clocks generated from it move with it.
A first build had the latency lines parsed but never applied (the post-pack function returned early when no
other clock setting existed); fixed, re-run pending.

### Jitter (set_input_jitter, set_system_jitter)
nextpnr (xdc3 = xdc4 here, nextpnr's timer, same placement as x_mcp_none at 68.85 MHz): the period lost is
1000/Fmax - 1000/68.85:

| Design | nextpnr Fmax | uncertainty taken | sqrt(TSJ^2 + TIJ^2)/2, TSJ = sqrt(2) x system jitter, TIJ = rss of both clocks' input jitter | Vivado |
|---|---|---|---|---|
| x_jit_in (input jitter 0.3) | 67.84 | 0.216 | 0.215 (system jitter 0.05, Vivado's default) | pending |
| x_jit_sys (system jitter 0.2) | 68.18 | 0.143 | 0.141 | pending |
| x_jit_both | 67.66 | 0.256 | 0.255 | pending |

Vivado's own report of x_mcp_none shows the default term: `Clock Uncertainty: 0.035ns ((TSJ^2 + TIJ^2)^1/2 + DJ) / 2
+ PE`, which is the formula above with system jitter 0.05; nextpnr adds no jitter at all unless the XDC sets one,
so on every other design it is 0.035 ns optimistic against Vivado. MMCM discrete jitter (DJ) and phase error (PE)
are not modelled. (Since release patch 0045 nextpnr applies Vivado's default system jitter itself: `-o
system-jitter=NS`, default 0.050, so 0.035 ns on every constrained clock; an XDC `set_system_jitter`, also 0, wins.
docs/ofx.md "Timing reports".)

### Pad buffer delays for other I/O standards
x_pad_a / x_pad_b put registered inputs and outputs on LVCMOS33 (4/8/12/16 mA x SLOW/FAST), LVTTL, LVCMOS25,
LVCMOS18 (4-24 mA), LVCMOS15, LVCMOS12, SSTL15, SSTL135, SSTL18_I, HSTL_I, HSTL_I_18, HSUL_12, LVDS_25 and
DIFF_SSTL15/DIFF_SSTL135 (in and out), each bank at its own VCCO, INTERNAL_VREF for the referenced standards.
Both build with xdc3 (`build/xdc/x_pad_{a,b}/xdc3/`); nextpnr warns "no ... buffer delay is known" for every
standard but LVCMOS33 input and LVCMOS33/12/SLOW output, as before. `flow/xdc_pads.py` turns Vivado's
`pad_arcs.txt` into the table for the draft (keys as nextpnr builds them); pending the Vivado run.

## xdc5: clocks on pins, redefined clocks, forwarded clocks, Vivado names, port exceptions (2026-11-11)

`xdc5` is `build/nextpnr-build/xdc5`: the release tree (patches 0001-0041, e5304312) plus
`docs/drafts/nextpnr-xdc5-constraints.patch` (what it does and why: `docs/drafts/nextpnr-xdc5-constraints.md`), which
is release patch 0042 (2026-11-11; `install/release_regress.sh` all stages PASS, `flow/xdc5_check.sh` 37 / 37 on the
installed binary).

**Designs** (`designs/xdc/`, hand-written, not in `flow/xdc_designs.py`): x_clk_pin, x_clk_pin_drv, x_clk_pin_in,
x_clk_redef, x_clk_redef_one, x_fwdclk_comb, x_gen_names, x_port_exc; x_ddr_in and x_fwdclk are the IDDR / ODDR forms
of the low-latency work.

**Check:** `bash flow/xdc5_check.sh` builds them (yosys, nextpnr through npwait) and asserts the after-state: 37
asserts, all pass; `--io-bin build/xdc5/bin/nextpnr-io` (release + the `-o io-timing` draft + this patch) adds 5 for
x_ddr_in / x_fwdclk, all pass. `--base <binary>` prints the before-state of a binary without the patch.

**Vivado references** (V, Vivado 2025.2, one invocation: `bash flow/xdc5_tools/vivado_ref.sh`, script
`vivado/build_xdc5.tcl`; results `C:\Users\user\open-dfx-xc7-vivado\build\xdc5ref\<design>\`: `paths.txt` with one
line per path (clocks, clock edges, requirement, exception), `clocks.rpt`, `clock_pins.txt`, `exceptions.rpt`,
`methodology.rpt`, `in_/out_ setup/hold.rpt`; summary `python3 flow/xdc5_tools/vivado_summary.py`). Requirement and
edge pair are compared; slack is not (different placements, and Vivado packs the port registers into the I/O logic).

| Design | Release (before) | xdc5 (after), final analysis | Vivado |
|---|---|---|---|
| x_clk_pin (2 ns clock on one register's C pin of a 10 ns net) | no message; `clk_g: 419.64 MHz (FAIL at 500.00 MHz)`: the whole net at 2 ns | warning `names 1 of the 8 load pin(s) of net 'clk_g' ... NOT created`; `clk_g: 419.64 MHz (PASS at 100.00 MHz)` | `hot {a_reg[0]/C}`: that pin alone is on hot, the 7 others on sys; hot -> sys requirement 2.000; TIMING-4. Not implemented here (warning says so) |
| x_clk_pin_drv (`[get_pins u_bufg/O]`), x_clk_pin_in (`[get_pins u_bufg/I]`) | `PASS at 100.00 MHz` | the same; x_clk_pin_in says `is every load of net ...` | `sys {u_bufg/O}` / `{u_bufg/I}`, every path 10.000: agrees |
| x_clk_redef (clock on the pad and on the BUFG net; -max 3.5 / -min 1.0 against both pad-clock edges) | `set_input_delay negedge <pad> -> posedge rxc_g ...: 4.33 ns (FAIL at requirement 0.00 ns, slack -4.33 ns)`; no rising-edge check | `negedge -> posedge ...: 5.82 ns (FAIL at requirement 4.00 ns, slack -1.82 ns)`; `posedge -> posedge ...: 5.82 ns (PASS at requirement 8.00 ns, slack 2.18 ns)`; hold PASS at -4.00 and 0.00 ns | `rxc P {rxc}`, `rxc_buf P {u_bufg/O}`, TIMING-4; `rxc rise@0 -> rxc_buf fall@4` and `rxc fall@4 -> rxc_buf rise@8`, requirement 4.000; hold 0.000: agrees (the rising -> falling pair needs the falling-edge register draft below) |
| x_clk_redef_one (control: one definition) | `negedge -> posedge: 2.46 ns (PASS at requirement 4.00 ns, slack 1.54 ns)` only | the same line, plus `posedge -> posedge: 2.46 ns (PASS at requirement 8.00 ns, slack 5.54 ns)` and a `Hold/min time violation` on the rising-edge -min 1.0 that the dropped entry had hidden | the two opposite-edge pairs at 4.000; input hold violated (-3.040): agrees |
| x_fwdclk_comb (clock forwarded BUFG -> OBUF, output delays against it) | `clock is NOT created`; `port 'd_out' ... is not timed` | `set_output_delay posedge clk_g -> posedge clk_g (worst at d_out, against forwarded clock 'ck_fwd', at its port 6.17..6.17 ns after the clock net's driver): 1.90 ns (PASS at requirement 8.00 ns, slack 6.10 ns)`; a `Hold/min time violation` against the -min -0.8 is reported too | `ck_fwd P,G {ck_out}`; `Requirement 8.000 (ck_fwd rise@8 - clk rise@0)`, destination clock path through the BUFG net (2.621) and the OBUF (3.326): agrees. Hold is the same check (requirement 0.000, output delay -0.8); V +0.279 at its Fast corner on its placement |
| x_gen_names | 3 x `matches no cell`; `-through [get_nets]` lost after packing | max delay 3.00 ns on 4 -> 4 cells, multicycle 20.00 ns, `-through` multicycle 30.00 ns; the false path written with RTL names (no `_reg`) is not applied and the warning names the register | `MaxDelay Path 3.000ns` (4 endpoints), multicycle requirement 20.000: agrees. Line 15 `No cells matched 'ch[1].u_core/d_r[1]'` (a first version of the patch applied it; changed). Line 16 `No nets matched`: Vivado's synthesis names the net otherwise, no reference |
| x_port_exc | 3 x `only clocks, cells and pins are taken`, 2 x `changes nothing`, group_path unsupported | requirement 4.00 ns from `sw[0]`, 20.00 ns from `sw[1]`, 9.00 ns to `led[1]`; `sw[3]` and `led[3]` not timed; group_path warning | `MaxDelay Path 4.000ns` (sw[0]), multicycle 20.000 (sw[1] -> r_reg[1]), `MaxDelay Path 9.000ns` (led[1]), sw[3] / led[3] false, the rest 10.000: agrees |
| x_ddr_in, x_fwdclk on the release binary | no port check (IDDR / ODDR have no arcs) | the same: x_ddr_in identical; x_fwdclk now says `no clock net reaches port 'ck_out' of the forwarded clock 'ck_fwd' through timed cells` | - |
| x_ddr_in, x_fwdclk with `-o io-timing` | `requirement 0.00 ns` (gtt binary, row above) | x_ddr_in `FAIL at requirement 4.00 ns, slack -0.16 ns` and `PASS at requirement 8.00 ns`; x_fwdclk `PASS at requirement 8.00 ns, slack 6.70 ns` and `PASS at requirement 4.00 ns, slack 2.70 ns` | x_ddr_in `rxc rise@0 -> rxc_buf fall@4`, `fall@4 -> rise@8`, 4.000; x_fwdclk `clk rise@0 -> ck_fwd fall@4`, `clk fall@4 -> ck_fwd rise@8`, 4.000: the opposite-edge requirement agrees; the second edge of the IDDR / ODDR is not in the io-timing draft |

x_clk_redef fails where x_clk_redef_one passes because the XDCs differ in meaning: with the second definition the
capture clock starts at the BUFG output (as in Vivado, TIMING-4), so the 3.4 ns of clock delay from the pad no longer
offsets the data pad's delay. (Vivado meets it, +0.502 ns, with the capture registers packed into the I/O logic.)

Seen in these Vivado runs and not new: `set_multicycle_path -setup 2` without `-hold 1` moves Vivado's hold check a
period later (XDCH-1); here hold stayed on the launch edge until xdc5c, which moves it as well (section xdc5c).

### No-op check for xdc5
Same netlist, same chipdb (`build/chipdb-rcal-a6pd`), seed 1, the binary of the release tree before the patch
(`build/xdc5/bin/nextpnr-base`) against the patched one (worktree commit 33a16c2a).

| Check | Result |
|---|---|
| blinky, rv_soc with nextpnr's defaults, and with the release defaults (static placer, placer_tuning args, hardblock-timing): `bash flow/xdc5_tools/noop.sh`, `flow/xdc5_tools/noop_bin.sh final build/xdc5/bin/nextpnr-final` | FASM byte-identical after the version line in 4 / 4; timing report lines identical |
| all 84 `designs/xdc/*` (`bash flow/xdc5_tools/regress.sh`, `python3 flow/xdc5_tools/compare.py base new`; plain `synth_xilinx` netlists, so the ASYNC_REG / KEEP yosys passes of the audit are not part of it) | 77 identical in FASM, final timing lines and warnings; 7 differ |
| the 7 | the six designs with a fixed construct (x_clk_pin, x_clk_redef, x_clk_redef_one, x_fwdclk_comb, x_gen_names, x_port_exc) and x_fwdclk (FASM and timing identical, warning text changed) |
| the 75 others | identical; x_clk_noncc, x_clk_nside and x_loc stop with the clock placement error in both, as before |

## Cells with an inverted clock are timed on the falling edge (release patch 0043, 2026-11-11)

Found while writing xdc5: the clock edge of a cell's timing arcs came from the chipdb / hard-block table alone (always
rising), so a falling-edge flip-flop (`IS_C_INVERTED`, FD*_1) was a rising-edge register to the timing analysis and a
rising-to-falling path was checked against the whole period. Patch and design notes:
`docs/drafts/nextpnr-negedge-ff-timing.md` (= `install/patches/nextpnr/0043-...`). Covered: flip-flops, LUT RAM / SRL
write clock (the arcs the chipdb has), block RAM port clocks, DSP48E1 (`-o hardblock-timing`), hold between the two
edges of one clock, and an `INV` in front of a flip-flop's clock is folded into the register. Left: latches with an
inverted gate (packing warns), the I/O logic cells (no arcs in the release tree).

Check: `bash flow/negedge_check.sh` (22 asserts). Vivado 2025.2 references: `build\xdc5ref\<design>\`.

| Design | 0042 | 0043 | Vivado |
|---|---|---|---|
| x_neg_pairs (rising -> falling -> falling -> rising registers, 10 ns) | 345.42 MHz, `posedge -> posedge` only | 174.95 MHz; pairs rising -> falling, falling -> falling, falling -> rising | 5.000 / 10.000 / 5.000, hold -5.000 / 0.000 / -5.000 |
| x_neg_bufg (the same behind an instantiated BUFG) | 358.81 MHz | 185.32 MHz, the same pairs | the same |
| x_neg_inv (FDRE cells on an INV of the clock) | two clocks `clk_g` 364.70 and `nclk` 410.34 MHz; `nclk` unconstrained | one clock, 173.79 MHz, the same pairs | one clock, the same requirements |
| x_neg_half | 367.65 MHz | 185.32 MHz | 5.000 / 5.000 |
| x_neg_bram (RAMB18E1, `IS_CLKARDCLK_INVERTED`) | 199.80 MHz | 99.80 MHz, `(negedge -> posedge)` from the RAM | address -> RAM 5.000, RAM -> register 5.000 |
| x_neg_dsp (DSP48E1, `IS_CLK_INVERTED`; `-o hardblock-timing`) | 184.84 MHz | 92.42 MHz | register -> DSP 5.000, DSP -> register 5.000 |
| x_clk_redef, x_clk_redef_one | only `-> posedge rxc_g` port checks | also `-> negedge rxc_g` (4.00 ns from the rising reference edge, 8.00 ns from the falling one) | `rxc rise@0 -> rxc_buf fall@4`, 4.000 |
| x_neg_none (control, all rising) | 350.88 MHz | identical (FASM too) | - |
| x_neg_srl (SRL on the falling edge) | no path ends or starts at the SRL | the same | Vivado times it (5.000 / 10.000 / 5.000) |

- **Affected cells on the bench and example designs: none** (`flow/negedge_count.py`: 2306 netlist modules, among
  them rv_soc, bram, rv_big, rv_mul, hft_tick, fir, the DFX configurations, the LiteX Ethernet / DDR3 / RGMII SoCs,
  the GT examples; table in the draft `.md`).
- **No-op:** blinky, rv_soc, rv_mul, hft_tick with the release options: FASM byte-identical after the version line,
  timing lines identical (`flow/xdc5_tools/noop43.sh`). Of the 89 `designs/xdc`, 82 identical; the 7 others are the 7
  with an inverted clock on a timed cell (`build/xdc5/compare_neg.txt`).
- **Not fixed (chipdb generator work):** an SRL16E's data pin (`DI2` after packing) has no setup arc and no SRL /
  LUT RAM output has a clock-to-out, so paths into an SRL16E and out of any SRL or LUT RAM storage are not timed
  (x_neg_srl).

## xdc5b: several -through lists in order, -start, port forms (2026-12-02)

nextpnr branch `xdc5b` (from the product tree 647b0b7b, worktree `build/xdc5b/np`); test branch `xdc5b` of this
repository. Not installed, not merged. Check: `bash flow/xdc5b_check.sh --bin <nextpnr>` builds the 13 new designs
(`designs/xdc/x_thru_*`, `x_mcp_x*`, `x_mcp_start*`, `x_mcp_end`, `x_port_min`; written by `flow/xdc_designs.py`) and
asserts the after-state in nextpnr's log: 52 asserts, all pass on the xdc5b binary. No Vivado run was made for this
part: the Vivado side is the list under "To verify against the reference" below.

### What the three forms do now

| Form | Before (product tree 647b0b7b) | xdc5b |
|---|---|---|
| Several `-through` lists on one command (`set_false_path`, `set_multicycle_path`, `set_max_delay`, `set_min_delay`) | warning `N -through lists are taken as one (a path through any of their pins)`; the command then cut or constrained the paths through *any* pin of any list, so a reversed order cut the same paths | a path matches when it passes a pin of the first list, then a pin of the second, and so on (each list is an OR of its pins; the same pin in two successive lists counts for both). The reversed order of x_thru_fp matches nothing. A path keeps its progress through every exception apart (a tag is the set of (exception, stage) pairs; one pair keeps the old tag number): a path in the middle of one command can still start or advance another, and a command is applied at an endpoint when its last stage was reached (`TimingAnalyser::through_domain`) |
| `-through [get_nets]` | the load pins of the net as packing left them, looked up once when the XDC is applied | the loads are looked up each time the timer is set up, and the copies that packing makes of a carry-input LUT (`<net>$S_DUP<n>`) count as the net. A path through a copy escaped the constraint (seen on a first version of x_thru_fp with kept wires instead of LUT1 buffers: the paths that should have been cut stayed the worst path) |
| `-through [get_pins reg/Q]` (the output pin of a register that starts the path) | never matched, with no message (a startpoint was never tagged for a through pin) | matched (x_thru_q) |
| `-from [get_ports]`, `-to [get_ports]` | done in xdc5 (x_port_exc: false path, max delay, multicycle) | the same forms for `set_min_delay`, `set_multicycle_path -to [get_ports]`, port to port, and port to register: x_port_min. A port without `set_input_delay` / `set_output_delay` is not timed: nextpnr says so (xdc5 warning) |
| `set_multicycle_path -start` | `ignoring set_multicycle_path with unsupported argument '-start'` (the line was refused with a warning) | applied; formula below. `-start` with `-end` on one command is refused with a warning. `-hold` with `-start` or `-end` is read like before: hold stays on the launch edge (changed in xdc5c: the hold check moves) |
| An exception whose startpoints, endpoints or `-through` pins another exception already took (a path carries one exception tag) | silent: the later command did nothing there | warning, once per command: `... of its N -from cell(s) are taken by <other command>, and a path takes one exception, so it is NOT applied to the paths from them`; the same for `-to`. Only startpoint and endpoint cells are exclusive; `-through` pins are not (commands that share a pin all advance) |

### The -start formula

For a setup multicycle path of N cycles the setup requirement of a clock pair is

    requirement = R + (N-1) * T_capture      (default, and with -end: the capture edge moves N-1 capture periods later)
    requirement = R + (N-1) * T_launch       (-start: the launch edge moves N-1 launch periods earlier)

where R is the setup relationship of the pair without the exception (the smallest distance from a launch edge to the
next capture edge: one period for one clock) and T the clock's period. The definitions are those of the public
description of the constraint as the author knows it (UG903, `set_multicycle_path`: `-end` is the default for setup
and counts capture clock periods, `-start` counts launch clock periods; a setup multiplier of N with `-start`
moves the launch edge N-1 launch periods back); the document was not at hand, which is why the Vivado numbers
below decide it. For one clock `-start` and `-end` are the same. Hold was not part of the xdc5b change: it kept the
check on the launch edge and warned (the warning and the hold rule that replaced it are in the xdc5c section).

Hand calculation for x_mcp_xnone / x_mcp_end / x_mcp_start (MMCM clocks c1 = 10 ns, c2 = 5 ns, rising edges aligned
at 0; R is the smallest launch-to-capture distance over the common period):

| Pair | R | -end 2 (+T_capture) | -start 2 (+T_launch) |
|---|---|---|---|
| c1 -> c2 (launch 10 ns, capture 5 ns) | 5 ns (launch at 0, next capture edge at 5) | 5 + 5 = 10 | 5 + 10 = 15 |
| c2 -> c1 (launch 5 ns, capture 10 ns) | 5 ns (launch at 5, capture at 10) | 5 + 10 = 15 | 5 + 5 = 10 |

### Results (xdc5b binary, seed 1, chipdb-rcal-a6pd, final analysis after routing)

| Design | Constraint | Hand computation | nextpnr xdc5b | Product tree (before) |
|---|---|---|---|---|
| x_thru_none | none | the worst path runs from s through m and n to dq | 60.85 MHz; the worst path starts at s | the same |
| x_thru_fp | `set_false_path -through m[*] -through n[*]` | every path from s to dq passes m, then n: cut. The worst path left starts at p (p -> n -> dq passes n only) | 96.90 MHz; the worst path starts at p; Fmax rises over x_thru_none | warns "taken as one"; 349.16 MHz: every path through m or n is cut, the paths of p among them |
| x_thru_rev | `set_false_path -through n[*] -through m[*]` | no path passes n before m (n depends on m): cuts nothing | 60.85 MHz, as x_thru_none | warns "taken as one"; 349.16 MHz, the same cut as x_thru_fp: the order is lost |
| x_thru_three | `-through s[*] -through m[*] -through n[*]` | the same cut paths as x_thru_fp | 96.90 MHz, worst path starts at p | warns "3 -through lists are taken as one"; 351.12 MHz |
| x_thru_q | `-through [get_pins s_reg[*]/Q] -through n[*]` | the paths of s cut, the paths of p stay | worst path starts at p; 103.85 MHz (another placement, as the exception relaxes the paths of s) | warns "taken as one"; 345.78 MHz: the Q pin of the first list never matched, the n list alone cut every path through n |
| x_thru_mcp | `set_multicycle_path 2 -setup -through m[*] -through n[*]` (+ `-hold 1 -end`) | requirement 20.00 ns (2 x 10) on the paths of s | `Max delay for set_multicycle_path 2 (line 11) ...: 16.39 ns (PASS at requirement 20.00 ns, slack 3.61 ns)` | warns "taken as one"; `16.54 ns (PASS at requirement 20.00 ns)`: the requirement on every path through m or n |
| x_thru_max | `set_max_delay 8 -from s_reg[*] -through m[*] -through n[*] -to dq_reg[*]` | requirement 8.00 ns | `16.34 ns (FAIL at requirement 8.00 ns, slack -8.35 ns)` | warns "taken as one", then aborts after placement: `std::out_of_range dict::at()` in the critical-path report (`build_crit_path_reports`, an exception pair with no endpoint of its own), exit 134, no result. Fixed here (the pair is skipped) |
| x_thru_min | `set_min_delay 9 -through m[*] -through n[*]` | requirement 9.00 ns | `Min delay (set_min_delay (line 11)): 5.78 ns (FAIL at requirement 9.00 ns, slack -3.22 ns)` | warns "taken as one"; `3.93 ns (FAIL at requirement 9.00 ns)`, the shorter paths of p included |
| x_mcp_xnone | none (clocks c1 10 ns, c2 5 ns from one MMCM) | c1 -> c2 5.00, c2 -> c1 5.00 | requirement 5.00 and 5.00 | the same |
| x_mcp_end | `set_multicycle_path 2 -setup -end` on both pairs | 10.00 and 15.00 | 10.00 (line 11, c1 -> c2) and 15.00 (line 12, c2 -> c1) | the same |
| x_mcp_start | the same with `-start` | 15.00 and 10.00 | 15.00 (line 11) and 10.00 (line 12) | refused with a warning (`unsupported argument '-start'`), requirements 5.00 as x_mcp_xnone |
| x_mcp_start1 | `-start 2 -from s_reg[*] -to dq_reg[*]` (one clock, 10 ns) | 20.00 ns (-start = -end for one clock) | `requirement 20.00 ns` | refused with a warning, 48.40 MHz without the constraint |
| x_port_min | `set_min_delay 0.5 -from [get_ports sw[3]]`; `set_min_delay 1 -to [get_ports led[1]]`; `set_multicycle_path 2 -setup -to [get_ports led[0]]`; `set_false_path -from sw[1] -to y[1]`; `set_max_delay 3 -from sw[2] -to r_reg[2]`; `set_max_delay 5 -from sw[0] -to y[0]` (y = sw ^ 1, combinational) | requirements 0.50, 1.00, 20.00 (10 + 10), cut, 3.00, 5.00 | all six lines present with these requirements (lines 15 to 20); the port-to-port line reports 13.98 ns FAIL at 5.00 | the same lines and numbers (the port forms are from xdc5); only the two-commands-on-one-port case is new (warning) |

The cut path set of the false paths is shown by the worst path left (it starts at p), and the order by x_thru_rev
(Fmax equal to x_thru_none to the last digit: the exception changed nothing). The Fmax of the other designs differs
because the exception relaxes the paths of s for the placer and the router.

Known limits, none silent:
- Hold advice (xdc5b): replaced by the hold rule of xdc5c; the NOT SIGNED OFF warning for `-setup N` without
  `-hold N-1` is gone.
- At most 256 different sets of exceptions can be carried by paths at once (a set is the exceptions a path is in the
  middle of; N commands on N stages that a path may pass or bypass can make 2^N). Past that a path that would enter a
  further set keeps the exceptions it carries and does not take the new one, so that command is NOT applied to it;
  one warning (`... sets of timing exceptions are in use by paths at once: the limit is 256 ...`) says so.
  The warning names the first command not applied (with its XDC line). Over the cap a path can be under-constrained
  in one case: a path that carries a `set_multicycle_path` and would then take a `set_max_delay` keeps the multicycle
  requirement and the max delay is not applied to it. Any other command that is not applied leaves the path with the
  exceptions it already has, or with its clock's requirement; a max or min delay tighter than that requirement is
  lost for it, which is why the warning exists.
  Test: x_thru_cap (nine bypassable stages, one `set_max_delay` each).
- The startpoint cells (`-from`) and endpoint cells (`-to`) of a command are claimed by one command each: a second
  command on the same cells is not applied to them and says so (see the table above). set_min_delay and
  set_max_delay on one port (different checks in Vivado) are the case that hurts: the later one is dropped. Paths
  that pass `-through` pins do not have this limit.
- `-through [get_pins]` names pins of cells as packed. A LUT input that routing moves to another input (`-o
  lut-a6-perm`) is not followed; use `[get_nets]`.
- In the critical path report of a path that crosses a `-through` pin but is not cut (the reversed order of
  x_thru_rev, for instance) the listing starts at the last through pin; the delay and the Fmax are those of the whole
  path.
- A stage of a `-through` sequence before the last one is timed like an ordinary path (its criticality counts for
  placement and routing), because the same arrival also continues on paths that are not cut.
- Hold is not changed (see the formula).

### No-op check for xdc5b

| Check | Result |
|---|---|
| FASM of `bram` seed 1 and `rv_soc` seed 1 (the product nextpnr command of the bench inputs, `build/ripbr/grun.sh`, product binary FASM hashes in `build/ripbr/builds.log`) | identical to the product: `523d3620cc43` (bram), `95b09624a59f` (rv_soc) |
| all 90 earlier `designs/xdc/*` on the product binary and on the xdc5b binary (same netlists; `build/xdc5b/compare.py base x8`) | 90 of 90 identical: FASM, final timing lines and warnings (the 13 new designs are not in this count). That includes the designs with `-through` (x_mcp_thru, x_fp_thru, x_gen_names), `-from`/`-to` ports (x_port_exc) and `set_multicycle_path` (x_mcp_*, x_mmcm_mcp, x_hold_ratio) |

### To verify against the reference

Not run: no Vivado job was started for this part. Same RTL and XDC as in `designs/xdc/<design>/`; `place_design`,
`route_design`, then in the Tcl console:

| Design | Vivado commands | Expected |
|---|---|---|
| x_thru_fp | `report_exceptions -ignored`; `report_timing -through [get_nets {m[*]}] -through [get_nets {n[*]}]`; `report_timing -setup -from [get_cells {s_reg[*]}] -max_paths 1` | the false path is listed (`-through {m[*]} -through {n[*]}`); `report_timing -through m -through n` prints no path; the worst path from s_reg does not pass n |
| x_thru_rev | `report_exceptions -ignored`; `report_timing -setup -max_paths 1` | the exception is listed and unused (no path passes n then m); the worst path is the s -> m -> n -> dq path |
| x_thru_three | `report_timing -through [get_nets {s[*]}] -through [get_nets {m[*]}] -through [get_nets {n[*]}]` | no path |
| x_thru_q | `report_timing -through [get_pins {s_reg[*]/Q}] -through [get_nets {n[*]}]` | no path |
| x_thru_mcp | `report_timing -through [get_nets {m[*]}] -through [get_nets {n[*]}] -setup` | `Requirement: 20.000ns`, `MultiCycle Path Setup -end 2` |
| x_thru_max | `report_timing -from [get_cells {s_reg[*]}] -through [get_nets {m[*]}] -through [get_nets {n[*]}] -to [get_cells {dq_reg[*]}]` | `MaxDelay Path 8.000ns` as the requirement; slack = 8.000 minus the data path delay |
| x_thru_min | `report_timing -delay_type min -through [get_nets {m[*]}] -through [get_nets {n[*]}]` | `MinDelay Path 9.000ns` as the requirement |
| x_mcp_xnone | `report_timing -from [get_clocks c1_mmcm] -to [get_clocks c2_mmcm]`; the same with `c2_mmcm -> c1_mmcm` | `Requirement: 5.000ns` for both |
| x_mcp_end | the same two commands | `Requirement: 10.000ns` (c1 -> c2) and `15.000ns` (c2 -> c1), `MultiCycle Path Setup -end 2` |
| x_mcp_start | the same two commands | `Requirement: 15.000ns` (c1 -> c2) and `10.000ns` (c2 -> c1), `MultiCycle Path Setup -start 2` |
| x_mcp_start1 | `report_timing -from [get_cells {s_reg[*]}] -to [get_cells {dq_reg[*]}]` | `Requirement: 20.000ns` |
| x_port_min | `report_timing -from [get_ports {sw[3]}] -delay_type min`; `report_timing -to [get_ports {led[1]}] -delay_type min`; `report_timing -to [get_ports {led[0]}]`; `report_timing -from [get_ports {sw[1]}] -to [get_ports {y[1]}]`; `report_timing -from [get_ports {sw[2]}] -to [get_cells {r_reg[2]}]`; `report_timing -from [get_ports {sw[0]}] -to [get_ports {y[0]}]` | `MinDelay Path 0.500ns`; `MinDelay Path 1.000ns`; requirement 20.000 ns (`MultiCycle Path Setup -end 2`); no path; `MaxDelay Path 3.000ns`; `MaxDelay Path 5.000ns` |

Two more cases for the same run (x_thru_fp with other XDC lines, in the check script): (a) the same pin in two
successive `-through` lists: `set_false_path -through [get_nets {m[*]}] -through [get_nets {m[*]}]` must cut the same
paths as the single list (`report_timing -through [get_nets {m[*]}]` prints no path), nextpnr counts the pin for both
lists; (b) two commands on one path: `set_false_path -through [get_nets {m[*]}] -through [get_nets {s[*]}]` (never
satisfiable) together with `set_max_delay 3 -through [get_nets {n[*]}]` and with `set_min_delay 9 -through [get_nets
{n[*]}]`: Vivado must report `MaxDelay Path 3.000ns` / `MinDelay Path 9.000ns` on the paths from s_reg as without the
false path (nextpnr: same worst path with and without it); and `set_max_delay 3 -through m[*]` with `set_min_delay 1
-through m[*]` both apply.

Questions the Vivado run settles beyond those numbers: (1) whether `-hold M -start` and `-hold M -end` move the hold
edge as written in the formula section; (2) whether the data path delay of a `set_max_delay` / `set_min_delay` from or
to a port includes the `set_input_delay` / `set_output_delay` value (nextpnr compares the path including the I/O
delay with the requirement in the port-to-port case: 13.98 ns against 5.00 ns in x_port_min); (3) whether Vivado
applies a `set_min_delay` and a `set_max_delay` on the same port both: it does (answered by the xdc5c reference run), and
nextpnr does since xdc5c.

## xdc5c: multicycle hold, one setup-side and one hold-side exception per point (2026-12-03)

Two corrections made after reference measurements (the numbers are in `build/xdcref/RESULT.txt` and
`build/xdcref/ref/<design>/res.txt`; no reference run was made for this change).

### 1. Multicycle hold

Before, the timer kept every hold check on the launch edge whatever `set_multicycle_path` said, and warned
(`... has no -hold N-1 ... NOT SIGNED OFF`) when a setup multiplier above 1 had no matching hold line. The
reference measurements (two clocks from an MMCM, c1 10 ns and c2 5 ns, both directions, 16 cases) all fit one rule:

    hold requirement shift = (N-1) * T(setup reference clock) - M * T(hold reference clock)

N is the setup multiplier, M the hold multiplier (0 without a hold line). The setup reference clock is the launch clock
with `-start` and the capture clock with `-end` (the default for a setup line). The hold reference clock is the launch
clock with `-start` (the default for a hold line, so a bare `-hold` means `-start`) and the capture clock with `-end`.

"Requirement" in our output is the number on the line `Min delay (hold) for <launch> -> <capture> ...: x ns (... at
requirement R ns, slack s ns)` of the final timing analysis: the hold check's capture edge minus its launch edge (0 for
two aligned clocks), plus the hold uncertainty, moved by the shift; positive means the hold check moves later (the data
must be held longer), as the reference tool's requirement of a hold path. The log prints R to 0.01 ns. The shift
itself is logged to a picosecond, once per clock pair, as `set_multicycle_path moves the hold check of 'c1' -> 'c2'
by +10.000 ns` (no line when it is zero). The hold slack is `arrival - required + clock delay - R`, so a larger R
lowers the slack by the same amount.

| setup N=2 | hold line | c1 -> c2 reference / ours | c2 -> c1 reference / ours |
|---|---|---|---|
| `-start` | none | 10 / 10.000 | 5 / 5.000 |
| `-start` | bare `-hold 1` | 0 / 0 | 0 / 0 |
| `-start` | `-hold 1 -start` | 0 / 0 | 0 / 0 |
| `-start` | `-hold 1 -end` | 5 / 5.000 | -5 / -5.000 |
| `-end` | none | 5 / 5.000 | 10 / 10.000 |
| `-end` | bare `-hold 1` | -5 / -5.000 | 5 / 5.000 |
| `-end` | `-hold 1 -start` | -5 / -5.000 | 5 / 5.000 |
| `-end` | `-hold 1 -end` | 0 / 0 | 0 / 0 |

(Reference hold requirement on the paths of the raw lines `R <variant>_h12 req ...`; the unconstrained control has 0.000.
`flow/xdc5c_check.sh` asserts both the logged shift and the printed requirement for these 16 cases.)

How it is applied: the setup line and the hold line of the same paths are one exception, in either order of the two
lines. They are paired by what their selectors resolve to (the same start cells or clocks, `-through` pins and end
cells or clocks, however the selectors are written: with or without braces, `get_cells` or a name list), not by
their text. A hold line whose end cells are a part of the setup line's end cells (same start cells or clocks, same
`-through`, same end clocks) takes those cells: they carry its M periods, the other end cells keep the shift of the
setup line alone. A hold line that covers only part of the start cells or clocks cannot be given to that part
alone (the timer tags a start cell with one exception per side); it is warned about, and it and the setup line
share cells, so the
second command is warned about as NOT applied there; `-from/-to/-through` forms, clock selectors, cell selectors and
ports alike. A hold line without a setup line is an exception of its own that shifts hold by `-M*T` and moves no setup
check (nothing is reported for it on the setup side); this case is derived from the rule above and is not among the 16
measured cases (every measured case has a setup line). The shift is applied to a clock pair only where it has a hold
relationship at all and no `set_false_path` or `set_min_delay` decides its hold check. For `set_multicycle_path -setup N -to
[get_cells]` alone (the form kept as an attribute on the endpoint cells) the shift is taken per endpoint from the
attributes `NEXTPNR_MCP_SETUP`, `NEXTPNR_MCP_HOLD` and `NEXTPNR_MCP_HOLD_END`; the `Min delay (hold)` summary line of a
clock pair does not include that per-endpoint shift (the slack of each endpoint does).

#### Behaviour changes

- **A design with a setup multicycle and no hold line now gets a stricter hold requirement**: `-setup 2` moves it by one
  period of the setup reference clock, as the reference does (the old timer left it at 0). The router's hold fix uses
  the same requirement, so such a design can now be given hold delays that it did not get before. This is intended: it
  matches the reference; a design that wants the old hold check adds `set_multicycle_path 1 -hold` for the same paths.
- A setup line with the matching hold line (`-setup N` with `-hold N-1` of the same kind: the usual pair) has shift 0
  and is unchanged.
- The `NOT SIGNED OFF` warning for `-setup N` without `-hold N-1` is removed, and with it the per-cell marking
  (`NEXTPNR_MCP_HOLD_UNSIGNED`) that put the clock pairs of those cells into the unsigned list. The hold of clock
  crossings through an MMCM or PLL stays unsigned for its own reason (`clock crossings through an MMCM / PLL`).
- A hold line alone (no setup line) used to be read and ignored; it now shifts hold by `-M*T` (derived from the rule,
  not measured).
- **A hold violation that exists only because of a later shift is a warning, not a failure and not a hold-fix target.**
  An endpoint that meets hold without the shift but not with it (a `-setup N` without a hold line moves the check
  N-1 periods later, an amount no routing detour can make up) is not in the hold violations of the build: the build
  completes, hold-fix spends no detour or buffer on it, and the routing is that of the same design without the
  shift. Each report says it once per exception, with the count, the worst slack and the advice to add the matching
  `set_multicycle_path <N-1> -hold` with the same `-from` / `-through` / `-to`, and lists the worst three as
  `Hold/min time violation ... (only because of the multicycle shift ...)` warnings. An endpoint that violates hold
  without the shift stays an ordinary hold-fix target judged against the unshifted requirement. A shift to an earlier
  check (a negative shift, from an explicit hold line) is honoured: it lowers the requirement everywhere.
- The `Min delay (hold)` summary line of a clock pair includes the shift (the pair's, and for cells tagged by a
  `-to`-only line the shift of the worst endpoint, taken after its own shift).
- Where the shift cannot be computed (a clock of the pair has no period constraint) the hold requirement is left
  as it was.

### 2. `set_min_delay` and `set_max_delay` on one start- or endpoint

The reference applies both from one port (setup requirement 3.000 and hold requirement 0.500 from sw[2]; 5.000 and
0.500 for sw[0] -> y[0]). A startpoint or endpoint cell now takes one exception per side instead of one in all: a max
delay and a setup multicycle line act on the setup side, a min delay and a hold-only multicycle line on the hold side,
a false path on both, a multicycle line with a hold line (or a multiplier above 1) on both. A path carries the tag of
each side (a set of two when the sides are two exceptions), so a max delay and a min delay from one port, or a
multicycle `-setup` and a `-hold` line, coexist. A multicycle command with a multiplier above 1 acts on both sides; when
a min delay on the same cell takes its hold side the warning names the side (`... on its hold side, so that side is
NOT applied ...; its setup side applies`). Two commands on the same side of one cell still collide, and the
second keeps the existing warning (`... are taken by <other command>, and a path takes one exception, so it is NOT
applied ...`). The row "An exception whose startpoints, endpoints or `-through` pins another exception already took"
of the xdc5b table above is therefore true per side.

#### Which designs change

Only designs with `set_multicycle_path`, or with `set_min_delay` / `set_max_delay` on a shared cell, can change. Against
the base binary (nextpnr 5574f7d5), seed 1, with the product arguments `-o hold-model -o hold-fix`: all 104 `designs/xdc` designs give identical FASM and the same exit status; bram seed 1 (FASM 523d3620cc43) and
rv_soc seed 1 (95b09624a59f) of the product flow are identical too. The 85 designs without any of these commands are
identical in FASM, final timing lines and warnings. Of the 19 designs with such commands, 13 are identical in every
respect (their hold lines restore the setup, or they have no multicycle). Six change in their reports only:

| Design | What changes and why |
|---|---|
| x_mcp_start | the hold requirement of c1 -> c2 / c2 -> c1 is now 10 / 5 ns (setup `-start 2` without a hold line); the pairs still say NOT SIGNED OFF for the MMCM crossing |
| x_mcp_end | the same, 5 / 10 ns (setup `-end 2`) |
| x_gen_names | `-setup 2` / `-setup 3` without hold lines move the hold check by +10 / +20 ns: one endpoint of each (2 in all, worst slack -9.72 and -19.71 ns) now violates hold only because of the shift; they are reported as warnings and are not hold-fix targets. Their setup lines say PASS where they said NOT SIGNED OFF (the unsigned marking is gone); the setup numbers are unchanged |
| x_port_exc | `-setup 2 -to [get_ports]` without a hold line: the setup lines say PASS instead of NOT SIGNED OFF; the hold check moves by one period and in the product run no endpoint violates hold only because of it (the hold-fix result is that of the base) |
| x_hold_ratio | the warning is gone; the hold requirement is one period later |
| x_port_min | the warning for `set_multicycle_path 2 -setup -to [get_ports {led[0]}]` is gone |

## Remaining gaps, in order of importance
1. **Vivado references for the 22 new designs: done 2026-11-06** (`build/xdc2_scratch/postviv.out`). They agree on every exception (requirement and which paths are cut), every clock DRC case and the IOB packing. The differences found, and where each stands (re-verified after WIP checkpoint 791d27d):
   - **OLOGIC SDR bug:** fixed by docs/drafts/nextpnr-ologic-iob-sdr (variant xdc3).
     - x_io_oiob: 123/123 IOI lines are now as Vivado.
     - The other 53 XDC designs give identical frames.
     - The no-op check passes on blinky, rv_soc and rv_pr (7/7).
   - **BITSTREAM words:** fixed in flow/bitstream_props.py.
     - CTL1 bit 12 with COMPRESS, COR0 0x06603fe5 for EXTMASTERCCLK_EN DIV-1, and CMD 0x13 for SPI_FALL_EDGE.
     - With Vivado's own frames, all 10 x_cfg_* settings give Vivado's .bit word for word.
     - On our frames, the 8 uncompressed settings give the same packets as Vivado (`build/xdc_bitprops_v3/`).
   - **Input-port slack:** cause found on one placement ("Port paths on one placement" above). It has three parts:
     - Vivado's router fixes hold on inputs, and ours does not. In x_iodly_minmax our build fails input hold by 0.10 to 0.63 ns.
     - Vivado also checks setup at the Fast corner, and nextpnr has one corner.
     - Our clock leaf delay is 0.72 ns short.
     - **Still to fix:**
       - a hold-repair step in routing;
       - a Fast-corner check for port paths, using prjxray's fast pip delays in the chipdb;
       - the clock leaf calibration (route-timing calibration).
     - **Output slack:** on one placement it is 1.03 ns optimistic, not within 0.06 ns as first reported.
     - **Fast corner:** docs/drafts/nextpnr-timing-corners (`-o timing-corners`) reports both corners. On one placement its worst input setup is 3.306 vs Vivado's 3.354 ns (x_iodly) and 3.420 vs 3.310 (x_iodly_fall).
   - **Exception slacks:** compared on one placement ("Exceptions on one placement" above).
     - Same requirements and same cut paths in both timers.
     - nextpnr is 1.1 to 2.9 ns more optimistic on the same cells. That is the general delay calibration, not the exceptions.
2. **Pad buffer delays** for standards other than LVCMOS33. They are not in prjxray. The table needs one Vivado run per standard and drive.
3. **BITSTREAM values** beyond the measured ones. Compression is valid but not word-identical to Vivado's ordering.
4. **One exception per path:** each domain pair takes one setup and one hold exception, and an endpoint or startpoint takes one exception tag. A second command on the same cells is now refused with a warning (xdc5b).
   - **Done in xdc5b:** several `-through` lists in order, `set_multicycle_path -start`, `-through` on a register output pin. (`-from/-to [get_ports]`: xdc5, more forms xdc5b.)
   - **Done in xdc5c:** `-hold` moves the hold check; a min delay and a max delay (or a multicycle `-setup` and `-hold` line) on one start- or endpoint both act.
   - **Not done:** uncertainty `-from/-to`.
5. **Jitter:** MMCM output jitter, discrete jitter and phase error are not modelled.
6. **DIFF_TERM bits** (gap-vivado.md G2).
7. **Clock names in reports** are still the buffered net names.
