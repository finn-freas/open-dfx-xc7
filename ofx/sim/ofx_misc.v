`timescale 1ns/1ps

module STARTUPE2(CFGCLK, CFGMCLK, EOS, PREQ, CLK, GSR, GTS, KEYCLEARB, PACK, USRCCLKO, USRCCLKTS, USRDONEO, USRDONETS);
    parameter PROG_USR = "FALSE";
    parameter real SIM_CCLK_FREQ = 0.0;
    output CFGCLK;
    output CFGMCLK;
    output EOS;
    output PREQ;
    input CLK;
    input GSR;
    input GTS;
    input KEYCLEARB;
    input PACK;
    input USRCCLKO;
    input USRCCLKTS;
    input USRDONEO;
    input USRDONETS;
    ofx_choice #(.NAME("STARTUPE2"), .PARAM("PROG_USR"), .V(PROG_USR), .A("FALSE"), .ALLOWED("FALSE (PROG_USR TRUE is not modelled)")) c ();
    ofx_refuse #(.NAME("STARTUPE2"), .WHAT("SIM_CCLK_FREQ must not be negative"), .BAD(SIM_CCLK_FREQ < 0.0)) r_f ();
    reg cfgclk = 1'b0;
    reg cfgmclk = 1'b0;
    initial if (SIM_CCLK_FREQ > 0.0) forever #(SIM_CCLK_FREQ / 2.0) cfgclk = ~cfgclk;
    initial forever #7.6923 cfgmclk = ~cfgmclk;
    assign CFGCLK = cfgclk;
    assign CFGMCLK = cfgmclk;
    assign EOS = 1'b1;
    assign PREQ = 1'b0;
    always @(GSR)
        if (GSR === 1'b1) begin
            $display("ERROR: STARTUPE2 %m: GSR high at %0t: global set / reset is not modelled", $time);
            $finish;
        end
    always @(GTS)
        if (GTS === 1'b1) begin
            $display("ERROR: STARTUPE2 %m: GTS high at %0t: global tristate is not modelled", $time);
            $finish;
        end
    initial begin
        #0.001;
        if (GSR === 1'b1) begin
            $display("ERROR: STARTUPE2 %m: GSR high at %0t: global set / reset is not modelled", $time);
            $finish;
        end
        if (GTS === 1'b1) begin
            $display("ERROR: STARTUPE2 %m: GTS high at %0t: global tristate is not modelled", $time);
            $finish;
        end
    end
endmodule

module DNA_PORT(DOUT, CLK, DIN, READ, SHIFT);
    parameter [56:0] SIM_DNA_VALUE = 57'h0;
    output DOUT;
    input CLK;
    input DIN;
    input READ;
    input SHIFT;
    reg [56:0] sr = 57'd0;
    reg noted = 1'b0;
    assign DOUT = sr[56];
    always @(posedge CLK)
        if ($realtime > 0.0) begin
            if (READ === 1'b1 && !noted) begin
                noted = 1'b1;
                $display("NOTE: DNA_PORT %m: the value is SIM_DNA_VALUE, shifted out most significant bit first; the bit order of the device is not verified");
            end
            if (READ === 1'b1) sr <= SIM_DNA_VALUE;
            else if (SHIFT === 1'b1) sr <= {sr[55:0], DIN === 1'bz ? 1'b0 : DIN};
        end
endmodule

module ICAPE2(O, CLK, CSIB, RDWRB, I);
    parameter [31:0] DEVICE_ID = 32'h04244093;
    parameter ICAP_WIDTH = "X32";
    parameter SIM_CFG_FILE_NAME = "NONE";
    output [31:0] O;
    input CLK;
    input CSIB;
    input RDWRB;
    input [31:0] I;
    ofx_choice #(.NAME("ICAPE2"), .PARAM("ICAP_WIDTH"), .V(ICAP_WIDTH), .A("X8"), .B("X16"), .C("X32"), .ALLOWED("X8, X16 or X32")) c ();
    ofx_refuse #(.NAME("ICAPE2"), .WHAT("SIM_CFG_FILE_NAME other than \"NONE\" is not modelled"), .BAD(SIM_CFG_FILE_NAME != "NONE")) r_f ();
    integer nwords = 0;
    reg noted = 1'b0, rnoted = 1'b0;
    assign O = ICAP_WIDTH == "X8" ? 32'h000000xx : ICAP_WIDTH == "X16" ? 32'h0000xxxx : 32'hxxxxxxxx;
    always @(posedge CLK)
        if ($realtime > 0.0 && CSIB === 1'b0 && RDWRB === 1'b0) begin
            nwords = nwords + 1;
            if (!noted) begin
                noted = 1'b1;
                $display("WARNING: ICAPE2 %m: configuration is not simulated; written words are counted and dropped, O stays x");
            end
        end else if ($realtime > 0.0 && CSIB === 1'b0 && RDWRB === 1'b1 && !rnoted) begin
            rnoted = 1'b1;
            $display("WARNING: ICAPE2 %m: a read at %0t returns nothing (configuration is not simulated), O stays x", $time);
        end
endmodule

module XADC(BUSY, DRDY, EOC, EOS, JTAGBUSY, JTAGLOCKED, JTAGMODIFIED, OT, DO, ALM, CHANNEL, MUXADDR, CONVST, CONVSTCLK,
            DCLK, DEN, DWE, RESET, VN, VP, DI, VAUXN, VAUXP, DADDR);
    parameter [15:0] INIT_40 = 16'h0;
    parameter [15:0] INIT_41 = 16'h0;
    parameter [15:0] INIT_42 = 16'h0800;
    parameter [15:0] INIT_43 = 16'h0;
    parameter [15:0] INIT_44 = 16'h0;
    parameter [15:0] INIT_45 = 16'h0;
    parameter [15:0] INIT_46 = 16'h0;
    parameter [15:0] INIT_47 = 16'h0;
    parameter [15:0] INIT_48 = 16'h0;
    parameter [15:0] INIT_49 = 16'h0;
    parameter [15:0] INIT_4A = 16'h0;
    parameter [15:0] INIT_4B = 16'h0;
    parameter [15:0] INIT_4C = 16'h0;
    parameter [15:0] INIT_4D = 16'h0;
    parameter [15:0] INIT_4E = 16'h0;
    parameter [15:0] INIT_4F = 16'h0;
    parameter [15:0] INIT_50 = 16'h0;
    parameter [15:0] INIT_51 = 16'h0;
    parameter [15:0] INIT_52 = 16'h0;
    parameter [15:0] INIT_53 = 16'h0;
    parameter [15:0] INIT_54 = 16'h0;
    parameter [15:0] INIT_55 = 16'h0;
    parameter [15:0] INIT_56 = 16'h0;
    parameter [15:0] INIT_57 = 16'h0;
    parameter [15:0] INIT_58 = 16'h0;
    parameter [15:0] INIT_59 = 16'h0;
    parameter [15:0] INIT_5A = 16'h0;
    parameter [15:0] INIT_5B = 16'h0;
    parameter [15:0] INIT_5C = 16'h0;
    parameter [15:0] INIT_5D = 16'h0;
    parameter [15:0] INIT_5E = 16'h0;
    parameter [15:0] INIT_5F = 16'h0;
    parameter IS_CONVSTCLK_INVERTED = 1'b0;
    parameter IS_DCLK_INVERTED = 1'b0;
    parameter SIM_DEVICE = "7SERIES";
    parameter SIM_MONITOR_FILE = "design.txt";
    output BUSY;
    output DRDY;
    output EOC;
    output EOS;
    output JTAGBUSY;
    output JTAGLOCKED;
    output JTAGMODIFIED;
    output OT;
    output [15:0] DO;
    output [7:0] ALM;
    output [4:0] CHANNEL;
    output [4:0] MUXADDR;
    input CONVST;
    input CONVSTCLK;
    input DCLK;
    input DEN;
    input DWE;
    input RESET;
    input VN;
    input VP;
    input [15:0] DI;
    input [15:0] VAUXN;
    input [15:0] VAUXP;
    input [6:0] DADDR;
    ofx_choice #(.NAME("XADC"), .PARAM("SIM_DEVICE"), .V(SIM_DEVICE), .A("7SERIES"), .ALLOWED("7SERIES")) c ();
    ofx_refuse #(.NAME("XADC"), .WHAT("SIM_MONITOR_FILE other than \"design.txt\" (analog stimulus file) is not modelled"),
                 .BAD(SIM_MONITOR_FILE != "design.txt")) r_f ();
    ofx_refuse #(.NAME("XADC"), .WHAT("INIT_40 bit 9 (EC, event-driven sampling, needs CONVST) is not modelled"),
                 .BAD(INIT_40[9])) r_ec ();
    initial $display("WARNING: XADC %m: only the DRP port is simulated; measurements are fixed nominal values, no conversion runs: EOC, EOS, BUSY, ALM and OT never change");
    reg [15:0] cfg [0:31];
    reg [15:0] stat [0:63];
    reg [15:0] dout = 16'd0;
    reg drdy = 1'b0;
    integer left = 0, i;
    reg [6:0] ad;
    reg we;
    reg [15:0] wd;
    reg noted = 1'b0;
    wire dclk = DCLK ^ IS_DCLK_INVERTED;
    wire reset = RESET === 1'bz ? 1'b0 : RESET;
    task load_cfg;
        begin
            cfg[0] = INIT_40; cfg[1] = INIT_41; cfg[2] = INIT_42; cfg[3] = INIT_43; cfg[4] = INIT_44; cfg[5] = INIT_45;
            cfg[6] = INIT_46; cfg[7] = INIT_47; cfg[8] = INIT_48; cfg[9] = INIT_49; cfg[10] = INIT_4A; cfg[11] = INIT_4B;
            cfg[12] = INIT_4C; cfg[13] = INIT_4D; cfg[14] = INIT_4E; cfg[15] = INIT_4F; cfg[16] = INIT_50;
            cfg[17] = INIT_51; cfg[18] = INIT_52; cfg[19] = INIT_53; cfg[20] = INIT_54; cfg[21] = INIT_55;
            cfg[22] = INIT_56; cfg[23] = INIT_57; cfg[24] = INIT_58; cfg[25] = INIT_59; cfg[26] = INIT_5A;
            cfg[27] = INIT_5B; cfg[28] = INIT_5C; cfg[29] = INIT_5D; cfg[30] = INIT_5E; cfg[31] = INIT_5F;
        end
    endtask
    initial begin
        load_cfg;
        for (i = 0; i < 64; i = i + 1) stat[i] = 16'd0;
        stat[7'h00] = 16'h9A00; stat[7'h01] = 16'h5550; stat[7'h02] = 16'h99A0; stat[7'h04] = 16'h6AB0;
        stat[7'h06] = 16'h5550;
        stat[7'h20] = 16'h9A00; stat[7'h21] = 16'h5550; stat[7'h22] = 16'h99A0; stat[7'h23] = 16'h5550;
        stat[7'h24] = 16'h9A00; stat[7'h25] = 16'h5550; stat[7'h26] = 16'h99A0; stat[7'h27] = 16'h5550;
    end
    assign DO = dout;
    assign DRDY = drdy;
    assign BUSY = 1'b0;
    assign EOC = 1'b0;
    assign EOS = 1'b0;
    assign JTAGBUSY = 1'b0;
    assign JTAGLOCKED = 1'b0;
    assign JTAGMODIFIED = 1'b0;
    assign OT = 1'b0;
    assign ALM = 8'd0;
    assign CHANNEL = 5'd0;
    assign MUXADDR = 5'd0;
    always @(posedge reset) begin
        load_cfg;
        left = 0;
        drdy <= 1'b0;
    end
    always @(posedge dclk)
        if ($realtime > 0.0 && !reset) begin
            drdy <= 1'b0;
            if (left > 0) begin
                if (DEN === 1'b1)
                    $display("WARNING: XADC %m: DEN while a DRP access is in progress at %0t, ignored", $time);
                left = left - 1;
                if (left == 0) begin
                    if (we && ad >= 7'h40 && ad <= 7'h5F) begin
                        cfg[ad - 7'h40] = wd;
                        dout <= wd;
                    end else if (ad >= 7'h40 && ad <= 7'h5F) dout <= cfg[ad - 7'h40];
                    else if (ad < 7'h40) dout <= stat[ad];
                    else dout <= 16'd0;
                    drdy <= 1'b1;
                end
            end else if (DEN === 1'b1) begin
                ad = DADDR;
                we = DWE === 1'b1;
                wd = DI;
                left = 4;
            end
        end
endmodule
