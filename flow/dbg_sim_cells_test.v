`timescale 1ns/1ps
`define CK(COND, MSG) begin checks = checks + 1; if (!(COND)) begin errors = errors + 1; if (errors <= 5) $display("FAIL %m at %0t ps: %0s", $time, MSG); end end

module chk_clk (input c);
    parameter NAME = "clk";
    parameter real PER = 10.0;
    parameter real HI = 5.0;
    parameter real T0 = 0.0;
    parameter real TA = 0.0;
    parameter real TB = 1.0e9;
    integer checks = 0, errors = 0, n = 0;
    real tr = -1.0, x, nexp;
    function real absr(input real v);
        absr = v < 0.0 ? -v : v;
    endfunction
    always @(posedge c)
        if ($realtime >= TA && $realtime < TB) begin
            x = ($realtime - T0) / PER;
            `CK(absr(x - $floor(x + 0.5)) * PER <= 0.0015, "rising edge off the expected phase")
            if (absr(x - $floor(x + 0.5)) * PER > 0.0015 && errors <= 5)
                $display("    %0s: rise at %0.4f ns, expected %0.4f + k * %0.4f", NAME, $realtime, T0, PER);
            tr = $realtime;
            n = n + 1;
        end else
            tr = -1.0;
    always @(negedge c)
        if (tr >= 0.0 && $realtime < TB) begin
            `CK(absr($realtime - tr - HI) <= 0.0015, "high time")
            if (absr($realtime - tr - HI) > 0.0015 && errors <= 5)
                $display("    %0s: high %0.4f ns, expected %0.4f", NAME, $realtime - tr, HI);
        end
    final begin
        nexp = $floor((TB - T0) / PER - 1.0e-9) - $ceil((TA - T0) / PER - 1.0e-9) + 1;
        `CK(n >= nexp - 1 && n <= nexp + 1 && n >= 2, "number of rising edges")
        $display("RESULT %0s checks %0d errors %0d (%0d rising edges, expected %0.0f)", NAME, checks, errors, n, nexp);
    end
endmodule

module chk_lock (input lk, input [7:0] outs);
    parameter NAME = "lock";
    parameter real TL1 = 0.0;
    parameter real TR = 0.0;
    parameter real TREL = 0.0;
    parameter real TL2 = 0.0;
    integer checks = 0, errors = 0, nrise = 0;
    real t1 = -1.0, t2 = -1.0;
    reg in_rst = 1'b0;
    function real absr(input real v);
        absr = v < 0.0 ? -v : v;
    endfunction
    task at(input real t);
        if (t > $realtime) #(t - $realtime);
    endtask
    always @(posedge lk) begin
        if (nrise == 0) t1 = $realtime;
        if (nrise == 1) t2 = $realtime;
        nrise = nrise + 1;
    end
    always @(outs)
        if (in_rst)
            `CK(outs === 8'h00, "a clock output changes in reset / power-down")
    initial begin
        at(TL1 - 0.5);
        `CK(lk === 1'b0, "LOCKED early")
        at(TL1 + 0.5);
        `CK(lk === 1'b1, "LOCKED late")
        if (TR > 0.0) begin
            at(TR - 0.01);
            `CK(lk === 1'b1, "LOCKED low before the reset")
            at(TR + 0.001);
            `CK(lk === 1'b0, "LOCKED still high in reset")
            `CK(outs === 8'h00, "clock outputs not stopped in reset")
            in_rst = 1'b1;
            at(TREL - 0.001);
            `CK(outs === 8'h00, "clock outputs not low in reset")
            in_rst = 1'b0;
            at(TL2 - 0.5);
            `CK(lk === 1'b0, "LOCKED early after the reset")
            at(TL2 + 0.5);
            `CK(lk === 1'b1, "LOCKED late after the reset")
        end
    end
    final begin
        `CK(nrise == (TR > 0.0 ? 2 : 1), "number of LOCKED rising edges")
        `CK(absr(t1 - TL1) <= 0.0015, "LOCKED rise time")
        if (TR > 0.0)
            `CK(absr(t2 - TL2) <= 0.0015, "LOCKED rise time after the reset")
        $display("RESULT %0s checks %0d errors %0d (LOCKED rose at %0.4f / %0.4f, expected %0.4f / %0.4f)", NAME,
                 checks, errors, t1, t2, TL1, TL2);
    end
endmodule

module t_bufgce;
    integer checks = 0, errors = 0;
    reg i = 1'b0, ce = 1'b1, ce_r, ce_f;
    always #5 i = ~i;
    wire o, o1, oi, om;
    BUFGCE u (.O(o), .CE(ce), .I(i));
    BUFGCE #(.IS_CE_INVERTED(1'b1)) ui (.O(oi), .CE(~ce), .I(i));
    BUFGCE_1 u1 (.O(o1), .CE(ce), .I(i));
    BUFMRCE um (.O(om), .CE(ce), .I(i));
    initial begin
        #1.25;
        forever begin
            #(5 * ({$random} % 3 + 1));
            ce = $random;
        end
    end
    always @(posedge i) begin
        ce_r = ce;
        #0.5 `CK(o === ce_r && oi === ce_r && om === ce_r && o1 === 1'b1, "after the rising edge")
        #3.25 `CK(o === ce_r && oi === ce_r && om === ce_r && o1 === 1'b1, "late in the high phase")
    end
    always @(negedge i) begin
        ce_f = ce;
        #0.5 `CK(o === 1'b0 && oi === 1'b0 && om === 1'b0 && o1 === ~ce_f, "after the falling edge")
        #3.25 `CK(o === 1'b0 && oi === 1'b0 && om === 1'b0 && o1 === ~ce_f, "late in the low phase")
    end
    initial begin
        #4000;
        $display("RESULT t_bufgce checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_bufgmux;
    integer checks = 0, errors = 0;
    reg i0 = 1'b0, i1 = 1'b0, s = 1'b0;
    always #5 i0 = ~i0;
    initial begin
        #3;
        forever begin
            i1 = ~i1;
            #8;
        end
    end
    wire o, oc, o1, oa;
    BUFGMUX u (.O(o), .I0(i0), .I1(i1), .S(s));
    BUFGMUX_CTRL uc (.O(oc), .I0(i0), .I1(i1), .S(s));
    BUFGMUX_1 u1 (.O(o1), .I0(i0), .I1(i1), .S(s));
    BUFGMUX #(.CLK_SEL_TYPE("ASYNC")) ua (.O(oa), .I0(i0), .I1(i1), .S(s));
    task at(input real t);
        if (t > $realtime) #(t - $realtime);
    endtask
    task ex(input real t, input e, input e1);
        begin
            at(t);
            `CK(o === e && oc === e, "BUFGMUX / BUFGMUX_CTRL output")
            `CK(o1 === e1, "BUFGMUX_1 output")
            if (o !== e || o1 !== e1)
                $display("    at %0.1f ns: BUFGMUX %b (expected %b), BUFGMUX_1 %b (expected %b)", t, o, e, o1, e1);
        end
    endtask
    always @(i0 or i1 or s) #0.01 `CK(oa === (s ? i1 : i0), "CLK_SEL_TYPE ASYNC output")
    initial begin
        ex(16, 1, 1);
        at(22);
        s = 1'b1;
        ex(24, 0, 0);
        ex(26, 1, 1);
        ex(31, 0, 1);
        ex(36, 0, 1);
        ex(44, 0, 0);
        ex(52, 1, 1);
        ex(60, 0, 0);
        ex(68, 1, 1);
        at(72);
        s = 1'b0;
        ex(73, 1, 1);
        ex(76, 0, 0);
        ex(81, 0, 0);
        ex(84, 0, 1);
        ex(86, 1, 1);
        ex(91, 0, 0);
        ex(96, 1, 1);
        $display("RESULT t_bufgmux_directed checks %0d errors %0d", checks, errors);
        checks = 0;
        errors = 0;
        at(100.5);
        repeat (300) begin
            #({$random} % 40 + 1);
            s = $random;
        end
        $display("RESULT t_bufgmux_async checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_bufgmux_glitch;
    integer checks = 0, errors = 0;
    reg i0 = 1'b0, i1 = 1'b0, s = 1'b0;
    real ts = 0.0, tr0 = -1.0, tf0 = -1.0, tr1 = -1.0, tf1 = -1.0;
    always #5 i0 = ~i0;
    initial begin
        #3;
        forever begin
            i1 = ~i1;
            #8;
        end
    end
    wire o, o1;
    BUFGMUX u (.O(o), .I0(i0), .I1(i1), .S(s));
    BUFGMUX_1 u1 (.O(o1), .I0(i0), .I1(i1), .S(s));
    function real absr(input real v);
        absr = v < 0.0 ? -v : v;
    endfunction
    always @(posedge o) begin
        if (tf0 >= 0.0) `CK($realtime - tf0 >= 4.999, "BUFGMUX low pulse shorter than an input's low time")
        tr0 = $realtime;
    end
    always @(negedge o) if ($realtime > 0.0) begin
        `CK(absr($realtime - tr0 - 5.0) < 0.001 || absr($realtime - tr0 - 8.0) < 0.001, "BUFGMUX high pulse not an input's")
        tf0 = $realtime;
    end
    always @(negedge o1) begin
        if (tr1 >= 0.0) `CK($realtime - tr1 >= 4.999, "BUFGMUX_1 high pulse shorter than an input's high time")
        tf1 = $realtime;
    end
    always @(posedge o1) begin
        if (tf1 >= 0.0)
            `CK(absr($realtime - tf1 - 5.0) < 0.001 || absr($realtime - tf1 - 8.0) < 0.001, "BUFGMUX_1 low pulse not an input's")
        tr1 = $realtime;
    end
    initial begin
        #0.5;
        repeat (400) begin
            #({$random} % 60 + 1);
            s = $random;
            ts = $realtime;
        end
        $display("RESULT t_bufgmux_glitch checks %0d errors %0d", checks, errors);
        $finish;
    end
    initial begin
        #0.1;
        forever begin
            if ($realtime - ts > 40.0)
                `CK(o === (s ? i1 : i0) && o1 === (s ? i1 : i0), "output not on the selected input 40 ns after S settled")
            #0.25;
        end
    end
endmodule

module t_bufr;
    integer checks = 0, errors = 0;
    reg i = 1'b0, clr = 1'b1, clr3 = 1'b1, ce4 = 1'b1;
    always #5 i = ~i;
    wire ob, o1, o2, o3, o4, o5, o6, o7, o8, oc;
    BUFR u_b (.O(ob), .CE(1'b1), .CLR(1'b0), .I(i));
    BUFR #(.BUFR_DIVIDE("1")) u_1 (.O(o1), .CE(1'b1), .CLR(clr), .I(i));
    BUFR #(.BUFR_DIVIDE("2")) u_2 (.O(o2), .CE(1'b1), .CLR(clr), .I(i));
    BUFR #(.BUFR_DIVIDE("3")) u_3 (.O(o3), .CE(1'b1), .CLR(clr3), .I(i));
    BUFR #(.BUFR_DIVIDE("4")) u_4 (.O(o4), .CE(ce4), .CLR(clr), .I(i));
    BUFR #(.BUFR_DIVIDE("5")) u_5 (.O(o5), .CE(1'b1), .CLR(clr), .I(i));
    BUFR #(.BUFR_DIVIDE("6")) u_6 (.O(o6), .CE(1'b1), .CLR(clr), .I(i));
    BUFR #(.BUFR_DIVIDE("7")) u_7 (.O(o7), .CE(1'b1), .CLR(clr), .I(i));
    BUFR #(.BUFR_DIVIDE("8")) u_8 (.O(o8), .CE(1'b1), .CLR(clr), .I(i));
    wire io, mo, ho;
    BUFIO u_io (.O(io), .I(i));
    BUFMR u_mr (.O(mo), .I(i));
    BUFH u_h (.O(ho), .I(i));
    chk_clk #(.NAME("t_bufr_bypass"), .PER(10), .HI(5), .T0(5), .TA(0), .TB(2000)) c_b (ob);
    chk_clk #(.NAME("t_bufr_1"), .PER(10), .HI(5), .T0(25), .TA(24), .TB(2000)) c_1 (o1);
    chk_clk #(.NAME("t_bufr_2"), .PER(20), .HI(10), .T0(25), .TA(24), .TB(2000)) c_2 (o2);
    chk_clk #(.NAME("t_bufr_3a"), .PER(30), .HI(10), .T0(25), .TA(24), .TB(120)) c_3a (o3);
    chk_clk #(.NAME("t_bufr_3b"), .PER(30), .HI(10), .T0(135), .TA(134), .TB(2000)) c_3b (o3);
    chk_clk #(.NAME("t_bufr_4a"), .PER(40), .HI(20), .T0(25), .TA(24), .TB(200)) c_4a (o4);
    chk_clk #(.NAME("t_bufr_4b"), .PER(40), .HI(20), .T0(285), .TA(280), .TB(2000)) c_4b (o4);
    chk_clk #(.NAME("t_bufr_5"), .PER(50), .HI(20), .T0(25), .TA(24), .TB(2000)) c_5 (o5);
    chk_clk #(.NAME("t_bufr_6"), .PER(60), .HI(30), .T0(25), .TA(24), .TB(2000)) c_6 (o6);
    chk_clk #(.NAME("t_bufr_7"), .PER(70), .HI(30), .T0(25), .TA(24), .TB(2000)) c_7 (o7);
    chk_clk #(.NAME("t_bufr_8"), .PER(80), .HI(40), .T0(25), .TA(24), .TB(2000)) c_8 (o8);
    always @(i) #0.01 `CK(io === i && mo === i && ho === i, "BUFIO / BUFMR / BUFH output")
    always @(o4) if ($realtime > 200.0 && $realtime < 264.0) `CK(1'b0, "BUFR output changes while CE is low")
    initial begin
        #21 clr = 1'b0;
        clr3 = 1'b0;
        #100 clr3 = 1'b1;
        #0.1 `CK(o3 === 1'b0, "BUFR output not low at once on CLR")
        #11.9 clr3 = 1'b0;
        #68 ce4 = 1'b0;
        #29 `CK(o4 === 1'b1, "BUFR output did not hold its level while CE is low")
        #33 ce4 = 1'b1;
        #1737;
        $display("RESULT t_bufr checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module ref_iddr (input c, input cb, input ce, input d, input r, input s, output reg q1, output reg q2);
    parameter MODE = "OPPOSITE_EDGE";
    parameter ASYNC = 0;
    parameter I1 = 0;
    parameter I2 = 0;
    reg prev_rise, fall_hold;
    initial begin
        q1 = I1;
        q2 = I2;
        prev_rise = I1;
        fall_hold = I2;
    end
    always @(posedge r or posedge s)
        if (ASYNC) begin
            q1 = s & ~r;
            q2 = s & ~r;
            prev_rise = s & ~r;
            fall_hold = s & ~r;
        end
    always @(posedge c)
        if ($time == 0) begin
        end else if (r || s) begin
            q1 = s & ~r;
            prev_rise = s & ~r;
            if (MODE != "OPPOSITE_EDGE" || ASYNC) q2 = s & ~r;
        end else if (ce) begin
            if (MODE == "OPPOSITE_EDGE") q1 = d;
            if (MODE == "SAME_EDGE") begin
                q1 = d;
                q2 = fall_hold;
            end
            if (MODE == "SAME_EDGE_PIPELINED") begin
                q1 = prev_rise;
                q2 = fall_hold;
                prev_rise = d;
            end
        end
    always @(posedge cb)
        if ($time == 0) begin
        end else if (r || s) begin
            fall_hold = s & ~r;
            if (MODE == "OPPOSITE_EDGE") q2 = s & ~r;
        end else if (ce) begin
            if (MODE == "OPPOSITE_EDGE") q2 = d;
            else fall_hold = d;
        end
endmodule

module ref_oddr (input c, input ce, input d1, input d2, input r, input s, output reg q);
    parameter MODE = "OPPOSITE_EDGE";
    parameter ASYNC = 0;
    parameter I = 0;
    reg d2_hold;
    initial begin
        q = I;
        d2_hold = I;
    end
    always @(posedge r or posedge s)
        if (ASYNC) begin
            q = s & ~r;
            d2_hold = s & ~r;
        end
    always @(posedge c)
        if ($time == 0) begin
        end else if (r || s) begin
            q = s & ~r;
            d2_hold = s & ~r;
        end else if (ce) begin
            q = d1;
            d2_hold = d2;
        end
    always @(negedge c)
        if ($time == 0) begin
        end else if (r || s)
            q = s & ~r;
        else if (ce)
            q = MODE == "SAME_EDGE" ? d2_hold : d2;
endmodule

module t_ddr;
    integer checks = 0, errors = 0, k;
    reg c = 1'b0, d = 1'b0, d2 = 1'b0, ce = 1'b1, r = 1'b0, s = 1'b0;
    always #5 c = ~c;
    initial begin
        #2.5;
        forever begin
            #5;
            d = $random;
            d2 = $random;
            ce = ({$random} % 4) != 0;
            k = {$random} % 32;
            r = k == 0;
            s = k == 1;
        end
    end
    wire [7:0] q1, q2, rq1, rq2;
    wire [5:0] q, rq;
    IDDR #(.DDR_CLK_EDGE("OPPOSITE_EDGE")) i0 (.Q1(q1[0]), .Q2(q2[0]), .C(c), .CE(ce), .D(d), .R(r), .S(s));
    IDDR #(.DDR_CLK_EDGE("SAME_EDGE")) i1 (.Q1(q1[1]), .Q2(q2[1]), .C(c), .CE(ce), .D(d), .R(r), .S(s));
    IDDR #(.DDR_CLK_EDGE("SAME_EDGE_PIPELINED")) i2 (.Q1(q1[2]), .Q2(q2[2]), .C(c), .CE(ce), .D(d), .R(r), .S(s));
    IDDR #(.DDR_CLK_EDGE("OPPOSITE_EDGE"), .SRTYPE("ASYNC")) i3 (.Q1(q1[3]), .Q2(q2[3]), .C(c), .CE(ce), .D(d), .R(r),
        .S(s));
    IDDR #(.DDR_CLK_EDGE("SAME_EDGE"), .SRTYPE("ASYNC"), .INIT_Q1(1'b1)) i4 (.Q1(q1[4]), .Q2(q2[4]), .C(c), .CE(ce),
        .D(d), .R(r), .S(s));
    IDDR #(.DDR_CLK_EDGE("SAME_EDGE_PIPELINED"), .SRTYPE("ASYNC"), .INIT_Q2(1'b1)) i5 (.Q1(q1[5]), .Q2(q2[5]),
        .C(c), .CE(ce), .D(d), .R(r), .S(s));
    IDDR #(.DDR_CLK_EDGE("OPPOSITE_EDGE"), .IS_C_INVERTED(1'b1), .IS_D_INVERTED(1'b1), .INIT_Q1(1'b1),
        .INIT_Q2(1'b1)) i6 (.Q1(q1[6]), .Q2(q2[6]), .C(c), .CE(ce), .D(d), .R(r), .S(s));
    IDDR_2CLK #(.DDR_CLK_EDGE("SAME_EDGE")) i7 (.Q1(q1[7]), .Q2(q2[7]), .C(c), .CB(~c), .CE(ce), .D(d), .R(r), .S(s));
    ref_iddr #(.MODE("OPPOSITE_EDGE")) j0 (.q1(rq1[0]), .q2(rq2[0]), .c(c), .cb(~c), .ce(ce), .d(d), .r(r), .s(s));
    ref_iddr #(.MODE("SAME_EDGE")) j1 (.q1(rq1[1]), .q2(rq2[1]), .c(c), .cb(~c), .ce(ce), .d(d), .r(r), .s(s));
    ref_iddr #(.MODE("SAME_EDGE_PIPELINED")) j2 (.q1(rq1[2]), .q2(rq2[2]), .c(c), .cb(~c), .ce(ce), .d(d), .r(r),
        .s(s));
    ref_iddr #(.MODE("OPPOSITE_EDGE"), .ASYNC(1)) j3 (.q1(rq1[3]), .q2(rq2[3]), .c(c), .cb(~c), .ce(ce), .d(d), .r(r),
        .s(s));
    ref_iddr #(.MODE("SAME_EDGE"), .ASYNC(1), .I1(1)) j4 (.q1(rq1[4]), .q2(rq2[4]), .c(c), .cb(~c), .ce(ce), .d(d),
        .r(r), .s(s));
    ref_iddr #(.MODE("SAME_EDGE_PIPELINED"), .ASYNC(1), .I2(1)) j5 (.q1(rq1[5]), .q2(rq2[5]), .c(c), .cb(~c), .ce(ce),
        .d(d), .r(r), .s(s));
    ref_iddr #(.MODE("OPPOSITE_EDGE"), .I1(1), .I2(1)) j6 (.q1(rq1[6]), .q2(rq2[6]), .c(~c), .cb(c), .ce(ce), .d(~d),
        .r(r), .s(s));
    ref_iddr #(.MODE("SAME_EDGE")) j7 (.q1(rq1[7]), .q2(rq2[7]), .c(c), .cb(~c), .ce(ce), .d(d), .r(r), .s(s));
    ODDR #(.DDR_CLK_EDGE("OPPOSITE_EDGE")) o0 (.Q(q[0]), .C(c), .CE(ce), .D1(d), .D2(d2), .R(r), .S(s));
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE")) o1 (.Q(q[1]), .C(c), .CE(ce), .D1(d), .D2(d2), .R(r), .S(s));
    ODDR #(.DDR_CLK_EDGE("OPPOSITE_EDGE"), .SRTYPE("ASYNC"), .INIT(1'b1)) o2 (.Q(q[2]), .C(c), .CE(ce), .D1(d),
        .D2(d2), .R(r), .S(s));
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE"), .SRTYPE("ASYNC")) o3 (.Q(q[3]), .C(c), .CE(ce), .D1(d), .D2(d2), .R(r), .S(s));
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE"), .IS_C_INVERTED(1'b1), .IS_D1_INVERTED(1'b1), .IS_D2_INVERTED(1'b1)) o4 (
        .Q(q[4]), .C(c), .CE(ce), .D1(d), .D2(d2), .R(r), .S(s));
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE")) o5 (.Q(q[5]), .C(c), .CE(1'b1), .D1(1'b1), .D2(1'b0), .R(1'b0), .S(1'b0));
    ref_oddr #(.MODE("OPPOSITE_EDGE")) p0 (.q(rq[0]), .c(c), .ce(ce), .d1(d), .d2(d2), .r(r), .s(s));
    ref_oddr #(.MODE("SAME_EDGE")) p1 (.q(rq[1]), .c(c), .ce(ce), .d1(d), .d2(d2), .r(r), .s(s));
    ref_oddr #(.MODE("OPPOSITE_EDGE"), .ASYNC(1), .I(1)) p2 (.q(rq[2]), .c(c), .ce(ce), .d1(d), .d2(d2), .r(r), .s(s));
    ref_oddr #(.MODE("SAME_EDGE"), .ASYNC(1)) p3 (.q(rq[3]), .c(c), .ce(ce), .d1(d), .d2(d2), .r(r), .s(s));
    ref_oddr #(.MODE("SAME_EDGE")) p4 (.q(rq[4]), .c(~c), .ce(ce), .d1(~d), .d2(~d2), .r(r), .s(s));
    ref_oddr #(.MODE("SAME_EDGE")) p5 (.q(rq[5]), .c(c), .ce(1'b1), .d1(1'b1), .d2(1'b0), .r(1'b0), .s(1'b0));
    initial begin
        #1 `CK(q1[4] === 1'b1 && q2[5] === 1'b1 && q1[6] === 1'b1 && q2[6] === 1'b1 && q[2] === 1'b1 &&
               q1[0] === 1'b0 && q2[0] === 1'b0 && q[0] === 1'b0, "INIT values at time 0")
    end
    initial begin
        #1.25;
        forever begin
            `CK(q1 === rq1 && q2 === rq2, "IDDR output against the reference")
            `CK(q === rq, "ODDR output against the reference")
            if ((q1 !== rq1 || q2 !== rq2 || q !== rq) && errors <= 5)
                $display("    IDDR Q1 %b Q2 %b (reference %b %b), ODDR Q %b (reference %b)", q1, q2, rq1, rq2, q, rq);
            #2.5;
        end
    end
    initial begin
        #20000;
        $display("RESULT t_ddr checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_ddr_rs;
    integer checks = 0, errors = 0;
    reg c = 1'b0, r = 1'b0, s = 1'b0;
    always #5 c = ~c;
    wire q1, q2, q;
    IDDR iddr (.Q1(q1), .Q2(q2), .C(c), .CE(1'b1), .D(1'b1), .R(r), .S(s));
    ODDR oddr (.Q(q), .C(c), .CE(1'b1), .D1(1'b1), .D2(1'b0), .R(r), .S(s));
    initial begin
        #22.5 r = 1'b1;
        s = 1'b1;
        #10 `CK(q1 === 1'bx && q2 === 1'bx && q === 1'bx, "R and S both high: outputs x")
        r = 1'b0;
        s = 1'b0;
        #14.5 `CK(q1 === 1'b1 && q === 1'b1, "outputs back after R and S")
        $display("RESULT t_ddr_rs checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_diffio;
    integer checks = 0, errors = 0, n;
    reg i = 1'b0, ib = 1'b1, a = 1'b0, t = 1'b0, tm = 1'b0, ts = 1'b0, drv = 1'b0;
    reg [1:0] ext = 2'bzz;
    wire o1, o2, ob2, o3, o4, ob4, p, pb, tp, tpb, io_o, iodo, iodob;
    tri io, iob, dio, diob;
    assign io = ext[0];
    assign iob = ext[1];
    assign dio = ext[0];
    assign diob = ext[1];
    IBUFDS u1 (.O(o1), .I(i), .IB(ib));
    IBUFDS_DIFF_OUT u2 (.O(o2), .OB(ob2), .I(i), .IB(ib));
    IBUFGDS u3 (.O(o3), .I(i), .IB(ib));
    IBUFGDS_DIFF_OUT u4 (.O(o4), .OB(ob4), .I(i), .IB(ib));
    OBUFDS u5 (.O(p), .OB(pb), .I(a));
    OBUFTDS u6 (.O(tp), .OB(tpb), .I(a), .T(t));
    IOBUFDS u7 (.O(io_o), .IO(io), .IOB(iob), .I(a), .T(t));
    IOBUFDS_DIFF_OUT u8 (.O(iodo), .OB(iodob), .IO(dio), .IOB(diob), .I(a), .TM(tm), .TS(ts));
    task rx(input vi, input vib, input e);
        begin
            i = vi;
            ib = vib;
            #1 `CK(o1 === e && o2 === e && o3 === e && o4 === e && ob2 === ~e && ob4 === ~e, "IBUFDS family output")
            if (o1 !== e) $display("    I %b IB %b: O %b, expected %b", vi, vib, o1, e);
        end
    endtask
    initial begin
        rx(1'b1, 1'b0, 1'b1);
        rx(1'b0, 1'b1, 1'b0);
        rx(1'b0, 1'b0, 1'bx);
        rx(1'b1, 1'b1, 1'bx);
        rx(1'bz, 1'bz, 1'bx);
        rx(1'bx, 1'b0, 1'bx);
        rx(1'b1, 1'bz, 1'bx);
        for (n = 0; n < 2; n = n + 1) begin
            a = n;
            t = 1'b0;
            ext = 2'bzz;
            #1 `CK(p === a && pb === ~a && tp === a && tpb === ~a, "OBUFDS / OBUFTDS driving")
            `CK(io === a && iob === ~a && io_o === a, "IOBUFDS driving, O reads the pins back")
            t = 1'b1;
            #1 `CK(tp === 1'bz && tpb === 1'bz, "OBUFTDS high impedance")
            `CK(io === 1'bz && iob === 1'bz && io_o === 1'bx, "IOBUFDS released, pins floating")
            ext = n ? 2'b01 : 2'b10;
            #1 `CK(io_o === n[0], "IOBUFDS receiving")
            tm = 1'b1;
            ts = 1'b1;
            #1 `CK(iodo === n[0] && iodob === ~n[0], "IOBUFDS_DIFF_OUT receiving")
            ext = 2'bzz;
            tm = 1'b0;
            ts = 1'b0;
            #1 `CK(dio === a && diob === ~a && iodo === a && iodob === ~a, "IOBUFDS_DIFF_OUT driving")
            tm = 1'b1;
            #1 `CK(dio === 1'bz && diob === ~a && iodo === 1'bx, "IOBUFDS_DIFF_OUT: TM releases IO only")
            tm = 1'b0;
            ts = 1'b1;
            #1 `CK(dio === a && diob === 1'bz && iodo === 1'bx, "IOBUFDS_DIFF_OUT: TS releases IOB only")
            ts = 1'b0;
        end
        $display("RESULT t_diffio checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_mmcm_adv;
    reg clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;
    wire fbo, fbi, lk;
    wire [6:0] co;
    wire c0b;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(12.5), .CLKOUT1_DIVIDE(20),
        .CLKOUT1_PHASE(90.0), .CLKOUT1_DUTY_CYCLE(0.25), .CLKOUT2_DIVIDE(5), .CLKOUT2_PHASE(-45.0), .CLKOUT3_DIVIDE(8),
        .CLKOUT3_PHASE(180.0), .CLKOUT4_DIVIDE(7), .CLKOUT4_DUTY_CYCLE(0.4), .CLKOUT5_DIVIDE(64), .CLKOUT6_DIVIDE(3),
        .CLKOUT6_PHASE(45.0)) u (
        .CLKIN1(clk), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(fbi), .CLKFBOUT(fbo), .RST(rst), .PWRDWN(1'b0),
        .LOCKED(lk), .DEN(1'b0), .DWE(1'b0), .DCLK(1'b0), .DADDR(7'h0), .DI(16'h0), .PSEN(1'b0), .PSCLK(1'b0),
        .PSINCDEC(1'b0), .CLKOUT0(co[0]), .CLKOUT0B(c0b), .CLKOUT1(co[1]), .CLKOUT2(co[2]), .CLKOUT3(co[3]),
        .CLKOUT4(co[4]), .CLKOUT5(co[5]), .CLKOUT6(co[6]));
    BUFG b (.I(fbo), .O(fbi));
    chk_lock #(.NAME("t_mmcm_adv_lock"), .TL1(745), .TR(1501), .TREL(1533), .TL2(2175)) l (.lk(lk), .outs({fbo, co}));
    chk_clk #(.NAME("t_mmcm_adv_fb"), .PER(10), .HI(5), .T0(105), .TA(104), .TB(1500)) k7 (fbo);
    chk_clk #(.NAME("t_mmcm_adv_o0"), .PER(12.5), .HI(6.25), .T0(105), .TA(104), .TB(1500)) k0 (co[0]);
    chk_clk #(.NAME("t_mmcm_adv_o0b"), .PER(12.5), .HI(6.25), .T0(111.25), .TA(104), .TB(1500)) k0b (c0b);
    chk_clk #(.NAME("t_mmcm_adv_o1"), .PER(20), .HI(5), .T0(110), .TA(104), .TB(1500)) k1 (co[1]);
    chk_clk #(.NAME("t_mmcm_adv_o2"), .PER(5), .HI(2.5), .T0(109.375), .TA(104), .TB(1500)) k2 (co[2]);
    chk_clk #(.NAME("t_mmcm_adv_o3"), .PER(8), .HI(4), .T0(109), .TA(104), .TB(1500)) k3 (co[3]);
    chk_clk #(.NAME("t_mmcm_adv_o4"), .PER(7), .HI(2.8), .T0(105), .TA(104), .TB(1500)) k4 (co[4]);
    chk_clk #(.NAME("t_mmcm_adv_o5"), .PER(64), .HI(32), .T0(105), .TA(104), .TB(1500)) k5 (co[5]);
    chk_clk #(.NAME("t_mmcm_adv_o6"), .PER(3), .HI(1.5), .T0(105.375), .TA(104), .TB(1500)) k6 (co[6]);
    chk_clk #(.NAME("t_mmcm_adv_o0_after_reset"), .PER(12.5), .HI(6.25), .T0(1535), .TA(1534), .TB(2700)) r0 (co[0]);
    chk_clk #(.NAME("t_mmcm_adv_o1_after_reset"), .PER(20), .HI(5), .T0(1540), .TA(1534), .TB(2700)) r1 (co[1]);
    initial begin
        #101 rst = 1'b0;
        #1400 rst = 1'b1;
        #32 rst = 1'b0;
        #1167 $finish;
    end
endmodule

module t_mmcm_base;
    reg clk = 1'b0, pd = 1'b0;
    always #4 clk = ~clk;
    wire fbo, fbi, lk, c1b;
    wire [6:0] co;
    MMCME2_BASE #(.CLKIN1_PERIOD(8.0), .CLKFBOUT_MULT_F(8.0), .CLKFBOUT_PHASE(90.0), .CLKOUT0_DIVIDE_F(8.0),
        .CLKOUT1_DIVIDE(4), .CLKOUT4_DIVIDE(10), .CLKOUT6_DIVIDE(16), .CLKOUT6_PHASE(45.0)) u (
        .CLKIN1(clk), .CLKFBIN(fbi), .CLKFBOUT(fbo), .RST(1'b0), .PWRDWN(pd), .LOCKED(lk), .CLKOUT0(co[0]),
        .CLKOUT1(co[1]), .CLKOUT1B(c1b), .CLKOUT2(co[2]), .CLKOUT3(co[3]), .CLKOUT4(co[4]), .CLKOUT5(co[5]),
        .CLKOUT6(co[6]));
    BUFG b (.I(fbo), .O(fbi));
    chk_lock #(.NAME("t_mmcm_base_lock"), .TL1(516), .TR(1201), .TREL(1235), .TL2(1748)) l (.lk(lk), .outs({fbo, co}));
    chk_clk #(.NAME("t_mmcm_base_fb"), .PER(8), .HI(4), .T0(4), .TA(3), .TB(1200)) k7 (fbo);
    chk_clk #(.NAME("t_mmcm_base_o0"), .PER(8), .HI(4), .T0(10), .TA(3), .TB(1200)) k0 (co[0]);
    chk_clk #(.NAME("t_mmcm_base_o1"), .PER(4), .HI(2), .T0(6), .TA(3), .TB(1200)) k1 (co[1]);
    chk_clk #(.NAME("t_mmcm_base_o1b"), .PER(4), .HI(2), .T0(8), .TA(3), .TB(1200)) k1b (c1b);
    chk_clk #(.NAME("t_mmcm_base_o4"), .PER(10), .HI(5), .T0(12), .TA(3), .TB(1200)) k4 (co[4]);
    chk_clk #(.NAME("t_mmcm_base_o6"), .PER(16), .HI(8), .T0(4), .TA(3), .TB(1200)) k6 (co[6]);
    chk_clk #(.NAME("t_mmcm_base_o4_after_pwrdwn"), .PER(10), .HI(5), .T0(1244), .TA(1235), .TB(2300)) r4 (co[4]);
    initial begin
        #1201 pd = 1'b1;
        #34 pd = 1'b0;
        #1065 $finish;
    end
endmodule

module t_pll_adv;
    reg clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;
    wire fbo, fbi, lk;
    wire [5:0] co;
    PLLE2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(16), .CLKOUT0_DIVIDE(16), .CLKOUT1_DIVIDE(8), .CLKOUT1_PHASE(45.0),
        .CLKOUT2_DIVIDE(32), .CLKOUT2_DUTY_CYCLE(0.75), .CLKOUT5_DIVIDE(10)) u (
        .CLKIN1(clk), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(fbi), .CLKFBOUT(fbo), .RST(rst), .PWRDWN(1'b0),
        .LOCKED(lk), .DEN(1'b0), .DWE(1'b0), .DCLK(1'b0), .DADDR(7'h0), .DI(16'h0), .CLKOUT0(co[0]), .CLKOUT1(co[1]),
        .CLKOUT2(co[2]), .CLKOUT3(co[3]), .CLKOUT4(co[4]), .CLKOUT5(co[5]));
    BUFG b (.I(fbo), .O(fbi));
    chk_lock #(.NAME("t_pll_adv_lock"), .TL1(745), .TR(1501), .TREL(1533), .TL2(2175)) l (.lk(lk),
        .outs({2'b00, co}));
    chk_clk #(.NAME("t_pll_adv_fb"), .PER(10), .HI(5), .T0(105), .TA(104), .TB(1500)) k7 (fbo);
    chk_clk #(.NAME("t_pll_adv_o0"), .PER(10), .HI(5), .T0(105), .TA(104), .TB(1500)) k0 (co[0]);
    chk_clk #(.NAME("t_pll_adv_o1"), .PER(5), .HI(2.5), .T0(105.625), .TA(104), .TB(1500)) k1 (co[1]);
    chk_clk #(.NAME("t_pll_adv_o2"), .PER(20), .HI(15), .T0(105), .TA(104), .TB(1500)) k2 (co[2]);
    chk_clk #(.NAME("t_pll_adv_o5"), .PER(6.25), .HI(3.125), .T0(105), .TA(104), .TB(1500)) k5 (co[5]);
    chk_clk #(.NAME("t_pll_adv_o1_after_reset"), .PER(5), .HI(2.5), .T0(1535.625), .TA(1534), .TB(2700)) r1 (co[1]);
    initial begin
        #101 rst = 1'b0;
        #1400 rst = 1'b1;
        #32 rst = 1'b0;
        #1167 $finish;
    end
endmodule

module t_pll_base;
    reg clk = 1'b0, rst = 1'b1;
    always #10 clk = ~clk;
    wire fbo, fbi, lk;
    wire [5:0] co;
    PLLE2_BASE #(.CLKIN1_PERIOD(20.0), .CLKFBOUT_MULT(32), .CLKOUT0_DIVIDE(25), .CLKOUT0_PHASE(22.5), .CLKOUT3_DIVIDE(6),
        .CLKOUT3_DUTY_CYCLE(0.333)) u (
        .CLKIN1(clk), .CLKFBIN(fbi), .CLKFBOUT(fbo), .RST(rst), .PWRDWN(1'b0), .LOCKED(lk), .CLKOUT0(co[0]),
        .CLKOUT1(co[1]), .CLKOUT2(co[2]), .CLKOUT3(co[3]), .CLKOUT4(co[4]), .CLKOUT5(co[5]));
    BUFG b (.I(fbo), .O(fbi));
    chk_lock #(.NAME("t_pll_base_lock"), .TL1(1390), .TR(2001), .TREL(2045), .TL2(3330)) l (.lk(lk),
        .outs({2'b00, co}));
    chk_clk #(.NAME("t_pll_base_fb"), .PER(20), .HI(10), .T0(110), .TA(109), .TB(2000)) k7 (fbo);
    chk_clk #(.NAME("t_pll_base_o0"), .PER(15.625), .HI(7.8125), .T0(110.9765625), .TA(109), .TB(2000)) k0 (co[0]);
    chk_clk #(.NAME("t_pll_base_o3"), .PER(3.75), .HI(1.24875), .T0(110), .TA(109), .TB(2000)) k3 (co[3]);
    chk_clk #(.NAME("t_pll_base_o0_after_reset"), .PER(15.625), .HI(7.8125), .T0(2050.9765625), .TA(2049), .TB(3800))
        r0 (co[0]);
    initial begin
        #101 rst = 1'b0;
        #1900 rst = 1'b1;
        #44 rst = 1'b0;
        #1755 $finish;
    end
endmodule

module t_mmcm_d2;
    localparam real PV = 5.0 * 2.0 / 12.375;
    localparam real P0 = PV * 6.125;
    localparam real P1 = PV * 9.0;
    reg clk = 1'b0, rst = 1'b1;
    always #2.5 clk = ~clk;
    wire fbo, fbi, lk, c0, c1;
    MMCME2_ADV #(.CLKIN1_PERIOD(5.0), .DIVCLK_DIVIDE(2), .CLKFBOUT_MULT_F(12.375), .CLKFBOUT_PHASE(45.0),
        .CLKOUT0_DIVIDE_F(6.125), .CLKOUT1_DIVIDE(9), .CLKOUT1_PHASE(-90.0)) u (
        .CLKIN1(clk), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(fbi), .CLKFBOUT(fbo), .RST(rst), .PWRDWN(1'b0),
        .LOCKED(lk), .DEN(1'b0), .PSEN(1'b0), .CLKOUT0(c0), .CLKOUT1(c1));
    BUFG b (.I(fbo), .O(fbi));
    chk_lock #(.NAME("t_mmcm_d2_lock"), .TL1(422.5), .TR(1001), .TREL(1023), .TL2(1347.5)) l (.lk(lk),
        .outs({5'b00000, fbo, c1, c0}));
    chk_clk #(.NAME("t_mmcm_d2_fb"), .PER(10), .HI(5), .T0(102.5), .TA(102), .TB(1000)) k7 (fbo);
    chk_clk #(.NAME("t_mmcm_d2_o0"), .PER(P0), .HI(P0 / 2), .T0(102.5 + P0 - 1.25), .TA(102), .TB(1000)) k0 (c0);
    chk_clk #(.NAME("t_mmcm_d2_o1"), .PER(P1), .HI(P1 / 2), .T0(102.5 + 0.75 * P1 - 1.25), .TA(102), .TB(1000)) k1 (c1);
    chk_clk #(.NAME("t_mmcm_d2_o0_after_reset"), .PER(P0), .HI(P0 / 2), .T0(1027.5 + P0 - 1.25), .TA(1027),
        .TB(1900)) r0 (c0);
    initial begin
        #101 rst = 1'b0;
        #900 rst = 1'b1;
        #22 rst = 1'b0;
        #877 $finish;
    end
endmodule

module t_pll_meas;
    reg clk = 1'b0, rst = 1'b1;
    always #12.5 clk = ~clk;
    wire fbo, fbi, lk, c0, c1;
    PLLE2_ADV #(.DIVCLK_DIVIDE(2), .CLKFBOUT_MULT(50), .CLKOUT0_DIVIDE(40), .CLKOUT0_PHASE(-90.0), .CLKOUT1_DIVIDE(20)) u (
        .CLKIN1(clk), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(fbi), .CLKFBOUT(fbo), .RST(rst), .PWRDWN(1'b0),
        .LOCKED(lk), .DEN(1'b0), .CLKOUT0(c0), .CLKOUT1(c1));
    BUFG b (.I(fbo), .O(fbi));
    chk_lock #(.NAME("t_pll_meas_lock"), .TL1(1737.5), .TR(2001), .TREL(2040), .TL2(3687.5)) l (.lk(lk),
        .outs({5'b00000, fbo, c1, c0}));
    chk_clk #(.NAME("t_pll_meas_fb"), .PER(50), .HI(25), .T0(137.5), .TA(137), .TB(2000)) k7 (fbo);
    chk_clk #(.NAME("t_pll_meas_o0"), .PER(40), .HI(20), .T0(167.5), .TA(137), .TB(2000)) k0 (c0);
    chk_clk #(.NAME("t_pll_meas_o1"), .PER(20), .HI(10), .T0(137.5), .TA(137), .TB(2000)) k1 (c1);
    chk_clk #(.NAME("t_pll_meas_o0_after_reset"), .PER(40), .HI(20), .T0(2117.5), .TA(2087), .TB(4200)) r0 (c0);
    initial begin
        #101 rst = 1'b0;
        #1900 rst = 1'b1;
        #39 rst = 1'b0;
        #2160 $finish;
    end
endmodule

module t_mmcm_inv;
    reg clk = 1'b0, rst_n = 1'b0;
    always #5.1 clk = ~clk;
    wire fbo, fbi, lk, c0;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(10.0), .IS_RST_INVERTED(1'b1)) u (
        .CLKIN1(clk), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(fbi), .CLKFBOUT(fbo), .RST(rst_n), .PWRDWN(1'b0),
        .LOCKED(lk), .DEN(1'b0), .PSEN(1'b0), .CLKOUT0(c0));
    BUFG b (.I(fbo), .O(fbi));
    chk_lock #(.NAME("t_mmcm_inv_lock"), .TL1(759.9)) l (.lk(lk), .outs(8'h00));
    chk_clk #(.NAME("t_mmcm_inv_o0"), .PER(10), .HI(5), .T0(107.1), .TA(107), .TB(1500)) k0 (c0);
    initial begin
        #101 rst_n = 1'b1;
        #1399 $finish;
    end
endmodule

module t_mmcm_nofb;
    integer checks = 0, errors = 0;
    reg clk = 1'b0;
    always #5 clk = ~clk;
    wire fbo, lk, lk2, stopped, c1;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(10.0)) u (
        .CLKIN1(clk), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(1'b0), .CLKFBOUT(fbo), .RST(1'b0), .PWRDWN(1'b0),
        .LOCKED(lk), .CLKFBSTOPPED(stopped), .DEN(1'b0), .PSEN(1'b0));
    PLLE2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10), .CLKOUT1_DIVIDE(5)) w (
        .CLKIN1(clk), .CLKFBIN(c1), .RST(1'b0), .PWRDWN(1'b0), .LOCKED(lk2), .CLKOUT1(c1));
    always @(posedge lk or posedge lk2) `CK(1'b0, "LOCKED without a working feedback")
    initial begin
        #1500 `CK(stopped === 1'b1, "CLKFBSTOPPED with CLKFBIN silent")
        `CK(lk === 1'b0 && lk2 === 1'b0, "LOCKED low")
        $display("RESULT t_mmcm_nofb checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_mmcm_stop;
    integer checks = 0, errors = 0;
    reg clk = 1'b0, run = 1'b1, rst = 1'b0;
    always #5 clk = run ? ~clk : 1'b0;
    wire fbo, fbi, lk, c0, stopped;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(20.0)) u (
        .CLKIN1(clk), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(fbi), .CLKFBOUT(fbo), .RST(rst), .PWRDWN(1'b0),
        .LOCKED(lk), .CLKINSTOPPED(stopped), .DEN(1'b0), .PSEN(1'b0), .CLKOUT0(c0));
    BUFG b (.I(fbo), .O(fbi));
    chk_clk #(.NAME("t_mmcm_stop_o0_before"), .PER(20), .HI(10), .T0(5), .TA(4), .TB(1000)) k0 (c0);
    chk_clk #(.NAME("t_mmcm_stop_o0_restart"), .PER(20), .HI(10), .T0(1155), .TA(1154), .TB(1900)) r0 (c0);
    always @(c0) if ($realtime > 1026.0 && $realtime < 1155.0) `CK(1'b0, "output toggles after CLKIN1 stopped")
    initial begin
        #700 `CK(lk === 1'b1 && stopped === 1'b0, "locked before the stop")
        #301 run = 1'b0;
        #29 `CK(stopped === 1'b1 && lk === 1'b0, "CLKINSTOPPED and LOCKED low 3 periods after the stop")
        #71 rst = 1'b1;
        #10 rst = 1'b0;
        #0.1 `CK(stopped === 1'b0, "CLKINSTOPPED cleared by RST")
        #39.9 run = 1'b1;
        #643.5 `CK(lk === 1'b0, "LOCKED early after the restart")
        #1 `CK(lk === 1'b1, "LOCKED after the restart")
        #104.5;
        $display("RESULT t_mmcm_stop checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_bufgmux_x;
    integer checks = 0, errors = 0;
    reg i0 = 1'b0, i1 = 1'b0, s = 1'b0;
    always #5 i0 = ~i0;
    always #7 i1 = ~i1;
    wire o, o1, oc, oz;
    BUFGMUX u (.O(o), .I0(i0), .I1(i1), .S(s));
    BUFGMUX_1 u1 (.O(o1), .I0(i0), .I1(i1), .S(s));
    BUFGMUX #(.CLK_SEL_TYPE("ASYNC")) ua (.O(oc), .I0(i0), .I1(i1), .S(s));
    BUFGMUX_CTRL uc (.O(oz), .I0(i0), .I1(i1), .S(s));
    wire ou;
    BUFGMUX uu (.O(ou), .I0(i0), .I1(i1));
    initial begin
        #100.3 `CK(o !== 1'bx && o1 !== 1'bx && oc !== 1'bx && oz !== 1'bx, "output x with S low")
        `CK(ou === 1'bx, "unconnected S (z) does not give x")
        s = 1'bx;
        #0.1 `CK(o === 1'bx && o1 === 1'bx && oc === 1'bx && oz === 1'bx, "output not x with S x")
        #200 `CK(o === 1'bx && o1 === 1'bx && oc === 1'bx && oz === 1'bx, "output left x with S still x")
        s = 1'b0;
        #100 `CK(o !== 1'bx && o1 !== 1'bx && oc !== 1'bx && oz !== 1'bx, "output still x after S is 0 again")
        s = 1'b1;
        #100 `CK(o === i1 && oc === i1 && oz === i1, "S 1 after x does not select I1")
        s = 1'bz;
        #0.1 `CK(o === 1'bx && oc === 1'bx, "output not x with S z")
        s = 1'b0;
        #100 `CK(o === i0 && oc === i0, "S 0 after z does not select I0")
        $display("RESULT t_bufgmux_x checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_bufr_clrx;
    integer checks = 0, errors = 0;
    reg i = 1'b0, clr = 1'b0;
    always #5 i = ~i;
    wire o;
    BUFR #(.BUFR_DIVIDE("4")) u (.O(o), .CE(1'b1), .CLR(clr), .I(i));
    wire ou;
    BUFR #(.BUFR_DIVIDE("4")) uz (.O(ou), .CE(1'b1), .I(i));
    initial begin
        #200.3 `CK(o !== 1'bx && ou !== 1'bx, "BUFR output x with CLR low or unconnected")
        clr = 1'bx;
        #0.1 `CK(o === 1'bx, "BUFR output not x with CLR x")
        #100 `CK(o === 1'bx, "BUFR output left x with CLR still x")
        clr = 1'b1;
        #0.1 `CK(o === 1'b0, "BUFR output not low with CLR high after x")
        #20 clr = 1'b0;
        #200 `CK(o !== 1'bx, "BUFR output still x after CLR 0 again")
        #50 `CK(ou !== 1'bx, "BUFR with CLR unconnected went x")
        $display("RESULT t_bufr_clrx checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_mmcm_rstx;
    integer checks = 0, errors = 0;
    reg clk = 1'b0, rst = 1'b0;
    always #5 clk = ~clk;
    wire fb, lk, c0;
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(10.0)) u (.CLKIN1(clk), .CLKFBIN(fb),
        .CLKFBOUT(fb), .CLKOUT0(c0), .LOCKED(lk), .RST(rst), .PWRDWN(1'b0));
    initial begin
        #1000.3 `CK(lk === 1'b1, "MMCM not locked before RST goes x")
        rst = 1'bx;
        #0.1 `CK(lk === 1'b0 && c0 === 1'b0, "LOCKED / CLKOUT0 not low with RST x")
        #300 `CK(lk === 1'b0 && c0 === 1'b0, "LOCKED / CLKOUT0 not held low with RST still x")
        rst = 1'b0;
        #1000 `CK(lk === 1'b1, "MMCM did not lock again after RST x then 0")
        $display("RESULT t_mmcm_rstx checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_mmcm_advopen;
    integer checks = 0, errors = 0;
    reg clk = 1'b0, r = 1'b0;
    always #5 clk = ~clk;
    wire fb1, lk1, c1, fb2, lk2, c2, fb3, lk3, c3, fb4, lk4, c4;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(10.0)) a (.CLKIN1(clk), .CLKFBIN(fb1),
        .CLKFBOUT(fb1), .CLKOUT0(c1), .LOCKED(lk1), .RST(r), .PWRDWN(1'b0), .CLKINSEL(1'b1), .DEN(1'b0));
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(10.0)) b (.CLKIN1(clk), .CLKFBIN(fb2),
        .CLKFBOUT(fb2), .CLKOUT0(c2), .LOCKED(lk2), .RST(r), .PWRDWN(1'b0), .PSEN(1'b0), .DEN(1'b0));
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(10.0)) c (.CLKIN1(clk), .CLKFBIN(fb3),
        .CLKFBOUT(fb3), .CLKOUT0(c3), .LOCKED(lk3), .RST(r), .PWRDWN(1'b0));
    PLLE2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10), .CLKOUT0_DIVIDE(10)) p (.CLKIN1(clk), .CLKFBIN(fb4),
        .CLKFBOUT(fb4), .CLKOUT0(c4), .LOCKED(lk4), .RST(r), .PWRDWN(1'b0));
    initial begin
        #1000.3 `CK(lk1 === 1'b1 && lk2 === 1'b1 && lk3 === 1'b1 && lk4 === 1'b1,
                    "MMCM / PLL with unconnected PSEN / CLKINSEL / DEN did not lock")
        `CK(c1 !== 1'bx && c2 !== 1'bx && c3 !== 1'bx && c4 !== 1'bx, "an output is x")
        $display("RESULT t_mmcm_advopen checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_mmcm_advrstx;
    integer checks = 0, errors = 0;
    reg clk = 1'b0, r;
    always #5 clk = ~clk;
    wire fb, lk, c0;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(10.0)) a (.CLKIN1(clk), .CLKFBIN(fb),
        .CLKFBOUT(fb), .CLKOUT0(c0), .LOCKED(lk), .RST(r), .PWRDWN(1'b0), .CLKINSEL(1'b1), .DEN(1'b0), .PSEN(1'b0));
    initial begin
        #500.3 `CK(lk === 1'b0 && c0 === 1'b0, "RST never driven (x): the cell is not held in reset")
        r = 1'b0;
        #1000 `CK(lk === 1'b1, "MMCM did not lock after RST left x for 0")
        r = 1'b1;
        #10.1 `CK(lk === 1'b0, "RST 1 after x: LOCKED not low")
        r = 1'b0;
        #1000 `CK(lk === 1'b1, "MMCM did not lock again")
        r = 1'bx;
        #0.1 `CK(lk === 1'b0 && c0 === 1'b0, "RST x later: not held in reset")
        #200 r = 1'b0;
        #1000 `CK(lk === 1'b1, "MMCM did not lock after the second x")
        $display("RESULT t_mmcm_advrstx checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module t_values_ok;
    integer checks = 0, errors = 0;
    reg clk = 1'b0, ce = 1'b1, sel = 1'b0;
    always #5 clk = ~clk;
    wire og, om, ob, fb, lk, c0, fbp, lkp, c0p, q1, q2, oo;
    BUFGCE #(.CE_TYPE("ASYNC")) g (.O(og), .CE(ce), .I(clk));
    BUFGMUX #(.CLK_SEL_TYPE("ASYNC")) m (.O(om), .I0(clk), .I1(1'b0), .S(sel));
    BUFMRCE #(.CE_TYPE("SYNC")) mr (.O(ob), .CE(ce), .I(clk));
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .BANDWIDTH("LOW"), .COMPENSATION("BUF_IN"),
        .CLKOUT0_USE_FINE_PS("FALSE"), .CLKOUT4_CASCADE("FALSE"), .SS_EN("FALSE")) a (.CLKIN1(clk), .CLKFBIN(fb),
        .CLKFBOUT(fb), .CLKOUT0(c0), .LOCKED(lk), .RST(1'b0), .PWRDWN(1'b0), .CLKINSEL(1'b1), .DEN(1'b0), .PSEN(1'b0));
    PLLE2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10), .CLKOUT0_DIVIDE(10), .BANDWIDTH("HIGH"),
        .COMPENSATION("INTERNAL")) p (.CLKIN1(clk), .CLKFBIN(fbp), .CLKFBOUT(fbp), .CLKOUT0(c0p), .LOCKED(lkp),
        .RST(1'b0), .PWRDWN(1'b0), .CLKINSEL(1'b1), .DEN(1'b0));
    IDDR #(.DDR_CLK_EDGE("SAME_EDGE_PIPELINED"), .SRTYPE("ASYNC")) di (.Q1(q1), .Q2(q2), .C(clk), .CE(1'b1), .D(1'b1),
        .R(1'b0), .S(1'b0));
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE"), .SRTYPE("ASYNC")) dop (.Q(oo), .C(clk), .CE(1'b1), .D1(1'b1), .D2(1'b1),
        .R(1'b0), .S(1'b0));
    initial begin
        #1000.3 `CK(lk === 1'b1 && lkp === 1'b1, "MMCM / PLL with accepted switch values did not lock")
        `CK(og === clk && om === clk && ob === clk, "buffers with accepted switch values do not pass the clock")
        `CK(q1 === 1'b1 && oo === 1'b1, "IDDR / ODDR with accepted switch values")
        $display("RESULT t_values_ok checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule

module r_mmcm_den;
    reg clk = 1'b0, den = 1'b0;
    always #5 clk = ~clk;
    wire fb;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0)) u (.CLKIN1(clk), .CLKINSEL(1'b1), .CLKFBIN(fb),
        .CLKFBOUT(fb), .RST(1'b0), .PWRDWN(1'b0), .DEN(den), .PSEN(1'b0));
    initial begin
        #300 den = 1'b1;
        #1000 $display("RAN ON");
        $finish;
    end
endmodule

module r_mmcm_psen;
    reg clk = 1'b0, psen = 1'b0;
    always #5 clk = ~clk;
    wire fb;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0)) u (.CLKIN1(clk), .CLKINSEL(1'b1), .CLKFBIN(fb),
        .CLKFBOUT(fb), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0), .PSEN(psen));
    initial begin
        #300 psen = 1'b1;
        #1000 $display("RAN ON");
        $finish;
    end
endmodule

module r_mmcm_clkinsel;
    reg clk = 1'b0;
    always #5 clk = ~clk;
    wire fb;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0)) u (.CLKIN1(clk), .CLKIN2(clk), .CLKINSEL(1'b0),
        .CLKFBIN(fb), .CLKFBOUT(fb), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0), .PSEN(1'b0));
    initial begin
        #1000 $display("RAN ON");
        $finish;
    end
endmodule

module r_mmcm_fineps;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT1_USE_FINE_PS("TRUE")) u (.CLKINSEL(1'b1),
        .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0), .PSEN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_ss;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .SS_EN("TRUE")) u (.CLKINSEL(1'b1), .RST(1'b0),
        .PWRDWN(1'b0), .DEN(1'b0), .PSEN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_cascade;
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT4_CASCADE("TRUE")) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_mult;
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(70.0)) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_vco;
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(20.0)) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_fracduty;
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(7.5), .CLKOUT0_DUTY_CYCLE(0.4)) u (
        .RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_pll_den;
    reg clk = 1'b0, den = 1'b0;
    always #5 clk = ~clk;
    wire fb;
    PLLE2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10)) u (.CLKIN1(clk), .CLKINSEL(1'b1), .CLKFBIN(fb),
        .CLKFBOUT(fb), .RST(1'b0), .PWRDWN(1'b0), .DEN(den));
    initial begin
        #300 den = 1'b1;
        #1000 $display("RAN ON");
        $finish;
    end
endmodule

module r_bufr;
    reg i = 1'b0;
    wire o;
    BUFR #(.BUFR_DIVIDE("9")) u (.O(o), .CE(1'b1), .CLR(1'b0), .I(i));
    initial #1000 $display("RAN ON");
endmodule

module r_iddr;
    wire q1, q2;
    IDDR #(.DDR_CLK_EDGE("BOTH_EDGES")) u (.Q1(q1), .Q2(q2), .C(1'b0), .CE(1'b1), .D(1'b0), .R(1'b0), .S(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_oddr;
    wire q;
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE_PIPELINED")) u (.Q(q), .C(1'b0), .CE(1'b1), .D1(1'b0), .D2(1'b0), .R(1'b0),
        .S(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_pll_fracmult;
    PLLE2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10.5)) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_pll_fracdiv;
    PLLE2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10), .CLKOUT0_DIVIDE(2.5)) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_pll_fracdivclk;
    PLLE2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10), .DIVCLK_DIVIDE(1.5)) u (.CLKINSEL(1'b1), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_fracdiv1;
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT1_DIVIDE(2.5)) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_fracdivclk;
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .DIVCLK_DIVIDE(1.5)) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_step0;
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT0_DIVIDE_F(7.3)) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_stepmult;
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.3)) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_fineps_yes;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT1_USE_FINE_PS("YES")) u (.CLKINSEL(1'b1), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0), .PSEN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_compen;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .COMPENSATION("FOO")) u (.CLKINSEL(1'b1), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0), .PSEN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_cascade_lc;
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .CLKOUT4_CASCADE("true")) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_ss_yes;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .SS_EN("YES")) u (.CLKINSEL(1'b1), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0), .PSEN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_pll_bw;
    PLLE2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10), .BANDWIDTH("FOO")) u (.RST(1'b0), .PWRDWN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_bufgce_type;
    BUFGCE #(.CE_TYPE("FOO")) u (.CE(1'b1), .I(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_bufgmux_type;
    BUFGMUX #(.CLK_SEL_TYPE("FOO")) u (.I0(1'b0), .I1(1'b0), .S(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_bufmrce_type;
    BUFMRCE #(.CE_TYPE("FOO")) u (.CE(1'b1), .I(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_iddr_srtype;
    IDDR #(.SRTYPE("sync")) u (.C(1'b0), .CE(1'b1), .D(1'b0), .R(1'b0), .S(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_oddr_srtype;
    ODDR #(.SRTYPE("FOO")) u (.C(1'b0), .CE(1'b1), .D1(1'b0), .D2(1'b0), .R(1'b0), .S(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_den_x;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0)) u (.CLKINSEL(1'b1), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'bx), .PSEN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_psen_x;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0)) u (.CLKINSEL(1'b1), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0), .PSEN(1'bx));
    initial #1000 $display("RAN ON");
endmodule

module r_mmcm_clkinsel_x;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0)) u (.CLKINSEL(1'bx), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0), .PSEN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_pll_clkinsel_x;
    PLLE2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10)) u (.CLKINSEL(1'bx), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0));
    initial #1000 $display("RAN ON");
endmodule

module r_pll_den_x;
    PLLE2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(10)) u (.CLKINSEL(1'b1), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'bx));
    initial #1000 $display("RAN ON");
endmodule


module n_cells (input clk, input d, input s, input clr, input dp, input dn, output o, output q1, output q2,
                output lk, output c1, output m, output r3, output op, output on, output dfo);
    wire fbo, fbi, c0, c0g, c1r, df;
    MMCME2_ADV #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.125), .CLKOUT0_DIVIDE_F(12.5), .CLKOUT1_DIVIDE(20),
        .CLKOUT1_PHASE(-22.5), .CLKOUT1_DUTY_CYCLE(0.25), .CLKFBOUT_PHASE(45.0)) u_m (
        .CLKIN1(clk), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(fbi), .CLKFBOUT(fbo), .CLKOUT0(c0), .CLKOUT1(c1r),
        .LOCKED(lk), .RST(1'b0), .PWRDWN(1'b0), .DEN(1'b0), .DWE(1'b0), .DCLK(1'b0), .DADDR(7'h0), .DI(16'h0),
        .PSEN(1'b0), .PSCLK(1'b0), .PSINCDEC(1'b0));
    BUFG u_fb (.I(fbo), .O(fbi));
    BUFG u_c0 (.I(c0), .O(c0g));
    BUFG u_c1 (.I(c1r), .O(c1));
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE"), .SRTYPE("ASYNC"), .INIT(1'b1)) u_o (.Q(o), .C(c0g), .CE(1'b1), .D1(d), .D2(~d),
        .R(clr), .S(1'b0));
    IDDR #(.DDR_CLK_EDGE("SAME_EDGE_PIPELINED")) u_i (.Q1(q1), .Q2(q2), .C(c0g), .CE(1'b1), .D(d), .R(1'b0),
        .S(1'b0));
    BUFGMUX u_mux (.O(m), .I0(c0g), .I1(c1), .S(s));
    BUFR #(.BUFR_DIVIDE("3")) u_r (.O(r3), .CE(1'b1), .CLR(clr), .I(c0g));
    reg t = 1'b0;
    always @(posedge c0g) t <= ~t;
    OBUFDS u_ob (.O(op), .OB(on), .I(t));
    IBUFDS u_ib (.O(df), .I(dp), .IB(dn));
    reg dfr = 1'b0;
    always @(posedge c0g) dfr <= df;
    assign dfo = dfr;
endmodule
