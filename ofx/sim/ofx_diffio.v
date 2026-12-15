`timescale 1ns/1ps

module ofx_diff_rx (o, i, ib);
    output o;
    input i, ib;
    assign o = (i === 1'b1 && ib === 1'b0) ? 1'b1 : (i === 1'b0 && ib === 1'b1) ? 1'b0 : 1'bx;
endmodule

module IBUFDS(O, I, IB);
    parameter CAPACITANCE = "DONT_CARE";
    parameter DIFF_TERM = "FALSE";
    parameter DQS_BIAS = "FALSE";
    parameter IBUF_DELAY_VALUE = "0";
    parameter IBUF_LOW_PWR = "TRUE";
    parameter IFD_DELAY_VALUE = "AUTO";
    parameter IOSTANDARD = "DEFAULT";
    output O;
    input I;
    input IB;
    ofx_diff_rx rx (.o(O), .i(I), .ib(IB));
endmodule

module IBUFGDS(O, I, IB);
    parameter CAPACITANCE = "DONT_CARE";
    parameter DIFF_TERM = "FALSE";
    parameter IBUF_DELAY_VALUE = "0";
    parameter IBUF_LOW_PWR = "TRUE";
    parameter IOSTANDARD = "DEFAULT";
    output O;
    input I;
    input IB;
    ofx_diff_rx rx (.o(O), .i(I), .ib(IB));
endmodule

module IBUFDS_DIFF_OUT(O, OB, I, IB);
    parameter DIFF_TERM = "FALSE";
    parameter DQS_BIAS = "FALSE";
    parameter IBUF_LOW_PWR = "TRUE";
    parameter IOSTANDARD = "DEFAULT";
    output O;
    output OB;
    input I;
    input IB;
    ofx_diff_rx rx (.o(O), .i(I), .ib(IB));
    assign OB = ~O;
endmodule

module IBUFGDS_DIFF_OUT(O, OB, I, IB);
    parameter DIFF_TERM = "FALSE";
    parameter DQS_BIAS = "FALSE";
    parameter IBUF_LOW_PWR = "TRUE";
    parameter IOSTANDARD = "DEFAULT";
    output O;
    output OB;
    input I;
    input IB;
    ofx_diff_rx rx (.o(O), .i(I), .ib(IB));
    assign OB = ~O;
endmodule

module OBUFDS(O, OB, I);
    parameter CAPACITANCE = "DONT_CARE";
    parameter IOSTANDARD = "DEFAULT";
    parameter SLEW = "SLOW";
    output O;
    output OB;
    input I;
    assign O = I;
    assign OB = ~I;
endmodule

module OBUFTDS(O, OB, I, T);
    parameter CAPACITANCE = "DONT_CARE";
    parameter IOSTANDARD = "DEFAULT";
    parameter SLEW = "SLOW";
    output O;
    output OB;
    input I;
    input T;
    assign O = T === 1'b0 ? I : T === 1'b1 ? 1'bz : 1'bx;
    assign OB = T === 1'b0 ? ~I : T === 1'b1 ? 1'bz : 1'bx;
endmodule

module IOBUFDS(O, IO, IOB, I, T);
    parameter DIFF_TERM = "FALSE";
    parameter DQS_BIAS = "FALSE";
    parameter IBUF_LOW_PWR = "TRUE";
    parameter IOSTANDARD = "DEFAULT";
    parameter SLEW = "SLOW";
    output O;
    inout IO;
    inout IOB;
    input I;
    input T;
    assign IO = T === 1'b0 ? I : T === 1'b1 ? 1'bz : 1'bx;
    assign IOB = T === 1'b0 ? ~I : T === 1'b1 ? 1'bz : 1'bx;
    ofx_diff_rx rx (.o(O), .i(IO), .ib(IOB));
endmodule

module IOBUFDS_DIFF_OUT(O, OB, IO, IOB, I, TM, TS);
    parameter DIFF_TERM = "FALSE";
    parameter DQS_BIAS = "FALSE";
    parameter IBUF_LOW_PWR = "TRUE";
    parameter IOSTANDARD = "DEFAULT";
    output O;
    output OB;
    inout IO;
    inout IOB;
    input I;
    input TM;
    input TS;
    assign IO = TM === 1'b0 ? I : TM === 1'b1 ? 1'bz : 1'bx;
    assign IOB = TS === 1'b0 ? ~I : TS === 1'b1 ? 1'bz : 1'bx;
    ofx_diff_rx rx (.o(O), .i(IO), .ib(IOB));
    assign OB = ~O;
endmodule
