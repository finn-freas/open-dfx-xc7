`timescale 1ns/1ps

module ofx_delay_core (c, ce, inc, ld, cntin, din, dout, cntout);
    parameter NAME = "IDELAYE2";
    parameter VAR = 0;
    parameter LOADIN = 0;
    parameter integer VALUE = 0;
    parameter real FREF = 200.0;
    input c, ce, inc, ld;
    input [4:0] cntin;
    input din;
    output reg dout;
    output [4:0] cntout;
    integer tap = LOADIN ? 0 : VALUE;
    reg tapx = 1'b0;
    real tapns = 1000.0 / (64.0 * FREF);
    reg warned = 1'b0;
    assign cntout = tapx ? 5'bxxxxx : tap;
    task bad(input [8*40:1] what);
        begin
            tapx = 1'b1;
            if (!warned) begin
                warned = 1'b1;
                $display("WARNING: %0s %m: %0s at a C edge, the tap value and DATAOUT are x until a valid load", NAME, what);
            end
        end
    endtask
    always @(posedge c)
        if ($realtime > 0.0 && VAR) begin
            if (ld === 1'b1) begin
                if (LOADIN && (^cntin === 1'bx)) bad("CNTVALUEIN is x with LD high");
                else begin
                    tap = LOADIN ? cntin : VALUE;
                    tapx = 1'b0;
                end
            end else if (ld === 1'b0 || ld === 1'bz) begin
                if (ce === 1'b1) begin
                    if (inc === 1'b1) begin
                        if (!tapx) tap = tap == 31 ? 0 : tap + 1;
                    end else if (inc === 1'b0 || inc === 1'bz) begin
                        if (!tapx) tap = tap == 0 ? 31 : tap - 1;
                    end else bad("INC is x with CE high");
                end else if (ce !== 1'b0 && ce !== 1'bz) bad("CE is x");
            end else bad("LD is x");
        end
    always @(din or tap or tapx)
        if (tapx) dout = 1'bx;
        else if (tap == 0) dout = din;
        else dout <= #(tap * tapns) din;
    initial dout = din;
endmodule

module ofx_delay_check;
    parameter NAME = "IDELAYE2";
    parameter TYPE = "FIXED";
    parameter integer VALUE = 0;
    parameter real FREF = 200.0;
    parameter SRC = "IDATAIN";
    parameter HPM = "FALSE";
    parameter PIPE = "FALSE";
    parameter CINV = "FALSE";
    parameter PATTERN = "DATA";
    parameter integer SIMD = 0;
    parameter IN = 1;
    ofx_refuse #(.NAME(NAME), .WHAT({"delay type \"", TYPE, "\" is not modelled"}),
                 .BAD(TYPE != "FIXED" && TYPE != "VARIABLE" && TYPE != "VAR_LOAD" && !(IN == 0 && 0))) r_t ();
    ofx_refuse #(.NAME(NAME), .WHAT("VALUE outside 0 to 31"), .BAD(VALUE < 0 || VALUE > 31)) r_v ();
    ofx_refuse #(.NAME(NAME), .WHAT("REFCLK_FREQUENCY outside 190 to 210 and 290 to 310 MHz"),
                 .BAD(!((FREF >= 190.0 && FREF <= 210.0) || (FREF >= 290.0 && FREF <= 310.0)))) r_f ();
    ofx_refuse #(.NAME(NAME), .WHAT({"DELAY_SRC \"", SRC, "\" is not modelled"}),
                 .BAD(IN ? (SRC != "IDATAIN" && SRC != "DATAIN") : SRC != "ODATAIN")) r_s ();
    ofx_choice #(.NAME(NAME), .PARAM("HIGH_PERFORMANCE_MODE"), .V(HPM), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) c_h ();
    ofx_choice #(.NAME(NAME), .PARAM("SIGNAL_PATTERN"), .V(PATTERN), .A("DATA"), .B("CLOCK"), .ALLOWED("DATA or CLOCK")) c_p ();
    ofx_refuse #(.NAME(NAME), .WHAT("PIPE_SEL TRUE (pipelined load) is not modelled"), .BAD(PIPE != "FALSE")) r_pp ();
    ofx_refuse #(.NAME(NAME), .WHAT("CINVCTRL_SEL TRUE (dynamic C inversion) is not modelled"), .BAD(CINV != "FALSE")) r_ci ();
    ofx_refuse #(.NAME(NAME), .WHAT("SIM_DELAY_D other than 0 is not modelled"), .BAD(SIMD != 0)) r_sd ();
endmodule

module IDELAYE2(CNTVALUEOUT, DATAOUT, C, CE, CINVCTRL, CNTVALUEIN, DATAIN, IDATAIN, INC, LD, LDPIPEEN, REGRST);
    parameter CINVCTRL_SEL = "FALSE";
    parameter DELAY_SRC = "IDATAIN";
    parameter HIGH_PERFORMANCE_MODE = "FALSE";
    parameter IDELAY_TYPE = "FIXED";
    parameter integer IDELAY_VALUE = 0;
    parameter [0:0] IS_C_INVERTED = 1'b0;
    parameter [0:0] IS_DATAIN_INVERTED = 1'b0;
    parameter [0:0] IS_IDATAIN_INVERTED = 1'b0;
    parameter PIPE_SEL = "FALSE";
    parameter real REFCLK_FREQUENCY = 200.0;
    parameter SIGNAL_PATTERN = "DATA";
    parameter integer SIM_DELAY_D = 0;
    output [4:0] CNTVALUEOUT;
    output DATAOUT;
    input C;
    input CE;
    input CINVCTRL;
    input [4:0] CNTVALUEIN;
    input DATAIN;
    input IDATAIN;
    input INC;
    input LD;
    input LDPIPEEN;
    input REGRST;
    ofx_delay_check #(.NAME("IDELAYE2"), .TYPE(IDELAY_TYPE), .VALUE(IDELAY_VALUE), .FREF(REFCLK_FREQUENCY),
                      .SRC(DELAY_SRC), .HPM(HIGH_PERFORMANCE_MODE), .PIPE(PIPE_SEL), .CINV(CINVCTRL_SEL),
                      .PATTERN(SIGNAL_PATTERN), .SIMD(SIM_DELAY_D), .IN(1)) chk ();
    wire src = DELAY_SRC == "DATAIN" ? (DATAIN ^ IS_DATAIN_INVERTED) : (IDATAIN ^ IS_IDATAIN_INVERTED);
    ofx_delay_core #(.NAME("IDELAYE2"), .VAR(IDELAY_TYPE != "FIXED"), .LOADIN(IDELAY_TYPE == "VAR_LOAD"),
                     .VALUE(IDELAY_VALUE), .FREF(REFCLK_FREQUENCY)) core (
        .c(C ^ IS_C_INVERTED), .ce(CE), .inc(INC), .ld(LD), .cntin(CNTVALUEIN), .din(src), .dout(DATAOUT),
        .cntout(CNTVALUEOUT));
endmodule

module ODELAYE2(CNTVALUEOUT, DATAOUT, C, CE, CINVCTRL, CLKIN, CNTVALUEIN, INC, LD, LDPIPEEN, ODATAIN, REGRST);
    parameter CINVCTRL_SEL = "FALSE";
    parameter DELAY_SRC = "ODATAIN";
    parameter HIGH_PERFORMANCE_MODE = "FALSE";
    parameter [0:0] IS_C_INVERTED = 1'b0;
    parameter [0:0] IS_ODATAIN_INVERTED = 1'b0;
    parameter ODELAY_TYPE = "FIXED";
    parameter integer ODELAY_VALUE = 0;
    parameter PIPE_SEL = "FALSE";
    parameter real REFCLK_FREQUENCY = 200.0;
    parameter SIGNAL_PATTERN = "DATA";
    parameter integer SIM_DELAY_D = 0;
    output [4:0] CNTVALUEOUT;
    output DATAOUT;
    input C;
    input CE;
    input CINVCTRL;
    input CLKIN;
    input [4:0] CNTVALUEIN;
    input INC;
    input LD;
    input LDPIPEEN;
    input ODATAIN;
    input REGRST;
    ofx_delay_check #(.NAME("ODELAYE2"), .TYPE(ODELAY_TYPE), .VALUE(ODELAY_VALUE), .FREF(REFCLK_FREQUENCY),
                      .SRC(DELAY_SRC), .HPM(HIGH_PERFORMANCE_MODE), .PIPE(PIPE_SEL), .CINV(CINVCTRL_SEL),
                      .PATTERN(SIGNAL_PATTERN), .SIMD(SIM_DELAY_D), .IN(0)) chk ();
    ofx_delay_core #(.NAME("ODELAYE2"), .VAR(ODELAY_TYPE != "FIXED"), .LOADIN(ODELAY_TYPE == "VAR_LOAD"),
                     .VALUE(ODELAY_VALUE), .FREF(REFCLK_FREQUENCY)) core (
        .c(C ^ IS_C_INVERTED), .ce(CE), .inc(INC), .ld(LD), .cntin(CNTVALUEIN), .din(ODATAIN ^ IS_ODATAIN_INVERTED),
        .dout(DATAOUT), .cntout(CNTVALUEOUT));
endmodule

module IDELAYCTRL(RDY, REFCLK, RST);
    parameter SIM_DEVICE = "7SERIES";
    output RDY;
    input REFCLK;
    input RST;
    ofx_choice #(.NAME("IDELAYCTRL"), .PARAM("SIM_DEVICE"), .V(SIM_DEVICE), .A("7SERIES"), .ALLOWED("7SERIES")) c ();
    reg rdy = 1'b0;
    reg rst_ok = 1'b0, w_norst = 1'b0, w_stopped = 1'b0;
    integer n = 0, gen = 0;
    real t_last = -1.0, p = 0.0, t_rst = 0.0;
    wire rst = RST === 1'bz ? 1'b0 : RST;
    assign RDY = rdy;
    initial $display("NOTE: IDELAYCTRL %m: the RST pulse limit is the 50 ns of UG953, the data sheet minimum was not checked");
    task automatic watch(input integer g, input real d);
        begin
            #(d);
            if (g == gen && (rdy || rst_ok)) begin
                rdy = 1'b0;
                rst_ok = 1'b0;
                w_stopped = 1'b1;
                n = 0;
                $display("NOTE: IDELAYCTRL %m: REFCLK stopped, RDY low at %0t until the next RST pulse", $time);
            end
        end
    endtask
    always @(posedge rst) begin
        t_rst = $realtime;
        rdy = 1'b0;
        rst_ok = 1'b0;
        w_norst = 1'b0;
        n = 0;
    end
    always @(negedge rst)
        if ($realtime > 0.0) begin
            if ($realtime - t_rst < 50.0)
                $display("WARNING: IDELAYCTRL %m: RST pulse %0.3f ns is shorter than the 50 ns of UG953", $realtime - t_rst);
            rst_ok = 1'b1;
            w_stopped = 1'b0;
        end
    always @(posedge REFCLK) begin
        if ($realtime > 0.0) begin
            gen = gen + 1;
            if (t_last >= 0.0 && (p == 0.0 || $realtime - t_last <= 2.5 * p)) begin
                p = $realtime - t_last;
                if (!((p >= 1000.0 / 210.0 - 0.001 && p <= 1000.0 / 190.0 + 0.001) ||
                      (p >= 1000.0 / 310.0 - 0.001 && p <= 1000.0 / 290.0 + 0.001)) && n < 2)
                    $display("WARNING: IDELAYCTRL %m: REFCLK period %0.3f ns is outside the documented 200 / 300 MHz (+- 10 MHz)", p);
            end
            else if (t_last >= 0.0) p = 0.0;
            t_last = $realtime;
            if (!rst && !rdy) begin
                if (n < 16) n = n + 1;
                if (n >= 16) begin
                    if (rst_ok) rdy = 1'b1;
                    else if (!w_norst) begin
                        w_norst = 1'b1;
                        $display("WARNING: IDELAYCTRL %m: no RST pulse %0s, RDY stays low until RST is applied (the guide requires a reset)",
                                 w_stopped ? "since REFCLK stopped" : "since configuration");
                    end
                end
            end
            if (p > 0.0)
                fork watch(gen, 3.0 * p); join_none
        end
    end
endmodule
