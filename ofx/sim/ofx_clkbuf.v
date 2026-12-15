`timescale 1ns/1ps

module ofx_choice;
    parameter NAME = "cell";
    parameter PARAM = "PARAM";
    parameter V = "";
    parameter A = 1'bx, B = 1'bx, C = 1'bx, D = 1'bx;
    parameter ALLOWED = "";
    initial
        if (!(V === A || V === B || V === C || V === D)) begin
            $display("ERROR: %0s %m: %0s \"%0s\" is not a recognised value (%0s)", NAME, PARAM, V, ALLOWED);
            $finish;
        end
endmodule

module ofx_clk_gate (o, i, ce);
    parameter INIT_OUT = 0;
    parameter ASYNC = 0;
    output o;
    input i, ce;
    reg en = 1'b0;
    always @(i or ce)
        if (i === INIT_OUT[0])
            en = ce;
    assign o = ASYNC ? (ce ? i : INIT_OUT[0]) : (en === 1'b1 ? i : en === 1'b0 ? INIT_OUT[0] : 1'bx);
endmodule

module BUFGCE(O, CE, I);
    parameter CE_TYPE = "SYNC";
    parameter [0:0] IS_CE_INVERTED = 1'b0;
    parameter [0:0] IS_I_INVERTED = 1'b0;
    parameter SIM_DEVICE = "ULTRASCALE";
    parameter STARTUP_SYNC = "FALSE";
    output O;
    input CE;
    input I;
    ofx_choice #(.NAME("BUFGCE"), .PARAM("CE_TYPE"), .V(CE_TYPE), .A("SYNC"), .B("ASYNC"), .ALLOWED("SYNC or ASYNC")) c ();
    ofx_clk_gate #(.INIT_OUT(0), .ASYNC(CE_TYPE == "ASYNC")) g (.o(O), .i(I ^ IS_I_INVERTED), .ce(CE ^ IS_CE_INVERTED));
endmodule

module BUFGCE_1(O, CE, I);
    output O;
    input CE;
    input I;
    ofx_clk_gate #(.INIT_OUT(1)) g (.o(O), .i(I), .ce(CE));
endmodule

module ofx_clk_mux (o, i0, i1, s);
    parameter INIT_OUT = 0;
    parameter ASYNC = 0;
    parameter NAME = "BUFGMUX";
    output o;
    input i0, i1, s;
    reg cur = 1'b0, on = 1'b1;
    wire e0 = INIT_OUT ? i0 : ~i0;
    wire e1 = INIT_OUT ? i1 : ~i1;
    always @(posedge e0)
        if (on && cur == 1'b0 && s === 1'b1)
            on <= 1'b0;
        else if (!on && s === 1'b0) begin
            cur <= 1'b0;
            on <= 1'b1;
        end
    always @(posedge e1)
        if (on && cur == 1'b1 && s === 1'b0)
            on <= 1'b0;
        else if (!on && s === 1'b1) begin
            cur <= 1'b1;
            on <= 1'b1;
        end
    assign o = (s !== 1'b0 && s !== 1'b1) ? 1'bx : ASYNC ? (s ? i1 : i0) : on ? (cur ? i1 : i0) : INIT_OUT[0];
endmodule

module BUFGMUX(O, I0, I1, S);
    parameter CLK_SEL_TYPE = "SYNC";
    output O;
    input I0;
    input I1;
    input S;
    ofx_choice #(.NAME("BUFGMUX"), .PARAM("CLK_SEL_TYPE"), .V(CLK_SEL_TYPE), .A("SYNC"), .B("ASYNC"), .ALLOWED("SYNC or ASYNC")) c ();
    ofx_clk_mux #(.INIT_OUT(0), .ASYNC(CLK_SEL_TYPE == "ASYNC")) m (.o(O), .i0(I0), .i1(I1), .s(S));
endmodule

module BUFGMUX_1(O, I0, I1, S);
    parameter CLK_SEL_TYPE = "SYNC";
    output O;
    input I0;
    input I1;
    input S;
    ofx_choice #(.NAME("BUFGMUX_1"), .PARAM("CLK_SEL_TYPE"), .V(CLK_SEL_TYPE), .A("SYNC"), .B("ASYNC"), .ALLOWED("SYNC or ASYNC")) c ();
    ofx_clk_mux #(.INIT_OUT(1), .ASYNC(CLK_SEL_TYPE == "ASYNC")) m (.o(O), .i0(I0), .i1(I1), .s(S));
endmodule

module BUFGMUX_CTRL(O, I0, I1, S);
    output O;
    input I0;
    input I1;
    input S;
    ofx_clk_mux #(.INIT_OUT(0)) m (.o(O), .i0(I0), .i1(I1), .s(S));
endmodule

module BUFR(O, CE, CLR, I);
    parameter BUFR_DIVIDE = "BYPASS";
    parameter SIM_DEVICE = "7SERIES";
    output O;
    input CE;
    input CLR;
    input I;
    localparam integer N = BUFR_DIVIDE == "BYPASS" ? 0 : BUFR_DIVIDE == "1" ? 1 : BUFR_DIVIDE == "2" ? 2 :
                           BUFR_DIVIDE == "3" ? 3 : BUFR_DIVIDE == "4" ? 4 : BUFR_DIVIDE == "5" ? 5 :
                           BUFR_DIVIDE == "6" ? 6 : BUFR_DIVIDE == "7" ? 7 : BUFR_DIVIDE == "8" ? 8 : -1;
    localparam integer HI = N / 2;
    initial
        if (N < 0) begin
            $display("ERROR: BUFR %m: BUFR_DIVIDE %0s is not modelled (BYPASS, 1 to 8)", BUFR_DIVIDE);
            $finish;
        end
    reg q = 1'b0;
    reg [3:0] c = 4'd0;
    reg en1 = 1'b0;
    reg bypass_warned = 1'b0;
    always @(posedge I or posedge CLR)
        if (N > 1) begin
            if (CLR === 1'b1) begin
                c = 4'd0;
                q = 1'b0;
            end else if (CLR !== 1'b0 && CLR !== 1'bz) begin
                q = 1'bx;
            end else if (CE === 1'b1) begin
                if (c == 0)
                    q = 1'b1;
                else if (c == HI)
                    q = 1'b0;
                c = (c == N - 1) ? 4'd0 : c + 4'd1;
            end else if (CE !== 1'b0) begin
                q = 1'bx;
            end
        end
    always @(I or CE or CLR)
        if (N == 1 && I !== 1'b1)
            en1 = CE & ~CLR;
    always @(CE or CLR)
        if (N == 0 && !bypass_warned && (CE === 1'b0 || CLR === 1'b1)) begin
            bypass_warned = 1'b1;
            $display("WARNING: BUFR %m: CE / CLR have no effect with BUFR_DIVIDE BYPASS (not usable there per UG472)");
        end
    assign O = N == 0 ? I : N == 1 ? (CLR === 1'b1 ? 1'b0 : I & en1) : q;
endmodule

module BUFIO(O, I);
    output O;
    input I;
    assign O = I;
endmodule

module BUFMR(O, I);
    output O;
    input I;
    assign O = I;
endmodule

module BUFH(O, I);
    output O;
    input I;
    assign O = I;
endmodule

module BUFMRCE(O, CE, I);
    parameter CE_TYPE = "SYNC";
    parameter integer INIT_OUT = 0;
    parameter [0:0] IS_CE_INVERTED = 1'b0;
    output O;
    input CE;
    input I;
    ofx_choice #(.NAME("BUFMRCE"), .PARAM("CE_TYPE"), .V(CE_TYPE), .A("SYNC"), .B("ASYNC"), .ALLOWED("SYNC or ASYNC")) c ();
    ofx_clk_gate #(.INIT_OUT(INIT_OUT), .ASYNC(CE_TYPE == "ASYNC")) g (.o(O), .i(I), .ce(CE ^ IS_CE_INVERTED));
endmodule
