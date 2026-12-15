"""Test of ofx's own cell models for FIFOs, I/O delays, SERDES and configuration blocks used by
`ofx debug capture --via sim`: FIFO18E1 / FIFO36E1 (ofx/sim/ofx_fifo.v), IDELAYE2 / ODELAYE2 / IDELAYCTRL
(ofx_delay.v), ISERDESE2 / OSERDESE2 (ofx_serdes.v), STARTUPE2 / DNA_PORT / ICAPE2 / XADC (ofx_misc.v).

  python3 flow/dbg_sim_cells2_test.py [--out DIR] [--no-negctl] [--jobs N]

1. Directed self-checking simulations (flow/dbg_sim_cells2_test.v, every module t_*): FIFOs against a scoreboard
   (sync / async, standard / first-word-fall-through, DO_REG 0 / 1, widths 4 to 72, almost-flag offsets, FULL / EMPTY
   safety at every clock, exact flags once idle, exact flags every clock in sync mode, WRERR / RDERR, RDCOUNT /
   WRCOUNT, two reset sequences) and the exact async flag latency; IDELAYE2 / ODELAYE2 tap times and the
   VARIABLE / VAR_LOAD controls, IDELAYCTRL RDY; OSERDESE2 bit order and TQ, ISERDESE2 word order, BITSLIP and CE1 / RST,
   and OSERDESE2 -> ISERDESE2 with a BITSLIP search; the DRP port of XADC, DNA_PORT, ICAPE2, STARTUPE2.
   Every RESULT line must show 0 errors; CONFIG["expect"] lists model messages a test must print.
2. Refusals: every r_* module uses a mode the models do not simulate; it must stop with an ERROR line naming the cell
   and the parameter or feature (CONFIG["refuse"]) and must not run on.
3. Where each cell's model comes from (CONFIG["origin"]).
4. Netlist binding: n2_cells (one cell of each family, real parameters included) is synthesized as `ofx debug` does
   (synth_xilinx, JSON netlist, Verilog again, real parameters restored) and simulated next to its RTL with the same
   models; every output must agree.
5. Negative control: broken copies of the model files (CONFIG["negctl"], one fault each) must fail at least one test
   of their family with a failed check (a compile error does not count).
Exit status 1 on any failure."""
import argparse
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ofx import debug
import dbg_sim_cells_test as base

FIFO_ALL = ["t_fifo18_sync", "t_fifo18_async_std", "t_fifo18_async_reg", "t_fifo18_slowrd", "t_fifo18_fwft4",
            "t_fifo36_async_std", "t_fifo36_72", "t_fifo36_sync", "t_fifo_lat_std", "t_fifo_lat_fwft"]
CONFIG = {
    "src": Path(__file__).resolve().with_suffix(".v"),
    "family": {"ofx_fifo.v": ("t_fifo",), "ofx_delay.v": ("t_dly", "t_idly"),
               "ofx_serdes.v": ("t_oser", "t_iser", "t_loop", "t_serdes"), "ofx_misc.v": ("t_startup", "t_dna", "t_icap", "t_xadc")},
    "expect": {
        "t_dly_x": ["WARNING: IDELAYE2", "at a C edge, the tap value and DATAOUT are x"],
        "t_idlyctrl": ["NOTE: IDELAYCTRL", "the RST pulse limit is the 50 ns of UG953", "WARNING: IDELAYCTRL",
                       "shorter than the 50 ns of UG953", "no RST pulse since configuration",
                       "no RST pulse since REFCLK stopped", "REFCLK stopped, RDY low"],
        "t_dna": ["NOTE: DNA_PORT", "the bit order of the device is not verified"],
        "t_icap": ["WARNING: ICAPE2", "configuration is not simulated", "a read at"],
        "t_xadc": ["WARNING: XADC", "DEN while a DRP access is in progress", "only the DRP port is simulated"],
        "t_oser_sdr": ["NOTE: OSERDESE2"], "t_oser_ddr": ["NOTE: OSERDESE2"],
        "t_oser_rst": ["NOTE: OSERDESE2", "WARNING: OSERDESE2", "no RST pulse seen"],
        "t_oser_default": ["NOTE: OSERDESE2", "WARNING: OSERDESE2", "OCE is not connected", "TCE is not connected"],
        "t_iser_sdr": ["NOTE: ISERDESE2"], "t_iser_ddr": ["NOTE: ISERDESE2"],
        "t_loop": ["NOTE: OSERDESE2", "NOTE: ISERDESE2"],
        "t_xadc_acq": ["WARNING: XADC", "only the DRP port is simulated"],
        "t_oser_tce": ["NOTE: OSERDESE2", "WARNING: OSERDESE2", "TCE low: the held tristate register is not modelled"],
        "t_serdes_warn": ["NOTE: OSERDESE2", "NOTE: ISERDESE2", "WARNING: OSERDESE2", "WARNING: ISERDESE2", "CLKDIV period",
                          "no RST pulse seen", "RST is x", "two consecutive CLKDIV edges", "BITSLIP is x"],
        "t_fifo_warn": ["WARNING: FIFO18E1", "before the first complete reset", "released before five rising edges",
                        "WREN or RDEN is high while RST is high", "RST is x"],
    },
    "count": {
        "t_fifo_warn": [("c1.u", "before the first complete reset", 1), ("c1.u", "WARNING", 1),
                        ("c2.u", "released before five rising edges", 1), ("c2.u", "WREN or RDEN is high while RST is high", 1),
                        ("c2.u", "WARNING", 2), ("c3.u", "RST is x", 1), ("c3.u", "WARNING", 1)],
        "t_dly_x": [("t_dly_x.u.", "WARNING", 1), ("t_dly_x.u2.", "WARNING", 1)],
        "t_idlyctrl": [("t_idlyctrl.u_nr", "no RST pulse since configuration", 1),
                       ("t_idlyctrl.u:", "no RST pulse since REFCLK stopped", 1),
                       ("t_idlyctrl.u:", "shorter than the 50 ns", 1), ("t_idlyctrl.u_nr", "WARNING", 1),
                       ("t_idlyctrl.u:", "WARNING", 2)],
        "t_dna": [("t_dna.u", "NOTE: DNA_PORT", 1)],
        "t_icap": [("t_icap.u:", "written words are counted", 1), ("t_icap.u:", "a read at", 1),
                   ("t_icap.u8:", "written words are counted", 1), ("t_icap.u8:", "a read at", 1),
                   ("t_icap.u16", "WARNING", 0)],
        "t_xadc": [("t_xadc.u", "only the DRP port is simulated", 1), ("t_xadc.u", "DEN while a DRP", 1)],
        "t_oser_default": [("t_oser_default.u", "OCE is not connected", 1), ("t_oser_default.u", "TCE is not connected", 1)],
        "t_oser_rst": [("t_oser_rst.u", "no RST pulse seen", 1)],
        "t_oser_tce": [("t_oser_tce.a", "TCE low", 1), ("t_oser_tce.b", "TCE low", 1)],
        "t_serdes_warn": [("o_ratio", "CLKDIV period is 8.000 bit times", 1), ("i_ratio", "CLKDIV period is 8.000 bit times", 1),
                          ("o_rstx", "RST is x", 1), ("i_rstx", "RST is x", 1), ("o_nopulse", "no RST pulse seen", 1),
                          ("i_bs.", "two consecutive CLKDIV edges", 1), ("i_bsx", "BITSLIP is x", 1),
                          ("i_bs.", "CLKDIV period", 0), ("i_bsx", "CLKDIV period", 0), ("i_rstx", "CLKDIV period", 0),
                          ("o_ratio", "no RST pulse", 0)],
    },
    "refuse": {
        "r_fifo_ecc": ("FIFO36E1", "ECC"),
        "r_fifo_width": ("FIFO18E1", "DATA_WIDTH is not a documented width"),
        "r_fifo_mode": ("FIFO18E1", "FIFO_MODE \"FIFO18\" does not match DATA_WIDTH"),
        "r_fifo_syn_fwft": ("FIFO18E1", "EN_SYN TRUE needs"),
        "r_fifo_syn_doreg": ("FIFO18E1", "EN_SYN TRUE needs"),
        "r_fifo_dual_doreg0": ("FIFO18E1", "EN_SYN FALSE (dual-clock FIFO) needs DO_REG 1"),
        "r_fifo_fwft_noreg": ("FIFO18E1", "FIRST_WORD_FALL_THROUGH TRUE needs DO_REG 1"),
        "r_fifo_offset0": ("FIFO18E1", "ALMOST_EMPTY_OFFSET outside 5 to depth - 6"),
        "r_fifo_ae4": ("FIFO18E1", "ALMOST_EMPTY_OFFSET outside 5 to depth - 6"),
        "r_fifo_ae_big": ("FIFO18E1", "ALMOST_EMPTY_OFFSET outside 5 to depth - 6"),
        "r_fifo_ae_fwft5": ("FIFO18E1", "ALMOST_EMPTY_OFFSET outside 6 to depth - 5"),
        "r_fifo_af3": ("FIFO18E1", "ALMOST_FULL_OFFSET outside 4 to depth - 7"),
        "r_fifo_offset_big": ("FIFO18E1", "ALMOST_FULL_OFFSET outside 4 to depth - 7"),
        "r_fifo_sync_af": ("FIFO18E1", "ALMOST_FULL_OFFSET outside 1 to depth - 2"),
        "r_fifo_doreg2": ("FIFO18E1", "DO_REG must be 0 or 1"),
        "r_fifo_en_syn": ("FIFO36E1", "EN_SYN \"MAYBE\" is not a recognised value"),
        "r_fifo_srval": ("FIFO18E1", "INIT / SRVAL other than 0"),
        "r_fifo_init": ("FIFO18E1", "INIT / SRVAL other than 0"),
        "r_fifo_device": ("FIFO18E1", "SIM_DEVICE \"ULTRASCALE\" is not a recognised value"),
        "r_idly_pipe": ("IDELAYE2", "delay type \"VAR_LOAD_PIPE\""),
        "r_idly_pipesel": ("IDELAYE2", "PIPE_SEL TRUE"),
        "r_idly_cinv": ("IDELAYE2", "CINVCTRL_SEL TRUE"),
        "r_idly_value": ("IDELAYE2", "VALUE outside 0 to 31"),
        "r_idly_freq": ("IDELAYE2", "REFCLK_FREQUENCY outside"),
        "r_idly_src": ("IDELAYE2", "DELAY_SRC \"CLKIN\""),
        "r_idly_simd": ("IDELAYE2", "SIM_DELAY_D"),
        "r_odly_src": ("ODELAYE2", "DELAY_SRC \"CLKIN\""),
        "r_odly_type": ("ODELAYE2", "delay type \"VAR_LOAD_PIPE\""),
        "r_idlyctrl_dev": ("IDELAYCTRL", "SIM_DEVICE \"ULTRASCALE\" is not a recognised value"),
        "r_oser_slave": ("OSERDESE2", "SERDES_MODE \"SLAVE\""),
        "r_oser_w": ("OSERDESE2", "DATA_WIDTH is not modelled"),
        "r_oser_w10": ("OSERDESE2", "DATA_WIDTH is not modelled"),
        "r_oser_tbyte": ("OSERDESE2", "TBYTE_CTL / TBYTE_SRC TRUE"),
        "r_oser_tw": ("OSERDESE2", "TRISTATE_WIDTH other than 1 or 4"),
        "r_oser_tw4_buf": ("OSERDESE2", "TRISTATE_WIDTH 4 is documented only with DATA_RATE_OQ DDR, DATA_RATE_TQ DDR and DATA_WIDTH 4"),
        "r_oser_tw4_sdr": ("OSERDESE2", "TRISTATE_WIDTH 4 is documented only with DATA_RATE_OQ DDR, DATA_RATE_TQ DDR and DATA_WIDTH 4"),
        "r_oser_tw4_w8": ("OSERDESE2", "TRISTATE_WIDTH 4 is documented only with DATA_RATE_OQ DDR, DATA_RATE_TQ DDR and DATA_WIDTH 4"),
        "r_oser_oce": ("OSERDESE2", "OCE low"),
        "r_oser_tw4_oqsdr": ("OSERDESE2", "TRISTATE_WIDTH 4 is documented only with DATA_RATE_OQ DDR"),
        "r_oser_rate": ("OSERDESE2", "DATA_RATE_OQ \"QDR\" is not a recognised value"),
        "r_iser_type": ("ISERDESE2", "INTERFACE_TYPE \"MEMORY\""),
        "r_iser_w": ("ISERDESE2", "DATA_WIDTH is not modelled"),
        "r_iser_slave": ("ISERDESE2", "SERDES_MODE \"SLAVE\""),
        "r_iser_init": ("ISERDESE2", "INIT_Q* / SRVAL_Q*"),
        "r_iser_dyn": ("ISERDESE2", "DYN_CLK_INV_EN"),
        "r_iser_ofb": ("ISERDESE2", "OFB_USED TRUE"),
        "r_iser_iob": ("ISERDESE2", "IOBDELAY \"BOTHX\" is not a recognised value"),
        "r_iser_ce2": ("ISERDESE2", "CE1 / CE2 low"),
        "r_iser_ce1": ("ISERDESE2", "CE1 / CE2 low"),
        "r_iser_clkb_open": ("ISERDESE2", "CLKB is not the inverse of CLK"),
        "r_iser_clkb_same": ("ISERDESE2", "CLKB is not the inverse of CLK"),
        "r_iser_di": ("ISERDESE2", "IS_D_INVERTED 1 with IOBDELAY other than NONE"),
        "r_xadc_event": ("XADC", "INIT_40 bit 9"),
        "r_xadc_file": ("XADC", "SIM_MONITOR_FILE"),
        "r_xadc_dev": ("XADC", "SIM_DEVICE \"ZYNQ\" is not a recognised value"),
        "r_startup_prog": ("STARTUPE2", "PROG_USR \"TRUE\" is not a recognised value"),
        "r_startup_gsr": ("STARTUPE2", "GSR high"),
        "r_startup_gsr0": ("STARTUPE2", "GSR high"),
        "r_startup_gts0": ("STARTUPE2", "GTS high"),
        "r_icap_file": ("ICAPE2", "SIM_CFG_FILE_NAME"),
        "r_icap_width": ("ICAPE2", "ICAP_WIDTH \"X64\" is not a recognised value"),
    },
    "origin": {"FIFO18E1": "ofx_fifo.v", "FIFO36E1": "ofx_fifo.v", "IDELAYE2": "ofx_delay.v", "ODELAYE2": "ofx_delay.v",
               "IDELAYCTRL": "ofx_delay.v", "ISERDESE2": "ofx_serdes.v", "OSERDESE2": "ofx_serdes.v",
               "ICAPE2": "ofx_misc.v", "STARTUPE2": "ofx_misc.v", "XADC": "ofx_misc.v", "DNA_PORT": "ofx_misc.v"},
    "bind": {"top": "n2_cells", "length": 6000, "step": 0.37},
    "negctl": {
        "fifo_ae_off": ("ofx_fifo.v", [("aempty <= cnt <= AEOFF;", "aempty <= cnt < AEOFF;")], ["t_fifo18_sync"]),
        "fifo_af_off": ("ofx_fifo.v", [("afull <= DEPTH - cnt <= AFOFF;", "afull <= DEPTH - cnt < AFOFF;")], ["t_fifo18_sync"]),
        "fifo_full_depth": ("ofx_fifo.v", [("full <= cnt == DEPTH;", "full <= cnt == DEPTH - 1;")], ["t_fifo18_sync"]),
        "fifo_wrerr": ("ofx_fifo.v", [("wrerr <= wren === 1'b1 && full;", "wrerr <= 1'b0;")], ["t_fifo18_sync"]),
        "fifo_read_addr": ("ofx_fifo.v", [("dout <= mem[rp % DEPTH];", "dout <= mem[(rp + 1) % DEPTH];")],
                           ["t_fifo18_async_std"]),
        "fifo_parity": ("ofx_fifo.v", [("assign DOP = PW == 0 ? 4'd0 : {{(4 - PW){1'b0}}, dout[DW +: (PW > 0 ? PW : 1)]};",
                                        "assign DOP = 4'd0;")], ["t_fifo18_slowrd"]),
        "fifo_latency": ("ofx_fifo.v", [("vis = wp_s2;", "vis = wp_s1;")], ["t_fifo_lat_std", "t_fifo_lat_fwft"]),
        "fifo_almost_stage": ("ofx_fifo.v", [("aempty <= aempty_p;", "aempty <= cnt <= AEOFF;")],
                              ["t_fifo_lat_std", "t_fifo_lat_fwft"]),
        "fifo_afull_stage": ("ofx_fifo.v", [("afull <= afull_p;", "afull <= DEPTH - cnt <= AFOFF;")],
                             ["t_fifo_lat_std", "t_fifo_lat_fwft"]),
        "fifo_fwft_capacity": ("ofx_fifo.v", [("full <= cnt == DEPTH;", "full <= cnt + FWFT == DEPTH;")],
                               ["t_fifo_lat_fwft"]),
        "fifo_fwft_preload": ("ofx_fifo.v", [("ov = fetch ? 1'b1 : pop ? 1'b0 : ov;", "ov = pop ? 1'b0 : fetch ? 1'b1 : ov;")],
                              ["t_fifo18_slowrd", "t_fifo_lat_fwft"]),
        "fifo_dual_doreg": ("ofx_fifo.v", [("empty <= cnt == 0;\n                            aempty <= aempty_p;",
                                            "iempty <= cnt == 0;\n                            aempty <= aempty_p;")],
                            ["t_fifo18_async_std"]),
        "fifo_warn_prereset": ("ofx_fifo.v", [("if (act && !rst_done)", "if (1'b0)")], ["t_fifo_warn"]),
        "fifo_warn_short": ("ofx_fifo.v", [("if (wcyc < 5 || (!SYN && rcyc < 5))", "if (1'b0)")], ["t_fifo_warn"]),
        "fifo_warn_inrst": ("ofx_fifo.v", [("if (act) warn(1,", "if (1'b0) warn(1,")], ["t_fifo_warn"]),
        "dly_tap": ("ofx_delay.v", [("tapns = 1000.0 / (64.0 * FREF);", "tapns = 1000.0 / (32.0 * FREF);")], ["t_dly_fixed"]),
        "dly_wrap": ("ofx_delay.v", [("tap = tap == 31 ? 0 : tap + 1;", "tap = tap == 31 ? 31 : tap + 1;")], ["t_dly_var"]),
        "dly_load": ("ofx_delay.v", [("tap = LOADIN ? cntin : VALUE;", "tap = VALUE;")], ["t_dly_var"]),
        "dly_start": ("ofx_delay.v", [("integer tap = LOADIN ? 0 : VALUE;", "integer tap = VALUE;")], ["t_dly_var"]),
        "dly_ld_prio": ("ofx_delay.v", [("if (ld === 1'b1) begin", "if (ld === 1'b1 && ce !== 1'b1) begin")], ["t_dly_var"]),
        "dly_x": ("ofx_delay.v", [("if (tapx) dout = 1'bx;", "if (1'b0) dout = 1'bx;")], ["t_dly_x"]),
        "idlyctrl_edges": ("ofx_delay.v", [("if (n >= 16) begin", "if (n >= 15) begin")], ["t_idlyctrl"]),
        "idlyctrl_stop": ("ofx_delay.v", [("fork watch(gen, 3.0 * p); join_none", "fork watch(gen, 6.0 * p); join_none")],
                          ["t_idlyctrl"]),
        "idlyctrl_reset": ("ofx_delay.v", [("if (rst_ok) rdy = 1'b1;", "rdy = 1'b1; if (1'b0) rdy = 1'b1;")], ["t_idlyctrl"]),
        "idlyctrl_stopreset": ("ofx_delay.v", [("rst_ok = 1'b0;\n                w_stopped = 1'b1;", "w_stopped = 1'b1;")],
                               ["t_idlyctrl"]),
        "oser_order": ("ofx_serdes.v", [("oq <= sr[slot];", "oq <= sr[W - 1 - slot];")], ["t_oser_sdr", "t_oser_ddr"]),
        "oser_ddr_fall": ("ofx_serdes.v", [("(clk === 1'b1 || DDR)", "(clk === 1'b1)")], ["t_oser_ddr"]),
        "oser_tq": ("ofx_serdes.v", [("if (TQM == 1) tq <= tsr[0];", "if (TQM == 1) tq <= ~tsr[0];")], ["t_oser_sdr", "t_oser_ddr"]),
        "oser_tw4": ("ofx_serdes.v", [("if (TQM == 2) tq <= tsr[slot];", "if (TQM == 2) tq <= tsr[0];")], ["t_oser_sdr", "t_oser_ddr"]),
        "oser_latency": ("ofx_serdes.v", [("if (qc[i] == LAT) begin", "if (qc[i] == LAT + 1) begin")],
                         ["t_oser_sdr", "t_oser_ddr", "t_oser_default"]),
        "oser_srval": ("ofx_serdes.v", [("tq <= SRVAL_TQ;", "tq <= INIT_TQ;")], ["t_oser_rst"]),
        "oser_nopulse": ("ofx_serdes.v", [("if (!rst_seen && !w_pre) begin", "if (1'b0) begin")], ["t_serdes_warn", "t_oser_rst"]),
        "serdes_ratio": ("ofx_serdes.v", [("if (bits < W - 0.02 || bits > W + 0.02) begin", "if (1'b0) begin")], ["t_serdes_warn"]),
        "iser_order": ("ofx_serdes.v", [("nw[j] = pq[k + j];", "nw[W - 1 - j] = pq[k + j];")], ["t_iser_sdr", "t_iser_ddr"]),
        "iser_slip": ("ofx_serdes.v", [("k = (W - se) % W;", "k = se % W;")], ["t_iser_sdr", "t_iser_ddr"]),
        "iser_ddr_slip": ("ofx_serdes.v", [("se = DDR ? ((nslip % 2) ? nslip - 2 : nslip) : nslip;", "se = nslip;")], ["t_iser_ddr"]),
        "iser_race": ("ofx_serdes.v", [("pq = ($realtime == tupd ? hprev : hist);", "pq = hist;")],
                      ["t_iser_sdr", "t_iser_ddr"]),
        "iser_ddr_clkb": ("ofx_serdes.v", [("always @(posedge clkb) if (DDR &&", "always @(posedge clkb) if (1'b0 && DDR &&")],
                          ["t_iser_ddr"]),
        "iser_latency": ("ofx_serdes.v", [("q <= nw;", "q <= {1'b0, pq[6:0]};")], ["t_iser_sdr", "t_iser_ddr"]),
        "iser_iob": ("ofx_serdes.v", [("wire dreg = (IOBDELAY == \"IFD\" || IOBDELAY == \"BOTH\") ? dl : dd;", "wire dreg = dd;")],
                     ["t_iser_sdr"]),
        "iser_bs_warn": ("ofx_serdes.v", [("if (bs_prev && !w_bs2) begin", "if (1'b0) begin")], ["t_serdes_warn"]),
        "dna_order": ("ofx_misc.v", [("assign DOUT = sr[56];", "assign DOUT = sr[0];")], ["t_dna"]),
        "dna_priority": ("ofx_misc.v", [("if (READ === 1'b1) sr <= SIM_DNA_VALUE;\n            else if (SHIFT === 1'b1)",
                                         "if (SHIFT === 1'b1) sr <= {sr[55:0], DIN === 1'bz ? 1'b0 : DIN};\n            else if (READ === 1'b1) sr <= SIM_DNA_VALUE;\n            else if (1'b0)")],
                         ["t_dna"]),
        "xadc_latency": ("ofx_misc.v", [("left = 4;", "left = 3;")], ["t_xadc"]),
        "xadc_readonly": ("ofx_misc.v", [("if (we && ad >= 7'h40 && ad <= 7'h5F) begin", "if (we && ad < 7'h40) begin stat[ad] = wd; dout <= wd; end else if (we && ad >= 7'h40 && ad <= 7'h5F) begin")],
                          ["t_xadc"]),
        "xadc_reset": ("ofx_misc.v", [("always @(posedge reset) begin\n        load_cfg;", "always @(posedge reset) begin\n        left = 0;")],
                       ["t_xadc"]),
        "xadc_vbram": ("ofx_misc.v", [("stat[7'h23] = 16'h5550;", "stat[7'h23] = 16'h0000;")], ["t_xadc"]),
        "icap_count": ("ofx_misc.v", [("CSIB === 1'b0 && RDWRB === 1'b0) begin", "CSIB === 1'b0) begin")], ["t_icap"]),
        "icap_idle": ("ofx_misc.v", [(": 32'hxxxxxxxx;", ": 32'hFFFFFFFF;")], ["t_icap"]),
        "startup_eos": ("ofx_misc.v", [("assign EOS = 1'b1;", "assign EOS = 1'b0;")], ["t_startup"]),
        "startup_cclk": ("ofx_misc.v", [("#(SIM_CCLK_FREQ / 2.0)", "#(SIM_CCLK_FREQ)")], ["t_startup"]),
    },
}


def judge(name, text, compiled, res):
    """(ok, failed): ok when every checker is clean and no message outside CONFIG["expect"] shows; failed when a check
    failed or an expected line is missing (a compile error is neither)."""
    if not compiled:
        return False, False, "no result (compile error)"
    bad = {n: v for n, v in res.items() if v[1] or v[0] < 2}
    exp = CONFIG["expect"].get(name, [])
    miss = [e for e in exp if e not in text]
    err = [ln for ln in text.splitlines() if ln.startswith("ERROR") or ln.startswith("FAIL")]
    warn = [ln for ln in text.splitlines() if ln.startswith("WARNING") and not any(e in ln for e in exp)]
    for org, what, n in CONFIG["count"].get(name, []):
        got = sum(1 for ln in text.splitlines() if org in ln and what in ln)
        if got != n:
            miss.append(f"{what} for {org} {n} times (seen {got})")
    ok = bool(res) and not bad and not miss and not err and not warn
    msg = (f"{len(res)} checkers, {sum(c for c, _ in res.values())} checks, {sum(e for _, e in res.values())} errors"
           + (f"; failed {sorted(bad)}" if bad else "") + (f"; missing output {miss}" if miss else "")
           + (f"; {err[0]}" if err else "") + (f"; unexpected {warn[0]}" if warn else ""))
    return ok, bool(bad or miss or warn or err or not res), msg


def ipfifo(own, lib, out):
    """`ofx ip fifo` built-in FIFOs (standard and first-word-fall-through) simulated on the open FIFO18E1 model."""
    from ofx import ip_fifo
    files = []
    for name, perf in (("ipf_std", "Standard_FIFO"), ("ipf_fwft", "First_Word_Fall_Through")):
        o = ip_fifo.options({"Fifo_Implementation": "Common_Clock_Builtin_FIFO", "Performance_Options": perf,
                             "Input_Data_Width": "18", "Input_Depth": "1024"})
        f = out / f"{name}.v"
        f.write_text("`timescale 1ns/1ps\n" + ip_fifo.verilog(name, o))
        files.append(f)
    tb = CONFIG["src"].with_name("dbg_sim_cells2_ip.v")
    text, compiled, res = base.run_sim("ipfifo", "tb_ipfifo", [tb] + files, own, lib, out)
    bad = [ln for ln in text.splitlines() if ln.startswith(("WARNING", "ERROR", "FAIL"))]
    ok = compiled and res.get("ipfifo", (0, 1))[1] == 0 and res["ipfifo"][0] > 50 and not bad
    msg = (f"{res['ipfifo'][0]} checks, {res['ipfifo'][1]} errors" if "ipfifo" in res else "no result") + "".join("\n    " + b for b in bad[:4])
    return ok, msg


def binding(own, lib, out):
    """n2_cells through synthesis and the JSON netlist round trip of `ofx debug`, against its RTL."""
    b = CONFIG["bind"]
    top = b["top"]
    m = re.search(rf"^module {top}\b.*?^endmodule\n", CONFIG["src"].read_text(), re.M | re.S)
    src = out / f"{top}.v"
    src.write_text("`timescale 1ns/1ps\n" + m[0])
    ys = out / "bind.ys"
    ys.write_text(f"read_verilog {src}\nhierarchy -top {top}\nsynth_xilinx -flatten -top {top}\n"
                  f"setundef -zero -params {top}\nwrite_json {out / 'bind_a.json'}\ndesign -reset\n"
                  f"read_json {out / 'bind_a.json'}\nrename {top} {top}_net\nwrite_verilog -noattr {out / 'bind_net.v'}\n")
    r = subprocess.run([str(debug.CONFIG["yosys"]), "-q", "-s", str(ys)], capture_output=True, text=True)
    if r.returncode:
        return False, f"yosys failed: {r.stderr[-800:]}"
    net = (out / "bind_net.v").read_text()
    reals = len(re.findall(r'\.\w+\("-?\d+\.\d+"\)', net))
    net = debug.real_params(net)
    (out / "bind_net.v").write_text(net)
    cells = sorted(set(re.findall(r"^\s+(FIFO18E1|IDELAYE2|ODELAYE2|IDELAYCTRL|ISERDESE2|OSERDESE2|STARTUPE2|DNA_PORT|ICAPE2|XADC)\s",
                                  net, re.M)))
    nout = 48
    tb = ["`timescale 1ns/1ps", "module tb_bind2;", "  reg clk = 0, d = 0, s = 0, clr = 0; reg [3:0] dp = 0;",
          "  always #5 clk = ~clk;", f"  wire [{nout - 1}:0] ov_r, ov_n;", f"  {top} u_r (.clk(clk), .d(d), .s(s), .clr(clr), .dp(dp), .ov(ov_r));",
          f"  {top}_net u_n (.clk(clk), .d(d), .s(s), .clr(clr), .dp(dp), .ov(ov_n));",
          "  integer cmp = 0, bad = 0, k;",
          "  initial begin #0.0137; forever begin #7.0011; d = $random; k = {$random} % 64; s = k < 40; clr = k > 30 && k < 50;",
          "    dp = $random; end end",
          f"  initial begin #0.1; repeat ({int(b['length'] / b['step'])}) begin",
          f"    cmp = cmp + 1; if (ov_r !== ov_n) begin bad = bad + 1; if (bad < 5) $display(\"MISMATCH %0t: rtl %b netlist %b\", $time, ov_r, ov_n); end",
          f"    #{b['step']}; end", "    $display(\"RESULT bind checks %0d errors %0d\", cmp, bad);", "    $finish;", "  end", "endmodule", ""]
    (out / "tb_bind2.v").write_text("\n".join(tb))
    text, compiled, res = base.run_sim("bind", "tb_bind2", [out / "tb_bind2.v", src, out / "bind_net.v"], own, lib, out)
    ok = compiled and res.get("bind", (0, 1))[1] == 0 and res["bind"][0] > 0 and "ERROR" not in text
    want = {"FIFO18E1", "IDELAYE2", "ODELAYE2", "ISERDESE2", "OSERDESE2", "STARTUPE2", "DNA_PORT", "ICAPE2"}
    ok = ok and want <= set(cells) and reals >= 2
    msg = (f"netlist cells {', '.join(cells)}; {reals} real parameters written as strings by the JSON round trip, restored; "
           + (f"{res['bind'][0]} comparisons, {res['bind'][1]} mismatches" if "bind" in res else "no result"))
    for ln in text.splitlines():
        if ln.startswith(("MISMATCH", "ERROR", "iverilog")):
            msg += "\n    " + ln
    return ok, msg


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "build" / "dbg_sim_cells2_test"))
    ap.add_argument("--no-negctl", action="store_true", help="skip the negative control")
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    own, lib, origin = debug.sim_models(out)
    src = CONFIG["src"].read_text()
    tests = re.findall(r"^module (t_\w+)", src, re.M)
    refusals = re.findall(r"^module (r_\w+)", src, re.M)
    fails = 0
    nres = 0
    pool = ThreadPoolExecutor(max_workers=a.jobs)

    def run_tests(names, models, d):
        def one(t):
            text, compiled, res = base.run_sim(t, t, [CONFIG["src"]], models, lib, d, timeout=1500)
            return t, (judge(t, text, compiled, res), text)
        return dict(pool.map(one, names))

    done = run_tests(tests, own, out)
    for t in tests:
        (ok, _, msg), text = done[t]
        nres += len(re.findall(r"^RESULT ", text, re.M))
        print(f"{'PASS' if ok else 'FAIL'} {t}: {msg}")
        if not ok:
            for ln in text.splitlines():
                if ln.startswith(("FAIL", "ERROR", "iverilog", "   ")):
                    print("    " + ln)
        fails += not ok
    print(f"     {len(tests)} directed tests, {nres} RESULT lines")

    def refuse_one(r):
        text, compiled, _ = base.run_sim(r, r, [CONFIG["src"]], own, lib, out)
        return r, text, compiled
    for r, text, compiled in pool.map(refuse_one, refusals):
        cell, feat = CONFIG["refuse"].get(r, ("?", "?"))
        line = next((ln for ln in text.splitlines() if ln.startswith("ERROR")), "")
        ok = compiled and line.startswith(f"ERROR: {cell} ") and feat in line and "RAN ON" not in text
        print(f"{'PASS' if ok else 'FAIL'} refusal {r}: {line or 'no ERROR line'}")
        fails += not ok
    missing = sorted(set(CONFIG["refuse"]) - set(refusals))
    if missing:
        print(f"FAIL refusal modules missing from {CONFIG['src'].name}: {missing}")
        fails += 1

    for cell, want in CONFIG["origin"].items():
        ok = origin.get(cell) == want
        print(f"{'PASS' if ok else 'FAIL'} model of {cell}: {origin.get(cell, 'none')} (expected {want})")
        fails += not ok

    ok, msg = ipfifo(own, lib, out)
    print(f"{'PASS' if ok else 'FAIL'} ofx ip fifo built-in output on the open model: {msg}")
    fails += not ok

    ok, msg = binding(own, lib, out)
    print(f"{'PASS' if ok else 'FAIL'} netlist binding n2_cells: {msg}")
    fails += not ok

    if not a.no_negctl:
        for neg, (fname, subs, names) in CONFIG["negctl"].items():
            d = out / "negctl" / neg
            d.mkdir(parents=True, exist_ok=True)
            f = next(x for x in own if x.name == fname)
            t = f.read_text()
            miss = [x for x, _ in subs if x not in t]
            for x, y in subs:
                t = t.replace(x, y)
            (d / fname).write_text(t)
            res = {} if miss else run_tests(names, [d / fname if x == f else x for x in own], d)
            caught = [n for n, ((ok, failed, _), _) in res.items() if failed and not ok]
            noresult = [n for n, ((ok, failed, m), _) in res.items() if m.startswith("no result")]
            ok = bool(caught) and not noresult
            print(f"{'PASS' if ok else 'FAIL'} negative control {neg} ({fname}): "
                  + (f"fault text not in {fname}: {miss}" if miss else f"caught by {', '.join(caught) or 'none'} of {len(names)} tests"
                     + (f"; no result from {', '.join(noresult)}" if noresult else "")))
            fails += not ok
    print(f"dbg_sim_cells2_test: {'PASSED' if not fails else f'{fails} FAILED'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
