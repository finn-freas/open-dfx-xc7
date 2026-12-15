`timescale 1ns/1ps

module ofx_bram_core (clka, ena, rstrama, rstrega, regcea, addra, dia, dipa, wea, doa, dopa,
                      clkb, enb, rstramb, rstregb, regceb, addrb, dib, dipb, web, dob, dopb);
    parameter integer N = 16384;
    parameter integer AW = 14;
    parameter integer W = 16;
    parameter integer PW = 2;
    parameter integer WEA_W = 2;
    parameter integer WEB_W = 4;
    parameter [N-1:0] INIT = 0;
    parameter [N/8-1:0] INITP = 0;
    parameter [W+PW-1:0] INIT_A = 0;
    parameter [W+PW-1:0] INIT_B = 0;
    parameter [W+PW-1:0] SRVAL_A = 0;
    parameter [W+PW-1:0] SRVAL_B = 0;
    parameter RAM_MODE = "TDP";
    parameter integer READ_WIDTH_A = 0;
    parameter integer READ_WIDTH_B = 0;
    parameter integer WRITE_WIDTH_A = 0;
    parameter integer WRITE_WIDTH_B = 0;
    parameter WRITE_MODE_A = "WRITE_FIRST";
    parameter WRITE_MODE_B = "WRITE_FIRST";
    parameter integer DOA_REG = 0;
    parameter integer DOB_REG = 0;
    parameter RSTREG_PRIORITY_A = "RSTREG";
    parameter RSTREG_PRIORITY_B = "RSTREG";
    parameter NAME = "RAMB18E1";

    input clka, ena, rstrama, rstrega, regcea;
    input [AW-1:0] addra;
    input [W-1:0] dia;
    input [PW-1:0] dipa;
    input [WEA_W-1:0] wea;
    output [W-1:0] doa;
    output [PW-1:0] dopa;
    input clkb, enb, rstramb, rstregb, regceb;
    input [AW-1:0] addrb;
    input [W-1:0] dib;
    input [PW-1:0] dipb;
    input [WEB_W-1:0] web;
    output [W-1:0] dob;
    output [PW-1:0] dopb;

    localparam integer WIDE = 2 * (W + PW);
    localparam SDP = RAM_MODE == "SDP";
    localparam integer RA = READ_WIDTH_A;
    localparam integer WA = SDP ? 0 : WRITE_WIDTH_A;
    localparam integer RB = SDP ? 0 : READ_WIDTH_B;
    localparam integer WB = WRITE_WIDTH_B;

    function integer dbits(input integer w);
        dbits = w == 1 ? 1 : w == 2 ? 2 : w == 4 ? 4 : w == 9 ? 8 : w == 18 ? 16 : w == 36 ? 32 : w == 72 ? 64 : 0;
    endfunction
    function integer pbits(input integer w);
        pbits = w == 9 ? 1 : w == 18 ? 2 : w == 36 ? 4 : w == 72 ? 8 : 0;
    endfunction
    function okw(input integer w, input integer maxw);
        okw = (w == 0 || dbits(w) != 0) && w <= maxw;
    endfunction
    function okm(input [8*12-1:0] m);
        okm = m == "WRITE_FIRST" || m == "READ_FIRST" || m == "NO_CHANGE";
    endfunction

    function [2*W-1:0] ival_d(input [W+PW-1:0] lo, input [W+PW-1:0] hi, input integer w);
        integer i;
        begin
            ival_d = 0;
            if (w == WIDE)
                ival_d = {hi[W-1:0], lo[W-1:0]};
            else
                for (i = 0; i < dbits(w); i = i + 1)
                    ival_d[i] = lo[i];
        end
    endfunction
    function [2*PW-1:0] ival_p(input [W+PW-1:0] lo, input [W+PW-1:0] hi, input integer w);
        integer j;
        begin
            ival_p = 0;
            if (w == WIDE)
                ival_p = {hi[W+PW-1:W], lo[W+PW-1:W]};
            else
                for (j = 0; j < pbits(w); j = j + 1)
                    ival_p[j] = lo[dbits(w) + j];
        end
    endfunction

    reg [N-1:0] mem = INIT;
    reg [N/8-1:0] memp = INITP;

    reg [2*W-1:0] lat_a = ival_d(INIT_A, INIT_B, RA), reg_a = ival_d(INIT_A, INIT_B, RA);
    reg [2*PW-1:0] latp_a = ival_p(INIT_A, INIT_B, RA), regp_a = ival_p(INIT_A, INIT_B, RA);
    reg [2*W-1:0] lat_b = ival_d(INIT_B, {W+PW{1'b0}}, RB), reg_b = ival_d(INIT_B, {W+PW{1'b0}}, RB);
    reg [2*PW-1:0] latp_b = ival_p(INIT_B, {W+PW{1'b0}}, RB), regp_b = ival_p(INIT_B, {W+PW{1'b0}}, RB);

    wire [2*W-1:0] out_a = DOA_REG ? reg_a : lat_a;
    wire [2*PW-1:0] outp_a = DOA_REG ? regp_a : latp_a;
    wire [2*W-1:0] out_b = DOB_REG ? reg_b : lat_b;
    wire [2*PW-1:0] outp_b = DOB_REG ? regp_b : latp_b;
    assign doa = out_a[W-1:0];
    assign dopa = outp_a[PW-1:0];
    assign dob = (SDP && RA == WIDE) ? out_a[2*W-1:W] : out_b[W-1:0];
    assign dopb = (SDP && RA == WIDE) ? outp_a[2*PW-1:PW] : outp_b[PW-1:0];

    wire [2*W-1:0] din_wide = {dib, dia};
    wire [2*PW-1:0] dinp_wide = {dipb, dipa};

    initial begin
        if (!(RAM_MODE == "TDP" || RAM_MODE == "SDP") || (SDP && (READ_WIDTH_B != 0 || WRITE_WIDTH_A != 0))
                || !okw(RA, SDP ? WIDE : W + PW) || !okw(WA, W + PW) || !okw(RB, W + PW) || !okw(WB, SDP ? WIDE : W + PW)) begin
            $display("ERROR: %s %m: RAM_MODE %0s, READ_WIDTH_A/B %0d/%0d, WRITE_WIDTH_A/B %0d/%0d is not modelled",
                     NAME, RAM_MODE, READ_WIDTH_A, READ_WIDTH_B, WRITE_WIDTH_A, WRITE_WIDTH_B);
            $finish;
        end
        if (!okm(WRITE_MODE_A) || !okm(WRITE_MODE_B)) begin
            $display("ERROR: %s %m: WRITE_MODE_A/B %0s/%0s is not modelled (WRITE_FIRST, READ_FIRST, NO_CHANGE)",
                     NAME, WRITE_MODE_A, WRITE_MODE_B);
            $finish;
        end
    end

    task automatic port_edge(input integer rw, input integer ww, input [AW-1:0] addr, input [2*W-1:0] din,
                             input [2*PW-1:0] dinp, input [7:0] we, input en, input rstram, input rstreg,
                             input regce, input integer doreg, input [8*12-1:0] wmode, input [8*6-1:0] prio,
                             input [W+PW-1:0] srlo, input [W+PW-1:0] srhi, input is_a);
        integer i, j, wd, wp, rd, rp, woff, roff, loc;
        reg wr, hit;
        reg [2*W-1:0] nd, od;
        reg [2*PW-1:0] np, op;
        begin
            wd = dbits(ww); wp = pbits(ww); rd = dbits(rw); rp = pbits(rw);
            woff = wd ? (addr & ~(wd - 1)) : 0;
            roff = rd ? (addr & ~(rd - 1)) : 0;
            wr = en && wd != 0 && |we;
            od = is_a ? lat_a : lat_b;
            op = is_a ? latp_a : latp_b;
            nd = 0; np = 0;
            for (i = 0; i < rd; i = i + 1) begin
                loc = roff + i;
                hit = wr && wmode == "WRITE_FIRST" && loc >= woff && loc < woff + wd && we[wd >= 8 ? (loc - woff) / 8 : 0];
                nd[i] = hit ? din[loc - woff] : mem[loc];
            end
            for (j = 0; j < rp; j = j + 1) begin
                loc = roff / 8 + j;
                hit = wr && wmode == "WRITE_FIRST" && loc >= woff / 8 && loc < woff / 8 + wp && we[loc - woff / 8];
                np[j] = hit ? dinp[loc - woff / 8] : memp[loc];
            end
            if (wr) begin
                for (i = 0; i < wd; i = i + 1)
                    if (we[wd >= 8 ? i / 8 : 0])
                        mem[woff + i] <= din[i];
                for (j = 0; j < wp; j = j + 1)
                    if (we[j])
                        memp[woff / 8 + j] <= dinp[j];
            end
            if (en && rd != 0) begin
                if (rstram) begin
                    nd = ival_d(srlo, srhi, rw);
                    np = ival_p(srlo, srhi, rw);
                end else if (wr && wmode == "NO_CHANGE") begin
                    nd = od;
                    np = op;
                end
                if (is_a) begin lat_a <= nd; latp_a <= np; end
                else begin lat_b <= nd; latp_b <= np; end
            end
            if (doreg && (prio == "RSTREG" ? (rstreg || regce) : regce)) begin
                if (is_a) begin
                    reg_a <= rstreg ? ival_d(srlo, srhi, rw) : lat_a;
                    regp_a <= rstreg ? ival_p(srlo, srhi, rw) : latp_a;
                end else begin
                    reg_b <= rstreg ? ival_d(srlo, srhi, rw) : lat_b;
                    regp_b <= rstreg ? ival_p(srlo, srhi, rw) : latp_b;
                end
            end
        end
    endtask

    wire wide_a = RA == WIDE;
    wire wide_b = WB == WIDE;

    always @(posedge clka)
        port_edge(RA, WA, addra, wide_a ? din_wide : {{W{1'b0}}, dia}, wide_a ? dinp_wide : {{PW{1'b0}}, dipa},
                  wea, ena, rstrama, rstrega, regcea, DOA_REG, WRITE_MODE_A, RSTREG_PRIORITY_A, SRVAL_A, SRVAL_B, 1'b1);

    always @(posedge clkb)
        port_edge(RB, WB, addrb, wide_b ? din_wide : {{W{1'b0}}, dib}, wide_b ? dinp_wide : {{PW{1'b0}}, dipb},
                  web, enb, rstramb, rstregb, regceb, DOB_REG, WRITE_MODE_B, RSTREG_PRIORITY_B, SRVAL_B,
                  {W+PW{1'b0}}, 1'b0);
endmodule

module RAMB18E1 (
    CLKARDCLK, CLKBWRCLK, ENARDEN, ENBWREN, REGCEAREGCE, REGCEB, RSTRAMARSTRAM, RSTRAMB, RSTREGARSTREG, RSTREGB, ADDRARDADDR, ADDRBWRADDR, DIADI, DIBDI, DIPADIP, DIPBDIP, WEA, WEBWE, DOADO, DOBDO, DOPADOP, DOPBDOP);
    parameter [255:0] INIT_00 = 256'h0;
    parameter [255:0] INIT_01 = 256'h0;
    parameter [255:0] INIT_02 = 256'h0;
    parameter [255:0] INIT_03 = 256'h0;
    parameter [255:0] INIT_04 = 256'h0;
    parameter [255:0] INIT_05 = 256'h0;
    parameter [255:0] INIT_06 = 256'h0;
    parameter [255:0] INIT_07 = 256'h0;
    parameter [255:0] INIT_08 = 256'h0;
    parameter [255:0] INIT_09 = 256'h0;
    parameter [255:0] INIT_0A = 256'h0;
    parameter [255:0] INIT_0B = 256'h0;
    parameter [255:0] INIT_0C = 256'h0;
    parameter [255:0] INIT_0D = 256'h0;
    parameter [255:0] INIT_0E = 256'h0;
    parameter [255:0] INIT_0F = 256'h0;
    parameter [255:0] INIT_10 = 256'h0;
    parameter [255:0] INIT_11 = 256'h0;
    parameter [255:0] INIT_12 = 256'h0;
    parameter [255:0] INIT_13 = 256'h0;
    parameter [255:0] INIT_14 = 256'h0;
    parameter [255:0] INIT_15 = 256'h0;
    parameter [255:0] INIT_16 = 256'h0;
    parameter [255:0] INIT_17 = 256'h0;
    parameter [255:0] INIT_18 = 256'h0;
    parameter [255:0] INIT_19 = 256'h0;
    parameter [255:0] INIT_1A = 256'h0;
    parameter [255:0] INIT_1B = 256'h0;
    parameter [255:0] INIT_1C = 256'h0;
    parameter [255:0] INIT_1D = 256'h0;
    parameter [255:0] INIT_1E = 256'h0;
    parameter [255:0] INIT_1F = 256'h0;
    parameter [255:0] INIT_20 = 256'h0;
    parameter [255:0] INIT_21 = 256'h0;
    parameter [255:0] INIT_22 = 256'h0;
    parameter [255:0] INIT_23 = 256'h0;
    parameter [255:0] INIT_24 = 256'h0;
    parameter [255:0] INIT_25 = 256'h0;
    parameter [255:0] INIT_26 = 256'h0;
    parameter [255:0] INIT_27 = 256'h0;
    parameter [255:0] INIT_28 = 256'h0;
    parameter [255:0] INIT_29 = 256'h0;
    parameter [255:0] INIT_2A = 256'h0;
    parameter [255:0] INIT_2B = 256'h0;
    parameter [255:0] INIT_2C = 256'h0;
    parameter [255:0] INIT_2D = 256'h0;
    parameter [255:0] INIT_2E = 256'h0;
    parameter [255:0] INIT_2F = 256'h0;
    parameter [255:0] INIT_30 = 256'h0;
    parameter [255:0] INIT_31 = 256'h0;
    parameter [255:0] INIT_32 = 256'h0;
    parameter [255:0] INIT_33 = 256'h0;
    parameter [255:0] INIT_34 = 256'h0;
    parameter [255:0] INIT_35 = 256'h0;
    parameter [255:0] INIT_36 = 256'h0;
    parameter [255:0] INIT_37 = 256'h0;
    parameter [255:0] INIT_38 = 256'h0;
    parameter [255:0] INIT_39 = 256'h0;
    parameter [255:0] INIT_3A = 256'h0;
    parameter [255:0] INIT_3B = 256'h0;
    parameter [255:0] INIT_3C = 256'h0;
    parameter [255:0] INIT_3D = 256'h0;
    parameter [255:0] INIT_3E = 256'h0;
    parameter [255:0] INIT_3F = 256'h0;
    parameter [255:0] INITP_00 = 256'h0;
    parameter [255:0] INITP_01 = 256'h0;
    parameter [255:0] INITP_02 = 256'h0;
    parameter [255:0] INITP_03 = 256'h0;
    parameter [255:0] INITP_04 = 256'h0;
    parameter [255:0] INITP_05 = 256'h0;
    parameter [255:0] INITP_06 = 256'h0;
    parameter [255:0] INITP_07 = 256'h0;
    parameter [17:0] INIT_A = 0;
    parameter [17:0] INIT_B = 0;
    parameter [17:0] SRVAL_A = 0;
    parameter [17:0] SRVAL_B = 0;
    parameter integer DOA_REG = 0;
    parameter integer DOB_REG = 0;
    parameter INIT_FILE = "NONE";
    parameter RAM_MODE = "TDP";
    parameter RDADDR_COLLISION_HWCONFIG = "DELAYED_WRITE";
    parameter integer READ_WIDTH_A = 0;
    parameter integer READ_WIDTH_B = 0;
    parameter RSTREG_PRIORITY_A = "RSTREG";
    parameter RSTREG_PRIORITY_B = "RSTREG";
    parameter SIM_COLLISION_CHECK = "ALL";
    parameter SIM_DEVICE = "7SERIES";
    parameter WRITE_MODE_A = "WRITE_FIRST";
    parameter WRITE_MODE_B = "WRITE_FIRST";
    parameter integer WRITE_WIDTH_A = 0;
    parameter integer WRITE_WIDTH_B = 0;
    parameter [0:0] IS_CLKARDCLK_INVERTED = 1'b0;
    parameter [0:0] IS_CLKBWRCLK_INVERTED = 1'b0;
    parameter [0:0] IS_ENARDEN_INVERTED = 1'b0;
    parameter [0:0] IS_ENBWREN_INVERTED = 1'b0;
    parameter [0:0] IS_RSTRAMARSTRAM_INVERTED = 1'b0;
    parameter [0:0] IS_RSTRAMB_INVERTED = 1'b0;
    parameter [0:0] IS_RSTREGARSTREG_INVERTED = 1'b0;
    parameter [0:0] IS_RSTREGB_INVERTED = 1'b0;
    input CLKARDCLK, CLKBWRCLK, ENARDEN, ENBWREN, REGCEAREGCE, REGCEB, RSTRAMARSTRAM, RSTRAMB, RSTREGARSTREG, RSTREGB;
    input [13:0] ADDRARDADDR, ADDRBWRADDR;
    input [15:0] DIADI, DIBDI;
    input [1:0] DIPADIP, DIPBDIP;
    input [1:0] WEA;
    input [3:0] WEBWE;
    output [15:0] DOADO, DOBDO;
    output [1:0] DOPADOP, DOPBDOP;

    initial begin
        if (INIT_FILE != "NONE") begin
            $display("ERROR: RAMB18E1 %m: INIT_FILE / cascading (RAM_EXTENSION_*) / ECC are not modelled");
            $finish;
        end
    end

    ofx_bram_core #(.N(16384), .AW(14), .W(16), .PW(2), .WEA_W(2), .WEB_W(4),
        .INIT({INIT_3F, INIT_3E, INIT_3D, INIT_3C, INIT_3B, INIT_3A, INIT_39, INIT_38, INIT_37, INIT_36, INIT_35, INIT_34, INIT_33, INIT_32, INIT_31, INIT_30, INIT_2F, INIT_2E, INIT_2D, INIT_2C, INIT_2B, INIT_2A, INIT_29, INIT_28, INIT_27, INIT_26, INIT_25, INIT_24, INIT_23, INIT_22, INIT_21, INIT_20, INIT_1F, INIT_1E, INIT_1D, INIT_1C, INIT_1B, INIT_1A, INIT_19, INIT_18, INIT_17, INIT_16, INIT_15, INIT_14, INIT_13, INIT_12, INIT_11, INIT_10, INIT_0F, INIT_0E, INIT_0D, INIT_0C, INIT_0B, INIT_0A, INIT_09, INIT_08, INIT_07, INIT_06, INIT_05, INIT_04, INIT_03, INIT_02, INIT_01, INIT_00}),
        .INITP({INITP_07, INITP_06, INITP_05, INITP_04, INITP_03, INITP_02, INITP_01, INITP_00}),
        .INIT_A(INIT_A), .INIT_B(INIT_B), .SRVAL_A(SRVAL_A), .SRVAL_B(SRVAL_B), .RAM_MODE(RAM_MODE),
        .READ_WIDTH_A(READ_WIDTH_A), .READ_WIDTH_B(READ_WIDTH_B), .WRITE_WIDTH_A(WRITE_WIDTH_A),
        .WRITE_WIDTH_B(WRITE_WIDTH_B), .WRITE_MODE_A(WRITE_MODE_A), .WRITE_MODE_B(WRITE_MODE_B),
        .DOA_REG(DOA_REG), .DOB_REG(DOB_REG), .RSTREG_PRIORITY_A(RSTREG_PRIORITY_A),
        .RSTREG_PRIORITY_B(RSTREG_PRIORITY_B), .NAME("RAMB18E1")) core (
        .clka(CLKARDCLK ^ IS_CLKARDCLK_INVERTED), .ena(ENARDEN ^ IS_ENARDEN_INVERTED),
        .rstrama(RSTRAMARSTRAM ^ IS_RSTRAMARSTRAM_INVERTED), .rstrega(RSTREGARSTREG ^ IS_RSTREGARSTREG_INVERTED),
        .regcea(REGCEAREGCE), .addra(ADDRARDADDR[13:0]), .dia(DIADI), .dipa(DIPADIP), .wea(WEA),
        .doa(DOADO), .dopa(DOPADOP),
        .clkb(CLKBWRCLK ^ IS_CLKBWRCLK_INVERTED), .enb(ENBWREN ^ IS_ENBWREN_INVERTED),
        .rstramb(RSTRAMB ^ IS_RSTRAMB_INVERTED), .rstregb(RSTREGB ^ IS_RSTREGB_INVERTED),
        .regceb(REGCEB), .addrb(ADDRBWRADDR[13:0]), .dib(DIBDI), .dipb(DIPBDIP), .web(WEBWE),
        .dob(DOBDO), .dopb(DOPBDOP));
endmodule

module RAMB36E1 (
    CLKARDCLK, CLKBWRCLK, ENARDEN, ENBWREN, REGCEAREGCE, REGCEB, RSTRAMARSTRAM, RSTRAMB, RSTREGARSTREG, RSTREGB, ADDRARDADDR, ADDRBWRADDR, DIADI, DIBDI, DIPADIP, DIPBDIP, WEA, WEBWE, DOADO, DOBDO, DOPADOP, DOPBDOP, CASCADEINA, CASCADEINB, INJECTDBITERR, INJECTSBITERR, CASCADEOUTA, CASCADEOUTB, ECCPARITY, RDADDRECC, SBITERR, DBITERR);
    parameter [255:0] INIT_00 = 256'h0;
    parameter [255:0] INIT_01 = 256'h0;
    parameter [255:0] INIT_02 = 256'h0;
    parameter [255:0] INIT_03 = 256'h0;
    parameter [255:0] INIT_04 = 256'h0;
    parameter [255:0] INIT_05 = 256'h0;
    parameter [255:0] INIT_06 = 256'h0;
    parameter [255:0] INIT_07 = 256'h0;
    parameter [255:0] INIT_08 = 256'h0;
    parameter [255:0] INIT_09 = 256'h0;
    parameter [255:0] INIT_0A = 256'h0;
    parameter [255:0] INIT_0B = 256'h0;
    parameter [255:0] INIT_0C = 256'h0;
    parameter [255:0] INIT_0D = 256'h0;
    parameter [255:0] INIT_0E = 256'h0;
    parameter [255:0] INIT_0F = 256'h0;
    parameter [255:0] INIT_10 = 256'h0;
    parameter [255:0] INIT_11 = 256'h0;
    parameter [255:0] INIT_12 = 256'h0;
    parameter [255:0] INIT_13 = 256'h0;
    parameter [255:0] INIT_14 = 256'h0;
    parameter [255:0] INIT_15 = 256'h0;
    parameter [255:0] INIT_16 = 256'h0;
    parameter [255:0] INIT_17 = 256'h0;
    parameter [255:0] INIT_18 = 256'h0;
    parameter [255:0] INIT_19 = 256'h0;
    parameter [255:0] INIT_1A = 256'h0;
    parameter [255:0] INIT_1B = 256'h0;
    parameter [255:0] INIT_1C = 256'h0;
    parameter [255:0] INIT_1D = 256'h0;
    parameter [255:0] INIT_1E = 256'h0;
    parameter [255:0] INIT_1F = 256'h0;
    parameter [255:0] INIT_20 = 256'h0;
    parameter [255:0] INIT_21 = 256'h0;
    parameter [255:0] INIT_22 = 256'h0;
    parameter [255:0] INIT_23 = 256'h0;
    parameter [255:0] INIT_24 = 256'h0;
    parameter [255:0] INIT_25 = 256'h0;
    parameter [255:0] INIT_26 = 256'h0;
    parameter [255:0] INIT_27 = 256'h0;
    parameter [255:0] INIT_28 = 256'h0;
    parameter [255:0] INIT_29 = 256'h0;
    parameter [255:0] INIT_2A = 256'h0;
    parameter [255:0] INIT_2B = 256'h0;
    parameter [255:0] INIT_2C = 256'h0;
    parameter [255:0] INIT_2D = 256'h0;
    parameter [255:0] INIT_2E = 256'h0;
    parameter [255:0] INIT_2F = 256'h0;
    parameter [255:0] INIT_30 = 256'h0;
    parameter [255:0] INIT_31 = 256'h0;
    parameter [255:0] INIT_32 = 256'h0;
    parameter [255:0] INIT_33 = 256'h0;
    parameter [255:0] INIT_34 = 256'h0;
    parameter [255:0] INIT_35 = 256'h0;
    parameter [255:0] INIT_36 = 256'h0;
    parameter [255:0] INIT_37 = 256'h0;
    parameter [255:0] INIT_38 = 256'h0;
    parameter [255:0] INIT_39 = 256'h0;
    parameter [255:0] INIT_3A = 256'h0;
    parameter [255:0] INIT_3B = 256'h0;
    parameter [255:0] INIT_3C = 256'h0;
    parameter [255:0] INIT_3D = 256'h0;
    parameter [255:0] INIT_3E = 256'h0;
    parameter [255:0] INIT_3F = 256'h0;
    parameter [255:0] INIT_40 = 256'h0;
    parameter [255:0] INIT_41 = 256'h0;
    parameter [255:0] INIT_42 = 256'h0;
    parameter [255:0] INIT_43 = 256'h0;
    parameter [255:0] INIT_44 = 256'h0;
    parameter [255:0] INIT_45 = 256'h0;
    parameter [255:0] INIT_46 = 256'h0;
    parameter [255:0] INIT_47 = 256'h0;
    parameter [255:0] INIT_48 = 256'h0;
    parameter [255:0] INIT_49 = 256'h0;
    parameter [255:0] INIT_4A = 256'h0;
    parameter [255:0] INIT_4B = 256'h0;
    parameter [255:0] INIT_4C = 256'h0;
    parameter [255:0] INIT_4D = 256'h0;
    parameter [255:0] INIT_4E = 256'h0;
    parameter [255:0] INIT_4F = 256'h0;
    parameter [255:0] INIT_50 = 256'h0;
    parameter [255:0] INIT_51 = 256'h0;
    parameter [255:0] INIT_52 = 256'h0;
    parameter [255:0] INIT_53 = 256'h0;
    parameter [255:0] INIT_54 = 256'h0;
    parameter [255:0] INIT_55 = 256'h0;
    parameter [255:0] INIT_56 = 256'h0;
    parameter [255:0] INIT_57 = 256'h0;
    parameter [255:0] INIT_58 = 256'h0;
    parameter [255:0] INIT_59 = 256'h0;
    parameter [255:0] INIT_5A = 256'h0;
    parameter [255:0] INIT_5B = 256'h0;
    parameter [255:0] INIT_5C = 256'h0;
    parameter [255:0] INIT_5D = 256'h0;
    parameter [255:0] INIT_5E = 256'h0;
    parameter [255:0] INIT_5F = 256'h0;
    parameter [255:0] INIT_60 = 256'h0;
    parameter [255:0] INIT_61 = 256'h0;
    parameter [255:0] INIT_62 = 256'h0;
    parameter [255:0] INIT_63 = 256'h0;
    parameter [255:0] INIT_64 = 256'h0;
    parameter [255:0] INIT_65 = 256'h0;
    parameter [255:0] INIT_66 = 256'h0;
    parameter [255:0] INIT_67 = 256'h0;
    parameter [255:0] INIT_68 = 256'h0;
    parameter [255:0] INIT_69 = 256'h0;
    parameter [255:0] INIT_6A = 256'h0;
    parameter [255:0] INIT_6B = 256'h0;
    parameter [255:0] INIT_6C = 256'h0;
    parameter [255:0] INIT_6D = 256'h0;
    parameter [255:0] INIT_6E = 256'h0;
    parameter [255:0] INIT_6F = 256'h0;
    parameter [255:0] INIT_70 = 256'h0;
    parameter [255:0] INIT_71 = 256'h0;
    parameter [255:0] INIT_72 = 256'h0;
    parameter [255:0] INIT_73 = 256'h0;
    parameter [255:0] INIT_74 = 256'h0;
    parameter [255:0] INIT_75 = 256'h0;
    parameter [255:0] INIT_76 = 256'h0;
    parameter [255:0] INIT_77 = 256'h0;
    parameter [255:0] INIT_78 = 256'h0;
    parameter [255:0] INIT_79 = 256'h0;
    parameter [255:0] INIT_7A = 256'h0;
    parameter [255:0] INIT_7B = 256'h0;
    parameter [255:0] INIT_7C = 256'h0;
    parameter [255:0] INIT_7D = 256'h0;
    parameter [255:0] INIT_7E = 256'h0;
    parameter [255:0] INIT_7F = 256'h0;
    parameter [255:0] INITP_00 = 256'h0;
    parameter [255:0] INITP_01 = 256'h0;
    parameter [255:0] INITP_02 = 256'h0;
    parameter [255:0] INITP_03 = 256'h0;
    parameter [255:0] INITP_04 = 256'h0;
    parameter [255:0] INITP_05 = 256'h0;
    parameter [255:0] INITP_06 = 256'h0;
    parameter [255:0] INITP_07 = 256'h0;
    parameter [255:0] INITP_08 = 256'h0;
    parameter [255:0] INITP_09 = 256'h0;
    parameter [255:0] INITP_0A = 256'h0;
    parameter [255:0] INITP_0B = 256'h0;
    parameter [255:0] INITP_0C = 256'h0;
    parameter [255:0] INITP_0D = 256'h0;
    parameter [255:0] INITP_0E = 256'h0;
    parameter [255:0] INITP_0F = 256'h0;
    parameter [35:0] INIT_A = 0;
    parameter [35:0] INIT_B = 0;
    parameter [35:0] SRVAL_A = 0;
    parameter [35:0] SRVAL_B = 0;
    parameter integer DOA_REG = 0;
    parameter integer DOB_REG = 0;
    parameter INIT_FILE = "NONE";
    parameter RAM_MODE = "TDP";
    parameter RDADDR_COLLISION_HWCONFIG = "DELAYED_WRITE";
    parameter integer READ_WIDTH_A = 0;
    parameter integer READ_WIDTH_B = 0;
    parameter RSTREG_PRIORITY_A = "RSTREG";
    parameter RSTREG_PRIORITY_B = "RSTREG";
    parameter SIM_COLLISION_CHECK = "ALL";
    parameter SIM_DEVICE = "7SERIES";
    parameter WRITE_MODE_A = "WRITE_FIRST";
    parameter WRITE_MODE_B = "WRITE_FIRST";
    parameter integer WRITE_WIDTH_A = 0;
    parameter integer WRITE_WIDTH_B = 0;
    parameter [0:0] IS_CLKARDCLK_INVERTED = 1'b0;
    parameter [0:0] IS_CLKBWRCLK_INVERTED = 1'b0;
    parameter [0:0] IS_ENARDEN_INVERTED = 1'b0;
    parameter [0:0] IS_ENBWREN_INVERTED = 1'b0;
    parameter [0:0] IS_RSTRAMARSTRAM_INVERTED = 1'b0;
    parameter [0:0] IS_RSTRAMB_INVERTED = 1'b0;
    parameter [0:0] IS_RSTREGARSTREG_INVERTED = 1'b0;
    parameter [0:0] IS_RSTREGB_INVERTED = 1'b0;
    parameter EN_ECC_READ = "FALSE";
    parameter EN_ECC_WRITE = "FALSE";
    parameter RAM_EXTENSION_A = "NONE";
    parameter RAM_EXTENSION_B = "NONE";
    input CLKARDCLK, CLKBWRCLK, ENARDEN, ENBWREN, REGCEAREGCE, REGCEB, RSTRAMARSTRAM, RSTRAMB, RSTREGARSTREG, RSTREGB;
    input [15:0] ADDRARDADDR, ADDRBWRADDR;
    input [31:0] DIADI, DIBDI;
    input [3:0] DIPADIP, DIPBDIP;
    input [3:0] WEA;
    input [7:0] WEBWE;
    output [31:0] DOADO, DOBDO;
    output [3:0] DOPADOP, DOPBDOP;
    input CASCADEINA;
    input CASCADEINB;
    input INJECTDBITERR;
    input INJECTSBITERR;
    output CASCADEOUTA;
    output CASCADEOUTB;
    output [7:0] ECCPARITY;
    output [8:0] RDADDRECC;
    output SBITERR;
    output DBITERR;
    assign CASCADEOUTA = 1'b0;
    assign CASCADEOUTB = 1'b0;
    assign ECCPARITY = 8'h0;
    assign RDADDRECC = 9'h0;
    assign SBITERR = 1'b0;
    assign DBITERR = 1'b0;

    initial begin
        if (INIT_FILE != "NONE" || EN_ECC_READ != "FALSE" || EN_ECC_WRITE != "FALSE" || RAM_EXTENSION_A != "NONE" || RAM_EXTENSION_B != "NONE") begin
            $display("ERROR: RAMB36E1 %m: INIT_FILE / cascading (RAM_EXTENSION_*) / ECC are not modelled");
            $finish;
        end
    end

    ofx_bram_core #(.N(32768), .AW(15), .W(32), .PW(4), .WEA_W(4), .WEB_W(8),
        .INIT({INIT_7F, INIT_7E, INIT_7D, INIT_7C, INIT_7B, INIT_7A, INIT_79, INIT_78, INIT_77, INIT_76, INIT_75, INIT_74, INIT_73, INIT_72, INIT_71, INIT_70, INIT_6F, INIT_6E, INIT_6D, INIT_6C, INIT_6B, INIT_6A, INIT_69, INIT_68, INIT_67, INIT_66, INIT_65, INIT_64, INIT_63, INIT_62, INIT_61, INIT_60, INIT_5F, INIT_5E, INIT_5D, INIT_5C, INIT_5B, INIT_5A, INIT_59, INIT_58, INIT_57, INIT_56, INIT_55, INIT_54, INIT_53, INIT_52, INIT_51, INIT_50, INIT_4F, INIT_4E, INIT_4D, INIT_4C, INIT_4B, INIT_4A, INIT_49, INIT_48, INIT_47, INIT_46, INIT_45, INIT_44, INIT_43, INIT_42, INIT_41, INIT_40, INIT_3F, INIT_3E, INIT_3D, INIT_3C, INIT_3B, INIT_3A, INIT_39, INIT_38, INIT_37, INIT_36, INIT_35, INIT_34, INIT_33, INIT_32, INIT_31, INIT_30, INIT_2F, INIT_2E, INIT_2D, INIT_2C, INIT_2B, INIT_2A, INIT_29, INIT_28, INIT_27, INIT_26, INIT_25, INIT_24, INIT_23, INIT_22, INIT_21, INIT_20, INIT_1F, INIT_1E, INIT_1D, INIT_1C, INIT_1B, INIT_1A, INIT_19, INIT_18, INIT_17, INIT_16, INIT_15, INIT_14, INIT_13, INIT_12, INIT_11, INIT_10, INIT_0F, INIT_0E, INIT_0D, INIT_0C, INIT_0B, INIT_0A, INIT_09, INIT_08, INIT_07, INIT_06, INIT_05, INIT_04, INIT_03, INIT_02, INIT_01, INIT_00}),
        .INITP({INITP_0F, INITP_0E, INITP_0D, INITP_0C, INITP_0B, INITP_0A, INITP_09, INITP_08, INITP_07, INITP_06, INITP_05, INITP_04, INITP_03, INITP_02, INITP_01, INITP_00}),
        .INIT_A(INIT_A), .INIT_B(INIT_B), .SRVAL_A(SRVAL_A), .SRVAL_B(SRVAL_B), .RAM_MODE(RAM_MODE),
        .READ_WIDTH_A(READ_WIDTH_A), .READ_WIDTH_B(READ_WIDTH_B), .WRITE_WIDTH_A(WRITE_WIDTH_A),
        .WRITE_WIDTH_B(WRITE_WIDTH_B), .WRITE_MODE_A(WRITE_MODE_A), .WRITE_MODE_B(WRITE_MODE_B),
        .DOA_REG(DOA_REG), .DOB_REG(DOB_REG), .RSTREG_PRIORITY_A(RSTREG_PRIORITY_A),
        .RSTREG_PRIORITY_B(RSTREG_PRIORITY_B), .NAME("RAMB36E1")) core (
        .clka(CLKARDCLK ^ IS_CLKARDCLK_INVERTED), .ena(ENARDEN ^ IS_ENARDEN_INVERTED),
        .rstrama(RSTRAMARSTRAM ^ IS_RSTRAMARSTRAM_INVERTED), .rstrega(RSTREGARSTREG ^ IS_RSTREGARSTREG_INVERTED),
        .regcea(REGCEAREGCE), .addra(ADDRARDADDR[14:0]), .dia(DIADI), .dipa(DIPADIP), .wea(WEA),
        .doa(DOADO), .dopa(DOPADOP),
        .clkb(CLKBWRCLK ^ IS_CLKBWRCLK_INVERTED), .enb(ENBWREN ^ IS_ENBWREN_INVERTED),
        .rstramb(RSTRAMB ^ IS_RSTRAMB_INVERTED), .rstregb(RSTREGB ^ IS_RSTREGB_INVERTED),
        .regceb(REGCEB), .addrb(ADDRBWRADDR[14:0]), .dib(DIBDI), .dipb(DIPBDIP), .web(WEBWE),
        .dob(DOBDO), .dopb(DOPBDOP));
endmodule
