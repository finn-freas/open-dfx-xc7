`timescale 1ns/1ps

module ofx_refuse;
    parameter NAME = "cell";
    parameter WHAT = "";
    parameter BAD = 0;
    initial
        if (BAD) begin
            $display("ERROR: %0s %m: %0s", NAME, WHAT);
            $finish;
        end
endmodule

module ofx_fifo_core (wrclk, rdclk, wren, rden, rst, din, dout, empty, aempty, full, afull, rdcount, wrcount, rderr, wrerr);
    parameter NAME = "FIFO";
    parameter WORD = 36;
    parameter DEPTH = 512;
    parameter SYN = 0;
    parameter FWFT = 0;
    parameter AEOFF = 128;
    parameter AFOFF = 128;
    input wrclk, rdclk, wren, rden, rst;
    input [71:0] din;
    output reg [71:0] dout = 72'd0;
    output reg empty = 1'b1, aempty = 1'b1, full = 1'b0, afull = 1'b0, rderr = 1'b0, wrerr = 1'b0;
    output reg [12:0] rdcount = 13'd0, wrcount = 13'd0;

    reg [71:0] mem [0:DEPTH-1];
    integer wp = 0, rp = 0;
    integer wp_s1 = 0, wp_s2 = 0, rp_s1 = 0, rp_s2 = 0;
    integer cnt, vis;
    reg wr_ok, rd_ok, pop, fetch;
    reg ov = 1'b0, iempty = 1'b1, aempty_p = 1'b1, afull_p = 1'b0;
    reg prev_rst = 1'b0, rst_done = 1'b0;
    integer wcyc = 0, rcyc = 0;
    reg [7:0] wmask = 8'd0;
    localparam integer TWO = 2 * DEPTH;

    function integer diff(input integer a, input integer b);
        diff = (a - b + TWO) % TWO;
    endfunction

    task warn(input integer which, input [8*100:1] what);
        if (!wmask[which]) begin
            wmask[which] = 1'b1;
            $display("WARNING: %0s %m: %0s at %0t", NAME, what, $time);
        end
    endtask

    task rst_edge(input isw, input act);
        begin
            if (rst === 1'b1) begin
                if (isw) wcyc = wcyc + 1;
                else rcyc = rcyc + 1;
            end else warn(0, "RST is x, the FIFO is held in reset");
            if (act) warn(1, "WREN or RDEN is high while RST is high");
        end
    endtask

    task pre_edge(input act);
        if (act && !rst_done) warn(2, "WREN or RDEN is high before the first complete reset (RST high for five edges of both clocks)");
    endtask

    always @(rst)
        if (rst !== 1'b0) begin
            if (rst !== 1'b1 && $realtime > 0.0) warn(0, "RST is x, the FIFO is held in reset");
            if (prev_rst !== 1'b1) begin wcyc = 0; rcyc = 0; end
            wp = 0; rp = 0; wp_s1 = 0; wp_s2 = 0; rp_s1 = 0; rp_s2 = 0; ov = 1'b0;
            empty <= 1'b1; aempty <= 1'b1; aempty_p <= 1'b1; iempty <= 1'b1;
            full <= 1'b0; afull <= 1'b0; afull_p <= 1'b0;
            rderr <= 1'b0; wrerr <= 1'b0; rdcount <= 13'd0; wrcount <= 13'd0;
            prev_rst = rst;
        end else begin
            if (prev_rst === 1'b1 && $realtime > 0.0) begin
                if (wcyc < 5 || (!SYN && rcyc < 5)) warn(3, "RST was released before five rising edges of both clocks");
                else rst_done = 1'b1;
            end
            prev_rst = rst;
        end

    generate
        if (SYN) begin : syn
            always @(posedge wrclk)
                if ($realtime > 0.0) begin
                    if (rst !== 1'b0) rst_edge(1'b1, wren === 1'b1 || rden === 1'b1);
                    else begin
                        pre_edge(wren === 1'b1 || rden === 1'b1);
                        if (wren !== 1'b0 && wren !== 1'b1) warn(4, "WREN is x, the operation is not done");
                        if (rden !== 1'b0 && rden !== 1'b1) warn(5, "RDEN is x, the operation is not done");
                        wr_ok = wren === 1'b1 && !full;
                        rd_ok = rden === 1'b1 && !empty;
                        wrerr <= wren === 1'b1 && full;
                        rderr <= rden === 1'b1 && empty;
                        if (wr_ok) begin
                            mem[wp % DEPTH] = din;
                            wp = (wp + 1) % TWO;
                        end
                        if (rd_ok) begin
                            dout <= mem[rp % DEPTH];
                            rp = (rp + 1) % TWO;
                        end
                        cnt = diff(wp, rp);
                        empty <= cnt == 0;
                        aempty <= cnt <= AEOFF;
                        full <= cnt == DEPTH;
                        afull <= DEPTH - cnt <= AFOFF;
                        wrcount <= wp % DEPTH;
                        rdcount <= rp % DEPTH;
                    end
                end
        end else begin : asyn
            always @(posedge wrclk)
                if ($realtime > 0.0) begin
                    if (rst !== 1'b0) rst_edge(1'b1, wren === 1'b1);
                    else begin
                        pre_edge(wren === 1'b1);
                        if (wren !== 1'b0 && wren !== 1'b1) warn(4, "WREN is x, the operation is not done");
                        wr_ok = wren === 1'b1 && !full;
                        wrerr <= wren === 1'b1 && full;
                        if (wr_ok) begin
                            mem[wp % DEPTH] = din;
                            wp = (wp + 1) % TWO;
                        end
                        vis = rp_s2;
                        rp_s2 = rp_s1;
                        rp_s1 = rp;
                        cnt = diff(wp, vis);
                        full <= cnt == DEPTH;
                        afull <= afull_p;
                        afull_p <= DEPTH - cnt <= AFOFF;
                        wrcount <= wp % DEPTH;
                    end
                end
            always @(posedge rdclk)
                if ($realtime > 0.0) begin
                    if (rst !== 1'b0) rst_edge(1'b0, rden === 1'b1);
                    else begin
                        pre_edge(rden === 1'b1);
                        if (rden !== 1'b0 && rden !== 1'b1) warn(5, "RDEN is x, the operation is not done");
                        if (FWFT) begin
                            pop = rden === 1'b1 && ov;
                            rderr <= rden === 1'b1 && !ov;
                            fetch = (!ov || pop) && !iempty;
                            if (fetch) begin
                                dout <= mem[rp % DEPTH];
                                rp = (rp + 1) % TWO;
                            end
                            ov = fetch ? 1'b1 : pop ? 1'b0 : ov;
                        end else begin
                            rd_ok = rden === 1'b1 && !empty;
                            rderr <= rden === 1'b1 && empty;
                            if (rd_ok) begin
                                dout <= mem[rp % DEPTH];
                                rp = (rp + 1) % TWO;
                            end
                        end
                        vis = wp_s2;
                        wp_s2 = wp_s1;
                        wp_s1 = wp;
                        cnt = diff(vis, rp);
                        iempty <= cnt == 0;
                        if (FWFT) begin
                            empty <= !ov;
                            aempty <= aempty_p;
                            aempty_p <= cnt + ov <= AEOFF;
                        end else begin
                            empty <= cnt == 0;
                            aempty <= aempty_p;
                            aempty_p <= cnt <= AEOFF;
                        end
                        rdcount <= rp % DEPTH;
                    end
                end
        end
    endgenerate
endmodule

module ofx_fifo_check;
    parameter NAME = "FIFO18E1";
    parameter BIG = 0;
    parameter integer DATA_WIDTH = 4;
    parameter FIFO_MODE = "FIFO18";
    parameter integer DO_REG = 1;
    parameter EN_SYN = "FALSE";
    parameter FWFT = "FALSE";
    parameter SIM_DEVICE = "VIRTEX6";
    parameter [12:0] AE = 13'h0080;
    parameter [12:0] AF = 13'h0080;
    parameter [71:0] INIT = 72'd0;
    parameter [71:0] SRVAL = 72'd0;
    parameter ECC = 0;
    localparam integer W = DATA_WIDTH;
    localparam integer DEPTH = (BIG ? 2 : 1) * (W == 4 ? 4096 : W == 9 ? 2048 : W == 18 ? 1024 : 512);
    localparam okw = BIG ? (W == 4 || W == 9 || W == 18 || W == 36 || W == 72) : (W == 4 || W == 9 || W == 18 || W == 36);
    localparam wantmode = BIG ? (W == 72 ? "FIFO36_72" : "FIFO36") : (W == 36 ? "FIFO18_36" : "FIFO18");
    localparam syn = EN_SYN == "TRUE";
    localparam fw = FWFT == "TRUE";
    ofx_refuse #(.NAME(NAME), .WHAT("DATA_WIDTH is not a documented width"), .BAD(!okw)) r_w ();
    ofx_refuse #(.NAME(NAME), .WHAT({"FIFO_MODE \"", FIFO_MODE, "\" does not match DATA_WIDTH"}), .BAD(okw && FIFO_MODE != wantmode)) r_m ();
    ofx_refuse #(.NAME(NAME), .WHAT("DO_REG must be 0 or 1"), .BAD(DO_REG != 0 && DO_REG != 1)) r_d ();
    ofx_choice #(.NAME(NAME), .PARAM("EN_SYN"), .V(EN_SYN), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) c_s ();
    ofx_choice #(.NAME(NAME), .PARAM("FIRST_WORD_FALL_THROUGH"), .V(FWFT), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) c_f ();
    ofx_choice #(.NAME(NAME), .PARAM("SIM_DEVICE"), .V(SIM_DEVICE), .A("7SERIES"), .B("VIRTEX6"), .ALLOWED("7SERIES or VIRTEX6")) c_d ();
    ofx_refuse #(.NAME(NAME), .WHAT("EN_SYN TRUE needs FIRST_WORD_FALL_THROUGH FALSE and DO_REG 0 (synchronous standard mode only; DO_REG 1 with REGCE / RSTREG is not modelled)"),
                 .BAD(syn && (fw || DO_REG != 0))) r_sy ();
    ofx_refuse #(.NAME(NAME), .WHAT("EN_SYN FALSE (dual-clock FIFO) needs DO_REG 1"),
                 .BAD(!syn && DO_REG == 0 && !fw)) r_d0 ();
    ofx_refuse #(.NAME(NAME), .WHAT("FIRST_WORD_FALL_THROUGH TRUE needs DO_REG 1"),
                 .BAD(fw && DO_REG != 1 && !syn)) r_fw ();
    ofx_refuse #(.NAME(NAME), .WHAT("ALMOST_EMPTY_OFFSET outside 1 to depth - 2 (synchronous FIFO)"), .BAD(okw && syn && (AE < 1 || AE > DEPTH - 2))) r_ae1 ();
    ofx_refuse #(.NAME(NAME), .WHAT("ALMOST_EMPTY_OFFSET outside 5 to depth - 6 (dual-clock FIFO)"), .BAD(okw && !syn && !fw && (AE < 5 || AE > DEPTH - 6))) r_ae5 ();
    ofx_refuse #(.NAME(NAME), .WHAT("ALMOST_EMPTY_OFFSET outside 6 to depth - 5 (dual-clock first-word-fall-through FIFO)"), .BAD(okw && !syn && fw && (AE < 6 || AE > DEPTH - 5))) r_ae6 ();
    ofx_refuse #(.NAME(NAME), .WHAT("ALMOST_FULL_OFFSET outside 1 to depth - 2 (synchronous FIFO)"), .BAD(okw && syn && (AF < 1 || AF > DEPTH - 2))) r_af1 ();
    ofx_refuse #(.NAME(NAME), .WHAT("ALMOST_FULL_OFFSET outside 4 to depth - 7 (dual-clock FIFO)"), .BAD(okw && !syn && (AF < 4 || AF > DEPTH - 7))) r_af4 ();
    ofx_refuse #(.NAME(NAME), .WHAT("INIT / SRVAL other than 0 apply only with EN_SYN TRUE and DO_REG 1, which is not modelled"), .BAD(INIT != 0 || SRVAL != 0)) r_sv ();
    ofx_refuse #(.NAME(NAME), .WHAT("ECC (EN_ECC_READ / EN_ECC_WRITE TRUE) is not modelled"), .BAD(ECC)) r_ecc ();
endmodule

module FIFO18E1(ALMOSTEMPTY, ALMOSTFULL, DO, DOP, EMPTY, FULL, RDCOUNT, RDERR, WRCOUNT, WRERR, DI, DIP, RDCLK, RDEN,
                REGCE, RST, RSTREG, WRCLK, WREN);
    parameter ALMOST_EMPTY_OFFSET = 13'h0080;
    parameter ALMOST_FULL_OFFSET = 13'h0080;
    parameter integer DATA_WIDTH = 4;
    parameter integer DO_REG = 1;
    parameter EN_SYN = "FALSE";
    parameter FIFO_MODE = "FIFO18";
    parameter FIRST_WORD_FALL_THROUGH = "FALSE";
    parameter INIT = 36'h0;
    parameter SIM_DEVICE = "VIRTEX6";
    parameter SRVAL = 36'h0;
    parameter IS_RDCLK_INVERTED = 1'b0;
    parameter IS_RDEN_INVERTED = 1'b0;
    parameter IS_RSTREG_INVERTED = 1'b0;
    parameter IS_RST_INVERTED = 1'b0;
    parameter IS_WRCLK_INVERTED = 1'b0;
    parameter IS_WREN_INVERTED = 1'b0;
    output ALMOSTEMPTY;
    output ALMOSTFULL;
    output [31:0] DO;
    output [3:0] DOP;
    output EMPTY;
    output FULL;
    output [11:0] RDCOUNT;
    output RDERR;
    output [11:0] WRCOUNT;
    output WRERR;
    input [31:0] DI;
    input [3:0] DIP;
    input RDCLK;
    input RDEN;
    input REGCE;
    input RST;
    input RSTREG;
    input WRCLK;
    input WREN;
    localparam integer W = DATA_WIDTH;
    localparam integer PW = W == 9 ? 1 : W == 18 ? 2 : W == 36 ? 4 : 0;
    localparam integer DW = W - PW;
    localparam integer DEPTH = W == 4 ? 4096 : W == 9 ? 2048 : W == 18 ? 1024 : 512;
    ofx_fifo_check #(.NAME("FIFO18E1"), .BIG(0), .DATA_WIDTH(DATA_WIDTH), .FIFO_MODE(FIFO_MODE), .DO_REG(DO_REG),
                     .EN_SYN(EN_SYN), .FWFT(FIRST_WORD_FALL_THROUGH), .SIM_DEVICE(SIM_DEVICE),
                     .AE(ALMOST_EMPTY_OFFSET), .AF(ALMOST_FULL_OFFSET), .INIT(INIT), .SRVAL(SRVAL), .ECC(0)) chk ();
    wire [71:0] word_in = {{(72 - W){1'b0}}, (PW > 0 ? DIP[PW > 0 ? PW - 1 : 0:0] : 1'b0), DI[DW-1:0]};
    wire [71:0] dout;
    wire [12:0] rdc, wrc;
    ofx_fifo_core #(.NAME("FIFO18E1"), .WORD(W), .DEPTH(DEPTH), .SYN(EN_SYN == "TRUE"), .FWFT(FIRST_WORD_FALL_THROUGH == "TRUE"),
                    .AEOFF(ALMOST_EMPTY_OFFSET), .AFOFF(ALMOST_FULL_OFFSET)) core (
        .wrclk(WRCLK ^ IS_WRCLK_INVERTED), .rdclk(RDCLK ^ IS_RDCLK_INVERTED),
        .wren((WREN === 1'bz ? 1'b0 : WREN) ^ IS_WREN_INVERTED), .rden((RDEN === 1'bz ? 1'b0 : RDEN) ^ IS_RDEN_INVERTED),
        .rst((RST === 1'bz ? 1'b0 : RST) ^ IS_RST_INVERTED), .din(word_in), .dout(dout), .empty(EMPTY),
        .aempty(ALMOSTEMPTY), .full(FULL), .afull(ALMOSTFULL), .rdcount(rdc), .wrcount(wrc), .rderr(RDERR), .wrerr(WRERR));
    assign RDCOUNT = rdc[11:0];
    assign WRCOUNT = wrc[11:0];
    assign DO = {{(32 - DW){1'b0}}, dout[DW-1:0]};
    assign DOP = PW == 0 ? 4'd0 : {{(4 - PW){1'b0}}, dout[DW +: (PW > 0 ? PW : 1)]};
endmodule

module FIFO36E1(ALMOSTEMPTY, ALMOSTFULL, DBITERR, DO, DOP, ECCPARITY, EMPTY, FULL, RDCOUNT, RDERR, SBITERR, WRCOUNT,
                WRERR, DI, DIP, INJECTDBITERR, INJECTSBITERR, RDCLK, RDEN, REGCE, RST, RSTREG, WRCLK, WREN);
    parameter ALMOST_EMPTY_OFFSET = 13'h0080;
    parameter ALMOST_FULL_OFFSET = 13'h0080;
    parameter integer DATA_WIDTH = 4;
    parameter integer DO_REG = 1;
    parameter EN_ECC_READ = "FALSE";
    parameter EN_ECC_WRITE = "FALSE";
    parameter EN_SYN = "FALSE";
    parameter FIFO_MODE = "FIFO36";
    parameter FIRST_WORD_FALL_THROUGH = "FALSE";
    parameter INIT = 72'h0;
    parameter SIM_DEVICE = "VIRTEX6";
    parameter SRVAL = 72'h0;
    parameter IS_RDCLK_INVERTED = 1'b0;
    parameter IS_RDEN_INVERTED = 1'b0;
    parameter IS_RSTREG_INVERTED = 1'b0;
    parameter IS_RST_INVERTED = 1'b0;
    parameter IS_WRCLK_INVERTED = 1'b0;
    parameter IS_WREN_INVERTED = 1'b0;
    output ALMOSTEMPTY;
    output ALMOSTFULL;
    output DBITERR;
    output [63:0] DO;
    output [7:0] DOP;
    output [7:0] ECCPARITY;
    output EMPTY;
    output FULL;
    output [12:0] RDCOUNT;
    output RDERR;
    output SBITERR;
    output [12:0] WRCOUNT;
    output WRERR;
    input [63:0] DI;
    input [7:0] DIP;
    input INJECTDBITERR;
    input INJECTSBITERR;
    input RDCLK;
    input RDEN;
    input REGCE;
    input RST;
    input RSTREG;
    input WRCLK;
    input WREN;
    localparam integer W = DATA_WIDTH;
    localparam integer PW = W == 9 ? 1 : W == 18 ? 2 : W == 36 ? 4 : W == 72 ? 8 : 0;
    localparam integer DW = W - PW;
    localparam integer DEPTH = W == 4 ? 8192 : W == 9 ? 4096 : W == 18 ? 2048 : W == 36 ? 1024 : 512;
    ofx_fifo_check #(.NAME("FIFO36E1"), .BIG(1), .DATA_WIDTH(DATA_WIDTH), .FIFO_MODE(FIFO_MODE), .DO_REG(DO_REG),
                     .EN_SYN(EN_SYN), .FWFT(FIRST_WORD_FALL_THROUGH), .SIM_DEVICE(SIM_DEVICE),
                     .AE(ALMOST_EMPTY_OFFSET), .AF(ALMOST_FULL_OFFSET), .INIT(INIT), .SRVAL(SRVAL),
                     .ECC(EN_ECC_READ != "FALSE" || EN_ECC_WRITE != "FALSE")) chk ();
    ofx_choice #(.NAME("FIFO36E1"), .PARAM("EN_ECC_READ"), .V(EN_ECC_READ), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) c_er ();
    ofx_choice #(.NAME("FIFO36E1"), .PARAM("EN_ECC_WRITE"), .V(EN_ECC_WRITE), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) c_ew ();
    wire [71:0] word_in = {{(72 - W){1'b0}}, (PW > 0 ? DIP[PW > 0 ? PW - 1 : 0:0] : 1'b0), DI[DW-1:0]};
    wire [71:0] dout;
    wire [12:0] rdc, wrc;
    ofx_fifo_core #(.NAME("FIFO36E1"), .WORD(W), .DEPTH(DEPTH), .SYN(EN_SYN == "TRUE"), .FWFT(FIRST_WORD_FALL_THROUGH == "TRUE"),
                    .AEOFF(ALMOST_EMPTY_OFFSET), .AFOFF(ALMOST_FULL_OFFSET)) core (
        .wrclk(WRCLK ^ IS_WRCLK_INVERTED), .rdclk(RDCLK ^ IS_RDCLK_INVERTED),
        .wren((WREN === 1'bz ? 1'b0 : WREN) ^ IS_WREN_INVERTED), .rden((RDEN === 1'bz ? 1'b0 : RDEN) ^ IS_RDEN_INVERTED),
        .rst((RST === 1'bz ? 1'b0 : RST) ^ IS_RST_INVERTED), .din(word_in), .dout(dout), .empty(EMPTY),
        .aempty(ALMOSTEMPTY), .full(FULL), .afull(ALMOSTFULL), .rdcount(rdc), .wrcount(wrc), .rderr(RDERR), .wrerr(WRERR));
    assign RDCOUNT = rdc;
    assign WRCOUNT = wrc;
    assign DO = {{(64 - DW){1'b0}}, dout[DW-1:0]};
    assign DOP = PW == 0 ? 8'd0 : {{(8 - PW){1'b0}}, dout[DW +: (PW > 0 ? PW : 1)]};
    assign DBITERR = 1'b0;
    assign SBITERR = 1'b0;
    assign ECCPARITY = 8'd0;
endmodule
