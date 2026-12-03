module gtp_1000x (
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

    assign rxusrclk = txusrclk;

    GTPE2_CHANNEL #(
        .ALIGN_COMMA_DOUBLE("FALSE"),
        .ALIGN_COMMA_ENABLE(10'b0001111111),
        .ALIGN_COMMA_WORD(1),
        .ALIGN_MCOMMA_DET("TRUE"),
        .ALIGN_MCOMMA_VALUE(10'b1010000011),
        .ALIGN_PCOMMA_DET("TRUE"),
        .ALIGN_PCOMMA_VALUE(10'b0101111100),
        .CLK_CORRECT_USE("TRUE"),
        .CLK_COR_KEEP_IDLE("FALSE"),
        .CLK_COR_MAX_LAT(10),
        .CLK_COR_MIN_LAT(8),
        .CLK_COR_SEQ_1_1(10'b0110111100),
        .CLK_COR_SEQ_1_2(10'b0001010000),
        .CLK_COR_SEQ_1_ENABLE(4'b0011),
        .CLK_COR_SEQ_2_USE("FALSE"),
        .CLK_COR_SEQ_LEN(2),
        .DEC_MCOMMA_DETECT("TRUE"),
        .DEC_PCOMMA_DETECT("TRUE"),
        .DEC_VALID_COMMA_ONLY("FALSE"),
        .RXBUF_EN("TRUE"),
        .RXOUT_DIV(4),
        .RX_CLK25_DIV(5),
        .RX_DATA_WIDTH(20),
        .RX_XCLK_SEL("RXREC"),
        .TXBUF_EN("TRUE"),
        .TXOUT_DIV(4),
        .TX_CLK25_DIV(5),
        .TX_DATA_WIDTH(20),
        .TX_XCLK_SEL("TXOUT")
    ) u_ch (
        .TX8B10BEN(1'b1), .RX8B10BEN(1'b1), .TXCHARISK(4'b0001), .TX8B10BBYPASS(4'b0000),
        .TXCHARDISPMODE(4'b0000), .TXCHARDISPVAL(4'b0000), .TXDATA(32'h000050BC),
        .PLL0CLK(pll0clk), .PLL0REFCLK(pll0refclk), .PLL1CLK(1'b0), .PLL1REFCLK(1'b0),
        .TXSYSCLKSEL(2'b00), .RXSYSCLKSEL(2'b00), .TXOUTCLKSEL(3'b010), .RXOUTCLKSEL(3'b010),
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
        else if (|rxdisperr[1:0] || |rxnotintable[1:0]) err <= 1'b1;
        else if (rxdata[15:0] != 16'h50BC || rxcharisk[1:0] != 2'b01) err <= 1'b1;
    end
    assign led = {pll0lock, txresetdone & rxresetdone, rxbyteisaligned, err};
endmodule
