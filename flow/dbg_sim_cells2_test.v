`timescale 1ns/1ps
`define CK(COND, MSG) begin checks = checks + 1; if (!(COND)) begin errors = errors + 1; if (errors <= 5) $display("FAIL %m at %0t ps: %0s", $time, MSG); end end

module chk_fifo (output reg wrclk, output reg rdclk, output reg wren, output reg rden, output reg rst, output reg regce,
                 output reg rstreg, output reg [71:0] word_in, input [71:0] word_out, input empty, input aempty,
                 input full, input afull, input rderr, input wrerr, input [12:0] rdcount, input [12:0] wrcount);
    parameter NAME = "fifo";
    parameter W = 18;
    parameter DEPTH = 1024;
    parameter SYN = 0;
    parameter FWFT = 0;
    parameter AE = 8;
    parameter AF = 8;
    parameter NCYC = 24000;
    parameter real WHALF = 5.0;
    parameter real RHALF = 3.5;
    parameter RSTS = 1;
    localparam integer FW1 = (FWFT && !SYN) ? 1 : 0;
    localparam integer CAP = DEPTH + FW1;
    localparam integer RLEN = SYN ? 8 : $rtoi(6.0 * RHALF / WHALF) + 8;
    localparam integer SLOW = SYN ? 40 : $rtoi(8.0 * RHALF / WHALF) + 40;
    integer checks = 0, errors = 0;
    reg [71:0] q [0:16383];
    integer wr_cnt = 0, rd_cnt = 0, cyc = 0, phase = 0, nrst = 0;
    reg [71:0] mask;
    reg [71:0] exp_do = 0;
    reg have_do = 1'b0, exp_wrerr = 1'b0, exp_rderr = 1'b0, acc_w, acc_r;
    integer cnt, free, wp_pct, rp_pct, nacc_w = 0, nacc_r = 0, nfull = 0, nempty = 0, nwerr = 0, nrerr = 0, nae = 0, naf = 0;
    integer qstart = 0;
    reg quiet = 1'b0, quiet_q = 1'b0;
    integer rst_left;
    reg running = 1'b1;
    initial begin
        wp_pct = 0; rp_pct = 0;
        rst_left = RLEN + 4;
        mask = (72'd1 << W) - 72'd1;
        wrclk = 1'b0; rdclk = 1'b0; wren = 1'b0; rden = 1'b0; rst = 1'b0; regce = 1'b1; rstreg = 1'b0; word_in = 72'd0;
    end
    always #(WHALF) if (running) wrclk = ~wrclk;
    generate if (SYN) begin : s
        always @(wrclk) rdclk = wrclk;
    end else begin : a
        always #(RHALF) if (running) rdclk = ~rdclk;
    end endgenerate
    always @(negedge wrclk) begin
        cyc = cyc + 1;
        phase = (cyc * 12) / NCYC;
        case (phase)
            0: begin wp_pct = 90; rp_pct = 5; end
            1: begin wp_pct = 50; rp_pct = 50; end
            2: begin wp_pct = 5; rp_pct = 90; end
            3: begin wp_pct = 60; rp_pct = 40; end
            4: begin wp_pct = 100; rp_pct = 0; end
            5: begin wp_pct = 0; rp_pct = 100; end
            6: begin wp_pct = 30; rp_pct = 70; end
            7: begin wp_pct = 70; rp_pct = 30; end
            8: begin wp_pct = 0; rp_pct = 0; end
            9: begin wp_pct = 100; rp_pct = 100; end
            default: begin wp_pct = 50; rp_pct = 50; end
        endcase
        if (cyc >= NCYC) begin
            running = 1'b0;
            #(20.0 * WHALF + 20.0 * RHALF) $finish;
        end
        quiet = phase == 8;
        if (quiet && !quiet_q) qstart = cyc;
        quiet_q = quiet;
        if (RSTS && rst_left == 0 && (cyc == NCYC / 3 || cyc == (NCYC * 7) / 12 + 40))
            rst_left = RLEN + 4;
        if (rst_left > 0) begin
            wren = 1'b0;
            if (rst_left == RLEN + 2) begin
                rst = 1'b1; wr_cnt = 0; rd_cnt = 0; exp_wrerr = 1'b0; exp_rderr = 1'b0; nrst = nrst + 1;
            end
            if (rst_left == 2) rst = 1'b0;
            rst_left = rst_left - 1;
        end else begin
            wren = ($random & 32'h7fffffff) % 100 < wp_pct;
            word_in = {$random, $random, $random} & mask;
        end
        regce = $random;
        rstreg = ($random & 7) == 0;
    end
    always @(negedge rdclk) begin
        if (rst_left > 0) rden = 1'b0;
        else rden = ($random & 32'h7fffffff) % 100 < rp_pct;
    end
    always @(posedge wrclk) if (!rst && $realtime > 0.0) begin
        acc_w = wren === 1'b1 && full === 1'b0;
        exp_wrerr <= wren === 1'b1 && full === 1'b1;
        if (acc_w) begin
            q[wr_cnt % 16384] = word_in;
            wr_cnt = wr_cnt + 1;
            nacc_w = nacc_w + 1;
        end
        if (wren === 1'b1 && full === 1'b1) nwerr = nwerr + 1;
        if (full === 1'b1) nfull = nfull + 1;
        if (afull === 1'b1) naf = naf + 1;
    end
    always @(posedge rdclk) if (!rst && $realtime > 0.0) begin
        acc_r = rden === 1'b1 && empty === 1'b0;
        exp_rderr <= rden === 1'b1 && empty === 1'b1;
        if (rden === 1'b1 && empty === 1'b1) nrerr = nrerr + 1;
        if (empty === 1'b1) nempty = nempty + 1;
        if (aempty === 1'b1) nae = nae + 1;
        if (acc_r) begin
            if (!FWFT) begin exp_do = q[rd_cnt % 16384]; have_do = 1'b1; end
            rd_cnt = rd_cnt + 1;
            nacc_r = nacc_r + 1;
        end
    end
    always @(negedge wrclk) if ($realtime > 20.0 && rst_left == 0) begin
        cnt = wr_cnt - rd_cnt;
        free = (FW1 && cnt > 0) ? DEPTH + 1 - cnt : DEPTH - cnt;
        `CK(cnt >= 0 && cnt <= CAP, "word count out of range")
        `CK(^{empty, aempty, full, afull, rderr, wrerr} !== 1'bx, "x on a flag")
        `CK(empty === 1'b1 || cnt > 0, "EMPTY low with no word")
        `CK(full === 1'b1 || cnt < CAP, "FULL low with a full FIFO")
        `CK(wrcount === wr_cnt % DEPTH, "WRCOUNT")
        if (SYN) begin
            `CK(empty === (cnt == 0), "EMPTY exact (sync)")
            `CK(full === (cnt == DEPTH), "FULL exact (sync)")
            `CK(aempty === (cnt <= AE), "ALMOSTEMPTY exact (sync)")
            `CK(afull === (DEPTH - cnt <= AF), "ALMOSTFULL exact (sync)")
        end
        if (quiet && cyc - qstart > SLOW) begin
            `CK(empty === (cnt == 0), "EMPTY after settling")
            `CK(full === (cnt == CAP), "FULL after settling")
            `CK(aempty === (cnt <= AE), "ALMOSTEMPTY after settling")
            `CK(afull === (free <= AF), "ALMOSTFULL after settling")
        end
        `CK(wrerr === exp_wrerr, "WRERR")
    end
    always @(negedge rdclk) if ($realtime > 20.0 && rst_left == 0) begin
        `CK(rdcount === (rd_cnt + ((FW1 && empty === 1'b0) ? 1 : 0)) % DEPTH, "RDCOUNT")
        `CK(rderr === exp_rderr, "RDERR")
        if (FWFT) begin
            if (empty === 1'b0) `CK((word_out & mask) === q[rd_cnt % 16384], "FWFT DO is not the next word")
        end else if (have_do) begin
            `CK((word_out & mask) === exp_do, "DO")
        end
        `CK((word_out & ~mask) === 72'd0, "unused DO bits not 0")
    end
    final begin
        `CK(nacc_w > 2 * DEPTH && nacc_r > 2 * DEPTH, "traffic: too few words moved")
        `CK(nfull > 20 && nempty > 20, "FULL / EMPTY never reached")
        `CK(nwerr > 3 && nrerr > 3, "WRERR / RDERR never provoked")
        `CK(nae > 20 && naf > 20, "almost flags never reached")
        `CK(nrst == (RSTS ? 3 : 1), "reset sequences")
        $display("RESULT %0s checks %0d errors %0d (%0d written, %0d read, full %0d empty %0d ae %0d af %0d werr %0d rerr %0d)",
                 NAME, checks, errors, nacc_w, nacc_r, nfull, nempty, nae, naf, nwerr, nrerr);
    end
endmodule

module dut18 (input wrclk, input rdclk, input wren, input rden, input rst, input regce, input rstreg,
              input [71:0] word_in, output [71:0] word_out, output empty, output aempty, output full, output afull,
              output rderr, output wrerr, output [12:0] rdcount, output [12:0] wrcount);
    parameter W = 18;
    parameter MODE = "FIFO18";
    parameter DOREG = 1;
    parameter SYN = "FALSE";
    parameter FWFT = "FALSE";
    parameter AE = 8;
    parameter AF = 8;
    parameter OPENREGCE = 0;
    localparam integer PW = W == 9 ? 1 : W == 18 ? 2 : W == 36 ? 4 : 0;
    localparam integer DW = W - PW;
    wire [31:0] d;
    wire [3:0] dp;
    wire [71:0] dsh = word_in >> DW;
    wire [3:0] dipw = PW ? dsh[3:0] & ((1 << PW) - 1) : 4'd0;
    wire [11:0] rc, wc;
    FIFO18E1 #(.DATA_WIDTH(W), .FIFO_MODE(MODE), .DO_REG(DOREG), .EN_SYN(SYN), .FIRST_WORD_FALL_THROUGH(FWFT),
               .ALMOST_EMPTY_OFFSET(AE), .ALMOST_FULL_OFFSET(AF), .SIM_DEVICE("7SERIES")) u (
        .ALMOSTEMPTY(aempty), .ALMOSTFULL(afull), .DO(d), .DOP(dp), .EMPTY(empty), .FULL(full), .RDCOUNT(rc),
        .RDERR(rderr), .WRCOUNT(wc), .WRERR(wrerr), .DI(word_in[31:0] & ((32'd1 << DW) - 1)),
        .DIP(dipw), .RDCLK(rdclk), .RDEN(rden), .REGCE(OPENREGCE ? 1'bz : regce), .RST(rst),
        .RSTREG(rstreg), .WRCLK(wrclk), .WREN(wren));
    assign word_out = {{(72 - W){1'b0}}, (PW ? dp[PW > 0 ? PW - 1 : 0:0] : 1'b0), d[DW-1:0]};
    assign rdcount = {1'b0, rc};
    assign wrcount = {1'b0, wc};
endmodule

module dut36 (input wrclk, input rdclk, input wren, input rden, input rst, input regce, input rstreg,
              input [71:0] word_in, output [71:0] word_out, output empty, output aempty, output full, output afull,
              output rderr, output wrerr, output [12:0] rdcount, output [12:0] wrcount);
    parameter W = 36;
    parameter MODE = "FIFO36";
    parameter DOREG = 1;
    parameter SYN = "FALSE";
    parameter FWFT = "FALSE";
    parameter AE = 8;
    parameter AF = 8;
    localparam integer PW = W == 9 ? 1 : W == 18 ? 2 : W == 36 ? 4 : W == 72 ? 8 : 0;
    localparam integer DW = W - PW;
    wire [63:0] d;
    wire [7:0] dp;
    wire [71:0] dsh = word_in >> DW;
    wire [7:0] dipw = PW ? dsh[7:0] & ((1 << PW) - 1) : 8'd0;
    FIFO36E1 #(.DATA_WIDTH(W), .FIFO_MODE(MODE), .DO_REG(DOREG), .EN_SYN(SYN), .FIRST_WORD_FALL_THROUGH(FWFT),
               .ALMOST_EMPTY_OFFSET(AE), .ALMOST_FULL_OFFSET(AF), .SIM_DEVICE("7SERIES")) u (
        .ALMOSTEMPTY(aempty), .ALMOSTFULL(afull), .DO(d), .DOP(dp), .EMPTY(empty), .FULL(full), .RDCOUNT(rdcount),
        .RDERR(rderr), .WRCOUNT(wrcount), .WRERR(wrerr), .DI(word_in[63:0] & ((64'd1 << DW) - 1)),
        .DIP(dipw), .INJECTDBITERR(1'b0), .INJECTSBITERR(1'b0),
        .RDCLK(rdclk), .RDEN(rden), .REGCE(regce), .RST(rst), .RSTREG(rstreg), .WRCLK(wrclk), .WREN(wren));
    assign word_out = {{(72 - W){1'b0}}, (PW ? dp[PW > 0 ? PW - 1 : 0:0] : 1'b0), d[DW-1:0]};
endmodule

module t_fifo18_sync;
    wire wrclk, rdclk, wren, rden, rst, regce, rstreg, empty, aempty, full, afull, rderr, wrerr;
    wire [71:0] wi, wo;
    wire [12:0] rc, wc;
    chk_fifo #(.NAME("fifo18_sync"), .W(18), .DEPTH(1024), .SYN(1), .AE(4), .AF(5)) c (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
    dut18 #(.W(18), .SYN("TRUE"), .DOREG(0), .AE(4), .AF(5)) d (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
endmodule

module t_fifo18_async_std;
    wire wrclk, rdclk, wren, rden, rst, regce, rstreg, empty, aempty, full, afull, rderr, wrerr;
    wire [71:0] wi, wo;
    wire [12:0] rc, wc;
    chk_fifo #(.NAME("fifo18_async_std"), .W(9), .DEPTH(2048), .AE(8), .AF(5), .NCYC(48000)) c (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
    dut18 #(.W(9), .AE(8), .AF(5), .OPENREGCE(1)) d (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
endmodule

module t_fifo18_async_reg;
    wire wrclk, rdclk, wren, rden, rst, regce, rstreg, empty, aempty, full, afull, rderr, wrerr;
    wire [71:0] wi, wo;
    wire [12:0] rc, wc;
    chk_fifo #(.NAME("fifo18_async_reg"), .W(18), .DEPTH(1024), .AE(6), .AF(4)) c (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
    dut18 #(.W(18), .AE(6), .AF(4)) d (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
endmodule

module t_fifo18_slowrd;
    wire wrclk, rdclk, wren, rden, rst, regce, rstreg, empty, aempty, full, afull, rderr, wrerr;
    wire [71:0] wi, wo;
    wire [12:0] rc, wc;
    chk_fifo #(.NAME("fifo18_slowrd"), .W(36), .DEPTH(512), .FWFT(1), .AE(10), .AF(7), .WHALF(3.0), .RHALF(8.3)) c (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
    dut18 #(.W(36), .MODE("FIFO18_36"), .FWFT("TRUE"), .AE(10), .AF(7)) d (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
endmodule

module t_fifo18_fwft4;
    wire wrclk, rdclk, wren, rden, rst, regce, rstreg, empty, aempty, full, afull, rderr, wrerr;
    wire [71:0] wi, wo;
    wire [12:0] rc, wc;
    chk_fifo #(.NAME("fifo18_fwft4"), .W(4), .DEPTH(4096), .FWFT(1), .AE(100), .AF(100), .NCYC(100000), .WHALF(5.0), .RHALF(5.0)) c (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
    dut18 #(.W(4), .FWFT("TRUE"), .AE(100), .AF(100)) d (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
endmodule

module t_fifo36_async_std;
    wire wrclk, rdclk, wren, rden, rst, regce, rstreg, empty, aempty, full, afull, rderr, wrerr;
    wire [71:0] wi, wo;
    wire [12:0] rc, wc;
    chk_fifo #(.NAME("fifo36_async_std"), .W(4), .DEPTH(8192), .AE(300), .AF(200), .NCYC(150000)) c (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
    dut36 #(.W(4), .AE(300), .AF(200)) d (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
endmodule

module t_fifo36_72;
    wire wrclk, rdclk, wren, rden, rst, regce, rstreg, empty, aempty, full, afull, rderr, wrerr;
    wire [71:0] wi, wo;
    wire [12:0] rc, wc;
    chk_fifo #(.NAME("fifo36_72"), .W(72), .DEPTH(512), .FWFT(1), .AE(6), .AF(9), .WHALF(4.0), .RHALF(6.1)) c (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
    dut36 #(.W(72), .MODE("FIFO36_72"), .FWFT("TRUE"), .AE(6), .AF(9)) d (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
endmodule

module t_fifo36_sync;
    wire wrclk, rdclk, wren, rden, rst, regce, rstreg, empty, aempty, full, afull, rderr, wrerr;
    wire [71:0] wi, wo;
    wire [12:0] rc, wc;
    chk_fifo #(.NAME("fifo36_sync"), .W(36), .DEPTH(1024), .SYN(1), .AE(1), .AF(1)) c (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
    dut36 #(.W(36), .SYN("TRUE"), .DOREG(0), .AE(1), .AF(1)) d (wrclk, rdclk, wren, rden, rst, regce, rstreg, wi, wo, empty, aempty, full, afull, rderr, wrerr, rc, wc);
endmodule

module chk_lat;
    parameter NAME = "lat";
    parameter FW = 0;
    localparam integer DEPTH = 512;
    localparam integer CAP = DEPTH + FW;
    localparam integer AE = 8;
    localparam integer AF = 8;
    localparam integer K_EMPTY_OFF = FW ? 4 : 3;
    localparam integer K_FULL_OFF = 3;
    localparam integer K_AEMPTY_ON = 1;
    localparam integer K_AEMPTY_OFF = 4;
    localparam integer K_AFULL_ON = 1;
    localparam integer K_AFULL_OFF = 4;
    reg wrclk = 0, rdclk = 0, wren = 0, rden = 0, rst = 0;
    reg [31:0] di = 0;
    reg [3:0] dip = 0;
    wire empty, aempty, full, afull, rderr, wrerr, empty2;
    wire [31:0] dout, dout2;
    wire [3:0] dop, dop2;
    wire [11:0] rcnt, wcnt;
    integer checks = 0, errors = 0, i, k, m, n0, seq = 0;
    integer redge = 0, wedge = 0, r_mark_r = 0, r_mark_w = 0, w_mark_r = 0, w_mark_w = 0, nwr = 0;
    integer we [0:2047];
    reg e_empty [0:8191];
    reg e_ae [0:8191];
    reg e_rderr [0:8191];
    reg [35:0] e_do [0:8191];
    reg [35:0] e_do2 [0:8191];
    reg f_full [0:8191];
    reg f_af [0:8191];
    reg f_werr [0:8191];
    reg [35:0] word;
    FIFO18E1 #(.DATA_WIDTH(36), .FIFO_MODE("FIFO18_36"), .DO_REG(1), .FIRST_WORD_FALL_THROUGH(FW ? "TRUE" : "FALSE"),
               .ALMOST_EMPTY_OFFSET(AE), .ALMOST_FULL_OFFSET(AF), .SIM_DEVICE("7SERIES")) u (
        .ALMOSTEMPTY(aempty), .ALMOSTFULL(afull), .DO(dout), .DOP(dop), .EMPTY(empty), .FULL(full), .RDCOUNT(rcnt),
        .RDERR(rderr), .WRCOUNT(wcnt), .WRERR(wrerr), .DI(di), .DIP(dip), .RDCLK(rdclk), .RDEN(rden), .WRCLK(wrclk),
        .WREN(wren), .RST(rst), .REGCE(1'b1), .RSTREG(1'b0));
    FIFO18E1 #(.DATA_WIDTH(36), .FIFO_MODE("FIFO18_36"), .DO_REG(1), .FIRST_WORD_FALL_THROUGH(FW ? "TRUE" : "FALSE"),
               .ALMOST_EMPTY_OFFSET(AE), .ALMOST_FULL_OFFSET(AF), .SIM_DEVICE("7SERIES")) u2 (
        .EMPTY(empty2), .DO(dout2), .DOP(dop2), .DI(di), .DIP(dip), .RDCLK(rdclk), .RDEN(rden), .WRCLK(wrclk),
        .WREN(wren), .RST(rst), .REGCE(1'b0), .RSTREG(1'b1));
    always #5 wrclk = ~wrclk;
    always #3.7 rdclk = ~rdclk;
    always @(posedge rdclk) begin
        redge = redge + 1;
        if (rden) begin r_mark_r = redge; r_mark_w = wedge; end
        #0.01;
        e_empty[redge] = empty; e_ae[redge] = aempty; e_rderr[redge] = rderr;
        e_do[redge] = {dop, dout}; e_do2[redge] = {dop2, dout2};
    end
    always @(posedge wrclk) begin
        wedge = wedge + 1;
        if (wren) begin w_mark_w = wedge; w_mark_r = redge; nwr = nwr + 1; we[nwr] = wedge; end
        #0.01;
        f_full[wedge] = full; f_af[wedge] = afull; f_werr[wedge] = wrerr;
    end
    task do_reset;
        begin
            @(negedge wrclk);
            wren = 0; rden = 0;
            #1 rst = 1;
            repeat (14) @(posedge rdclk);
            @(negedge wrclk);
            #1 rst = 0;
            repeat (4) @(posedge wrclk);
            nwr = 0;
        end
    endtask
    task wr_n(input integer n);
        integer j;
        begin
            @(negedge wrclk);
            wren = 1; di = seq; dip = seq[3:0] ^ 4'hA;
            for (j = 0; j < n; j = j + 1) begin
                @(posedge wrclk);
                seq = seq + 1;
                #1 di = seq; dip = seq[3:0] ^ 4'hA;
            end
            wren = 0;
        end
    endtask
    task rd_n(input integer n);
        begin
            @(negedge rdclk);
            rden = 1;
            repeat (n) @(posedge rdclk);
            #1 rden = 0;
        end
    endtask
    task settle;
        begin
            repeat (30) @(posedge rdclk);
            repeat (30) @(posedge wrclk);
        end
    endtask
    initial begin
        #0.5;
        `CK(empty === 1'b1 && aempty === 1'b1 && full === 1'b0 && afull === 1'b0, "flags at time 0")
        `CK(rderr === 1'b0 && wrerr === 1'b0 && rcnt === 12'd0 && wcnt === 12'd0, "errors and counts at time 0")
        `CK(dout === 32'd0 && dop === 4'd0, "DO at time 0")
        #50;
        do_reset;
        seq = 32'h1000;
        wr_n(1);
        m = w_mark_r;
        settle;
        k = 0;
        for (i = m + 1; i < m + 30 && k == 0; i = i + 1) if (e_empty[i] === 1'b0) k = i - m;
        `CK(k == K_EMPTY_OFF, "EMPTY falls on the documented RDCLK edge after the write")
        `CK(e_empty[m + K_EMPTY_OFF - 1] === 1'b1, "EMPTY still high one edge earlier")
        `CK(rcnt === (FW ? 12'd1 : 12'd0) && wcnt === 12'd1, "RDCOUNT (preload with first-word-fall-through) / WRCOUNT after one write")
        if (FW) begin
            `CK(e_do[m + K_EMPTY_OFF] === {4'hA, 32'h1000}, "first-word-fall-through: the word is on DO when EMPTY falls")
        end
        rd_n(1);
        settle;
        n0 = r_mark_r;
        `CK(e_empty[n0] === 1'b1, "EMPTY asserts on the read edge itself")
        `CK(e_rderr[n0] === 1'b0, "no RDERR for a read of a word")
        if (!FW) begin
            `CK(e_do[n0 - 1] === 36'd0, "DO holds its old value before the read edge")
            `CK(e_do[n0] === {4'hA, 32'h1000}, "standard mode: the word is on DO at the read edge")
            `CK(e_do2[n0] === e_do[n0], "REGCE 0 / RSTREG 1 change nothing in the dual-clock FIFO")
        end
        rd_n(1);
        settle;
        `CK(e_rderr[r_mark_r] === 1'b1, "RDERR for a read with EMPTY high")
        do_reset;
        wr_n(AE);
        m = w_mark_r;
        settle;
        k = 1;
        for (i = m + 1; i < m + 30; i = i + 1) if (e_ae[i] !== 1'b1) k = 0;
        `CK(k == 1, "ALMOSTEMPTY stays high with AE words")
        wr_n(1);
        m = w_mark_r;
        settle;
        k = 0;
        for (i = m + 1; i < m + 30 && k == 0; i = i + 1) if (e_ae[i] === 1'b0) k = i - m;
        `CK(k == K_AEMPTY_OFF, "ALMOSTEMPTY falls on the documented RDCLK edge after the write")
        rd_n(1);
        settle;
        n0 = r_mark_r;
        `CK(e_ae[n0] === 1'b0 && e_ae[n0 + K_AEMPTY_ON] === 1'b1, "ALMOSTEMPTY asserts one RDCLK cycle after the read")
        do_reset;
        seq = 32'h2000;
        wr_n(CAP + 1);
        settle;
        n0 = we[CAP];
        `CK(f_full[n0] === 1'b1 && f_full[n0 - 1] === 1'b0, "FULL asserts on the write edge of the CAP th word (depth, depth + 1 first-word-fall-through)")
        `CK(f_werr[we[CAP + 1]] === 1'b1 && f_werr[n0] === 1'b0, "WRERR for the write with FULL high")
        `CK(wcnt === (CAP % DEPTH), "WRCOUNT wraps")
        `CK(rcnt === (FW ? 12'd1 : 12'd0), "RDCOUNT with no read")
        n0 = we[CAP - AF];
        `CK(f_af[n0 - 1] === 1'b0 && f_af[n0] === 1'b0 && f_af[n0 + K_AFULL_ON] === 1'b1, "ALMOSTFULL asserts one WRCLK cycle after the write that leaves AF free locations")
        rd_n(1);
        settle;
        n0 = r_mark_w;
        k = 0;
        for (i = n0 + 1; i < n0 + 30 && k == 0; i = i + 1) if (f_full[i] === 1'b0) k = i - n0;
        `CK(k == K_FULL_OFF, "FULL falls on the documented WRCLK edge after the read")
        rd_n(AF);
        settle;
        n0 = r_mark_w;
        k = 0;
        for (i = n0 + 1; i < n0 + 30 && k == 0; i = i + 1) if (f_af[i] === 1'b0) k = i - n0;
        `CK(k == K_AFULL_OFF, "ALMOSTFULL falls on the documented WRCLK edge after the read that frees AF + 1 locations")
        $display("RESULT %0s checks %0d errors %0d", NAME, checks, errors);
        $finish;
    end
endmodule

module t_fifo_lat_std;
    chk_lat #(.NAME("fifo_lat_std"), .FW(0)) c ();
endmodule

module t_fifo_lat_fwft;
    chk_lat #(.NAME("fifo_lat_fwft"), .FW(1)) c ();
endmodule

module fw_case;
    parameter CASE = 1;
    reg wrclk = 0, rdclk = 0, wren = 0, rden = 0, rst = 0, run = 1;
    wire empty, full;
    wire [11:0] wcnt, rcnt;
    integer checks = 0, errors = 0;
    FIFO18E1 #(.DATA_WIDTH(36), .FIFO_MODE("FIFO18_36"), .DO_REG(1), .ALMOST_EMPTY_OFFSET(8), .ALMOST_FULL_OFFSET(8),
               .SIM_DEVICE("7SERIES")) u (.EMPTY(empty), .FULL(full), .WRCOUNT(wcnt), .RDCOUNT(rcnt), .DI(32'h1234),
        .DIP(4'd0), .RDCLK(rdclk), .RDEN(rden), .WRCLK(wrclk), .WREN(wren), .RST(rst));
    always #5 if (run) wrclk = ~wrclk;
    always #3.7 rdclk = ~rdclk;
    initial begin
        #1;
        case (CASE)
            1: begin
                @(negedge wrclk) wren = 1;
                repeat (10) @(posedge wrclk);
                #1 wren = 0;
                repeat (10) @(posedge rdclk);
                `CK(wcnt === 12'd10, "without a reset the FIFO still runs (and warns)")
                `CK(rcnt === 12'd0, "nothing was read")
            end
            2: begin
                #21.0 wren = 1;
                #1 rst = 1;
                #7 rst = 0;
                #1 wren = 0;
                repeat (12) @(posedge rdclk);
                `CK(wcnt === 12'd0 && empty === 1'b1, "a short reset still clears the FIFO")
                `CK(rcnt === 12'd0, "RDCOUNT is cleared too")
            end
            default: begin
                @(negedge wrclk) rst = 1;
                repeat (14) @(posedge rdclk);
                @(negedge wrclk) rst = 0;
                repeat (4) @(posedge wrclk);
                @(negedge wrclk) run = 0;
                #2 wren = 1;
                #20 rst = 1'bx;
                #20;
                `CK(wcnt === 12'd0 && empty === 1'b1, "no word is written while RST is x")
                rst = 0;
                #20;
                run = 1;
                repeat (10) @(posedge wrclk);
                #1 wren = 0;
                `CK(wcnt > 12'd0, "the FIFO runs again after RST is 0")
            end
        endcase
        $display("RESULT fifo_warn%0d checks %0d errors %0d", CASE, checks, errors);
    end
endmodule

module t_fifo_warn;
    fw_case #(.CASE(1)) c1 ();
    fw_case #(.CASE(2)) c2 ();
    fw_case #(.CASE(3)) c3 ();
    initial #600 $finish;
endmodule


module r_fifo_ecc;
    FIFO36E1 #(.DATA_WIDTH(72), .FIFO_MODE("FIFO36_72"), .EN_ECC_READ("TRUE"), .SIM_DEVICE("7SERIES")) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_width;
    FIFO18E1 #(.DATA_WIDTH(5)) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_mode;
    FIFO18E1 #(.DATA_WIDTH(36), .FIFO_MODE("FIFO18")) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_syn_fwft;
    FIFO18E1 #(.EN_SYN("TRUE"), .FIRST_WORD_FALL_THROUGH("TRUE"), .DO_REG(1)) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_syn_doreg;
    FIFO18E1 #(.EN_SYN("TRUE"), .DO_REG(1)) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_dual_doreg0;
    FIFO18E1 #(.DO_REG(0)) u (.RDCLK(1'b0), .WRCLK(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_fwft_noreg;
    FIFO18E1 #(.FIRST_WORD_FALL_THROUGH("TRUE"), .DO_REG(0)) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_offset0;
    FIFO18E1 #(.ALMOST_EMPTY_OFFSET(13'd0)) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_ae4;
    FIFO18E1 #(.ALMOST_EMPTY_OFFSET(13'd4)) u (.RDCLK(1'b0), .WRCLK(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_ae_big;
    FIFO18E1 #(.DATA_WIDTH(36), .FIFO_MODE("FIFO18_36"), .ALMOST_EMPTY_OFFSET(13'd507)) u (.RDCLK(1'b0), .WRCLK(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_ae_fwft5;
    FIFO18E1 #(.FIRST_WORD_FALL_THROUGH("TRUE"), .ALMOST_EMPTY_OFFSET(13'd5)) u (.RDCLK(1'b0), .WRCLK(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_af3;
    FIFO18E1 #(.ALMOST_FULL_OFFSET(13'd3)) u (.RDCLK(1'b0), .WRCLK(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_offset_big;
    FIFO18E1 #(.DATA_WIDTH(36), .FIFO_MODE("FIFO18_36"), .ALMOST_FULL_OFFSET(13'd506)) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_sync_af;
    FIFO18E1 #(.EN_SYN("TRUE"), .DO_REG(0), .ALMOST_FULL_OFFSET(13'd0)) u (.RDCLK(1'b0), .WRCLK(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_doreg2;
    FIFO18E1 #(.DO_REG(2)) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_en_syn;
    FIFO36E1 #(.EN_SYN("MAYBE")) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_srval;
    FIFO18E1 #(.SRVAL(36'h5)) u (.RDCLK(1'b0), .WRCLK(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_init;
    FIFO18E1 #(.DATA_WIDTH(9), .INIT(36'h1A5)) u (.RDCLK(1'b0), .WRCLK(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_fifo_device;
    FIFO18E1 #(.SIM_DEVICE("ULTRASCALE")) u (.RDCLK(1'b0), .WRCLK(1'b0), .REGCE(1'b1));
    initial #1000 $display("RAN ON");
endmodule

module chk_delay (input in, input out);
    parameter NAME = "delay";
    parameter real EXP = 0.0;
    parameter INV = 0;
    integer checks = 0, errors = 0, n = 0;
    real tq = 0.0;
    reg vq = 1'b0;
    real dl;
    always @(in) if ($realtime > 0.0) begin tq = $realtime; vq = in; end
    always @(out) if ($realtime > 1.0) begin
        dl = $realtime - tq;
        n = n + 1;
        `CK(dl >= EXP - 0.0015 && dl <= EXP + 0.0015, "delay of an edge")
        if (!(dl >= EXP - 0.0015 && dl <= EXP + 0.0015) && errors <= 5) $display("    %0s: delay %0.4f ns, expected %0.4f", NAME, dl, EXP);
        `CK(out === (vq ^ INV), "value after the delay")
    end
    final begin
        `CK(n > 20, "too few edges seen")
        $display("RESULT %0s checks %0d errors %0d (%0d edges)", NAME, checks, errors, n);
    end
endmodule

module t_dly_fixed;
    reg din = 0, dfab = 0;
    reg [7:0] k;
    wire o0, o1, o2, o3, o4, o5, o6;
    wire [4:0] cv0, cv1, cv3;
    IDELAYE2 #(.IDELAY_VALUE(5), .REFCLK_FREQUENCY(200.0)) i0 (.IDATAIN(din), .DATAOUT(o0), .CNTVALUEOUT(cv0));
    IDELAYE2 #(.IDELAY_VALUE(17), .REFCLK_FREQUENCY(300.0)) i1 (.IDATAIN(din), .DATAOUT(o1), .CNTVALUEOUT(cv1));
    IDELAYE2 #(.IDELAY_VALUE(0)) i2 (.IDATAIN(din), .DATAOUT(o2));
    IDELAYE2 #(.IDELAY_VALUE(7), .DELAY_SRC("DATAIN"), .IS_DATAIN_INVERTED(1'b1)) i3 (.DATAIN(dfab), .DATAOUT(o3), .CNTVALUEOUT(cv3));
    IDELAYE2 #(.IDELAY_VALUE(11), .IS_IDATAIN_INVERTED(1'b1), .REFCLK_FREQUENCY(195.0), .HIGH_PERFORMANCE_MODE("TRUE"), .SIGNAL_PATTERN("CLOCK")) i4 (.IDATAIN(din), .DATAOUT(o4));
    ODELAYE2 #(.ODELAY_VALUE(9)) o5i (.ODATAIN(din), .DATAOUT(o5));
    ODELAYE2 #(.ODELAY_VALUE(31), .REFCLK_FREQUENCY(300.0), .IS_ODATAIN_INVERTED(1'b1)) o6i (.ODATAIN(din), .DATAOUT(o6));
    chk_delay #(.NAME("dly_i5_200"), .EXP(0.3906), .INV(0)) c0 (din, o0);
    chk_delay #(.NAME("dly_i17_300"), .EXP(0.885), .INV(0)) c1 (din, o1);
    chk_delay #(.NAME("dly_i0"), .EXP(0.0), .INV(0)) c2 (din, o2);
    chk_delay #(.NAME("dly_datain_inv"), .EXP(0.547), .INV(1)) c3 (dfab, o3);
    chk_delay #(.NAME("dly_idatain_inv_195"), .EXP(0.8814), .INV(1)) c4 (din, o4);
    chk_delay #(.NAME("odly_9"), .EXP(0.703), .INV(0)) c5 (din, o5);
    chk_delay #(.NAME("odly_31_300_inv"), .EXP(1.615), .INV(1)) c6 (din, o6);
    integer errors = 0, checks = 0;
    initial begin
        #1;
        `CK(cv0 === 5'd5 && cv1 === 5'd17 && cv3 === 5'd7, "CNTVALUEOUT shows the tap value at time 0")
        `CK(o2 !== 1'bx, "no x on the zero-tap output")
        repeat (200) begin
            #(3.0 + ($random & 7) * 0.37);
            din = $random;
            dfab = $random;
        end
        #10;
        $display("RESULT dly_fixed checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_dly_var;
    reg c = 0, ce = 0, inc = 0, ld = 0, din = 0;
    reg [4:0] cin = 0;
    wire dout, odout;
    wire [4:0] cv, ocv;
    integer checks = 0, errors = 0;
    real t0, a, b;
    always #5 c = ~c;
    IDELAYE2 #(.IDELAY_TYPE("VARIABLE"), .IDELAY_VALUE(3)) u (.C(c), .CE(ce), .INC(inc), .LD(ld), .IDATAIN(din), .DATAOUT(dout), .CNTVALUEOUT(cv));
    ODELAYE2 #(.ODELAY_TYPE("VAR_LOAD"), .ODELAY_VALUE(2), .IS_C_INVERTED(1'b1), .REFCLK_FREQUENCY(300.0)) o (.C(c), .CE(ce), .INC(inc), .LD(ld), .CNTVALUEIN(cin), .ODATAIN(din), .DATAOUT(odout), .CNTVALUEOUT(ocv));
    task ctl(input e, input i, input l, input integer n);
        begin
            @(negedge c);
            #1;
            ce = e; inc = i; ld = l;
            #(n * 10);
            ce = 0; ld = 0;
            #1;
        end
    endtask
    task meas(input integer tap, input integer otap);
        begin
            a = -1.0; b = -1.0;
            t0 = $realtime;
            din = ~din;
            fork
                begin @(dout); a = $realtime - t0; end
                begin @(odout); b = $realtime - t0; end
            join_none
            #6;
            `CK(a >= tap * 0.078125 - 0.0015 && a <= tap * 0.078125 + 0.0015, "IDELAYE2 delay at the tap value")
            `CK(b >= otap * 0.052083 - 0.0015 && b <= otap * 0.052083 + 0.0015, "ODELAYE2 delay at the tap value")
        end
    endtask
    initial begin
        #1;
        `CK(cv === 5'd3 && ocv === 5'd0, "VARIABLE starts at IDELAY_VALUE, VAR_LOAD at tap 0 (ODELAY_VALUE ignored)")
        #50;
        meas(3, 0);
        ctl(1, 1, 0, 3);
        `CK(cv === 5'd6 && ocv === 5'd3, "three increments (ODELAYE2 on the inverted clock)")
        #20;
        meas(6, 3);
        ctl(1, 0, 0, 1);
        `CK(cv === 5'd5 && ocv === 5'd2, "one decrement")
        ctl(0, 1, 0, 3);
        `CK(cv === 5'd5 && ocv === 5'd2, "INC without CE does nothing")
        cin = 5'd12;
        ctl(0, 0, 1, 1);
        `CK(cv === 5'd3, "LD loads IDELAY_VALUE in VARIABLE mode")
        `CK(ocv === 5'd12, "LD loads CNTVALUEIN in VAR_LOAD mode")
        #20;
        meas(3, 12);
        cin = 5'd30;
        ctl(1, 1, 1, 1);
        `CK(ocv === 5'd30 && cv === 5'd3, "LD has priority over CE")
        ctl(1, 1, 0, 2);
        `CK(ocv === 5'd0 && cv === 5'd5, "ODELAYE2 wraps from 31 to 0 (UG471)")
        ctl(1, 0, 0, 1);
        `CK(ocv === 5'd31, "ODELAYE2 wraps from 0 to 31 (UG471)")
        #20;
        meas(4, 31);
        $display("RESULT dly_var checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_dly_x;
    reg c = 0, ce = 0, inc = 0, ld = 0, din = 0;
    reg [4:0] cin = 5'd7;
    wire dout, dout2;
    wire [4:0] cv, cv2;
    integer checks = 0, errors = 0;
    always #5 c = ~c;
    IDELAYE2 #(.IDELAY_TYPE("VARIABLE"), .IDELAY_VALUE(4)) u (.C(c), .CE(ce), .INC(inc), .LD(ld), .IDATAIN(din), .DATAOUT(dout), .CNTVALUEOUT(cv));
    IDELAYE2 #(.IDELAY_TYPE("VAR_LOAD")) u2 (.C(c), .CE(ce), .INC(inc), .LD(ld), .CNTVALUEIN(cin), .IDATAIN(din), .DATAOUT(dout2), .CNTVALUEOUT(cv2));
    initial begin
        #1;
        `CK(cv === 5'd4 && cv2 === 5'd0, "start values")
        @(negedge c) #1 ce = 1'bx;
        @(negedge c) #1 ce = 0;
        #3;
        `CK(cv === 5'bxxxxx && dout === 1'bx, "CE x: CNTVALUEOUT and DATAOUT are x")
        `CK(cv2 === 5'bxxxxx && dout2 === 1'bx, "CE x: VAR_LOAD too")
        @(negedge c) #1 ld = 1;
        @(negedge c) #1 ld = 0;
        #3;
        `CK(cv === 5'd4 && dout !== 1'bx, "a valid LD recovers (IDELAY_VALUE)")
        `CK(cv2 === 5'd7 && dout2 !== 1'bx, "a valid LD recovers (CNTVALUEIN)")
        cin = 5'bx1000;
        @(negedge c) #1 ld = 1;
        @(negedge c) #1 ld = 0;
        #3;
        `CK(cv === 5'd4 && cv2 === 5'bxxxxx && dout2 === 1'bx, "CNTVALUEIN x with LD: only the VAR_LOAD element goes x")
        cin = 5'd9;
        @(negedge c) #1 ld = 1;
        @(negedge c) #1 ld = 0;
        #3;
        `CK(cv2 === 5'd9, "recovers with a valid CNTVALUEIN")
        $display("RESULT dly_x checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_idlyctrl;
    reg refclk = 0, rst = 1, rst_nr = 0;
    reg run = 1;
    wire rdy, rdy_nr;
    integer checks = 0, errors = 0, n;
    real t_rel, t_up, t_last;
    IDELAYCTRL u (.RDY(rdy), .REFCLK(refclk), .RST(rst));
    IDELAYCTRL u_nr (.RDY(rdy_nr), .REFCLK(refclk), .RST(rst_nr));
    always #2.5 if (run) refclk = ~refclk;
    initial begin
        #1;
        `CK(rdy === 1'b0 && rdy_nr === 1'b0, "RDY low at time 0")
        #99;
        `CK(rdy === 1'b0, "RDY low in reset")
        `CK(rdy_nr === 1'b0, "RDY of the never reset instance low after 20 edges")
        @(negedge refclk);
        rst = 0;
        t_rel = $realtime;
        n = 0;
        while (rdy !== 1'b1 && n < 40) begin
            @(posedge refclk);
            n = n + 1;
            #0.01;
        end
        `CK(n == 16, "RDY on the 16th REFCLK edge after RST")
        `CK(rdy === 1'b1, "RDY high")
        #50;
        `CK(rdy === 1'b1, "RDY stays high")
        `CK(rdy_nr === 1'b0, "RDY of the never reset instance stays low (the guide requires a reset)")
        rst = 1;
        #100;
        rst = 0;
        #1;
        `CK(rdy === 1'b0, "RDY low after a RST pulse")
        n = 0;
        while (rdy !== 1'b1 && n < 40) begin
            @(posedge refclk);
            n = n + 1;
            #0.01;
        end
        `CK(n == 16, "16 edges again after RST")
        @(posedge refclk);
        t_last = $realtime;
        run = 0;
        @(negedge rdy);
        `CK($realtime - t_last > 14.9 && $realtime - t_last < 15.1, "RDY falls 3 periods after the last REFCLK edge")
        run = 1;
        #200;
        `CK(rdy === 1'b0, "RDY stays low after REFCLK returns, until RST")
        rst = 1;
        #60;
        rst = 0;
        n = 0;
        while (rdy !== 1'b1 && n < 40) begin
            @(posedge refclk);
            n = n + 1;
            #0.01;
        end
        `CK(n == 16 || n == 17, "RDY rises 16 edges after the RST pulse")
        #50;
        rst = 1;
        #20;
        rst = 0;
        #100;
        $display("RESULT idlyctrl checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module r_idly_pipe;
    IDELAYE2 #(.IDELAY_TYPE("VAR_LOAD_PIPE")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_idly_pipesel;
    IDELAYE2 #(.PIPE_SEL("TRUE")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_idly_cinv;
    IDELAYE2 #(.CINVCTRL_SEL("TRUE")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_idly_value;
    IDELAYE2 #(.IDELAY_VALUE(32)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_idly_freq;
    IDELAYE2 #(.REFCLK_FREQUENCY(250.0)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_idly_src;
    IDELAYE2 #(.DELAY_SRC("CLKIN")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_idly_simd;
    IDELAYE2 #(.SIM_DELAY_D(5)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_odly_src;
    ODELAYE2 #(.DELAY_SRC("CLKIN")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_odly_type;
    ODELAYE2 #(.ODELAY_TYPE("VAR_LOAD_PIPE")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_idlyctrl_dev;
    IDELAYCTRL #(.SIM_DEVICE("ULTRASCALE")) u ();
    initial #1000 $display("RAN ON");
endmodule

function integer tab311(input integer ddr, input integer w);
    begin
        tab311 = -1;
        if (ddr == 0) begin
            if (w == 2) tab311 = 1;
            if (w == 3) tab311 = 2;
            if (w == 4) tab311 = 3;
            if (w == 5) tab311 = 4;
            if (w == 6) tab311 = 5;
            if (w == 7) tab311 = 6;
            if (w == 8) tab311 = 7;
        end else begin
            if (w == 4) tab311 = 2;
            if (w == 6) tab311 = 3;
            if (w == 8) tab311 = 4;
        end
    end
endfunction

module chk_oser;
    parameter NAME = "oser";
    parameter DDR = 0;
    parameter integer W = 4;
    parameter integer TQM = 0;
    parameter INVD = 0;
    parameter INITQ = 0;
    parameter BLK = 0;
    parameter real HALF = 1.0;
    localparam real T = 2.0 * HALF;
    localparam real STEP = DDR ? HALF : T;
    localparam integer N = DDR ? W / 2 : W;
    localparam integer NW = 40;
    localparam integer LATC = tab311(DDR, W);
    reg clk = 0, clkdiv = 0, rst = 0;
    reg [7:0] d;
    reg [3:0] tv;
    wire oq, tq, ofb, tfb;
    integer cnt = 0, nw = 0, i, n, j, checks = 0, errors = 0;
    reg [7:0] words [0:NW + 4];
    reg [3:0] twords [0:NW + 4];
    reg [7:0] exp_w;
    reg [3:0] exp_t;
    OSERDESE2 #(.DATA_RATE_OQ(DDR ? "DDR" : "SDR"), .DATA_RATE_TQ(TQM == 0 ? "BUF" : TQM == 1 ? "SDR" : "DDR"),
                .DATA_WIDTH(W), .TRISTATE_WIDTH(TQM == 3 ? 4 : 1), .INIT_OQ(INITQ), .INIT_TQ(INITQ), .SRVAL_OQ(INITQ),
                .SRVAL_TQ(INITQ), .IS_D1_INVERTED(INVD)) u (
        .CLK(clk), .CLKDIV(clkdiv), .D1(d[0]), .D2(d[1]), .D3(d[2]), .D4(d[3]), .D5(d[4]), .D6(d[5]), .D7(d[6]), .D8(d[7]),
        .T1(tv[0]), .T2(tv[1]), .T3(tv[2]), .T4(tv[3]), .OCE(1'b1), .TCE(1'b1), .RST(rst), .OQ(oq), .TQ(tq), .OFB(ofb), .TFB(tfb));
    always #(HALF) clk = ~clk;
    always @(posedge clk)
        if (BLK) begin
            if (cnt == 0) clkdiv = 1'b1;
            else if (cnt == N / 2) clkdiv = 1'b0;
            cnt = cnt == N - 1 ? 0 : cnt + 1;
        end else begin
            if (cnt == 0) clkdiv <= 1'b1;
            else if (cnt == N / 2) clkdiv <= 1'b0;
            cnt <= cnt == N - 1 ? 0 : cnt + 1;
        end
    always @(negedge clkdiv) begin d = $random; tv = $random; end
    always @(posedge clkdiv) begin
        words[nw] = d ^ (INVD ? 8'd1 : 8'd0);
        twords[nw] = tv;
        nw = nw + 1;
    end
    initial begin
        d = $random;
        tv = $random;
        #0.2 rst = 1;
        #0.3 rst = 0;
        #0.1;
        `CK(LATC > 0, "latency from the table")
        `CK(oq === INITQ[0] && ofb === INITQ[0], "OQ / OFB at INIT_OQ before the first word")
        if (TQM != 0) `CK(tq === INITQ[0], "TQ at INIT_TQ before the first word")
        #(HALF - 0.6 + LATC * T + 0.5 * STEP);
        for (i = 0; i < (NW - 2) * W; i = i + 1) begin
            n = i / W;
            j = i % W;
            exp_w = words[n];
            exp_t = twords[n];
            `CK(oq === exp_w[j], "serial bit")
            `CK(ofb === oq, "OFB follows OQ")
            if (TQM == 0) `CK(tq === tv[0], "TQ follows T1 in BUF mode")
            else if (TQM == 3) `CK(tq === exp_t[j], "TQ serialises T1 to T4")
            else `CK(tq === exp_t[0], "TQ holds T1 of the word")
            if (errors > 0 && errors < 4 && !(oq === exp_w[j])) $display("    %0s: word %0d bit %0d at %0t: got %b, word %b", NAME, n, j, $time, oq, exp_w);
            #(STEP);
        end
        $display("RESULT %0s checks %0d errors %0d (latency %0d CLK cycles)", NAME, checks, errors, LATC);
    end
endmodule

module t_oser_sdr;
    chk_oser #(.NAME("oser_sdr2"), .DDR(0), .W(2)) a ();
    chk_oser #(.NAME("oser_sdr3"), .DDR(0), .W(3)) b ();
    chk_oser #(.NAME("oser_sdr4_tq"), .DDR(0), .W(4), .TQM(1)) c ();
    chk_oser #(.NAME("oser_sdr5"), .DDR(0), .W(5), .INVD(1)) d ();
    chk_oser #(.NAME("oser_sdr6"), .DDR(0), .W(6)) e ();
    chk_oser #(.NAME("oser_sdr7_init"), .DDR(0), .W(7), .INITQ(1)) f ();
    chk_oser #(.NAME("oser_sdr8"), .DDR(0), .W(8), .HALF(0.7)) g ();
    initial #3000 $finish;
endmodule

module t_oser_ddr;
    chk_oser #(.NAME("oser_ddr4_tq"), .DDR(1), .W(4), .TQM(2)) b ();
    chk_oser #(.NAME("oser_ddr4_tw4"), .DDR(1), .W(4), .TQM(3)) a ();
    chk_oser #(.NAME("oser_ddr6_inv"), .DDR(1), .W(6), .INVD(1)) c ();
    chk_oser #(.NAME("oser_ddr8"), .DDR(1), .W(8)) d ();
    chk_oser #(.NAME("oser_ddr4_blk"), .DDR(1), .W(4), .BLK(1)) f ();
    chk_oser #(.NAME("oser_sdr4_blk"), .DDR(0), .W(4), .BLK(1), .TQM(1)) g ();
    chk_oser #(.NAME("oser_ddr8_tq_init"), .DDR(1), .W(8), .TQM(2), .INITQ(1), .HALF(0.625)) e ();
    initial #3000 $finish;
endmodule

module t_oser_default;
    reg clk = 0, clkdiv = 0, rst = 0;
    wire oq, tq;
    integer cnt = 0, checks = 0, errors = 0;
    OSERDESE2 u (.CLK(clk), .CLKDIV(clkdiv), .D1(1'b1), .D2(1'b0), .D3(1'b1), .D4(1'b1), .T1(1'b1), .T2(1'b1), .T3(1'b0),
                 .T4(1'b0), .RST(rst), .OQ(oq), .TQ(tq));
    always #1 clk = ~clk;
    always @(posedge clk) begin
        clkdiv <= cnt == 0;
        cnt <= cnt == 1 ? 0 : cnt + 1;
    end
    initial begin
        #0.2 rst = 1;
        #0.3 rst = 0;
        #4.0;
        `CK(oq === 1'b0 && tq === 1'b0, "reset values before the first bit")
        #1.0;
        `CK(oq === 1'b1 && tq === 1'b1, "D1 / T1 at 5 ns")
        #1.0;
        `CK(oq === 1'b0 && tq === 1'b1, "D2 / T2")
        #1.0;
        `CK(oq === 1'b1 && tq === 1'b0, "D3 / T3")
        #1.0;
        `CK(oq === 1'b1 && tq === 1'b0, "D4 / T4")
        #1.0;
        `CK(oq === 1'b1 && tq === 1'b1, "next word starts")
        $display("RESULT oser_default checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_oser_rst;
    reg clk = 0, clkdiv = 0, rst = 0;
    reg [3:0] d = 4'b1011;
    wire oq, tq;
    integer cnt = 0, checks = 0, errors = 0;
    OSERDESE2 #(.DATA_RATE_OQ("DDR"), .DATA_RATE_TQ("SDR"), .DATA_WIDTH(4), .TRISTATE_WIDTH(1), .SRVAL_OQ(1'b1),
                .SRVAL_TQ(1'b1), .INIT_OQ(1'b0)) u (.CLK(clk), .CLKDIV(clkdiv), .D1(d[0]), .D2(d[1]), .D3(d[2]), .D4(d[3]),
        .T1(1'b0), .OCE(1'b1), .TCE(1'b1), .RST(rst), .OQ(oq), .TQ(tq));
    always #1 clk = ~clk;
    always @(posedge clk) begin
        if (cnt == 0) clkdiv <= 1'b1;
        else if (cnt == 1) clkdiv <= 1'b0;
        cnt <= cnt == 1 ? 0 : cnt + 1;
    end
    initial begin
        #2.5;
        `CK(oq === 1'b0, "OQ at INIT before the first bit")
        #3.0;
        `CK(oq === 1'b1, "D1 of the first word")
        #1;
        `CK(oq === 1'b1, "D2")
        #1;
        `CK(oq === 1'b0, "D3")
        #1;
        `CK(oq === 1'b1, "D4")
        d = 4'b0000;
        #5;
        rst = 1;
        #0.5;
        `CK(oq === 1'b1 && tq === 1'b1, "RST puts OQ / TQ at SRVAL")
        #20;
        `CK(oq === 1'b1 && tq === 1'b1, "OQ / TQ stay at SRVAL while RST is high")
        rst = 0;
        #12;
        `CK(oq === 1'b0 && tq === 1'b0, "after RST the words (all 0, T1 0) are sent again")
        $display("RESULT oser_rst checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module chk_iser;
    parameter NAME = "iser";
    parameter DDR = 0;
    parameter integer W = 4;
    parameter IOB = "NONE";
    parameter real HALF = 1.0;
    localparam real T = 2.0 * HALF;
    localparam real STEP = DDR ? HALF : T;
    localparam integer N = DDR ? W / 2 : W;
    localparam integer NCYC = 90;
    localparam integer NB = NCYC * W + 64;
    reg clk = 0, clkdiv = 0, rst = 0, bs = 0;
    wire clkb = ~clk;
    reg d, dl;
    reg bitsa [0:NB], bitsb [0:NB];
    wire [7:0] q;
    wire o;
    integer cnt = 0, k = 0, i, j, offs = 0, nb = 0, e, kk, checks = 0, errors = 0;
    reg [7:0] exp_q, pend = 8'd0;
    ISERDESE2 #(.DATA_RATE(DDR ? "DDR" : "SDR"), .DATA_WIDTH(W), .INTERFACE_TYPE("NETWORKING"), .IOBDELAY(IOB), .NUM_CE(1)) u (
        .CLK(clk), .CLKB(clkb), .CLKDIV(clkdiv), .D(d), .DDLY(dl), .BITSLIP(bs), .CE1(1'b1), .RST(rst), .O(o),
        .Q1(q[0]), .Q2(q[1]), .Q3(q[2]), .Q4(q[3]), .Q5(q[4]), .Q6(q[5]), .Q7(q[6]), .Q8(q[7]));
    always #(HALF) clk = ~clk;
    always @(posedge clk) begin
        if (cnt == 0) clkdiv <= 1'b1;
        else if (cnt == N / 2) clkdiv <= 1'b0;
        cnt <= cnt == N - 1 ? 0 : cnt + 1;
    end
    initial begin
        for (i = 0; i <= NB; i = i + 1) begin bitsa[i] = $random; bitsb[i] = $random; end
        d = bitsa[0]; dl = bitsb[0];
        #(HALF + STEP / 2);
        for (i = 1; i <= NB; i = i + 1) begin
            d = bitsa[i]; dl = bitsb[i];
            #(STEP);
        end
    end
    always @(negedge clkdiv) begin
        bs = (k >= 6 && k < 6 + 3 * (W + 3) && (k % 3) == 0);
        rst = k == 70 || k == 71;
    end
    always @(posedge clkdiv) begin
        #0.3;
        exp_q = rst ? 8'd0 : pend;
        if (k >= 3 && k < NCYC) begin
            `CK(q === exp_q, "word")
            if (q !== exp_q && errors < 4) $display("    %0s: cycle %0d offset %0d got %b expected %b", NAME, k, offs, q, exp_q);
        end
        if (rst) begin offs = 0; nb = 0; end
        else if (bs) begin
            nb = nb + 1;
            offs = offs + (DDR ? ((nb % 2) ? -1 : 3) : 1);
        end
        kk = (W - ((offs % W) + W) % W) % W;
        e = k * W - 1 - kk;
        pend = 8'd0;
        if (!rst && k >= 1)
            for (j = 0; j < W; j = j + 1)
                pend[j] = (IOB == "IFD" || IOB == "BOTH") ? bitsb[e - j] : bitsa[e - j];
        k = k + 1;
        if (k == NCYC) $display("RESULT %0s checks %0d errors %0d", NAME, checks, errors);
    end
    always @(d or dl) begin
        #0.2;
        `CK(o === ((IOB == "IBUF" || IOB == "BOTH") ? dl : d), "O path")
    end
endmodule

module t_iser_sdr;
    chk_iser #(.NAME("iser_sdr2"), .DDR(0), .W(2)) a ();
    chk_iser #(.NAME("iser_sdr3"), .DDR(0), .W(3)) b ();
    chk_iser #(.NAME("iser_sdr4"), .DDR(0), .W(4)) c ();
    chk_iser #(.NAME("iser_sdr5_ifd"), .DDR(0), .W(5), .IOB("IFD")) d ();
    chk_iser #(.NAME("iser_sdr6"), .DDR(0), .W(6)) e ();
    chk_iser #(.NAME("iser_sdr7_ibuf"), .DDR(0), .W(7), .IOB("IBUF")) f ();
    chk_iser #(.NAME("iser_sdr8_both"), .DDR(0), .W(8), .IOB("BOTH"), .HALF(0.7)) g ();
    initial #2000 $finish;
endmodule

module t_iser_ddr;
    chk_iser #(.NAME("iser_ddr4"), .DDR(1), .W(4)) a ();
    chk_iser #(.NAME("iser_ddr4_ifd"), .DDR(1), .W(4), .IOB("IFD")) b ();
    chk_iser #(.NAME("iser_ddr6"), .DDR(1), .W(6)) c ();
    chk_iser #(.NAME("iser_ddr8_both"), .DDR(1), .W(8), .IOB("BOTH")) d ();
    chk_iser #(.NAME("iser_ddr8"), .DDR(1), .W(8), .HALF(0.625)) e ();
    initial #2000 $finish;
endmodule

module chk_loop;
    parameter NAME = "loop";
    parameter DDR = 0;
    parameter integer W = 4;
    localparam real HALF = 1.0;
    localparam real T = 2.0 * HALF;
    localparam integer N = DDR ? W / 2 : W;
    localparam integer NCYC = 400;
    reg clk = 0, clkdiv = 0, bs = 0, bs_req = 0, rst = 0;
    wire clkb = ~clk;
    reg [7:0] d;
    wire s, oq;
    wire [7:0] q;
    reg [7:0] words [0:NCYC + 8];
    reg [7:0] r;
    integer cnt = 0, k = 0, nw = 0, m, okcnt = 0, since = 0, lag = 0, nslip = 0, locked_at = -1, post = 0, i;
    integer checks = 0, errors = 0;
    reg locked = 1'b0, matched;
    OSERDESE2 #(.DATA_RATE_OQ(DDR ? "DDR" : "SDR"), .DATA_RATE_TQ("BUF"), .DATA_WIDTH(W), .TRISTATE_WIDTH(1)) os (
        .CLK(clk), .CLKDIV(clkdiv), .D1(d[0]), .D2(d[1]), .D3(d[2]), .D4(d[3]), .D5(d[4]), .D6(d[5]), .D7(d[6]), .D8(d[7]),
        .OCE(1'b1), .RST(rst), .OQ(s));
    ISERDESE2 #(.DATA_RATE(DDR ? "DDR" : "SDR"), .DATA_WIDTH(W), .INTERFACE_TYPE("NETWORKING"), .NUM_CE(1)) is (
        .CLK(clk), .CLKB(clkb), .CLKDIV(clkdiv), .D(s), .BITSLIP(bs), .CE1(1'b1), .RST(rst),
        .Q1(q[0]), .Q2(q[1]), .Q3(q[2]), .Q4(q[3]), .Q5(q[4]), .Q6(q[5]), .Q7(q[6]), .Q8(q[7]));
    always #(HALF) clk = ~clk;
    always @(posedge clk) begin
        if (cnt == 0) clkdiv <= 1'b1;
        else if (cnt == N / 2) clkdiv <= 1'b0;
        cnt <= cnt == N - 1 ? 0 : cnt + 1;
    end
    initial begin
        d = $random >> 9;
        #0.2 rst = 1;
        #0.3 rst = 0;
    end
    always @(negedge clkdiv) begin
        d = $random >> 9;
        bs = bs_req;
        bs_req = 1'b0;
    end
    always @(posedge clkdiv) begin
        words[nw] = d;
        nw = nw + 1;
        #0.3;
        r = 8'd0;
        for (i = 0; i < W; i = i + 1) r[i] = q[W - 1 - i];
        matched = 1'b0;
        if (k >= NCYC) begin
        end else if (!locked) begin
            for (m = 1; m <= 6; m = m + 1)
                if (k - m >= 0 && !matched && r[W-1:0] === words[k - m][W-1:0]) begin matched = 1'b1; lag = m; end
            if (matched) okcnt = okcnt + 1; else okcnt = 0;
            since = since + 1;
            if (okcnt >= 10) begin locked = 1'b1; locked_at = k; end
            else if (okcnt == 0 && since >= 20) begin bs_req = 1'b1; since = 0; nslip = nslip + 1; end
        end else if (k < NCYC) begin
            post = post + 1;
            `CK(k - lag >= 0 && r[W-1:0] === words[k - lag][W-1:0], "word comes back after the alignment search")
        end
        k = k + 1;
        if (k == NCYC) begin
            `CK(locked, "alignment found by BITSLIP")
            `CK(nslip < W, "at most DATA_WIDTH - 1 BITSLIP pulses")
            `CK(post > 100, "enough words checked after the lock")
            $display("RESULT %0s checks %0d errors %0d (locked at cycle %0d after %0d BITSLIP pulses, lag %0d cycles)", NAME, checks, errors, locked_at, nslip, lag);
        end
    end
endmodule

module t_loop;
    chk_loop #(.NAME("loop_sdr4"), .DDR(0), .W(4)) a ();
    chk_loop #(.NAME("loop_sdr6"), .DDR(0), .W(6)) b ();
    chk_loop #(.NAME("loop_sdr8"), .DDR(0), .W(8)) c ();
    chk_loop #(.NAME("loop_ddr4"), .DDR(1), .W(4)) d ();
    chk_loop #(.NAME("loop_ddr6"), .DDR(1), .W(6)) e ();
    chk_loop #(.NAME("loop_ddr8"), .DDR(1), .W(8)) f ();
    initial #20000 $finish;
endmodule

module t_serdes_warn;
    reg clk = 0, rstx = 1'b0, rstp = 1'b0, bs = 1'b0, bsx = 1'b0, bsok = 1'b0;
    reg cdiv = 0, cslow = 0;
    integer cnt = 0, checks = 0, errors = 0;
    wire clkb = ~clk;
    wire o1, o2, o3, t1, t2, t3;
    wire [7:0] q1, q2, q3, q4;
    always #1 clk = ~clk;
    always @(posedge clk) begin
        cdiv <= (cnt % 2) == 0;
        cslow <= (cnt % 4) < 2;
        cnt <= cnt + 1;
    end
    OSERDESE2 #(.DATA_RATE_TQ("BUF"), .TRISTATE_WIDTH(1)) o_ratio (.CLK(clk), .CLKDIV(cslow), .D1(1'b1), .D2(1'b0),
        .D3(1'b1), .D4(1'b0), .OCE(1'b1), .RST(rstp), .OQ(o1));
    OSERDESE2 #(.DATA_RATE_TQ("BUF"), .TRISTATE_WIDTH(1), .SRVAL_OQ(1'b1)) o_rstx (.CLK(clk), .CLKDIV(cdiv), .D1(1'b0),
        .D2(1'b0), .D3(1'b0), .D4(1'b0), .OCE(1'b1), .RST(rstx), .OQ(o2));
    OSERDESE2 #(.DATA_RATE_TQ("BUF"), .TRISTATE_WIDTH(1)) o_nopulse (.CLK(clk), .CLKDIV(cdiv), .D1(1'b1), .D2(1'b1),
        .D3(1'b0), .D4(1'b0), .OCE(1'b1), .RST(1'b0), .OQ(o3));
    ISERDESE2 #(.DATA_RATE("DDR"), .DATA_WIDTH(4), .INTERFACE_TYPE("NETWORKING"), .NUM_CE(1)) i_ratio (.CLK(clk), .CLKB(clkb),
        .CLKDIV(cslow), .D(o1), .CE1(1'b1), .RST(rstp), .Q1(q1[0]));
    ISERDESE2 #(.DATA_RATE("DDR"), .DATA_WIDTH(4), .INTERFACE_TYPE("NETWORKING"), .NUM_CE(1)) i_bs (.CLK(clk), .CLKB(clkb),
        .CLKDIV(cdiv), .D(o1), .CE1(1'b1), .RST(rstp), .BITSLIP(bs), .Q1(q2[0]));
    ISERDESE2 #(.DATA_RATE("DDR"), .DATA_WIDTH(4), .INTERFACE_TYPE("NETWORKING"), .NUM_CE(1)) i_bsx (.CLK(clk), .CLKB(clkb),
        .CLKDIV(cdiv), .D(o1), .CE1(1'b1), .RST(rstp), .BITSLIP(bsx), .Q1(q3[0]));
    ISERDESE2 #(.DATA_RATE("DDR"), .DATA_WIDTH(4), .INTERFACE_TYPE("NETWORKING"), .NUM_CE(1)) i_rstx (.CLK(clk), .CLKB(clkb),
        .CLKDIV(cdiv), .D(o1), .CE1(1'b1), .RST(rstx), .Q1(q4[0]));
    initial begin
        #0.2 rstp = 1;
        #0.3 rstp = 0;
        #29.5;
        bs = 1;
        #14 bs = 0;
        #6 bsx = 1'bx;
        #8 bsx = 0;
        #1 rstx = 1'bx;
        #1;
        `CK(o2 === 1'b1, "OQ held at SRVAL_OQ while RST is x")
        #20 rstx = 0;
        #20;
        `CK(o2 === 1'b0, "OQ runs again after RST is 0")
        $display("RESULT serdes_warn checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module r_oser_slave;
    OSERDESE2 #(.SERDES_MODE("SLAVE")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_oser_w;
    OSERDESE2 #(.DATA_RATE_OQ("DDR"), .DATA_WIDTH(5)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_oser_w10;
    OSERDESE2 #(.DATA_RATE_OQ("DDR"), .DATA_WIDTH(10)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_oser_tbyte;
    OSERDESE2 #(.DATA_RATE_TQ("BUF"), .TBYTE_CTL("TRUE")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_oser_tw;
    OSERDESE2 #(.DATA_RATE_TQ("DDR"), .TRISTATE_WIDTH(2)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_oser_tw4_buf;
    OSERDESE2 #(.DATA_RATE_TQ("BUF"), .TRISTATE_WIDTH(4)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_oser_tw4_sdr;
    OSERDESE2 #(.DATA_RATE_TQ("SDR"), .TRISTATE_WIDTH(4)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_oser_tw4_oqsdr;
    OSERDESE2 #(.DATA_RATE_OQ("SDR"), .DATA_RATE_TQ("DDR"), .DATA_WIDTH(4), .TRISTATE_WIDTH(4)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_oser_tw4_w8;
    OSERDESE2 #(.DATA_RATE_OQ("DDR"), .DATA_RATE_TQ("DDR"), .DATA_WIDTH(8), .TRISTATE_WIDTH(4)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_oser_oce;
    reg clk = 0, clkdiv = 0;
    always #1 clk = ~clk;
    always #2 clkdiv = ~clkdiv;
    OSERDESE2 #(.DATA_RATE_TQ("BUF"), .TRISTATE_WIDTH(1)) u (.CLK(clk), .CLKDIV(clkdiv), .OCE(1'b0), .RST(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module t_oser_tce;
    reg clk = 0, clkdiv = 0, rst = 0;
    integer cnt = 0, checks = 0, errors = 0;
    wire oq1, tq1, tf1, oq2, tq2;
    always #1 clk = ~clk;
    always @(posedge clk) begin
        clkdiv <= cnt == 0;
        cnt <= cnt == 3 ? 0 : cnt + 1;
    end
    OSERDESE2 #(.DATA_RATE_OQ("DDR"), .DATA_RATE_TQ("DDR"), .DATA_WIDTH(4), .TRISTATE_WIDTH(1)) a (.CLK(clk), .CLKDIV(clkdiv),
        .D1(1'b1), .D2(1'b0), .D3(1'b1), .D4(1'b1), .T1(1'b0), .OCE(1'b1), .TCE(1'b0), .RST(rst), .OQ(oq1), .TQ(tq1), .TFB(tf1));
    OSERDESE2 #(.DATA_RATE_OQ("SDR"), .DATA_RATE_TQ("SDR"), .DATA_WIDTH(4), .TRISTATE_WIDTH(1)) b (.CLK(clk), .CLKDIV(clkdiv),
        .D1(1'b1), .D2(1'b0), .D3(1'b1), .D4(1'b1), .T1(1'b0), .OCE(1'b1), .TCE(1'b0), .RST(rst), .OQ(oq2), .TQ(tq2));
    initial begin
        #0.2 rst = 1;
        #0.3 rst = 0;
        #5.3;
        `CK(oq1 === 1'b1 && tq1 === 1'bx && tf1 === 1'bx, "DDR: OQ runs (D1), TQ and TFB are x with TCE low")
        #1;
        `CK(oq1 === 1'b0, "DDR: D2")
        #1;
        `CK(oq1 === 1'b1, "DDR: D3")
        #8;
        `CK(tq2 === 1'bx, "SDR: TQ is x with TCE low")
        `CK(oq2 === 1'b1 || oq2 === 1'b0, "SDR: OQ is a known value")
        $display("RESULT oser_tce checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule
module r_oser_rate;
    OSERDESE2 #(.DATA_RATE_OQ("QDR")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_iser_type;
    ISERDESE2 u ();
    initial #1000 $display("RAN ON");
endmodule
module r_iser_w;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .DATA_RATE("SDR"), .DATA_WIDTH(10)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_iser_slave;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .SERDES_MODE("SLAVE")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_iser_init;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .INIT_Q2(1'b1)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_iser_dyn;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .DYN_CLKDIV_INV_EN("TRUE")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_iser_ofb;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .OFB_USED("TRUE")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_iser_iob;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .IOBDELAY("BOTHX")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_iser_ce2;
    reg clkdiv = 0;
    always #5 clkdiv = ~clkdiv;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .NUM_CE(2)) u (.CLKDIV(clkdiv), .CE1(1'b1), .CE2(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_iser_ce1;
    reg clkdiv = 0;
    always #5 clkdiv = ~clkdiv;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .NUM_CE(1)) u (.CLKDIV(clkdiv), .CE1(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_iser_clkb_open;
    reg clk = 0;
    always #1 clk = ~clk;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .DATA_RATE("DDR"), .NUM_CE(1)) u (.CLK(clk), .CLKDIV(1'b0), .CE1(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_iser_clkb_same;
    reg clk = 0;
    always #1 clk = ~clk;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .DATA_RATE("DDR"), .NUM_CE(1)) u (.CLK(clk), .CLKB(clk), .CLKDIV(1'b0), .CE1(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_iser_di;
    ISERDESE2 #(.INTERFACE_TYPE("NETWORKING"), .IOBDELAY("IFD"), .IS_D_INVERTED(1'b1)) u ();
    initial #1000 $display("RAN ON");
endmodule

module n2_cells(input clk, input d, input s, input clr, input [3:0] dp, output [47:0] ov);
    wire [31:0] fdo;
    wire [3:0] fdop;
    wire fe, ff, fae, faf, frd, fwr;
    wire [11:0] frc, fwc;
    FIFO18E1 #(.DATA_WIDTH(9), .FIFO_MODE("FIFO18"), .EN_SYN("TRUE"), .DO_REG(0), .ALMOST_EMPTY_OFFSET(13'd3),
               .ALMOST_FULL_OFFSET(13'd5), .SIM_DEVICE("7SERIES")) fifo (
        .RDCLK(clk), .WRCLK(clk), .WREN(s), .RDEN(clr), .DI({28'd0, dp}), .DIP({3'd0, d}), .RST(1'b0), .REGCE(1'b0),
        .RSTREG(1'b0), .DO(fdo), .DOP(fdop), .EMPTY(fe), .FULL(ff), .ALMOSTEMPTY(fae), .ALMOSTFULL(faf), .RDERR(frd),
        .WRERR(fwr), .RDCOUNT(frc), .WRCOUNT(fwc));
    wire idq, odq;
    wire [4:0] icv, ocv;
    IDELAYE2 #(.IDELAY_TYPE("FIXED"), .IDELAY_VALUE(9), .REFCLK_FREQUENCY(200.0)) idly (.IDATAIN(d), .DATAOUT(idq),
        .CNTVALUEOUT(icv));
    ODELAYE2 #(.ODELAY_TYPE("VARIABLE"), .ODELAY_VALUE(4), .REFCLK_FREQUENCY(300.0)) odly (.C(clk), .CE(s), .INC(d), .LD(clr),
        .ODATAIN(d), .DATAOUT(odq), .CNTVALUEOUT(ocv));
    reg cdiv = 1'b0;
    always @(posedge clk) cdiv <= ~cdiv;
    wire ser, tq;
    wire [7:0] iq;
    OSERDESE2 #(.DATA_RATE_OQ("DDR"), .DATA_RATE_TQ("BUF"), .DATA_WIDTH(4), .TRISTATE_WIDTH(1)) os (.CLK(clk), .CLKDIV(cdiv),
        .D1(dp[0]), .D2(dp[1]), .D3(dp[2]), .D4(dp[3]), .OCE(1'b1), .RST(1'b0), .T1(1'b0), .OQ(ser), .TQ(tq));
    ISERDESE2 #(.DATA_RATE("DDR"), .DATA_WIDTH(4), .INTERFACE_TYPE("NETWORKING"), .NUM_CE(1)) is (.CLK(clk), .CLKB(~clk),
        .CLKDIV(cdiv), .D(ser), .BITSLIP(clr), .CE1(1'b1), .RST(1'b0), .Q1(iq[0]), .Q2(iq[1]), .Q3(iq[2]), .Q4(iq[3]),
        .Q5(iq[4]), .Q6(iq[5]), .Q7(iq[6]), .Q8(iq[7]));
    wire cclk, cmclk, eos, dna;
    STARTUPE2 #(.SIM_CCLK_FREQ(20.0)) su (.CFGCLK(cclk), .CFGMCLK(cmclk), .EOS(eos), .GSR(1'b0), .GTS(1'b0));
    DNA_PORT #(.SIM_DNA_VALUE(57'h1ABCDEF0123456)) dn (.DOUT(dna), .CLK(clk), .DIN(d), .READ(clr), .SHIFT(s));
    wire [31:0] icap;
    ICAPE2 ic (.O(icap), .CLK(clk), .CSIB(1'b1), .RDWRB(1'b1), .I(32'd0));
    assign ov = {icap[31], icap[0], dna, eos, cclk, iq, tq, ser, odq, ocv, idq, faf, fae, ff, fe, fwr, frd, fdop[0], fdo[7:0]};
endmodule

module t_startup;
    wire cfgclk, cfgmclk, eos, preq, cfgclk2, cfgmclk2, eos2, preq2;
    integer checks = 0, errors = 0, i;
    real t1, t2, per;
    STARTUPE2 #(.SIM_CCLK_FREQ(20.0)) u (.CFGCLK(cfgclk), .CFGMCLK(cfgmclk), .EOS(eos), .PREQ(preq), .GSR(1'b0), .GTS(1'b0),
        .USRCCLKO(1'b0), .USRCCLKTS(1'b1), .USRDONEO(1'b1), .USRDONETS(1'b0), .KEYCLEARB(1'b1), .PACK(1'b0), .CLK(1'b0));
    STARTUPE2 u2 (.CFGCLK(cfgclk2), .CFGMCLK(cfgmclk2), .EOS(eos2), .PREQ(preq2));
    initial begin
        #1;
        `CK(eos === 1'b1 && preq === 1'b0 && eos2 === 1'b1 && preq2 === 1'b0, "EOS high, PREQ low from time 0")
        `CK(cfgclk2 === 1'b0, "CFGCLK stays low with SIM_CCLK_FREQ 0")
        @(posedge cfgclk);
        t1 = $realtime;
        @(posedge cfgclk);
        per = $realtime - t1;
        `CK(per > 19.99 && per < 20.01, "CFGCLK period is SIM_CCLK_FREQ")
        @(posedge cfgmclk);
        t1 = $realtime;
        repeat (10) @(posedge cfgmclk);
        per = ($realtime - t1) / 10.0;
        `CK(per > 15.37 && per < 15.40, "CFGMCLK nominal 65 MHz")
        `CK(cfgmclk2 !== 1'bx, "CFGMCLK defined with every pin open")
        $display("RESULT startup checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_dna;
    reg clk = 0, din = 0, rd = 0, sh = 0;
    wire dout;
    integer checks = 0, errors = 0, i;
    reg [56:0] got, pat;
    DNA_PORT #(.SIM_DNA_VALUE(57'h123456789ABCDEF)) u (.DOUT(dout), .CLK(clk), .DIN(din), .READ(rd), .SHIFT(sh));
    always #5 clk = ~clk;
    initial begin
        pat = 57'h0AAAA5555AAAA55;
        #1;
        `CK(dout === 1'b0, "DOUT 0 before READ")
        @(negedge clk) rd = 1;
        @(negedge clk) rd = 0;
        #1;
        got = 0;
        for (i = 0; i < 57; i = i + 1) begin
            got = {got[55:0], dout};
            din = pat[56 - i];
            @(negedge clk) sh = 1;
            @(negedge clk) sh = 0;
            #1;
        end
        `CK(got === 57'h123456789ABCDEF, "57 bits read, MSB first")
        got = 0;
        for (i = 0; i < 57; i = i + 1) begin
            got = {got[55:0], dout};
            @(negedge clk) sh = 1;
            @(negedge clk) sh = 0;
            #1;
        end
        `CK(got === pat, "DIN shifted in at bit 0 comes out after 57 shifts")
        @(negedge clk) begin rd = 1; sh = 1; end
        @(negedge clk) begin rd = 0; sh = 0; end
        #1;
        `CK(dout === 1'b1, "READ with SHIFT reloads (MSB of the value is 1)")
        got = 0;
        for (i = 0; i < 57; i = i + 1) begin
            got = {got[55:0], dout};
            @(negedge clk) sh = 1;
            @(negedge clk) sh = 0;
            #1;
        end
        `CK(got === 57'h123456789ABCDEF, "reloaded value read again")
        $display("RESULT dna checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_icap;
    reg clk = 0, csib = 1, rdwrb = 1;
    reg [31:0] i = 32'h0;
    wire [31:0] o, o8, o16;
    integer checks = 0, errors = 0;
    ICAPE2 u (.O(o), .CLK(clk), .CSIB(csib), .RDWRB(rdwrb), .I(i));
    ICAPE2 #(.ICAP_WIDTH("X8")) u8 (.O(o8), .CLK(clk), .CSIB(csib), .RDWRB(rdwrb), .I(i));
    ICAPE2 #(.ICAP_WIDTH("X16")) u16 (.O(o16), .CLK(clk), .CSIB(1'b1), .RDWRB(1'b1), .I(i));
    always #5 clk = ~clk;
    initial begin
        #1;
        `CK(o === 32'hxxxxxxxx && o8 === 32'h000000xx && o16 === 32'h0000xxxx, "O is x (the idle value is not known), the unused bits of X8 / X16 are 0")
        repeat (3) begin
            @(negedge clk) begin csib = 0; rdwrb = 0; i = i + 32'h11; end
        end
        @(negedge clk) begin csib = 0; rdwrb = 1; end
        @(negedge clk) begin csib = 1; rdwrb = 0; end
        repeat (2) @(negedge clk) begin csib = 0; rdwrb = 0; i = i + 1; end
        @(negedge clk) csib = 1;
        #1;
        `CK(u.nwords == 5, "five write words counted (CSIB low, RDWRB low)")
        `CK(o === 32'hxxxxxxxx, "O stays x after writes and a read")
        $display("RESULT icap checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_xadc;
    reg dclk = 0, den = 0, dwe = 0, rst = 0;
    reg [6:0] daddr = 0;
    reg [15:0] di = 0;
    wire [15:0] dout;
    wire drdy, busy, eoc, eos, ot, jb, jl, jm;
    wire [7:0] alm;
    wire [4:0] ch, mux;
    integer checks = 0, errors = 0, n;
    XADC #(.INIT_40(16'h1034), .INIT_41(16'h2000), .INIT_57(16'hABCD)) u (.BUSY(busy), .DRDY(drdy), .EOC(eoc), .EOS(eos),
        .JTAGBUSY(jb), .JTAGLOCKED(jl), .JTAGMODIFIED(jm), .OT(ot), .DO(dout), .ALM(alm), .CHANNEL(ch), .MUXADDR(mux),
        .DCLK(dclk), .DEN(den), .DWE(dwe), .RESET(rst), .DI(di), .DADDR(daddr));
    always #5 dclk = ~dclk;
    task drp(input [6:0] a, input w, input [15:0] v);
        begin
            @(negedge dclk);
            den = 1; dwe = w; daddr = a; di = v;
            @(negedge dclk);
            den = 0; dwe = 0;
            n = 0;
            while (drdy !== 1'b1 && n < 20) begin
                @(posedge dclk);
                #1;
                n = n + 1;
            end
        end
    endtask
    initial begin
        #1;
        `CK(drdy === 1'b0 && busy === 1'b0 && eoc === 1'b0 && eos === 1'b0 && ot === 1'b0 && alm === 8'd0 && ch === 5'd0 &&
            mux === 5'd0 && jb === 1'b0 && jl === 1'b0 && jm === 1'b0, "status outputs low at time 0")
        `CK(dout === 16'd0, "DO 0 at time 0")
        drp(7'h00, 0, 0);
        `CK(n == 4 && dout === 16'h9A00, "temperature register, DRDY on the 4th edge")
        @(posedge dclk); #1;
        `CK(drdy === 1'b0, "DRDY is a one-cycle pulse")
        drp(7'h01, 0, 0);
        `CK(dout === 16'h5550, "VCCINT register")
        drp(7'h23, 0, 0);
        `CK(dout === 16'h5550, "VBRAM maximum register")
        drp(7'h27, 0, 0);
        `CK(dout === 16'h5550, "VBRAM minimum register")
        drp(7'h40, 0, 0);
        `CK(dout === 16'h1034, "INIT_40 read back")
        drp(7'h42, 0, 0);
        `CK(dout === 16'h0800, "INIT_42 default")
        drp(7'h57, 0, 0);
        `CK(dout === 16'hABCD, "INIT_57 read back")
        drp(7'h41, 1, 16'hBEEF);
        drp(7'h41, 0, 0);
        `CK(dout === 16'hBEEF, "written configuration register read back")
        drp(7'h00, 1, 16'h0001);
        drp(7'h00, 0, 0);
        `CK(dout === 16'h9A00, "status registers are read-only")
        drp(7'h7F, 0, 0);
        `CK(dout === 16'h0000, "unknown register reads 0")
        u.stat[7'h00] = 16'h1111;
        drp(7'h00, 0, 0);
        `CK(dout === 16'h1111, "status value forced from the testbench")
        @(negedge dclk) rst = 1;
        @(negedge dclk) rst = 0;
        drp(7'h41, 0, 0);
        `CK(dout === 16'h2000, "RESET restores INIT_41")
        @(negedge dclk) begin den = 1; daddr = 7'h40; end
        @(negedge dclk) begin den = 1; daddr = 7'h41; end
        @(negedge dclk) den = 0;
        repeat (8) @(posedge dclk);
        #1;
        `CK(dout === 16'h1034, "second DEN during an access is ignored")
        $display("RESULT xadc checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_xadc_acq;
    wire [15:0] dout;
    wire drdy;
    reg dclk = 0, den = 0;
    reg [6:0] daddr = 0;
    integer checks = 0, errors = 0;
    XADC #(.INIT_40(16'h0100)) u (.DCLK(dclk), .DEN(den), .DADDR(daddr), .DWE(1'b0), .DI(16'd0), .DO(dout), .DRDY(drdy));
    always #5 dclk = ~dclk;
    initial begin
        #100 daddr = 7'h40;
        @(negedge dclk) den = 1;
        @(negedge dclk) den = 0;
        repeat (8) @(negedge dclk);
        `CK(dout === 16'h0100, "INIT_40 with bit 8 (ACQ) is accepted and read back")
        `CK(drdy === 1'b0, "no access in progress")
        $display("RESULT xadc_acq checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule
module r_xadc_event;
    XADC #(.INIT_40(16'h0200)) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_xadc_file;
    XADC #(.SIM_MONITOR_FILE("analog.txt")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_xadc_dev;
    XADC #(.SIM_DEVICE("ZYNQ")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_startup_prog;
    STARTUPE2 #(.PROG_USR("TRUE")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_startup_gsr0;
    STARTUPE2 u (.GSR(1'b1), .GTS(1'b0));
    initial #1000 $display("RAN ON");
endmodule
module r_startup_gts0;
    STARTUPE2 u (.GSR(1'b0), .GTS(1'b1));
    initial #1000 $display("RAN ON");
endmodule
module r_startup_gsr;
    reg gsr = 0;
    STARTUPE2 u (.GSR(gsr), .GTS(1'b0));
    initial begin #50 gsr = 1; #1000 $display("RAN ON"); end
endmodule
module r_icap_file;
    ICAPE2 #(.SIM_CFG_FILE_NAME("x.bit")) u ();
    initial #1000 $display("RAN ON");
endmodule
module r_icap_width;
    ICAPE2 #(.ICAP_WIDTH("X64")) u ();
    initial #1000 $display("RAN ON");
endmodule
