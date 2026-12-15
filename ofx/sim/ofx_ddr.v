`timescale 1ns/1ps

module ofx_iddr_core (q1, q2, c, cb, ce, d, r, s);
    parameter MODE = "OPPOSITE_EDGE";
    parameter ASYNC = 0;
    parameter [0:0] INIT_Q1 = 1'b0;
    parameter [0:0] INIT_Q2 = 1'b0;
    output reg q1 = INIT_Q1;
    output reg q2 = INIT_Q2;
    input c, cb, ce, d, r, s;
    reg rq = INIT_Q1, fq = INIT_Q2;
    wire both = r === 1'b1 && s === 1'b1;
    function srv(input rr, input ss);
        srv = rr === 1'b1 && ss === 1'b1 ? 1'bx : rr === 1'b1 ? 1'b0 : 1'b1;
    endfunction
    wire ra = ASYNC ? r : 1'b0;
    wire sa = ASYNC ? s : 1'b0;
    always @(posedge both)
        $display("WARNING: IDDR %m: R and S both high at %0t, outputs x", $time);
    always @(posedge c or posedge ra or posedge sa)
        if ($time == 0 && ra !== 1'b1 && sa !== 1'b1) begin
        end else if (r === 1'b1 || s === 1'b1) begin
            q1 <= srv(r, s);
            if (MODE != "OPPOSITE_EDGE" || ASYNC)
                q2 <= srv(r, s);
            rq <= srv(r, s);
        end else if (ce) begin
            if (MODE == "OPPOSITE_EDGE") begin
                q1 <= d;
            end else if (MODE == "SAME_EDGE") begin
                q1 <= d;
                q2 <= fq;
            end else begin
                q1 <= rq;
                q2 <= fq;
                rq <= d;
            end
        end else if (ce !== 1'b0) begin
            q1 <= 1'bx;
            if (MODE != "OPPOSITE_EDGE")
                q2 <= 1'bx;
        end
    always @(posedge cb or posedge ra or posedge sa)
        if ($time == 0 && ra !== 1'b1 && sa !== 1'b1) begin
        end else if (r === 1'b1 || s === 1'b1) begin
            fq <= srv(r, s);
            if (MODE == "OPPOSITE_EDGE")
                q2 <= srv(r, s);
        end else if (ce) begin
            if (MODE == "OPPOSITE_EDGE")
                q2 <= d;
            else
                fq <= d;
        end else if (ce !== 1'b0) begin
            fq <= 1'bx;
            if (MODE == "OPPOSITE_EDGE")
                q2 <= 1'bx;
        end
endmodule

module ofx_ddr_check;
    parameter NAME = "IDDR";
    parameter MODE = "OPPOSITE_EDGE";
    parameter SRTYPE = "SYNC";
    ofx_choice #(.NAME(NAME), .PARAM("DDR_CLK_EDGE"), .V(MODE), .A("OPPOSITE_EDGE"), .B("SAME_EDGE"),
                 .C(NAME == "ODDR" ? 1'bx : "SAME_EDGE_PIPELINED"),
                 .ALLOWED(NAME == "ODDR" ? "OPPOSITE_EDGE or SAME_EDGE" : "OPPOSITE_EDGE, SAME_EDGE or SAME_EDGE_PIPELINED")) m ();
    ofx_choice #(.NAME(NAME), .PARAM("SRTYPE"), .V(SRTYPE), .A("SYNC"), .B("ASYNC"), .ALLOWED("SYNC or ASYNC")) s ();
endmodule

module IDDR(Q1, Q2, C, CE, D, R, S);
    parameter DDR_CLK_EDGE = "OPPOSITE_EDGE";
    parameter INIT_Q1 = 1'b0;
    parameter INIT_Q2 = 1'b0;
    parameter [0:0] IS_C_INVERTED = 1'b0;
    parameter [0:0] IS_D_INVERTED = 1'b0;
    parameter SRTYPE = "SYNC";
    parameter MSGON = "TRUE";
    parameter XON = "TRUE";
    output Q1;
    output Q2;
    input C;
    input CE;
    input D;
    input R;
    input S;
    ofx_ddr_check #(.NAME("IDDR"), .MODE(DDR_CLK_EDGE), .SRTYPE(SRTYPE)) chk ();
    wire c = C ^ IS_C_INVERTED;
    ofx_iddr_core #(.MODE(DDR_CLK_EDGE), .ASYNC(SRTYPE == "ASYNC"), .INIT_Q1(INIT_Q1), .INIT_Q2(INIT_Q2)) core (
        .q1(Q1), .q2(Q2), .c(c), .cb(~c), .ce(CE), .d(D ^ IS_D_INVERTED), .r(R), .s(S));
endmodule

module IDDR_2CLK(Q1, Q2, C, CB, CE, D, R, S);
    parameter DDR_CLK_EDGE = "OPPOSITE_EDGE";
    parameter INIT_Q1 = 1'b0;
    parameter INIT_Q2 = 1'b0;
    parameter [0:0] IS_CB_INVERTED = 1'b0;
    parameter [0:0] IS_C_INVERTED = 1'b0;
    parameter [0:0] IS_D_INVERTED = 1'b0;
    parameter SRTYPE = "SYNC";
    output Q1;
    output Q2;
    input C;
    input CB;
    input CE;
    input D;
    input R;
    input S;
    ofx_ddr_check #(.NAME("IDDR_2CLK"), .MODE(DDR_CLK_EDGE), .SRTYPE(SRTYPE)) chk ();
    ofx_iddr_core #(.MODE(DDR_CLK_EDGE), .ASYNC(SRTYPE == "ASYNC"), .INIT_Q1(INIT_Q1), .INIT_Q2(INIT_Q2)) core (
        .q1(Q1), .q2(Q2), .c(C ^ IS_C_INVERTED), .cb(CB ^ IS_CB_INVERTED), .ce(CE), .d(D ^ IS_D_INVERTED), .r(R),
        .s(S));
endmodule

module ODDR(Q, C, CE, D1, D2, R, S);
    parameter DDR_CLK_EDGE = "OPPOSITE_EDGE";
    parameter INIT = 1'b0;
    parameter [0:0] IS_C_INVERTED = 1'b0;
    parameter [0:0] IS_D1_INVERTED = 1'b0;
    parameter [0:0] IS_D2_INVERTED = 1'b0;
    parameter SRTYPE = "SYNC";
    parameter MSGON = "TRUE";
    parameter XON = "TRUE";
    output reg Q = INIT;
    input C;
    input CE;
    input D1;
    input D2;
    input R;
    input S;
    ofx_ddr_check #(.NAME("ODDR"), .MODE(DDR_CLK_EDGE), .SRTYPE(SRTYPE)) chk ();
    localparam ASYNC = SRTYPE == "ASYNC";
    wire c = C ^ IS_C_INVERTED;
    wire d1 = D1 ^ IS_D1_INVERTED;
    wire d2 = D2 ^ IS_D2_INVERTED;
    reg d2r = INIT;
    wire both = R === 1'b1 && S === 1'b1;
    function srv(input rr, input ss);
        srv = rr === 1'b1 && ss === 1'b1 ? 1'bx : rr === 1'b1 ? 1'b0 : 1'b1;
    endfunction
    wire ra = ASYNC ? R : 1'b0;
    wire sa = ASYNC ? S : 1'b0;
    always @(posedge both)
        $display("WARNING: ODDR %m: R and S both high at %0t, output x", $time);
    always @(posedge c or posedge ra or posedge sa)
        if ($time == 0 && ra !== 1'b1 && sa !== 1'b1) begin
        end else if (R === 1'b1 || S === 1'b1) begin
            Q <= srv(R, S);
            d2r <= srv(R, S);
        end else if (CE) begin
            Q <= d1;
            d2r <= d2;
        end else if (CE !== 1'b0) begin
            Q <= 1'bx;
            d2r <= 1'bx;
        end
    always @(negedge c or posedge ra or posedge sa)
        if ($time == 0 && ra !== 1'b1 && sa !== 1'b1) begin
        end else if (R === 1'b1 || S === 1'b1) begin
            Q <= srv(R, S);
        end else if (CE) begin
            Q <= DDR_CLK_EDGE == "SAME_EDGE" ? d2r : d2;
        end else if (CE !== 1'b0) begin
            Q <= 1'bx;
        end
endmodule
