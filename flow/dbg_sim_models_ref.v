`timescale 1ns/1ps

module ofx_ref_tdp #(parameter integer DW = 16, parameter integer PW = 2, parameter integer AW = 10,
                     parameter WMODE_A = "READ_FIRST", parameter WMODE_B = "READ_FIRST",
                     parameter integer DOREG_A = 0, parameter integer DOREG_B = 0,
                     parameter PRIO_A = "RSTREG", parameter PRIO_B = "RSTREG",
                     parameter [DW+PW-1:0] INIT_A = 0, parameter [DW+PW-1:0] INIT_B = 0,
                     parameter [DW+PW-1:0] SRVAL_A = 0, parameter [DW+PW-1:0] SRVAL_B = 0)
    (input clka, ena, rstrama, rstrega, regcea, input [AW-1:0] addra, input [PW-1:0] wea,
     input [DW+PW-1:0] dia, output [DW+PW-1:0] qa,
     input clkb, enb, rstramb, rstregb, regceb, input [AW-1:0] addrb, input [PW-1:0] web,
     input [DW+PW-1:0] dib, output [DW+PW-1:0] qb);
    reg [DW+PW-1:0] m [0:(1<<AW)-1];
    reg [DW+PW-1:0] lat_a = INIT_A, reg_a = INIT_A, lat_b = INIT_B, reg_b = INIT_B;
    integer i;
    initial for (i = 0; i < (1 << AW); i = i + 1) m[i] = 0;

    function [DW+PW-1:0] merge(input [DW+PW-1:0] old, input [DW+PW-1:0] d, input [PW-1:0] we);
        integer k;
        begin
            merge = old;
            for (k = 0; k < DW; k = k + 1) if (we[k / 8]) merge[k] = d[k];
            for (k = 0; k < PW; k = k + 1) if (we[k]) merge[DW + k] = d[DW + k];
        end
    endfunction

    always @(posedge clka) begin : port_a
        reg [DW+PW-1:0] o, n;
        reg w;
        o = m[addra];
        n = merge(o, dia, wea);
        w = ena && |wea;
        if (DOREG_A) begin
            if (PRIO_A == "RSTREG") begin
                if (rstrega) reg_a = SRVAL_A; else if (regcea) reg_a = lat_a;
            end else if (regcea)
                reg_a = rstrega ? SRVAL_A : lat_a;
        end
        if (w) m[addra] = n;
        if (ena)
            lat_a = rstrama ? SRVAL_A : (w && WMODE_A == "NO_CHANGE") ? lat_a : (w && WMODE_A == "WRITE_FIRST") ? n : o;
    end

    always @(posedge clkb) begin : port_b
        reg [DW+PW-1:0] o, n;
        reg w;
        o = m[addrb];
        n = merge(o, dib, web);
        w = enb && |web;
        if (DOREG_B) begin
            if (PRIO_B == "RSTREG") begin
                if (rstregb) reg_b = SRVAL_B; else if (regceb) reg_b = lat_b;
            end else if (regceb)
                reg_b = rstregb ? SRVAL_B : lat_b;
        end
        if (w) m[addrb] = n;
        if (enb)
            lat_b = rstramb ? SRVAL_B : (w && WMODE_B == "NO_CHANGE") ? lat_b : (w && WMODE_B == "WRITE_FIRST") ? n : o;
    end

    assign qa = DOREG_A ? reg_a : lat_a;
    assign qb = DOREG_B ? reg_b : lat_b;
endmodule

module ofx_chk18 #(parameter WMODE_A = "READ_FIRST", parameter WMODE_B = "READ_FIRST",
                   parameter integer DOREG_A = 0, parameter integer DOREG_B = 0,
                   parameter PRIO_A = "RSTREG", parameter PRIO_B = "RSTREG",
                   parameter [17:0] INIT_A = 0, parameter [17:0] INIT_B = 0,
                   parameter [17:0] SRVAL_A = 0, parameter [17:0] SRVAL_B = 0,
                   parameter [3:0] INV_A = 0, parameter [3:0] INV_B = 0)
    (input clka, ena, rstrama, rstrega, regcea, input [13:0] addra, input [1:0] wea, input [17:0] dia,
     input clkb, enb, rstramb, rstregb, regceb, input [13:0] addrb, input [1:0] web, input [17:0] dib,
     output [17:0] qa_ref, qa_dut, qb_ref, qb_dut);
    ofx_ref_tdp #(.DW(16), .PW(2), .AW(10), .WMODE_A(WMODE_A), .WMODE_B(WMODE_B), .DOREG_A(DOREG_A),
                  .DOREG_B(DOREG_B), .PRIO_A(PRIO_A), .PRIO_B(PRIO_B), .INIT_A(INIT_A), .INIT_B(INIT_B),
                  .SRVAL_A(SRVAL_A), .SRVAL_B(SRVAL_B)) r (
        clka ^ INV_A[0], ena ^ INV_A[1], rstrama ^ INV_A[2], rstrega ^ INV_A[3], regcea, addra[13:4], wea, dia, qa_ref,
        clkb ^ INV_B[0], enb ^ INV_B[1], rstramb ^ INV_B[2], rstregb ^ INV_B[3], regceb, addrb[13:4], web, dib, qb_ref);
    RAMB18E1 #(.RAM_MODE("TDP"), .READ_WIDTH_A(18), .WRITE_WIDTH_A(18), .READ_WIDTH_B(18), .WRITE_WIDTH_B(18),
               .WRITE_MODE_A(WMODE_A), .WRITE_MODE_B(WMODE_B), .DOA_REG(DOREG_A), .DOB_REG(DOREG_B),
               .RSTREG_PRIORITY_A(PRIO_A), .RSTREG_PRIORITY_B(PRIO_B), .INIT_A(INIT_A), .INIT_B(INIT_B),
               .SRVAL_A(SRVAL_A), .SRVAL_B(SRVAL_B),
               .IS_CLKARDCLK_INVERTED(INV_A[0]), .IS_ENARDEN_INVERTED(INV_A[1]),
               .IS_RSTRAMARSTRAM_INVERTED(INV_A[2]), .IS_RSTREGARSTREG_INVERTED(INV_A[3]),
               .IS_CLKBWRCLK_INVERTED(INV_B[0]), .IS_ENBWREN_INVERTED(INV_B[1]),
               .IS_RSTRAMB_INVERTED(INV_B[2]), .IS_RSTREGB_INVERTED(INV_B[3])) u (
        .CLKARDCLK(clka), .ENARDEN(ena), .RSTRAMARSTRAM(rstrama), .RSTREGARSTREG(rstrega), .REGCEAREGCE(regcea),
        .ADDRARDADDR(addra), .WEA(wea), .DIADI(dia[15:0]), .DIPADIP(dia[17:16]),
        .DOADO(qa_dut[15:0]), .DOPADOP(qa_dut[17:16]),
        .CLKBWRCLK(clkb), .ENBWREN(enb), .RSTRAMB(rstramb), .RSTREGB(rstregb), .REGCEB(regceb),
        .ADDRBWRADDR(addrb), .WEBWE({2'b00, web}), .DIBDI(dib[15:0]), .DIPBDIP(dib[17:16]),
        .DOBDO(qb_dut[15:0]), .DOPBDOP(qb_dut[17:16]));
endmodule

module ofx_chk36 #(parameter WMODE_A = "READ_FIRST", parameter WMODE_B = "READ_FIRST",
                   parameter integer DOREG_A = 0, parameter integer DOREG_B = 0,
                   parameter PRIO_A = "RSTREG", parameter PRIO_B = "RSTREG",
                   parameter [35:0] INIT_A = 0, parameter [35:0] INIT_B = 0,
                   parameter [35:0] SRVAL_A = 0, parameter [35:0] SRVAL_B = 0,
                   parameter [3:0] INV_A = 0, parameter [3:0] INV_B = 0)
    (input clka, ena, rstrama, rstrega, regcea, input [14:0] addra, input [3:0] wea, input [35:0] dia,
     input clkb, enb, rstramb, rstregb, regceb, input [14:0] addrb, input [3:0] web, input [35:0] dib,
     output [35:0] qa_ref, qa_dut, qb_ref, qb_dut);
    ofx_ref_tdp #(.DW(32), .PW(4), .AW(10), .WMODE_A(WMODE_A), .WMODE_B(WMODE_B), .DOREG_A(DOREG_A),
                  .DOREG_B(DOREG_B), .PRIO_A(PRIO_A), .PRIO_B(PRIO_B), .INIT_A(INIT_A), .INIT_B(INIT_B),
                  .SRVAL_A(SRVAL_A), .SRVAL_B(SRVAL_B)) r (
        clka ^ INV_A[0], ena ^ INV_A[1], rstrama ^ INV_A[2], rstrega ^ INV_A[3], regcea, addra[14:5], wea, dia, qa_ref,
        clkb ^ INV_B[0], enb ^ INV_B[1], rstramb ^ INV_B[2], rstregb ^ INV_B[3], regceb, addrb[14:5], web, dib, qb_ref);
    RAMB36E1 #(.RAM_MODE("TDP"), .READ_WIDTH_A(36), .WRITE_WIDTH_A(36), .READ_WIDTH_B(36), .WRITE_WIDTH_B(36),
               .WRITE_MODE_A(WMODE_A), .WRITE_MODE_B(WMODE_B), .DOA_REG(DOREG_A), .DOB_REG(DOREG_B),
               .RSTREG_PRIORITY_A(PRIO_A), .RSTREG_PRIORITY_B(PRIO_B), .INIT_A(INIT_A), .INIT_B(INIT_B),
               .SRVAL_A(SRVAL_A), .SRVAL_B(SRVAL_B),
               .IS_CLKARDCLK_INVERTED(INV_A[0]), .IS_ENARDEN_INVERTED(INV_A[1]),
               .IS_RSTRAMARSTRAM_INVERTED(INV_A[2]), .IS_RSTREGARSTREG_INVERTED(INV_A[3]),
               .IS_CLKBWRCLK_INVERTED(INV_B[0]), .IS_ENBWREN_INVERTED(INV_B[1]),
               .IS_RSTRAMB_INVERTED(INV_B[2]), .IS_RSTREGB_INVERTED(INV_B[3])) u (
        .CLKARDCLK(clka), .ENARDEN(ena), .RSTRAMARSTRAM(rstrama), .RSTREGARSTREG(rstrega), .REGCEAREGCE(regcea),
        .ADDRARDADDR({1'b0, addra}), .WEA(wea), .DIADI(dia[31:0]), .DIPADIP(dia[35:32]),
        .DOADO(qa_dut[31:0]), .DOPADOP(qa_dut[35:32]),
        .CLKBWRCLK(clkb), .ENBWREN(enb), .RSTRAMB(rstramb), .RSTREGB(rstregb), .REGCEB(regceb),
        .ADDRBWRADDR({1'b0, addrb}), .WEBWE({4'b0000, web}), .DIBDI(dib[31:0]), .DIPBDIP(dib[35:32]),
        .DOBDO(qb_dut[31:0]), .DOPBDOP(qb_dut[35:32]),
        .CASCADEINA(1'b0), .CASCADEINB(1'b0), .INJECTDBITERR(1'b0), .INJECTSBITERR(1'b0));
endmodule

module tb_ref;
    reg clk = 0, clk2 = 0;
    always #5 clk = ~clk;
    initial begin #3.3; forever begin clk2 = ~clk2; #7; end end

    reg ena = 0, rstrama = 0, rstrega = 0, regcea = 0, enb = 0, rstramb = 0, rstregb = 0, regceb = 0;
    reg [14:0] addra = 0, addrb = 0;
    reg [3:0] wea = 0, web = 0;
    reg [35:0] dia = 0, dib = 0;

    localparam integer N = 5;
    wire [35:0] qa_ref [0:N-1], qa_dut [0:N-1], qb_ref [0:N-1], qb_dut [0:N-1];
    ofx_chk18 #(.WMODE_A("READ_FIRST"), .WMODE_B("WRITE_FIRST"), .DOREG_A(1), .DOREG_B(1), .PRIO_A("RSTREG"),
                .PRIO_B("REGCE"), .INIT_A(18'h2ABCD), .INIT_B(18'h1F00F), .SRVAL_A(18'h15A5A), .SRVAL_B(18'h0C3C3)) c0 (
        clk, ena, rstrama, rstrega, regcea, addra[13:0], wea[1:0], dia[17:0],
        clk2, enb, rstramb, rstregb, regceb, addrb[13:0], web[1:0], dib[17:0],
        qa_ref[0][17:0], qa_dut[0][17:0], qb_ref[0][17:0], qb_dut[0][17:0]);
    ofx_chk18 #(.WMODE_A("NO_CHANGE"), .WMODE_B("READ_FIRST"), .DOREG_A(1), .DOREG_B(0), .PRIO_A("REGCE"),
                .INIT_A(18'h3C001), .INIT_B(18'h00777), .SRVAL_A(18'h2E2E2), .SRVAL_B(18'h31111),
                .INV_A(4'b1111), .INV_B(4'b0111)) c1 (
        clk, ena, rstrama, rstrega, regcea, addra[13:0], wea[1:0], dia[17:0],
        clk2, enb, rstramb, rstregb, regceb, addrb[13:0], web[1:0], dib[17:0],
        qa_ref[1][17:0], qa_dut[1][17:0], qb_ref[1][17:0], qb_dut[1][17:0]);
    ofx_chk18 #(.WMODE_A("WRITE_FIRST"), .WMODE_B("NO_CHANGE"), .INIT_A(18'h00001), .INIT_B(18'h20000),
                .SRVAL_A(18'h3FFFF), .SRVAL_B(18'h12345), .INV_A(4'b1000)) c2 (
        clk, ena, rstrama, rstrega, regcea, addra[13:0], wea[1:0], dia[17:0],
        clk2, enb, rstramb, rstregb, regceb, addrb[13:0], web[1:0], dib[17:0],
        qa_ref[2][17:0], qa_dut[2][17:0], qb_ref[2][17:0], qb_dut[2][17:0]);
    ofx_chk36 #(.WMODE_A("WRITE_FIRST"), .WMODE_B("NO_CHANGE"), .DOREG_A(1), .DOREG_B(1), .PRIO_A("REGCE"),
                .PRIO_B("RSTREG"), .INIT_A(36'h9_8765_4321), .INIT_B(36'h1_0000_0001), .SRVAL_A(36'hA_5A5A_5A5A),
                .SRVAL_B(36'h5_A5A5_A5A5), .INV_B(4'b1001)) c3 (
        clk, ena, rstrama, rstrega, regcea, addra, wea, dia,
        clk2, enb, rstramb, rstregb, regceb, addrb, web, dib,
        qa_ref[3], qa_dut[3], qb_ref[3], qb_dut[3]);
    ofx_chk36 #(.INIT_A(36'hF_0000_000F), .SRVAL_A(36'h0_FFFF_0000), .SRVAL_B(36'hC_CCCC_CCCC), .INV_A(4'b0110)) c4 (
        clk, ena, rstrama, rstrega, regcea, addra, wea, dia,
        clk2, enb, rstramb, rstregb, regceb, addrb, web, dib,
        qa_ref[4], qa_dut[4], qb_ref[4], qb_dut[4]);
    for (genvar g = 0; g < 3; g = g + 1) begin : hi
        assign qa_ref[g][35:18] = 0; assign qa_dut[g][35:18] = 0; assign qb_ref[g][35:18] = 0; assign qb_dut[g][35:18] = 0;
    end

    integer cycles, k, ca [0:N-1], ba [0:N-1], cb [0:N-1], bb [0:N-1];
    initial begin
        if (!$value$plusargs("cycles=%d", cycles)) cycles = 20000;
        for (k = 0; k < N; k = k + 1) begin ca[k] = 0; ba[k] = 0; cb[k] = 0; bb[k] = 0; end
    end

    task automatic port_a; begin
        ena = ($random % 4) != 0; wea = $random; rstrama = ($random % 8) == 0; rstrega = ($random % 8) == 0;
        regcea = $random; addra = $random; addra[14:10] = {$random} % 24; dia = {$random, $random};
    end endtask
    task automatic port_b; begin
        enb = ($random % 4) != 0; web = $random; rstramb = ($random % 8) == 0; rstregb = ($random % 8) == 0;
        regceb = $random; addrb = $random; addrb[14:10] = {$random} % 24; dib = {$random, $random};
    end endtask

    integer n;
    initial begin
        #2.5;
        for (n = 0; n < cycles; n = n + 1) begin
            for (k = 0; k < N; k = k + 1) begin
                ca[k] = ca[k] + 1;
                if (qa_ref[k] !== qa_dut[k]) begin
                    ba[k] = ba[k] + 1;
                    if (ba[k] < 4) $display("MISMATCH c%0d port A t=%0t ref %h model %h", k, $time, qa_ref[k], qa_dut[k]);
                end
            end
            port_a;
            #5;
        end
        for (k = 0; k < N; k = k + 1)
            $display("RESULT ref_c%0d compared %0d mismatches %0d", k, ca[k] + cb[k], ba[k] + bb[k]);
        $finish;
    end
    initial begin
        #6.8;
        forever begin
            for (k = 0; k < N; k = k + 1) begin
                cb[k] = cb[k] + 1;
                if (qb_ref[k] !== qb_dut[k]) begin
                    bb[k] = bb[k] + 1;
                    if (bb[k] < 4) $display("MISMATCH c%0d port B t=%0t ref %h model %h", k, $time, qb_ref[k], qb_dut[k]);
                end
            end
            port_b;
            #7;
        end
    end
endmodule
