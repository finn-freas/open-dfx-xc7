"""ofx ip gt: attribute calculator and wrapper generator for one GTPE2_CHANNEL + GTPE2_COMMON (Artix-7 GTP).

From the line rate, the reference clock and the datapath choices (8b/10b in the GT or raw code groups, TX / RX
buffer or buffer bypass, comma alignment, clock correction) it derives the attributes that follow from the public
user guide (UG482 v1.9) and writes a Verilog wrapper with the clock buffers and the reset / phase-alignment
sequencers, plus an XDC. Rules and where they come from:

  PLL dividers     f_PLL = f_ref * N1 * N2 / M, line rate = 2 * f_PLL / D (equations 2-1, 2-2); N1 = PLLx_FBDIV_45 in
                   {4, 5}, N2 = PLLx_FBDIV in 1..5, M = PLLx_REFCLK_DIV in {1, 2}, D = TX/RXOUT_DIV in {1, 2, 4, 8}
                   (table 2-7); f_PLL within 1.6 .. 3.3 GHz. Among exact solutions: N1 = 5 for a 20-bit internal
                   datapath and 4 for a 16-bit one where possible, then the smallest M, then the smallest D.
  data widths      TX/RX_DATA_WIDTH 20 for 8b/10b or raw 10-bit code groups, 16 for raw bytes (table 3-1).
  CDR              RXCDR_CFG from tables 4-13 (scrambled / PRBS), 4-14 (SSC) and 4-15 (8b/10b) by RXOUT_DIV and the
                   reference clock tolerance.
  buffers          TXBUF_EN / TX_XCLK_SEL (TXOUT with the buffer, TXUSR without), RXBUF_EN / RX_XCLK_SEL (RXREC /
                   RXUSR), TXSYNC_OVRD 1 and the RXSYNC_* single-lane auto settings for bypass ("TX Buffer Bypass",
                   "RX Buffer Bypass"); the matching TXOUTCLKSEL / RXOUTCLKSEL port values.
  comma            K28.5 in both disparities: ALIGN_*COMMA_* (RX byte and word alignment), DEC_*COMMA_DETECT.
  clock correction CLK_COR_SEQ_* from the ordered set given (e.g. K28.5,D16.2 = /I2/).
  CLK25 dividers   ceil(f_ref / 25 MHz): the usual GT convention; UG482 does not state the rule.

Not derivable from public text, left at the UNISIM default unless given: the analog and equalisation attributes
(PMA_RSV*, RXLPM_*, RX_BIAS_CFG, RX_CM_*, TX drive / emphasis, PLLx_CFG, ES_*, RXPI_*, TXPI_*, CFOK_*, ...), and
CLK_COR_MIN_LAT / CLK_COR_MAX_LAT, which UG482 says the wizard chooses (they are inputs here).
"""
import math
import re

CONFIG = {
    "vco": (1.6, 3.3),
    "n1": (4, 5), "n2": (1, 2, 3, 4, 5), "m": (1, 2), "d": (1, 2, 4, 8),
    "rate_tol": 1e-9,
    "cdr": {
        ("8b10b", 1): {200: "83'h0000107FE406001041010", 700: "83'h0000107FE406021041010"},
        ("8b10b", 2): {200: "83'h0000107FE206001041010", 700: "83'h0000107FE206021041010"},
        ("8b10b", 4): {200: "83'h0000107FE106001041010", 700: "83'h0000107FE106021041010"},
        ("8b10b", 8): {200: "83'h0000107FE086001041010", 700: "83'h0000107FE086021041010"},
        ("scrambled", 1): {200: "83'h0001107FE206021041010"},
        ("scrambled", 2): {200: "83'h0001107FE206021081010"},
        ("scrambled", 4): {200: "83'h0001107FE086021101010"},
        ("scrambled", 8): {200: "83'h0001107FE086021101010"},
        ("ssc", 1): {200: "83'h0000087FE206024481010"},
        ("ssc", 2): {200: "83'h0000047FE206024501010"},
        ("ssc", 4): {200: "83'h0000047FE106024501010"},
    },
    "analog_note": ["PMA_RSV", "PMA_RSV2..7", "RXLPM_*", "RX_BIAS_CFG", "RX_CM_SEL", "RX_CM_TRIM", "RX_OS_CFG",
                    "RXPI_CFG*", "TXPI_CFG*", "CFOK_CFG*", "PLL0_CFG / PLL1_CFG", "PLLx_LOCK_CFG", "BIAS_CFG",
                    "TX drive and emphasis (TXDIFFCTRL, TXPRECURSOR, TXPOSTCURSOR ports; TX_DEEMPH*, TX_MARGIN_*)",
                    "ES_* (eye scan)", "TERM_RCAL_*", "TXPH_CFG / RXPH_CFG, *DLY_CFG (phase alignment tuning)"],
}


class GtError(Exception):
    pass


def symbol(s):
    """K28.5 / D16.2 -> the 10-bit CLK_COR_SEQ / comparison value {0, K, byte}"""
    m = re.fullmatch(r"([KD])(\d+)\.(\d)", s.strip().upper())
    if not m:
        raise GtError(f"bad code-group name {s!r} (expected K28.5, D16.2, ...)")
    x, y = int(m[2]), int(m[3])
    if x > 31 or y > 7:
        raise GtError(f"bad code-group name {s!r}")
    return ((1 << 8) if m[1] == "K" else 0) | (y << 5) | x


def b10(v):
    return "10'b" + format(v, "010b")


def pll(line_rate, refclk, internal):
    lo, hi = CONFIG["vco"]
    sols = []
    for m in CONFIG["m"]:
        for n1 in CONFIG["n1"]:
            for n2 in CONFIG["n2"]:
                f = refclk * n1 * n2 / m / 1000.0
                if not lo <= f <= hi:
                    continue
                for d in CONFIG["d"]:
                    if abs(2 * f / d - line_rate) <= CONFIG["rate_tol"] * line_rate:
                        sols.append((0 if n1 == (5 if internal == 20 else 4) else 1, m, d, n1, n2, f))
    if not sols:
        raise GtError(f"no PLL setting gives {line_rate} Gb/s from {refclk} MHz (PLL range {lo} .. {hi} GHz, "
                      f"N1 4/5, N2 1..5, M 1/2, D 1/2/4/8)")
    _, m, d, n1, n2, f = min(sols)
    return {"m": m, "d": d, "n1": n1, "n2": n2, "f_pll": f, "alternatives": len(sols) - 1}


def solve(line_rate, refclk, encoding="8b10b", tx_buffer=True, rx_buffer=True, comma="K28.5", clk_cor=None,
          cc_min_lat=None, cc_max_lat=None, ppm=200, ssc=False, pll_index=0, cdr=True):
    """line_rate in Gb/s, refclk in MHz; encoding 8b10b | raw20 (10-bit code groups) | raw16 (bytes)"""
    if encoding not in ("8b10b", "raw20", "raw16"):
        raise GtError(f"encoding {encoding!r}: 8b10b, raw20 or raw16")
    internal = 16 if encoding == "raw16" else 20
    p = pll(line_rate, refclk, internal)
    k = pll_index
    common = {f"PLL{k}_FBDIV": str(p["n2"]), f"PLL{k}_FBDIV_45": str(p["n1"]), f"PLL{k}_REFCLK_DIV": str(p["m"])}
    clk25 = str(max(1, math.ceil(refclk / 25.0 - 1e-9)))
    ch = {"TXOUT_DIV": str(p["d"]), "RXOUT_DIV": str(p["d"]), "TX_DATA_WIDTH": str(internal),
          "RX_DATA_WIDTH": str(internal), "TX_CLK25_DIV": clk25, "RX_CLK25_DIV": clk25}
    notes = []
    if cdr:
        kind = "ssc" if ssc else "8b10b" if encoding != "raw16" else "scrambled"
        row = CONFIG["cdr"].get((kind, p["d"]))
        if row is None:
            notes.append(f"no CDR table row for {kind} data at RXOUT_DIV {p['d']}: RXCDR_CFG stays at its default")
        else:
            ch["RXCDR_CFG"] = row.get(700 if ppm > 200 and 700 in row else 200)
    ch.update({"TXBUF_EN": '"TRUE"', "TX_XCLK_SEL": '"TXOUT"'} if tx_buffer else
              {"TXBUF_EN": '"FALSE"', "TX_XCLK_SEL": '"TXUSR"', "TXSYNC_OVRD": "1'b1"})
    ch.update({"RXBUF_EN": '"TRUE"', "RX_XCLK_SEL": '"RXREC"'} if rx_buffer else
              {"RXBUF_EN": '"FALSE"', "RX_XCLK_SEL": '"RXUSR"', "RXSYNC_OVRD": "1'b0", "RXSYNC_MULTILANE": "1'b0",
               "RXSYNC_SKIP_DA": "1'b0"})
    if comma:
        if comma.upper() != "K28.5":
            raise GtError("comma: only K28.5 (or none) is supported")
        if internal != 20:
            raise GtError("comma alignment needs a 20-bit datapath (8b10b or raw20)")
        ch.update({"ALIGN_COMMA_ENABLE": "10'b0001111111", "ALIGN_COMMA_WORD": "1", "ALIGN_COMMA_DOUBLE": '"FALSE"',
                   "ALIGN_MCOMMA_DET": '"TRUE"', "ALIGN_MCOMMA_VALUE": "10'b1010000011",
                   "ALIGN_PCOMMA_DET": '"TRUE"', "ALIGN_PCOMMA_VALUE": "10'b0101111100"})
        if encoding == "8b10b":
            ch.update({"DEC_MCOMMA_DETECT": '"TRUE"', "DEC_PCOMMA_DETECT": '"TRUE"', "DEC_VALID_COMMA_ONLY": '"FALSE"'})
    if clk_cor:
        if not rx_buffer:
            raise GtError("clock correction needs the RX elastic buffer")
        if encoding != "8b10b":
            raise GtError("clock correction on named code groups needs 8b10b in the GT")
        seq = [symbol(s) for s in clk_cor.split(",")]
        if not 1 <= len(seq) <= 4:
            raise GtError("clock correction sequence: 1 to 4 code groups")
        ch.update({"CLK_CORRECT_USE": '"TRUE"', "CLK_COR_SEQ_LEN": str(len(seq)),
                   "CLK_COR_SEQ_1_ENABLE": "4'b" + format((1 << len(seq)) - 1, "04b"),
                   "CLK_COR_SEQ_2_USE": '"FALSE"', "CLK_COR_KEEP_IDLE": '"FALSE"'})
        for i, v in enumerate(seq):
            ch[f"CLK_COR_SEQ_1_{i + 1}"] = b10(v)
        if cc_min_lat is not None:
            ch["CLK_COR_MIN_LAT"] = str(cc_min_lat)
        if cc_max_lat is not None:
            ch["CLK_COR_MAX_LAT"] = str(cc_max_lat)
        if cc_min_lat is None or cc_max_lat is None:
            notes.append("CLK_COR_MIN_LAT / CLK_COR_MAX_LAT not given: UNISIM defaults (18 / 20) stay; UG482 leaves "
                         "the choice to the wizard")
    else:
        ch["CLK_CORRECT_USE"] = '"FALSE"'
    usr_mhz = line_rate * 1000.0 / internal
    ports = {"TXSYSCLKSEL": "2'b00" if k == 0 else "2'b11", "RXSYSCLKSEL": "2'b00" if k == 0 else "2'b11",
             "TXOUTCLKSEL": "3'b010", "RXOUTCLKSEL": "3'b010",
             "TX8B10BEN": "1'b1" if encoding == "8b10b" else "1'b0",
             "RX8B10BEN": "1'b1" if encoding == "8b10b" else "1'b0"}
    if not tx_buffer:
        ratio = refclk / usr_mhz
        if abs(ratio - 1) < 1e-9:
            ports["TXOUTCLKSEL"] = "3'b011"
        elif abs(ratio - 2) < 1e-9:
            ports["TXOUTCLKSEL"] = "3'b100"
        else:
            raise GtError(f"TX buffer bypass needs TXUSRCLK = reference clock or reference clock / 2 "
                          f"({refclk} MHz against a {usr_mhz:.4f} MHz user clock)")
    return {"line_rate": line_rate, "refclk": refclk, "encoding": encoding, "tx_buffer": tx_buffer,
            "rx_buffer": rx_buffer, "pll_index": k, "pll": p, "internal": internal, "usrclk_mhz": usr_mhz,
            "common": common, "channel": ch, "ports": ports, "notes": notes, "clk_cor": clk_cor, "comma": comma}


def table(res):
    p = res["pll"]
    out = [f"line rate {res['line_rate']} Gb/s from {res['refclk']} MHz: PLL{res['pll_index']} {p['f_pll']:.4f} GHz "
           f"(N1 {p['n1']} x N2 {p['n2']} / M {p['m']}), OUT_DIV {p['d']}, {res['internal']}-bit datapath, user clock "
           f"{res['usrclk_mhz']:.4f} MHz ({1000 / res['usrclk_mhz']:.3f} ns); {p['alternatives']} other exact divider "
           f"setting(s)"]
    for group in ("common", "channel", "ports"):
        out.append(f"{group}: " + ", ".join(f"{k}={v}" for k, v in sorted(res[group].items())))
    out += [f"note: {n}" for n in res["notes"]]
    out.append("left at UNISIM defaults (not derivable from UG482): " + "; ".join(CONFIG["analog_note"]))
    return "\n".join(out)


def _params(d, indent="        "):
    return ",\n".join(f"{indent}.{k}({v})" for k, v in sorted(d.items()))


TX_ALIGN = """
    // TX buffer bypass, single lane (UG482 "Using TX Buffer Bypass in Single-Lane Mode"): DLYSRESET, PHINIT, PHALIGN,
    // DLYEN in turn, each held until its done flag rises. The GT's flags are asynchronous: two flops each.
    reg [1:0] s_rdone = 2'b00, s_dly = 2'b00, s_init = 2'b00, s_al = 2'b00;
    reg       al_q = 1'b0, init_q = 1'b0;
    reg [2:0] txst = 3'd0;
    localparam T_RST = 3'd0, T_DLYS = 3'd1, T_INIT = 3'd2, T_ALIGN = 3'd3, T_DLYEN = 3'd4, T_DONE = 3'd5;
    always @(posedge tx_usrclk) begin
        s_rdone <= {s_rdone[0], txresetdone};
        s_dly   <= {s_dly[0], txdlysresetdone};
        s_init  <= {s_init[0], txphinitdone};
        s_al    <= {s_al[0], txphaligndone};
        al_q    <= s_al[1];
        init_q  <= s_init[1];
        if (!s_rdone[1]) txst <= T_RST;
        else case (txst)
            T_RST:   txst <= T_DLYS;
            T_DLYS:  if (s_dly[1]) txst <= T_INIT;
            T_INIT:  if (s_init[1] && !init_q) txst <= T_ALIGN;
            T_ALIGN: if (s_al[1] && !al_q) txst <= T_DLYEN;
            T_DLYEN: if (s_al[1] && !al_q) txst <= T_DONE;
            default: txst <= T_DONE;
        endcase
    end
    assign tx_ready = (txst == T_DONE);
"""

RX_ALIGN = """
    // RX buffer bypass, single-lane auto mode (UG482 figure 4-36 / 4-37): one RXDLYSRESET pulse of {pulse} user
    // clocks ({pulse_ns:.0f} ns, the limit is 50 ns) 1024 clocks after reset done; RXSYNCDONE then reports alignment.
    reg [1:0]  r_rdone = 2'b00;
    reg [10:0] rxw = 11'd0;
    always @(posedge rx_usrclk) begin
        r_rdone <= {{r_rdone[0], rxresetdone}};
        if (!r_rdone[1]) rxw <= 11'd0; else if (!rxw[10] || rxw[1:0] != 2'd{pulse}) rxw <= rxw + 11'd1;
    end
    wire rxdlysreset = rxw[10] && (rxw[1:0] < 2'd{pulse});
    assign rx_ready = rxsyncdone;
"""


def verilog(name, res):
    k = res["pll_index"]
    raw = res["encoding"] != "8b10b"
    w = res["internal"]
    txb, rxb = res["tx_buffer"], res["rx_buffer"]
    pr = res["ports"]
    L = [f"// Generated by `ofx ip gt` (ofx/ip_gt.py). {res['line_rate']} Gb/s from a {res['refclk']} MHz reference, "
         f"{res['encoding']}, TX buffer {'on' if txb else 'bypassed'}, RX buffer {'on' if rxb else 'bypassed'}.",
         f"// User clock {res['usrclk_mhz']:.4f} MHz. Analog attributes are UNISIM defaults (see `ofx ip gt` output).",
         f"module {name} (",
         "    input  wire        clk,          // free-running clock: reset counter, DRP, PLL lock detector",
         "    input  wire        reset,",
         "    input  wire        refclk_p, refclk_n,",
         "    output wire        txp, txn,",
         "    input  wire        rxp, rxn,",
         "    output wire        tx_usrclk, rx_usrclk,"]
    if raw:
        L += [f"    input  wire [{w - 1}:0] tx_data,      // {'two 10-bit code groups, bit 0 first' if w == 20 else 'two bytes, bit 0 first'}",
              f"    output wire [{w - 1}:0] rx_data,"]
    else:
        L += ["    input  wire [15:0] tx_data,", "    input  wire [1:0]  tx_charisk,", "    output wire [15:0] rx_data,",
              "    output wire [1:0]  rx_charisk, rx_disperr, rx_notintable,"]
    L += ["    output wire        pll_lock, tx_ready, rx_ready, rx_aligned", ");",
          "    wire refclk, pllclk, pllrefclk, txoutclk, rxoutclk, txresetdone, rxresetdone;",
          "    wire txdlysresetdone, txphinitdone, txphaligndone, rxsyncdone, rxphaligndone;",
          "    wire [31:0] rxd;", "    wire [3:0] rxk, rxde, rxnt;",
          "    reg  [7:0] rst_cnt = 8'd0;", "    wire rst = ~rst_cnt[7];",
          "    always @(posedge clk) if (reset) rst_cnt <= 8'd0; else if (rst) rst_cnt <= rst_cnt + 8'd1;", "",
          "    IBUFDS_GTE2 u_refbuf (.I(refclk_p), .IB(refclk_n), .CEB(1'b0), .O(refclk), .ODIV2());", "",
          "    GTPE2_COMMON #(", _params(res["common"]), "    ) u_common (",
          f"        .GTREFCLK0(refclk), .PLL{k}LOCKDETCLK(clk), .PLL{k}LOCKEN(1'b1), .PLL{k}PD(1'b0),",
          f"        .PLL{k}REFCLKSEL(3'b001), .PLL{k}RESET(rst), .PLL{1 - k}PD(1'b1), .PLL{1 - k}RESET(1'b0), .PLL{1 - k}REFCLKSEL(3'b001),",
          f"        .PLL{k}OUTCLK(pllclk), .PLL{k}OUTREFCLK(pllrefclk), .PLL{k}LOCK(pll_lock),",
          "        .BGBYPASSB(1'b1), .BGMONITORENB(1'b1), .BGPDB(1'b1), .BGRCALOVRD(5'b11111), .RCALENB(1'b1)", "    );", "",
          "    BUFG u_txbufg (.I(txoutclk), .O(tx_usrclk));"]
    L.append("    BUFG u_rxbufg (.I(rxoutclk), .O(rx_usrclk));" if not rxb else "    assign rx_usrclk = tx_usrclk;")
    L.append(TX_ALIGN.rstrip("\n") if not txb else "    assign tx_ready = txresetdone;")
    if not rxb:
        pulse = 2 if 2000.0 / res["usrclk_mhz"] < 50 else 1
        L.append(RX_ALIGN.format(pulse=pulse, pulse_ns=pulse * 1000.0 / res["usrclk_mhz"]).rstrip("\n"))
    else:
        L.append("    assign rx_ready = rxresetdone;")
    L += ["", "    GTPE2_CHANNEL #(", _params(res["channel"]), "    ) u_ch (",
          f"        .PLL{k}CLK(pllclk), .PLL{k}REFCLK(pllrefclk), .PLL{1 - k}CLK(1'b0), .PLL{1 - k}REFCLK(1'b0),",
          f"        .TXSYSCLKSEL({pr['TXSYSCLKSEL']}), .RXSYSCLKSEL({pr['RXSYSCLKSEL']}), .TXOUTCLKSEL({pr['TXOUTCLKSEL']}), "
          f".RXOUTCLKSEL({pr['RXOUTCLKSEL']}),",
          "        .LOOPBACK(3'b000),",
          "        .GTTXRESET(~pll_lock), .GTRXRESET(~pll_lock), .TXUSERRDY(pll_lock), .RXUSERRDY(pll_lock),",
          "        .GTRESETSEL(1'b0), .RESETOVRD(1'b0),",
          "        .TXUSRCLK(tx_usrclk), .TXUSRCLK2(tx_usrclk), .RXUSRCLK(rx_usrclk), .RXUSRCLK2(rx_usrclk),",
          f"        .TX8B10BEN({pr['TX8B10BEN']}), .RX8B10BEN({pr['RX8B10BEN']}), .TX8B10BBYPASS(4'b0000),"]
    if raw and w == 20:
        L += ["        .TXCHARISK(4'b0000), .TXCHARDISPMODE({2'b00, tx_data[19], tx_data[9]}),",
              "        .TXCHARDISPVAL({2'b00, tx_data[18], tx_data[8]}), .TXDATA({16'd0, tx_data[17:10], tx_data[7:0]}),"]
    elif raw:
        L += ["        .TXCHARISK(4'b0000), .TXCHARDISPMODE(4'b0000), .TXCHARDISPVAL(4'b0000), .TXDATA({16'd0, tx_data}),"]
    else:
        L += ["        .TXCHARISK({2'b00, tx_charisk}), .TXCHARDISPMODE(4'b0000), .TXCHARDISPVAL(4'b0000),",
              "        .TXDATA({16'd0, tx_data}),"]
    L += ["        .RXDATA(rxd), .RXCHARISK(rxk), .RXDISPERR(rxde), .RXNOTINTABLE(rxnt),",
          f"        .RXCOMMADETEN(1'b{1 if res['comma'] else 0}), .RXMCOMMAALIGNEN(1'b{1 if res['comma'] else 0}), "
          f".RXPCOMMAALIGNEN(1'b{1 if res['comma'] else 0}), .RXBYTEISALIGNED(rx_aligned),"]
    if not txb:
        L += ["        .TXPHDLYRESET(1'b0), .TXDLYBYPASS(1'b0), .TXPHALIGNEN(1'b1), .TXPHDLYPD(1'b0), .TXPHOVRDEN(1'b0),",
              "        .TXDLYOVRDEN(1'b0), .TXDLYSRESET(txst == T_DLYS), .TXPHINIT(txst == T_INIT),",
              "        .TXPHALIGN(txst == T_ALIGN), .TXDLYEN(txst == T_DLYEN), .TXDLYSRESETDONE(txdlysresetdone),",
              "        .TXPHINITDONE(txphinitdone), .TXPHALIGNDONE(txphaligndone),",
              "        .TXSYNCMODE(1'b0), .TXSYNCALLIN(1'b0), .TXSYNCIN(1'b0),"]
    if not rxb:
        L += ["        .RXDLYSRESET(rxdlysreset), .RXPHALIGNDONE(rxphaligndone), .RXSYNCDONE(rxsyncdone),",
              "        .RXSYNCMODE(1'b1), .RXSYNCALLIN(rxphaligndone), .RXSYNCIN(1'b0), .RXDDIEN(1'b1),",
              "        .RXPHDLYRESET(1'b0), .RXPHALIGN(1'b0), .RXPHALIGNEN(1'b0), .RXPHDLYPD(1'b0), .RXPHOVRDEN(1'b0),",
              "        .RXDLYBYPASS(1'b0), .RXDLYEN(1'b0), .RXDLYOVRDEN(1'b0), .RXOUTCLK(rxoutclk),"]
    L += ["        .RXLPMHFHOLD(1'b0), .RXLPMLFHOLD(1'b0), .RXLPMHFOVRDEN(1'b0), .RXLPMLFOVRDEN(1'b0), .RXLPMRESET(1'b0),",
          "        .RXCDRHOLD(1'b0), .RXCDROVRDEN(1'b0), .RXCDRRESET(1'b0), .RXCDRFREQRESET(1'b0), .RXCDRRESETRSV(1'b0),",
          "        .TXRESETDONE(txresetdone), .RXRESETDONE(rxresetdone), .TXOUTCLK(txoutclk),",
          "        .GTPTXP(txp), .GTPTXN(txn), .GTPRXP(rxp), .GTPRXN(rxn),",
          "        .TXPD(2'b00), .RXPD(2'b00), .TXPOLARITY(1'b0), .RXPOLARITY(1'b0),",
          "        .TXDIFFCTRL(4'b1000), .TXMAINCURSOR(7'd0), .TXPOSTCURSOR(5'd0), .TXPRECURSOR(5'd0),",
          "        .TXPRBSSEL(3'b000), .RXPRBSSEL(3'b000), .TXELECIDLE(1'b0), .TXINHIBIT(1'b0),",
          "        .RXBUFRESET(1'b0), .TXPCSRESET(1'b0), .RXPCSRESET(1'b0), .TXPMARESET(1'b0), .RXPMARESET(1'b0),",
          "        .DRPCLK(clk), .DRPEN(1'b0), .DRPWE(1'b0), .DRPADDR(9'd0), .DRPDI(16'd0)", "    );"]
    if raw and w == 20:
        L.append("    assign rx_data = {rxde[1], rxk[1], rxd[15:8], rxde[0], rxk[0], rxd[7:0]};")
    elif raw:
        L.append("    assign rx_data = rxd[15:0];")
    else:
        L += ["    assign rx_data = rxd[15:0];", "    assign rx_charisk = rxk[1:0];", "    assign rx_disperr = rxde[1:0];",
              "    assign rx_notintable = rxnt[1:0];"]
    L.append("endmodule")
    return "\n".join(L) + "\n"


def xdc(res):
    return (f"# {res['line_rate']} Gb/s GTP wrapper; set the MGT pins for your board.\n"
            f"create_clock -name gt_refclk -period {1000.0 / res['refclk']:.3f} [get_ports refclk_p]\n"
            "# The flow derives the user clocks (flow/gt_clocks.py); for Vivado state them on the GT pins:\n"
            f"# create_clock -period {1000.0 / res['usrclk_mhz']:.3f} [get_pins u_ch/TXOUTCLK]\n")


def instance_params(text, prim):
    """parameters of the first instance of prim in a Verilog source, as written"""
    m = re.search(prim + r"\s*#\s*\((.*?)\n\s*\)\s*\w+\s*\(", text, re.S)
    if not m:
        return {}
    return {k: v.strip() for k, v in re.findall(r"\.(\w+)\s*\(([^()]*(?:\([^()]*\))?[^()]*)\)", m.group(1))}


def norm(v):
    v = v.strip().replace("_", "")
    m = re.fullmatch(r"(\d+)'([bhd])([0-9a-fA-F]+)", v)
    if m:
        return ("n", int(m[1]), int(m[3], {"b": 2, "h": 16, "d": 10}[m[2]]))
    if re.fullmatch(r"\d+", v):
        return ("n", None, int(v))
    return ("s", None, v.strip('"').upper())


def same(a, b):
    x, y = norm(a), norm(b)
    return x[0] == y[0] and x[2] == y[2]


def presets():
    return {
        "1000base-x": dict(line_rate=1.25, refclk=125.0, encoding="8b10b", clk_cor="K28.5,D16.2"),
        "1000base-x-ll": dict(line_rate=1.25, refclk=125.0, encoding="raw20", tx_buffer=False, rx_buffer=False),
        "sgmii": dict(line_rate=1.25, refclk=125.0, encoding="8b10b", clk_cor="K28.5,D16.2"),
        "2g5-8b10b": dict(line_rate=2.5, refclk=125.0, encoding="8b10b"),
    }
