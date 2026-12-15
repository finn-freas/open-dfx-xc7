`timescale 1ns/1ps

module ofx_jtag_tap;
    parameter IR_LEN = 6;
    parameter [IR_LEN-1:0] USER1 = 6'h02;
    parameter [IR_LEN-1:0] USER2 = 6'h03;
    parameter [IR_LEN-1:0] USER3 = 6'h22;
    parameter [IR_LEN-1:0] USER4 = 6'h23;
    parameter [IR_LEN-1:0] IR_CAPTURE = 1;

    localparam [3:0] TLR = 4'd0, RTI = 4'd1, SEL_DR = 4'd2, CAP_DR = 4'd3, SH_DR = 4'd4, EX1_DR = 4'd5,
                     PA_DR = 4'd6, EX2_DR = 4'd7, UPD_DR = 4'd8, SEL_IR = 4'd9, CAP_IR = 4'd10, SH_IR = 4'd11,
                     EX1_IR = 4'd12, PA_IR = 4'd13, EX2_IR = 4'd14, UPD_IR = 4'd15;

    reg tck = 1'b0, tms = 1'b1, tdi = 1'b0;
    reg tdo = 1'bz;
    reg [4:1] user_tdo = 4'b0;
    reg [4:1] claimed = 4'b0;

    reg [3:0] state = TLR;
    reg [IR_LEN-1:0] ir = {IR_LEN{1'b1}};
    reg [IR_LEN-1:0] ir_sr = {IR_LEN{1'b0}};
    reg bypass = 1'b0;

    wire [4:1] sel = {ir == USER4, ir == USER3, ir == USER2, ir == USER1};
    wire reset = state == TLR;
    wire runtest = state == RTI;
    wire capture = state == CAP_DR;
    wire shift = state == SH_DR;
    wire update = state == UPD_DR;
    wire [4:1] drck = {4{tck}} | ~(sel & {4{capture | shift}});

    function [3:0] next(input [3:0] s, input m);
        case (s)
            TLR:    next = m ? TLR : RTI;
            RTI:    next = m ? SEL_DR : RTI;
            SEL_DR: next = m ? SEL_IR : CAP_DR;
            CAP_DR: next = m ? EX1_DR : SH_DR;
            SH_DR:  next = m ? EX1_DR : SH_DR;
            EX1_DR: next = m ? UPD_DR : PA_DR;
            PA_DR:  next = m ? EX2_DR : PA_DR;
            EX2_DR: next = m ? UPD_DR : SH_DR;
            UPD_DR: next = m ? SEL_DR : RTI;
            SEL_IR: next = m ? TLR : CAP_IR;
            CAP_IR: next = m ? EX1_IR : SH_IR;
            SH_IR:  next = m ? EX1_IR : SH_IR;
            EX1_IR: next = m ? UPD_IR : PA_IR;
            PA_IR:  next = m ? EX2_IR : PA_IR;
            EX2_IR: next = m ? UPD_IR : SH_IR;
            default: next = m ? SEL_DR : RTI;
        endcase
    endfunction

    always @(posedge tck) begin
        case (state)
            CAP_IR: ir_sr <= IR_CAPTURE;
            SH_IR:  ir_sr <= {tdi, ir_sr[IR_LEN-1:1]};
            CAP_DR: bypass <= 1'b0;
            SH_DR:  bypass <= tdi;
            default: ;
        endcase
        state <= next(state, tms);
    end

    always @(negedge tck) begin
        if (state == TLR)
            ir <= {IR_LEN{1'b1}};
        else if (state == UPD_IR)
            ir <= ir_sr;
        if (state == SH_IR)
            tdo <= ir_sr[0];
        else if (state == SH_DR)
            tdo <= sel[1] ? user_tdo[1] : sel[2] ? user_tdo[2] : sel[3] ? user_tdo[3] : sel[4] ? user_tdo[4] : bypass;
        else
            tdo <= 1'bz;
    end
endmodule

module BSCANE2 (CAPTURE, DRCK, RESET, RUNTEST, SEL, SHIFT, TCK, TDI, TMS, UPDATE, TDO);
    parameter DISABLE_JTAG = "FALSE";
    parameter integer JTAG_CHAIN = 1;
    output CAPTURE, DRCK, RESET, RUNTEST, SEL, SHIFT, TCK, TDI, TMS, UPDATE;
    input TDO;

    localparam integer CH = (JTAG_CHAIN >= 1 && JTAG_CHAIN <= 4) ? JTAG_CHAIN : 1;
    wire on = DISABLE_JTAG != "TRUE";

    assign TCK = ofx_jtag_tap.tck;
    assign TMS = ofx_jtag_tap.tms;
    assign TDI = ofx_jtag_tap.tdi;
    assign RESET = ofx_jtag_tap.reset;
    assign RUNTEST = ofx_jtag_tap.runtest;
    assign CAPTURE = ofx_jtag_tap.capture;
    assign SHIFT = ofx_jtag_tap.shift;
    assign UPDATE = ofx_jtag_tap.update;
    assign SEL = on & ofx_jtag_tap.sel[CH];
    assign DRCK = on ? ofx_jtag_tap.drck[CH] : 1'b1;

    initial begin
        if (JTAG_CHAIN < 1 || JTAG_CHAIN > 4) begin
            $display("ERROR: BSCANE2 %m: JTAG_CHAIN = %0d, must be 1..4", JTAG_CHAIN);
            $finish;
        end
        if (ofx_jtag_tap.claimed[CH]) begin
            $display("ERROR: BSCANE2 %m: a second BSCANE2 on JTAG_CHAIN %0d", CH);
            $finish;
        end
        ofx_jtag_tap.claimed[CH] = 1'b1;
        ofx_jtag_tap.user_tdo[CH] = TDO;
    end

    always @(TDO)
        ofx_jtag_tap.user_tdo[CH] = TDO;
endmodule
