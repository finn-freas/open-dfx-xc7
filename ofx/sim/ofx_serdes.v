`timescale 1ns/1ps

module ofx_oserdes_core (clk, clkdiv, rst, oce, tce, d, t, oq, tq, tbad);
    parameter NAME = "OSERDESE2";
    parameter DDR = 0;
    parameter integer W = 4;
    parameter integer TQM = 0;
    parameter integer LAT = 1;
    parameter INIT_OQ = 1'b0;
    parameter INIT_TQ = 1'b0;
    parameter SRVAL_OQ = 1'b0;
    parameter SRVAL_TQ = 1'b0;
    input clk, clkdiv, rst, oce, tce;
    input [3:0] t;
    input [7:0] d;
    output reg oq = INIT_OQ;
    output reg tq = INIT_TQ;
    output reg tbad = 1'b0;
    reg [7:0] qw [0:3];
    reg [3:0] qt [0:3];
    real qtime [0:3];
    integer qc [0:3];
    reg [3:0] qv = 4'd0;
    reg [7:0] sr = 8'd0;
    reg [3:0] tsr = 4'd0;
    reg active = 1'b0;
    integer slot = 0, wi = 0, i;
    real tclk = 0.0, tclk_last = -1.0, tdiv_last = -1.0, bits;
    reg rst_seen = 1'b0, w_rstx = 1'b0, w_pre = 1'b0, w_ratio = 1'b0, w_tce = 1'b0;
    initial for (i = 0; i < 4; i = i + 1) begin qw[i] = 8'd0; qt[i] = 4'd0; qtime[i] = 0.0; qc[i] = 0; end
    always @(posedge clkdiv)
        if ($realtime > 0.0) begin
            if (rst === 1'b1) rst_seen = 1'b1;
            if (rst === 1'b0) begin
                if (!rst_seen && !w_pre) begin
                    w_pre = 1'b1;
                    $display("WARNING: %0s %m: a word is taken with no RST pulse seen (the guide requires a reset before use)", NAME);
                end
                if (oce === 1'b0) begin
                    $display("ERROR: %0s %m: OCE low (output register clock enable) is not modelled", NAME);
                    $finish;
                end
                if (TQM != 0 && tce === 1'b0) begin
                    tbad = 1'b1;
                    if (!w_tce) begin
                        w_tce = 1'b1;
                        $display("WARNING: %0s %m: TCE low: the held tristate register is not modelled, TQ is x", NAME);
                    end
                end
                qw[wi] = d;
                qt[wi] = t;
                qtime[wi] = $realtime;
                qc[wi] = 0;
                qv[wi] = 1'b1;
                wi = (wi + 1) % 4;
                if (tdiv_last >= 0.0 && tclk > 0.0 && !w_ratio) begin
                    bits = ($realtime - tdiv_last) / (DDR ? tclk / 2.0 : tclk);
                    if (bits < W - 0.02 || bits > W + 0.02) begin
                        w_ratio = 1'b1;
                        $display("WARNING: %0s %m: CLKDIV period is %0.3f bit times, DATA_WIDTH is %0d", NAME, bits, W);
                    end
                end
            end
            tdiv_last = $realtime;
        end
    always @(clk) if ($realtime > 0.0) begin
        if (clk === 1'b1) begin
            if (tclk_last >= 0.0) tclk = $realtime - tclk_last;
            tclk_last = $realtime;
        end
        if (rst !== 1'b0) begin
            oq <= SRVAL_OQ;
            if (TQM != 0) tq <= SRVAL_TQ;
            active = 1'b0;
            qv = 4'd0;
        end else begin
            if (clk === 1'b1)
                for (i = 0; i < 4; i = i + 1)
                    if (qv[i] && $realtime > qtime[i]) begin
                        qc[i] = qc[i] + 1;
                        if (qc[i] == LAT) begin
                            active = 1'b1;
                            slot = 0;
                            sr = qw[i];
                            tsr = qt[i];
                            qv[i] = 1'b0;
                            if (TQM == 1) tq <= tsr[0];
                        end
                    end
            if (active && (clk === 1'b1 || DDR)) begin
                oq <= sr[slot];
                if (TQM == 2) tq <= tsr[slot];
                slot = slot + 1;
                if (slot == W) active = 1'b0;
            end
        end
    end
    always @(rst)
        if (rst !== 1'b0) begin
            if (rst === 1'b1) rst_seen = 1'b1;
            else if ($realtime > 0.0 && !w_rstx) begin
                w_rstx = 1'b1;
                $display("WARNING: %0s %m: RST is x, the cell is held in reset", NAME);
            end
            oq <= SRVAL_OQ;
            if (TQM != 0) tq <= SRVAL_TQ;
            active = 1'b0;
            qv = 4'd0;
        end
    always @(t)
        if (TQM == 0) tq = t[0];
endmodule

module OSERDESE2(OFB, OQ, SHIFTOUT1, SHIFTOUT2, TBYTEOUT, TFB, TQ, CLK, CLKDIV, D1, D2, D3, D4, D5, D6, D7, D8, OCE, RST,
                 SHIFTIN1, SHIFTIN2, T1, T2, T3, T4, TBYTEIN, TCE);
    parameter DATA_RATE_OQ = "DDR";
    parameter DATA_RATE_TQ = "DDR";
    parameter integer DATA_WIDTH = 4;
    parameter [0:0] INIT_OQ = 1'b0;
    parameter [0:0] INIT_TQ = 1'b0;
    parameter [0:0] IS_CLKDIV_INVERTED = 1'b0;
    parameter [0:0] IS_CLK_INVERTED = 1'b0;
    parameter [0:0] IS_D1_INVERTED = 1'b0;
    parameter [0:0] IS_D2_INVERTED = 1'b0;
    parameter [0:0] IS_D3_INVERTED = 1'b0;
    parameter [0:0] IS_D4_INVERTED = 1'b0;
    parameter [0:0] IS_D5_INVERTED = 1'b0;
    parameter [0:0] IS_D6_INVERTED = 1'b0;
    parameter [0:0] IS_D7_INVERTED = 1'b0;
    parameter [0:0] IS_D8_INVERTED = 1'b0;
    parameter [0:0] IS_T1_INVERTED = 1'b0;
    parameter [0:0] IS_T2_INVERTED = 1'b0;
    parameter [0:0] IS_T3_INVERTED = 1'b0;
    parameter [0:0] IS_T4_INVERTED = 1'b0;
    parameter SERDES_MODE = "MASTER";
    parameter [0:0] SRVAL_OQ = 1'b0;
    parameter [0:0] SRVAL_TQ = 1'b0;
    parameter TBYTE_CTL = "FALSE";
    parameter TBYTE_SRC = "FALSE";
    parameter integer TRISTATE_WIDTH = 4;
    output OFB;
    output OQ;
    output SHIFTOUT1;
    output SHIFTOUT2;
    output TBYTEOUT;
    output TFB;
    output TQ;
    input CLK;
    input CLKDIV;
    input D1;
    input D2;
    input D3;
    input D4;
    input D5;
    input D6;
    input D7;
    input D8;
    input OCE;
    input RST;
    input SHIFTIN1;
    input SHIFTIN2;
    input T1;
    input T2;
    input T3;
    input T4;
    input TBYTEIN;
    input TCE;
    localparam DDR = DATA_RATE_OQ == "DDR";
    localparam integer TQM = DATA_RATE_TQ == "BUF" ? 0 : (DATA_RATE_TQ == "DDR" && TRISTATE_WIDTH == 4) ? 2 : 1;
    localparam integer LAT = DDR ? DATA_WIDTH / 2 : DATA_WIDTH - 1;
    ofx_choice #(.NAME("OSERDESE2"), .PARAM("DATA_RATE_OQ"), .V(DATA_RATE_OQ), .A("SDR"), .B("DDR"), .ALLOWED("SDR or DDR")) c_oq ();
    ofx_choice #(.NAME("OSERDESE2"), .PARAM("DATA_RATE_TQ"), .V(DATA_RATE_TQ), .A("BUF"), .B("SDR"), .C("DDR"), .ALLOWED("BUF, SDR or DDR")) c_tq ();
    ofx_refuse #(.NAME("OSERDESE2"), .WHAT("SERDES_MODE \"SLAVE\" (cascade) is not modelled"), .BAD(SERDES_MODE != "MASTER")) r_sm ();
    ofx_refuse #(.NAME("OSERDESE2"), .WHAT("DATA_WIDTH is not modelled (SDR 2 to 8, DDR 4, 6, 8; 10 and 14 need the cascade)"),
                 .BAD(DDR ? !(DATA_WIDTH == 4 || DATA_WIDTH == 6 || DATA_WIDTH == 8) : (DATA_WIDTH < 2 || DATA_WIDTH > 8))) r_w ();
    ofx_refuse #(.NAME("OSERDESE2"), .WHAT("TBYTE_CTL / TBYTE_SRC TRUE (byte-group tristate) is not modelled"),
                 .BAD(TBYTE_CTL != "FALSE" || TBYTE_SRC != "FALSE")) r_tb ();
    ofx_refuse #(.NAME("OSERDESE2"), .WHAT("TRISTATE_WIDTH other than 1 or 4 is not modelled"),
                 .BAD(TRISTATE_WIDTH != 1 && TRISTATE_WIDTH != 4)) r_tw ();
    ofx_refuse #(.NAME("OSERDESE2"), .WHAT("TRISTATE_WIDTH 4 is documented only with DATA_RATE_OQ DDR, DATA_RATE_TQ DDR and DATA_WIDTH 4"),
                 .BAD(TRISTATE_WIDTH == 4 && !(DATA_RATE_OQ == "DDR" && DATA_RATE_TQ == "DDR" && DATA_WIDTH == 4))) r_tw4 ();
    wire [7:0] d = {D8 ^ IS_D8_INVERTED, D7 ^ IS_D7_INVERTED, D6 ^ IS_D6_INVERTED, D5 ^ IS_D5_INVERTED,
                    D4 ^ IS_D4_INVERTED, D3 ^ IS_D3_INVERTED, D2 ^ IS_D2_INVERTED, D1 ^ IS_D1_INVERTED};
    wire [3:0] t = {T4 ^ IS_T4_INVERTED, T3 ^ IS_T3_INVERTED, T2 ^ IS_T2_INVERTED, T1 ^ IS_T1_INVERTED};
    wire oce = OCE === 1'bz ? 1'b1 : OCE;
    wire tce = TCE === 1'bz ? 1'b1 : TCE;
    wire rst = RST === 1'bz ? 1'b0 : RST;
    wire tq_c, tbad;
    initial begin
        $display("NOTE: OSERDESE2 %m: serial output starts %0d CLK cycles after the CLKDIV edge (UG471 table 3-11); the guide allows one cycle of variation when the CLK and CLKDIV edges are aligned", LAT);
        if (TQM == 2)
            $display("NOTE: OSERDESE2 %m: TRISTATE_WIDTH 4: T1 to T4 are serialised like D1 to D4, the timing of TQ against OQ is not verified");
        #0.001;
        if (OCE === 1'bz) $display("WARNING: OSERDESE2 %m: OCE is not connected, counted as high");
        if (TQM != 0 && TCE === 1'bz) $display("WARNING: OSERDESE2 %m: TCE is not connected, counted as high");
    end
    ofx_oserdes_core #(.DDR(DDR), .W(DATA_WIDTH), .TQM(TQM), .LAT(LAT), .INIT_OQ(INIT_OQ), .INIT_TQ(INIT_TQ),
                       .SRVAL_OQ(SRVAL_OQ), .SRVAL_TQ(SRVAL_TQ)) core (
        .clk(CLK ^ IS_CLK_INVERTED), .clkdiv(CLKDIV ^ IS_CLKDIV_INVERTED), .rst(rst), .oce(oce), .tce(tce), .d(d),
        .t(t), .oq(OQ), .tq(tq_c), .tbad(tbad));
    assign TQ = tbad ? 1'bx : tq_c;
    assign OFB = OQ;
    assign TFB = TQ;
    assign SHIFTOUT1 = 1'b0;
    assign SHIFTOUT2 = 1'b0;
    assign TBYTEOUT = 1'b0;
endmodule

module ofx_iserdes_core (clk, clkb, clkdiv, rst, ce1, ce2, numce, bitslip, d, q);
    parameter DDR = 0;
    parameter integer W = 4;
    input clk, clkb, clkdiv, rst, ce1, ce2, bitslip, d;
    input numce;
    output reg [7:0] q = 8'd0;
    reg [15:0] hist = 16'd0;
    reg [15:0] hprev = 16'd0;
    reg [15:0] pq = 16'd0;
    real tupd = -1.0;
    real tclk = 0.0, tclk_last = -1.0, tdiv_last = -1.0, bits;
    integer nslip = 0, se, k, j;
    reg [7:0] nw;
    reg bs_prev = 1'b0, w_rstx = 1'b0, w_bsx = 1'b0, w_bs2 = 1'b0, w_ratio = 1'b0;
    always @(posedge clk) if ($realtime > 0.0) begin
        hprev = hist; tupd = $realtime; hist = {hist[14:0], d};
        if (tclk_last >= 0.0) tclk = $realtime - tclk_last;
        tclk_last = $realtime;
    end
    always @(posedge clkb) if (DDR && $realtime > 0.0) begin hprev = hist; tupd = $realtime; hist = {hist[14:0], d}; end
    always @(clk or clkb)
        if ($realtime > 0.0) begin
            #0.002;
            if (clkb !== ~clk) begin
                $display("ERROR: ISERDESE2 %m: CLKB is not the inverse of CLK at %0t (UG471: connect CLKB to the inverted CLK)", $time);
                $finish;
            end
        end
    always @(rst)
        if (rst !== 1'b0) begin
            if (rst !== 1'b1 && $realtime > 0.0 && !w_rstx) begin
                w_rstx = 1'b1;
                $display("WARNING: ISERDESE2 %m: RST is x, the cell is held in reset");
            end
            q <= 8'd0;
            pq = 16'd0;
            nslip = 0;
            bs_prev = 1'b0;
        end
    always @(posedge clkdiv) if ($realtime > 0.0 && rst !== 1'b0) tdiv_last = $realtime;
    always @(posedge clkdiv)
        if ($realtime > 0.0 && rst === 1'b0) begin
            if (ce1 === 1'b0 || (numce && ce2 === 1'b0)) begin
                $display("ERROR: ISERDESE2 %m: CE1 / CE2 low (input register clock enable) is not modelled");
                $finish;
            end
            if (bitslip !== 1'b0 && bitslip !== 1'b1 && !w_bsx) begin
                w_bsx = 1'b1;
                $display("WARNING: ISERDESE2 %m: BITSLIP is x, taken as low");
            end
            se = DDR ? ((nslip % 2) ? nslip - 2 : nslip) : nslip;
            se = ((se % W) + W) % W;
            k = (W - se) % W;
            nw = 8'd0;
            for (j = 0; j < W; j = j + 1)
                nw[j] = pq[k + j];
            q <= nw;
            pq = ($realtime == tupd ? hprev : hist);
            if (bitslip === 1'b1) begin
                if (bs_prev && !w_bs2) begin
                    w_bs2 = 1'b1;
                    $display("WARNING: ISERDESE2 %m: BITSLIP is high on two consecutive CLKDIV edges (not allowed)");
                end
                nslip = (nslip + 1) % W;
            end
            bs_prev = bitslip === 1'b1;
            if (tdiv_last >= 0.0 && tclk > 0.0 && !w_ratio) begin
                bits = ($realtime - tdiv_last) / (DDR ? tclk / 2.0 : tclk);
                if (bits < W - 0.02 || bits > W + 0.02) begin
                    w_ratio = 1'b1;
                    $display("WARNING: ISERDESE2 %m: CLKDIV period is %0.3f bit times, DATA_WIDTH is %0d", bits, W);
                end
            end
            tdiv_last = $realtime;
        end
endmodule

module ISERDESE2(O, Q1, Q2, Q3, Q4, Q5, Q6, Q7, Q8, SHIFTOUT1, SHIFTOUT2, BITSLIP, CE1, CE2, CLK, CLKB, CLKDIV, CLKDIVP,
                 D, DDLY, DYNCLKDIVSEL, DYNCLKSEL, OCLK, OCLKB, OFB, RST, SHIFTIN1, SHIFTIN2);
    parameter DATA_RATE = "DDR";
    parameter integer DATA_WIDTH = 4;
    parameter DYN_CLKDIV_INV_EN = "FALSE";
    parameter DYN_CLK_INV_EN = "FALSE";
    parameter [0:0] INIT_Q1 = 1'b0;
    parameter [0:0] INIT_Q2 = 1'b0;
    parameter [0:0] INIT_Q3 = 1'b0;
    parameter [0:0] INIT_Q4 = 1'b0;
    parameter INTERFACE_TYPE = "MEMORY";
    parameter IOBDELAY = "NONE";
    parameter [0:0] IS_CLKB_INVERTED = 1'b0;
    parameter [0:0] IS_CLKDIVP_INVERTED = 1'b0;
    parameter [0:0] IS_CLKDIV_INVERTED = 1'b0;
    parameter [0:0] IS_CLK_INVERTED = 1'b0;
    parameter [0:0] IS_D_INVERTED = 1'b0;
    parameter [0:0] IS_OCLKB_INVERTED = 1'b0;
    parameter [0:0] IS_OCLK_INVERTED = 1'b0;
    parameter integer NUM_CE = 2;
    parameter OFB_USED = "FALSE";
    parameter SERDES_MODE = "MASTER";
    parameter [0:0] SRVAL_Q1 = 1'b0;
    parameter [0:0] SRVAL_Q2 = 1'b0;
    parameter [0:0] SRVAL_Q3 = 1'b0;
    parameter [0:0] SRVAL_Q4 = 1'b0;
    output O;
    output Q1;
    output Q2;
    output Q3;
    output Q4;
    output Q5;
    output Q6;
    output Q7;
    output Q8;
    output SHIFTOUT1;
    output SHIFTOUT2;
    input BITSLIP;
    input CE1;
    input CE2;
    input CLK;
    input CLKB;
    input CLKDIV;
    input CLKDIVP;
    input D;
    input DDLY;
    input DYNCLKDIVSEL;
    input DYNCLKSEL;
    input OCLK;
    input OCLKB;
    input OFB;
    input RST;
    input SHIFTIN1;
    input SHIFTIN2;
    localparam DDR = DATA_RATE == "DDR";
    ofx_choice #(.NAME("ISERDESE2"), .PARAM("DATA_RATE"), .V(DATA_RATE), .A("SDR"), .B("DDR"), .ALLOWED("SDR or DDR")) c_dr ();
    ofx_refuse #(.NAME("ISERDESE2"), .WHAT({"INTERFACE_TYPE \"", INTERFACE_TYPE, "\" is not modelled (NETWORKING only)"}),
                 .BAD(INTERFACE_TYPE != "NETWORKING")) r_it ();
    ofx_refuse #(.NAME("ISERDESE2"), .WHAT("SERDES_MODE \"SLAVE\" (cascade) is not modelled"), .BAD(SERDES_MODE != "MASTER")) r_sm ();
    ofx_refuse #(.NAME("ISERDESE2"), .WHAT("DATA_WIDTH is not modelled (SDR 2 to 8, DDR 4, 6, 8; 10 and 14 need the cascade)"),
                 .BAD(DDR ? !(DATA_WIDTH == 4 || DATA_WIDTH == 6 || DATA_WIDTH == 8) : (DATA_WIDTH < 2 || DATA_WIDTH > 8))) r_w ();
    ofx_choice #(.NAME("ISERDESE2"), .PARAM("IOBDELAY"), .V(IOBDELAY), .A("NONE"), .B("IFD"), .C("IBUF"), .D("BOTH"), .ALLOWED("NONE, IFD, IBUF or BOTH")) c_io ();
    ofx_refuse #(.NAME("ISERDESE2"), .WHAT("OFB_USED TRUE (OFB path) is not modelled"), .BAD(OFB_USED != "FALSE")) r_ofb ();
    ofx_refuse #(.NAME("ISERDESE2"), .WHAT("DYN_CLK_INV_EN / DYN_CLKDIV_INV_EN TRUE (dynamic clock inversion) is not modelled"),
                 .BAD(DYN_CLK_INV_EN != "FALSE" || DYN_CLKDIV_INV_EN != "FALSE")) r_dy ();
    ofx_refuse #(.NAME("ISERDESE2"), .WHAT("NUM_CE must be 1 or 2"), .BAD(NUM_CE != 1 && NUM_CE != 2)) r_nc ();
    ofx_refuse #(.NAME("ISERDESE2"), .WHAT("INIT_Q* / SRVAL_Q* other than 0 are not modelled"),
                 .BAD({INIT_Q1, INIT_Q2, INIT_Q3, INIT_Q4, SRVAL_Q1, SRVAL_Q2, SRVAL_Q3, SRVAL_Q4} != 8'd0)) r_iv ();
    ofx_refuse #(.NAME("ISERDESE2"), .WHAT("IS_D_INVERTED 1 with IOBDELAY other than NONE (the inversion of DDLY is not documented)"),
                 .BAD(IS_D_INVERTED == 1'b1 && IOBDELAY != "NONE")) r_di ();
    initial $display("NOTE: ISERDESE2 %m: latency is two CLKDIV cycles (UG471 ISERDESE2 Latencies); the sample alignment at coincident CLK / CLKDIV edges (newest sample before the CLKDIV edge is Q1) is the model's own choice, not verified");
    wire dd = D ^ IS_D_INVERTED;
    wire dl = DDLY ^ IS_D_INVERTED;
    wire dreg = (IOBDELAY == "IFD" || IOBDELAY == "BOTH") ? dl : dd;
    assign O = (IOBDELAY == "IBUF" || IOBDELAY == "BOTH") ? dl : dd;
    wire ce1 = CE1 === 1'bz ? 1'b1 : CE1;
    wire ce2 = CE2 === 1'bz ? 1'b1 : CE2;
    wire rst = RST === 1'bz ? 1'b0 : RST;
    wire bitslip = BITSLIP === 1'bz ? 1'b0 : BITSLIP;
    wire [7:0] q;
    ofx_iserdes_core #(.DDR(DDR), .W(DATA_WIDTH)) core (
        .clk(CLK ^ IS_CLK_INVERTED), .clkb(CLKB ^ IS_CLKB_INVERTED), .clkdiv(CLKDIV ^ IS_CLKDIV_INVERTED), .rst(rst),
        .ce1(ce1), .ce2(ce2), .numce(NUM_CE == 2), .bitslip(bitslip), .d(dreg), .q(q));
    assign {Q8, Q7, Q6, Q5, Q4, Q3, Q2, Q1} = q;
    assign SHIFTOUT1 = 1'b0;
    assign SHIFTOUT2 = 1'b0;
endmodule
