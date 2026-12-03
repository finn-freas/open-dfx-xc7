module gtp_1000x_ll (
    input  wire       clk,
    input  wire       refclk_p,
    input  wire       refclk_n,
    output wire       txp,
    output wire       txn,
    input  wire       rxp,
    input  wire       rxn,
    output wire [3:0] led
);
    wire refclk, pll0clk, pll0refclk, pll0lock, txoutclk, txusrclk, rxusrclk;
    wire txresetdone, rxresetdone, rxbyteisaligned;
    wire [31:0] rxdata;
    wire [3:0] rxcharisk, rxdisperr, rxnotintable;
    reg  [7:0] rst_cnt = 8'd0;
    wire rst = ~rst_cnt[7];
    always @(posedge clk) if (rst) rst_cnt <= rst_cnt + 8'd1;

    IBUFDS_GTE2 u_refbuf (.I(refclk_p), .IB(refclk_n), .CEB(1'b0), .O(refclk), .ODIV2());

    GTPE2_COMMON #(
        .PLL0_FBDIV(4),
        .PLL0_FBDIV_45(5),
        .PLL0_REFCLK_DIV(1)
    ) u_common (
        .GTREFCLK0(refclk), .PLL0LOCKDETCLK(clk), .PLL0LOCKEN(1'b1), .PLL0PD(1'b0),
        .PLL0REFCLKSEL(3'b001), .PLL0RESET(rst), .PLL1PD(1'b1), .PLL1RESET(1'b0), .PLL1REFCLKSEL(3'b001),
        .PLL0OUTCLK(pll0clk), .PLL0OUTREFCLK(pll0refclk), .PLL0LOCK(pll0lock),
        .BGBYPASSB(1'b1), .BGMONITORENB(1'b1), .BGPDB(1'b1), .BGRCALOVRD(5'b11111), .RCALENB(1'b1)
    );

    BUFG u_txbufg (.I(txoutclk), .O(txusrclk));

    wire rxoutclk, txphaligndone, rxphaligndone, txdlysresetdone, txphinitdone, rxsyncdone;
    BUFG u_rxbufg (.I(rxoutclk), .O(rxusrclk));

    localparam [9:0] K28_5_N = 10'h17C, D16_2_P = 10'h289;
    wire [19:0] txcg = {D16_2_P, K28_5_N};
    wire [19:0] rxcg = {rxdisperr[1], rxcharisk[1], rxdata[15:8], rxdisperr[0], rxcharisk[0], rxdata[7:0]};

    reg [1:0] s_rdone = 2'b00, s_dly = 2'b00, s_init = 2'b00, s_al = 2'b00;
    reg       al_q = 1'b0, init_q = 1'b0;
    reg [2:0] txst = 3'd0;
    localparam T_RST = 3'd0, T_DLYS = 3'd1, T_INIT = 3'd2, T_ALIGN = 3'd3, T_DLYEN = 3'd4, T_DONE = 3'd5;
    always @(posedge txusrclk) begin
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
    wire txaligned = (txst == T_DONE);

    reg [1:0]  r_rdone = 2'b00;
    reg [10:0] rxw = 11'd0;
    always @(posedge rxusrclk) begin
        r_rdone <= {r_rdone[0], rxresetdone};
        if (!r_rdone[1]) rxw <= 11'd0; else if (!rxw[10] || rxw[1:0] != 2'd2) rxw <= rxw + 11'd1;
    end
    wire rxdlysreset = rxw[10] && (rxw[1:0] < 2'd2);

    GTPE2_CHANNEL #(
        .ALIGN_COMMA_DOUBLE("FALSE"),
        .ALIGN_COMMA_ENABLE(10'b0001111111),
        .ALIGN_COMMA_WORD(1),
        .ALIGN_MCOMMA_DET("TRUE"),
        .ALIGN_MCOMMA_VALUE(10'b1010000011),
        .ALIGN_PCOMMA_DET("TRUE"),
        .ALIGN_PCOMMA_VALUE(10'b0101111100),
        .CLK_CORRECT_USE("FALSE"),
        .RXBUF_EN("FALSE"),
        .RXOUT_DIV(4),
        .RXSYNC_MULTILANE(1'b0),
        .RXSYNC_OVRD(1'b0),
        .RXSYNC_SKIP_DA(1'b0),
        .RX_CLK25_DIV(5),
        .RX_DATA_WIDTH(20),
        .RX_XCLK_SEL("RXUSR"),
        .TXBUF_EN("FALSE"),
        .TXOUT_DIV(4),
        .TXSYNC_OVRD(1'b1),
        .TX_CLK25_DIV(5),
        .TX_DATA_WIDTH(20),
        .TX_XCLK_SEL("TXUSR")
    ) u_ch (
        .TX8B10BEN(1'b0), .RX8B10BEN(1'b0), .TXCHARISK(4'b0000), .TX8B10BBYPASS(4'b0000),
        .TXCHARDISPMODE({2'b00, txcg[19], txcg[9]}), .TXCHARDISPVAL({2'b00, txcg[18], txcg[8]}),
        .TXDATA({16'd0, txcg[17:10], txcg[7:0]}),
        .TXPHDLYRESET(1'b0), .TXDLYBYPASS(1'b0), .TXPHALIGNEN(1'b1), .TXPHDLYPD(1'b0), .TXPHOVRDEN(1'b0),
        .TXDLYOVRDEN(1'b0),
        .TXDLYSRESET(txst == T_DLYS), .TXPHINIT(txst == T_INIT), .TXPHALIGN(txst == T_ALIGN),
        .TXDLYEN(txst == T_DLYEN),
        .TXDLYSRESETDONE(txdlysresetdone), .TXPHINITDONE(txphinitdone), .TXPHALIGNDONE(txphaligndone),
        .TXSYNCMODE(1'b0), .TXSYNCALLIN(1'b0), .TXSYNCIN(1'b0),
        .RXDLYSRESET(rxdlysreset), .RXPHALIGNDONE(rxphaligndone), .RXSYNCDONE(rxsyncdone),
        .RXSYNCMODE(1'b1), .RXSYNCALLIN(rxphaligndone), .RXSYNCIN(1'b0), .RXDDIEN(1'b1),
        .RXPHDLYRESET(1'b0), .RXPHALIGN(1'b0), .RXPHALIGNEN(1'b0), .RXPHDLYPD(1'b0), .RXPHOVRDEN(1'b0),
        .RXDLYBYPASS(1'b0), .RXDLYEN(1'b0), .RXDLYOVRDEN(1'b0),
        .RXOUTCLK(rxoutclk),
        .PLL0CLK(pll0clk), .PLL0REFCLK(pll0refclk), .PLL1CLK(1'b0), .PLL1REFCLK(1'b0),
        .TXSYSCLKSEL(2'b00), .RXSYSCLKSEL(2'b00), .TXOUTCLKSEL(3'b100), .RXOUTCLKSEL(3'b010),
        .LOOPBACK(3'b000),
        .GTTXRESET(~pll0lock), .GTRXRESET(~pll0lock), .TXUSERRDY(pll0lock), .RXUSERRDY(pll0lock),
        .GTRESETSEL(1'b0), .RESETOVRD(1'b0),
        .TXUSRCLK(txusrclk), .TXUSRCLK2(txusrclk), .RXUSRCLK(rxusrclk), .RXUSRCLK2(rxusrclk),
        .RXDATA(rxdata), .RXCHARISK(rxcharisk), .RXDISPERR(rxdisperr), .RXNOTINTABLE(rxnotintable),
        .RXCOMMADETEN(1'b1), .RXMCOMMAALIGNEN(1'b1), .RXPCOMMAALIGNEN(1'b1), .RXBYTEISALIGNED(rxbyteisaligned),
        .RXLPMHFHOLD(1'b0), .RXLPMLFHOLD(1'b0), .RXLPMHFOVRDEN(1'b0), .RXLPMLFOVRDEN(1'b0), .RXLPMRESET(1'b0),
        .RXCDRHOLD(1'b0), .RXCDROVRDEN(1'b0), .RXCDRRESET(1'b0), .RXCDRFREQRESET(1'b0), .RXCDRRESETRSV(1'b0),
        .TXRESETDONE(txresetdone), .RXRESETDONE(rxresetdone), .TXOUTCLK(txoutclk),
        .GTPTXP(txp), .GTPTXN(txn), .GTPRXP(rxp), .GTPRXN(rxn),
        .TXPD(2'b00), .RXPD(2'b00), .TXPOLARITY(1'b0), .RXPOLARITY(1'b0),
        .TXDIFFCTRL(4'b1000), .TXMAINCURSOR(7'd0), .TXPOSTCURSOR(5'd0), .TXPRECURSOR(5'd0),
        .TXPRBSSEL(3'b000), .RXPRBSSEL(3'b000), .TXELECIDLE(1'b0), .TXINHIBIT(1'b0),
        .RXBUFRESET(1'b0), .TXPCSRESET(1'b0), .RXPCSRESET(1'b0), .TXPMARESET(1'b0), .RXPMARESET(1'b0),
        .DRPCLK(clk), .DRPEN(1'b0), .DRPWE(1'b0), .DRPADDR(9'd0), .DRPDI(16'd0)
    );

    reg err = 1'b0;
    always @(posedge rxusrclk) begin
        if (!rxresetdone || !rxbyteisaligned) err <= 1'b0;
        else if (rxcg != txcg && rxcg != ~txcg) err <= 1'b1;
    end
    assign led = {pll0lock, txaligned & rxsyncdone, rxbyteisaligned, err};
endmodule
