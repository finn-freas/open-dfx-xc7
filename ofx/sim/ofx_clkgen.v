`timescale 1ns/1ps

module ofx_clkgen_core (clkin, clkfbin, rst, pwrdwn, clkfbout, clkout, clkoutb, locked, clkinstopped, clkfbstopped);
    parameter NAME = "MMCME2_ADV";
    parameter integer NOUT = 7;
    parameter real MULT = 5.0;
    parameter real MULT_STEP = 0.125;
    parameter integer FRAC0 = 1;
    parameter real DIVCLK = 1.0;
    parameter integer DIVCLK_MAX = 106;
    parameter real CLKIN_PERIOD = 0.0;
    parameter real FB_PHASE = 0.0;
    parameter real DIV0 = 1.0, DIV1 = 1.0, DIV2 = 1.0, DIV3 = 1.0, DIV4 = 1.0, DIV5 = 1.0, DIV6 = 1.0;
    parameter real DUTY0 = 0.5, DUTY1 = 0.5, DUTY2 = 0.5, DUTY3 = 0.5, DUTY4 = 0.5, DUTY5 = 0.5, DUTY6 = 0.5;
    parameter real PHASE0 = 0.0, PHASE1 = 0.0, PHASE2 = 0.0, PHASE3 = 0.0, PHASE4 = 0.0, PHASE5 = 0.0, PHASE6 = 0.0;
    parameter real IN_MIN = 10.0, IN_MAX = 1066.0, PFD_MIN = 10.0, PFD_MAX = 550.0, VCO_MIN = 600.0, VCO_MAX = 1600.0;
    input clkin, clkfbin, rst, pwrdwn;
    output clkfbout;
    output [6:0] clkout;
    output [7:0] clkoutb;
    output locked, clkinstopped, clkfbstopped;

    reg [7:0] q = 8'h00;
    reg [7:0] qb = 8'h00;
    reg run = 1'b0, lk = 1'b0, in_stop = 1'b0, fb_stop = 1'b0, fb_ok = 1'b0, warned_in = 1'b0, warned_fb = 1'b0;
    real per [0:7];
    real hi [0:7];
    real off [0:7];
    real pin = 0.0, t_in = 0.0, t_fb = 0.0, t0 = 0.0, dt = 0.0, dfb = 0.0;
    integer n_in = 0, n_fb = 0, n_lock = 0, lock_cycles = 64, i;
    event kick, halt;
    wire hold = rst !== 1'b0 || pwrdwn !== 1'b0;

    assign clkfbout = q[7];
    assign clkout = q[6:0];
    assign clkoutb = qb;
    assign locked = lk;
    assign clkinstopped = in_stop;
    assign clkfbstopped = fb_stop;

    function real div_of(input integer n);
        div_of = n == 0 ? DIV0 : n == 1 ? DIV1 : n == 2 ? DIV2 : n == 3 ? DIV3 : n == 4 ? DIV4 : n == 5 ? DIV5 : DIV6;
    endfunction
    function real duty_of(input integer n);
        duty_of = n == 0 ? DUTY0 : n == 1 ? DUTY1 : n == 2 ? DUTY2 : n == 3 ? DUTY3 : n == 4 ? DUTY4 : n == 5 ? DUTY5 :
                  DUTY6;
    endfunction
    function real phase_of(input integer n);
        phase_of = n == 0 ? PHASE0 : n == 1 ? PHASE1 : n == 2 ? PHASE2 : n == 3 ? PHASE3 : n == 4 ? PHASE4 :
                   n == 5 ? PHASE5 : PHASE6;
    endfunction
    function is_step(input real v, input real step);
        is_step = v / step == $floor(v / step);
    endfunction

    initial begin
        if (!$value$plusargs("ofx_pll_lock_cycles=%d", lock_cycles))
            lock_cycles = 64;
        if (MULT < 2.0 || MULT > 64.0 || !is_step(MULT, MULT_STEP)) begin
            if (FRAC0)
                $display("ERROR: %0s %m: CLKFBOUT_MULT_F %f outside the documented range (2 to 64, steps of %0.3f)", NAME,
                         MULT, MULT_STEP);
            else
                $display("ERROR: %0s %m: CLKFBOUT_MULT %f must be an integer from 2 to 64", NAME, MULT);
            $finish;
        end
        if (DIVCLK != $floor(DIVCLK)) begin
            $display("ERROR: %0s %m: DIVCLK_DIVIDE %f must be an integer", NAME, DIVCLK);
            $finish;
        end
        if (DIVCLK < 1 || DIVCLK > DIVCLK_MAX) begin
            $display("ERROR: %0s %m: DIVCLK_DIVIDE %0.0f outside the documented range (1 to %0d)", NAME, DIVCLK,
                     DIVCLK_MAX);
            $finish;
        end
        if (FB_PHASE < -360.0 || FB_PHASE > 360.0) begin
            $display("ERROR: %0s %m: CLKFBOUT_PHASE %f outside the documented range (-360 to 360)", NAME, FB_PHASE);
            $finish;
        end
        for (i = 0; i < NOUT; i = i + 1) begin
            if (!(i == 0 && FRAC0) && div_of(i) != $floor(div_of(i))) begin
                $display("ERROR: %0s %m: CLKOUT%0d_DIVIDE %f must be an integer (only the MMCM's CLKOUT0_DIVIDE_F may be fractional)",
                         NAME, i, div_of(i));
                $finish;
            end
            if (div_of(i) < 1.0 || div_of(i) > 128.0 || !is_step(div_of(i), (i == 0 && FRAC0) ? 0.125 : 1.0) || (div_of(i) != $floor(div_of(i)) && div_of(i) < 2.0)) begin
                $display("ERROR: %0s %m: CLKOUT%0d_DIVIDE%0s %f outside the documented range (1 to 128%0s)", NAME, i,
                         i == 0 && FRAC0 ? "_F" : "", div_of(i),
                         i == 0 && FRAC0 ? ", fractional 2.000 to 128.000 in steps of 0.125" : "");
                $finish;
            end
            if (duty_of(i) < 0.01 || duty_of(i) > 0.99) begin
                $display("ERROR: %0s %m: CLKOUT%0d_DUTY_CYCLE %f outside the documented range (0.01 to 0.99)", NAME,
                         i, duty_of(i));
                $finish;
            end
            if (phase_of(i) < -360.0 || phase_of(i) > 360.0) begin
                $display("ERROR: %0s %m: CLKOUT%0d_PHASE %f outside the documented range (-360 to 360)", NAME, i,
                         phase_of(i));
                $finish;
            end
        end
        if (DIV0 != $floor(DIV0) && DUTY0 != 0.5) begin
            $display("ERROR: %0s %m: a fractional CLKOUT0_DIVIDE_F (%f) with CLKOUT0_DUTY_CYCLE %f (not 0.5) is not modelled",
                     NAME, DIV0, DUTY0);
            $finish;
        end
        if (CLKIN_PERIOD > 0.0)
            check_range(CLKIN_PERIOD);
    end

    task check_range(input real p);
        real fin, fpfd, fvco;
        begin
            fin = 1000.0 / p;
            fpfd = fin / DIVCLK;
            fvco = fpfd * MULT;
            if (fin < IN_MIN || fin > IN_MAX || fpfd < PFD_MIN || fpfd > PFD_MAX || fvco < VCO_MIN || fvco > VCO_MAX) begin
                $display("ERROR: %0s %m: input %0.3f MHz, PFD %0.3f MHz, VCO %0.3f MHz: outside the documented range (input %0.1f to %0.1f, PFD %0.1f to %0.1f, VCO %0.1f to %0.1f MHz)",
                         NAME, fin, fpfd, fvco, IN_MIN, IN_MAX, PFD_MIN, PFD_MAX, VCO_MIN, VCO_MAX);
                $finish;
            end
        end
    endtask

    function real wrap(input real a, input real m);
        wrap = a - m * $floor(a / m);
    endfunction

    task setup;
        real pvco;
        integer n;
        begin
            pvco = pin * DIVCLK / MULT;
            per[7] = pin * DIVCLK;
            hi[7] = per[7] / 2.0;
            off[7] = 0.0;
            for (n = 0; n < 7; n = n + 1) begin
                per[n] = pvco * div_of(n);
                hi[n] = per[n] * duty_of(n);
                off[n] = wrap(phase_of(n) / 360.0 * per[n] - FB_PHASE / 360.0 * per[7], per[n]);
            end
        end
    endtask

    reg warned_x = 1'b0;
    task judge_x;
        if (!warned_x && ((rst !== 1'b0 && rst !== 1'b1) || (pwrdwn !== 1'b0 && pwrdwn !== 1'b1))) begin
            warned_x = 1'b1;
            $display("WARNING: %0s %m: RST or PWRDWN is x: treated as asserted (outputs held low, LOCKED low) until it is 0",
                     NAME);
        end
    endtask
    initial #0.001 judge_x;
    always @(rst or pwrdwn)
        if ($realtime >= 0.001) judge_x;

    always @(posedge hold) begin
        run = 1'b0;
        lk = 1'b0;
        in_stop = 1'b0;
        fb_stop = 1'b0;
        n_in = 0;
        q = 8'h00;
        qb = 8'h00;
        -> halt;
    end

    always @(posedge clkin)
        if (!hold) begin
            if (n_in > 0) begin
                dt = $realtime - t_in;
                if (CLKIN_PERIOD > 0.0 && !warned_in && (dt > 1.01 * CLKIN_PERIOD || dt < 0.99 * CLKIN_PERIOD)) begin
                    warned_in = 1'b1;
                    $display("WARNING: %0s %m: CLKIN1 period measured %0.4f ns at %0t ps, CLKIN1_PERIOD is %0.4f ns (more than 1 %% apart); the outputs keep the CLKIN1_PERIOD timing",
                             NAME, dt, $time, CLKIN_PERIOD);
                end
            end
            t_in = $realtime;
            n_in = n_in + 1;
            if (!run && !in_stop) begin
                if (CLKIN_PERIOD > 0.0 || n_in >= 2) begin
                    pin = CLKIN_PERIOD > 0.0 ? CLKIN_PERIOD : dt;
                    if (CLKIN_PERIOD <= 0.0) begin
                        $display("NOTE: %0s %m: CLKIN1_PERIOD not set, using the measured period %0.4f ns", NAME, pin);
                        check_range(pin);
                    end
                    setup;
                    t0 = $realtime;
                    n_lock = 0;
                    n_fb = 0;
                    fb_ok = 1'b0;
                    fb_stop = 1'b0;
                    run = 1'b1;
                    -> kick;
                end
            end else if (run) begin
                n_lock = n_lock + 1;
                if ($realtime - (n_fb == 0 ? t0 : t_fb) > 2.0 * per[7] + pin) begin
                    fb_stop = 1'b1;
                    fb_ok = 1'b0;
                    lk = 1'b0;
                    if (!warned_fb) begin
                        warned_fb = 1'b1;
                        $display("WARNING: %0s %m: CLKFBIN shows no rising edge (CLKFBOUT period %0.4f ns): is it connected to CLKFBOUT? LOCKED stays low",
                                 NAME, per[7]);
                    end
                end else begin
                    fb_stop = 1'b0;
                end
                if (n_lock >= lock_cycles && fb_ok && !fb_stop)
                    lk = 1'b1;
            end
        end

    always @(posedge clkfbin)
        if (run) begin
            if (n_fb > 0) begin
                dfb = $realtime - t_fb;
                fb_ok = dfb <= 1.01 * per[7] && dfb >= 0.99 * per[7];
                if (!fb_ok) begin
                    lk = 1'b0;
                    if (!warned_fb) begin
                        warned_fb = 1'b1;
                        $display("WARNING: %0s %m: CLKFBIN period %0.4f ns, CLKFBOUT period %0.4f ns: CLKFBIN must carry CLKFBOUT; LOCKED stays low",
                                 NAME, dfb, per[7]);
                    end
                end
            end
            t_fb = $realtime;
            n_fb = n_fb + 1;
        end

    always @(posedge q[7])
        if (run && $realtime - t_in > 2.0 * pin) begin
            in_stop = 1'b1;
            run = 1'b0;
            lk = 1'b0;
            q = 8'h00;
            qb = 8'h00;
            -> halt;
            $display("WARNING: %0s %m: CLKIN1 stopped (no rising edge since %0.4f ns): CLKINSTOPPED, LOCKED low, outputs stopped until RST",
                     NAME, t_in);
        end

    genvar g;
    generate
        for (g = 0; g < 8; g = g + 1) begin : o
            real tr;
            integer k;
            always @(kick) if (g == 7 || g < NOUT) begin : gen
                k = 0;
                if (t0 + off[g] > $realtime)
                    qb[g] = 1'b1;
                forever begin
                    tr = t0 + off[g] + k * per[g];
                    if (tr > $realtime)
                        #(tr - $realtime);
                    q[g] = 1'b1;
                    qb[g] = 1'b0;
                    tr = tr + hi[g];
                    if (tr > $realtime)
                        #(tr - $realtime);
                    q[g] = 1'b0;
                    qb[g] = 1'b1;
                    k = k + 1;
                end
            end
            always @(halt)
                disable gen;
        end
    endgenerate
endmodule

module ofx_clkgen_refuse (pin, en);
    parameter NAME = "MMCME2_ADV";
    parameter FEATURE = "dynamic reconfiguration (DRP: DEN high)";
    parameter PIN = "DEN";
    parameter [0:0] BAD = 1'b1;
    input pin, en;
    task refuse;
        begin
            if (pin === 1'bx)
                $display("ERROR: %0s %m: %0s is x: its level selects %0s, which is not modelled; drive it to a known level", NAME,
                         PIN, FEATURE);
            else
                $display("ERROR: %0s %m: %0s is not modelled", NAME, FEATURE);
            $finish;
        end
    endtask
    initial #0.001 if (en === 1'b1 && (pin === BAD || pin === 1'bx)) refuse;
    always @(pin) if (en === 1'b1 && (pin === BAD || pin === 1'bx)) refuse;
endmodule

module ofx_clkgen_static;
    parameter NAME = "MMCME2_ADV";
    parameter FEATURE = "";
    initial
        if (FEATURE != "") begin
            $display("ERROR: %0s %m: %0s is not modelled", NAME, FEATURE);
            $finish;
        end
endmodule

module MMCME2_ADV(CLKFBOUT, CLKFBOUTB, CLKFBSTOPPED, CLKINSTOPPED, CLKOUT0, CLKOUT0B, CLKOUT1, CLKOUT1B, CLKOUT2, CLKOUT2B,
                  CLKOUT3, CLKOUT3B, CLKOUT4, CLKOUT5, CLKOUT6, DO, DRDY, LOCKED, PSDONE, CLKFBIN, CLKIN1, CLKIN2,
                  CLKINSEL, DADDR, DCLK, DEN, DI, DWE, PSCLK, PSEN, PSINCDEC, PWRDWN, RST);
    parameter real CLKIN_FREQ_MAX = 1066.000;
    parameter real CLKIN_FREQ_MIN = 10.000;
    parameter real CLKPFD_FREQ_MAX = 550.000;
    parameter real CLKPFD_FREQ_MIN = 10.000;
    parameter real VCOCLK_FREQ_MAX = 1600.000;
    parameter real VCOCLK_FREQ_MIN = 600.000;
    parameter BANDWIDTH = "OPTIMIZED";
    parameter real CLKFBOUT_MULT_F = 5.000;
    parameter real CLKFBOUT_PHASE = 0.000;
    parameter CLKFBOUT_USE_FINE_PS = "FALSE";
    parameter real CLKIN1_PERIOD = 0.000;
    parameter real CLKIN2_PERIOD = 0.000;
    parameter real CLKOUT0_DIVIDE_F = 1.000;
    parameter real CLKOUT0_DUTY_CYCLE = 0.500;
    parameter real CLKOUT0_PHASE = 0.000;
    parameter CLKOUT0_USE_FINE_PS = "FALSE";
    parameter real CLKOUT1_DIVIDE = 1.000;
    parameter real CLKOUT1_DUTY_CYCLE = 0.500;
    parameter real CLKOUT1_PHASE = 0.000;
    parameter CLKOUT1_USE_FINE_PS = "FALSE";
    parameter real CLKOUT2_DIVIDE = 1.000;
    parameter real CLKOUT2_DUTY_CYCLE = 0.500;
    parameter real CLKOUT2_PHASE = 0.000;
    parameter CLKOUT2_USE_FINE_PS = "FALSE";
    parameter real CLKOUT3_DIVIDE = 1.000;
    parameter real CLKOUT3_DUTY_CYCLE = 0.500;
    parameter real CLKOUT3_PHASE = 0.000;
    parameter CLKOUT3_USE_FINE_PS = "FALSE";
    parameter CLKOUT4_CASCADE = "FALSE";
    parameter real CLKOUT4_DIVIDE = 1.000;
    parameter real CLKOUT4_DUTY_CYCLE = 0.500;
    parameter real CLKOUT4_PHASE = 0.000;
    parameter CLKOUT4_USE_FINE_PS = "FALSE";
    parameter real CLKOUT5_DIVIDE = 1.000;
    parameter real CLKOUT5_DUTY_CYCLE = 0.500;
    parameter real CLKOUT5_PHASE = 0.000;
    parameter CLKOUT5_USE_FINE_PS = "FALSE";
    parameter real CLKOUT6_DIVIDE = 1.000;
    parameter real CLKOUT6_DUTY_CYCLE = 0.500;
    parameter real CLKOUT6_PHASE = 0.000;
    parameter CLKOUT6_USE_FINE_PS = "FALSE";
    parameter COMPENSATION = "ZHOLD";
    parameter real DIVCLK_DIVIDE = 1.000;
    parameter [0:0] IS_CLKINSEL_INVERTED = 1'b0;
    parameter [0:0] IS_PSEN_INVERTED = 1'b0;
    parameter [0:0] IS_PSINCDEC_INVERTED = 1'b0;
    parameter [0:0] IS_PWRDWN_INVERTED = 1'b0;
    parameter [0:0] IS_RST_INVERTED = 1'b0;
    parameter real REF_JITTER1 = 0.010;
    parameter real REF_JITTER2 = 0.010;
    parameter SS_EN = "FALSE";
    parameter SS_MODE = "CENTER_HIGH";
    parameter integer SS_MOD_PERIOD = 10000;
    parameter STARTUP_WAIT = "FALSE";
    output CLKFBOUT;
    output CLKFBOUTB;
    output CLKFBSTOPPED;
    output CLKINSTOPPED;
    output CLKOUT0;
    output CLKOUT0B;
    output CLKOUT1;
    output CLKOUT1B;
    output CLKOUT2;
    output CLKOUT2B;
    output CLKOUT3;
    output CLKOUT3B;
    output CLKOUT4;
    output CLKOUT5;
    output CLKOUT6;
    output [15:0] DO;
    output DRDY;
    output LOCKED;
    output PSDONE;
    input CLKFBIN;
    input CLKIN1;
    input CLKIN2;
    input CLKINSEL;
    input [6:0] DADDR;
    input DCLK;
    input DEN;
    input [15:0] DI;
    input DWE;
    input PSCLK;
    input PSEN;
    input PSINCDEC;
    input PWRDWN;
    input RST;

    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("CLKFBOUT_USE_FINE_PS"), .V(CLKFBOUT_USE_FINE_PS), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_0 ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("CLKOUT0_USE_FINE_PS"), .V(CLKOUT0_USE_FINE_PS), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_1 ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("CLKOUT1_USE_FINE_PS"), .V(CLKOUT1_USE_FINE_PS), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_2 ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("CLKOUT2_USE_FINE_PS"), .V(CLKOUT2_USE_FINE_PS), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_3 ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("CLKOUT3_USE_FINE_PS"), .V(CLKOUT3_USE_FINE_PS), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_4 ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("CLKOUT4_USE_FINE_PS"), .V(CLKOUT4_USE_FINE_PS), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_5 ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("CLKOUT5_USE_FINE_PS"), .V(CLKOUT5_USE_FINE_PS), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_6 ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("CLKOUT6_USE_FINE_PS"), .V(CLKOUT6_USE_FINE_PS), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_7 ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("CLKOUT4_CASCADE"), .V(CLKOUT4_CASCADE), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_8 ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("SS_EN"), .V(SS_EN), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_9 ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("BANDWIDTH"), .V(BANDWIDTH), .A("OPTIMIZED"), .B("HIGH"), .C("LOW"), .ALLOWED("OPTIMIZED, HIGH or LOW")) e_bw ();
    ofx_choice #(.NAME("MMCME2_ADV"), .PARAM("COMPENSATION"), .V(COMPENSATION), .A("ZHOLD"), .B("BUF_IN"), .C("EXTERNAL"), .D("INTERNAL"), .ALLOWED("ZHOLD, BUF_IN, EXTERNAL or INTERNAL")) e_comp ();
    localparam FINE = CLKFBOUT_USE_FINE_PS == "TRUE" || CLKOUT0_USE_FINE_PS == "TRUE" || CLKOUT1_USE_FINE_PS == "TRUE" ||
                      CLKOUT2_USE_FINE_PS == "TRUE" || CLKOUT3_USE_FINE_PS == "TRUE" || CLKOUT4_USE_FINE_PS == "TRUE" ||
                      CLKOUT5_USE_FINE_PS == "TRUE" || CLKOUT6_USE_FINE_PS == "TRUE";
    ofx_clkgen_static #(.NAME("MMCME2_ADV"), .FEATURE(FINE ? "fine phase shift (*_USE_FINE_PS TRUE)" :
        CLKOUT4_CASCADE == "TRUE" ? "cascade (CLKOUT4_CASCADE TRUE)" : SS_EN == "TRUE" ? "spread spectrum (SS_EN TRUE)" :
        "")) chk ();
    ofx_clkgen_refuse #(.NAME("MMCME2_ADV"), .FEATURE("dynamic reconfiguration (DRP: DEN high)"), .PIN("DEN")) drp (.pin(DEN),
        .en(1'b1));
    ofx_clkgen_refuse #(.NAME("MMCME2_ADV"), .FEATURE("dynamic phase shift (PSEN high)"), .PIN("PSEN")) ps (
        .pin((PSEN === 1'bz ? 1'b0 : PSEN) ^ IS_PSEN_INVERTED), .en(1'b1));
    ofx_clkgen_refuse #(.NAME("MMCME2_ADV"), .FEATURE("input clock switching (CLKINSEL low selects CLKIN2)"), .PIN("CLKINSEL"),
        .BAD(1'b0)) sel (.pin((CLKINSEL === 1'bz ? 1'b1 : CLKINSEL) ^ IS_CLKINSEL_INVERTED), .en(1'b1));

    wire [6:0] co;
    wire [7:0] cb;
    ofx_clkgen_core #(.NAME("MMCME2_ADV"), .NOUT(7), .MULT(CLKFBOUT_MULT_F), .MULT_STEP(0.125), .DIVCLK(DIVCLK_DIVIDE),
        .DIVCLK_MAX(106), .CLKIN_PERIOD(CLKIN1_PERIOD), .FB_PHASE(CLKFBOUT_PHASE),
        .DIV0(CLKOUT0_DIVIDE_F), .DIV1(CLKOUT1_DIVIDE), .DIV2(CLKOUT2_DIVIDE), .DIV3(CLKOUT3_DIVIDE),
        .DIV4(CLKOUT4_DIVIDE), .DIV5(CLKOUT5_DIVIDE), .DIV6(CLKOUT6_DIVIDE),
        .DUTY0(CLKOUT0_DUTY_CYCLE), .DUTY1(CLKOUT1_DUTY_CYCLE), .DUTY2(CLKOUT2_DUTY_CYCLE), .DUTY3(CLKOUT3_DUTY_CYCLE),
        .DUTY4(CLKOUT4_DUTY_CYCLE), .DUTY5(CLKOUT5_DUTY_CYCLE), .DUTY6(CLKOUT6_DUTY_CYCLE),
        .PHASE0(CLKOUT0_PHASE), .PHASE1(CLKOUT1_PHASE), .PHASE2(CLKOUT2_PHASE), .PHASE3(CLKOUT3_PHASE),
        .PHASE4(CLKOUT4_PHASE), .PHASE5(CLKOUT5_PHASE), .PHASE6(CLKOUT6_PHASE),
        .IN_MIN(CLKIN_FREQ_MIN), .IN_MAX(CLKIN_FREQ_MAX), .PFD_MIN(CLKPFD_FREQ_MIN), .PFD_MAX(CLKPFD_FREQ_MAX),
        .VCO_MIN(VCOCLK_FREQ_MIN), .VCO_MAX(VCOCLK_FREQ_MAX)) core (
        .clkin(CLKIN1), .clkfbin(CLKFBIN), .rst((RST === 1'bz ? 1'b0 : RST) ^ IS_RST_INVERTED),
        .pwrdwn((PWRDWN === 1'bz ? 1'b0 : PWRDWN) ^ IS_PWRDWN_INVERTED),
        .clkfbout(CLKFBOUT), .clkout(co), .clkoutb(cb), .locked(LOCKED), .clkinstopped(CLKINSTOPPED),
        .clkfbstopped(CLKFBSTOPPED));
    assign {CLKOUT6, CLKOUT5, CLKOUT4, CLKOUT3, CLKOUT2, CLKOUT1, CLKOUT0} = co;
    assign {CLKFBOUTB, CLKOUT3B, CLKOUT2B, CLKOUT1B, CLKOUT0B} = {cb[7], cb[3:0]};
    assign DO = 16'h0000;
    assign DRDY = 1'b0;
    assign PSDONE = 1'b0;
endmodule

module MMCME2_BASE(CLKFBOUT, CLKFBOUTB, CLKOUT0, CLKOUT0B, CLKOUT1, CLKOUT1B, CLKOUT2, CLKOUT2B, CLKOUT3, CLKOUT3B,
                   CLKOUT4, CLKOUT5, CLKOUT6, LOCKED, CLKFBIN, CLKIN1, PWRDWN, RST);
    parameter BANDWIDTH = "OPTIMIZED";
    parameter real CLKFBOUT_MULT_F = 5.000;
    parameter real CLKFBOUT_PHASE = 0.000;
    parameter real CLKIN1_PERIOD = 0.000;
    parameter real CLKOUT0_DIVIDE_F = 1.000;
    parameter real CLKOUT0_DUTY_CYCLE = 0.500;
    parameter real CLKOUT0_PHASE = 0.000;
    parameter real CLKOUT1_DIVIDE = 1.000;
    parameter real CLKOUT1_DUTY_CYCLE = 0.500;
    parameter real CLKOUT1_PHASE = 0.000;
    parameter real CLKOUT2_DIVIDE = 1.000;
    parameter real CLKOUT2_DUTY_CYCLE = 0.500;
    parameter real CLKOUT2_PHASE = 0.000;
    parameter real CLKOUT3_DIVIDE = 1.000;
    parameter real CLKOUT3_DUTY_CYCLE = 0.500;
    parameter real CLKOUT3_PHASE = 0.000;
    parameter CLKOUT4_CASCADE = "FALSE";
    parameter real CLKOUT4_DIVIDE = 1.000;
    parameter real CLKOUT4_DUTY_CYCLE = 0.500;
    parameter real CLKOUT4_PHASE = 0.000;
    parameter real CLKOUT5_DIVIDE = 1.000;
    parameter real CLKOUT5_DUTY_CYCLE = 0.500;
    parameter real CLKOUT5_PHASE = 0.000;
    parameter real CLKOUT6_DIVIDE = 1.000;
    parameter real CLKOUT6_DUTY_CYCLE = 0.500;
    parameter real CLKOUT6_PHASE = 0.000;
    parameter real DIVCLK_DIVIDE = 1.000;
    parameter real REF_JITTER1 = 0.010;
    parameter STARTUP_WAIT = "FALSE";
    output CLKFBOUT;
    output CLKFBOUTB;
    output CLKOUT0;
    output CLKOUT0B;
    output CLKOUT1;
    output CLKOUT1B;
    output CLKOUT2;
    output CLKOUT2B;
    output CLKOUT3;
    output CLKOUT3B;
    output CLKOUT4;
    output CLKOUT5;
    output CLKOUT6;
    output LOCKED;
    input CLKFBIN;
    input CLKIN1;
    input PWRDWN;
    input RST;

    ofx_choice #(.NAME("MMCME2_BASE"), .PARAM("CLKOUT4_CASCADE"), .V(CLKOUT4_CASCADE), .A("TRUE"), .B("FALSE"), .ALLOWED("TRUE or FALSE")) e_0 ();
    ofx_choice #(.NAME("MMCME2_BASE"), .PARAM("BANDWIDTH"), .V(BANDWIDTH), .A("OPTIMIZED"), .B("HIGH"), .C("LOW"), .ALLOWED("OPTIMIZED, HIGH or LOW")) e_bw ();
    ofx_clkgen_static #(.NAME("MMCME2_BASE"), .FEATURE(CLKOUT4_CASCADE == "TRUE" ? "cascade (CLKOUT4_CASCADE TRUE)" :
        "")) chk ();
    wire [6:0] co;
    wire [7:0] cb;
    wire nc_in, nc_fb;
    ofx_clkgen_core #(.NAME("MMCME2_BASE"), .NOUT(7), .MULT(CLKFBOUT_MULT_F), .MULT_STEP(0.125),
        .DIVCLK(DIVCLK_DIVIDE), .DIVCLK_MAX(106), .CLKIN_PERIOD(CLKIN1_PERIOD), .FB_PHASE(CLKFBOUT_PHASE),
        .DIV0(CLKOUT0_DIVIDE_F), .DIV1(CLKOUT1_DIVIDE), .DIV2(CLKOUT2_DIVIDE), .DIV3(CLKOUT3_DIVIDE),
        .DIV4(CLKOUT4_DIVIDE), .DIV5(CLKOUT5_DIVIDE), .DIV6(CLKOUT6_DIVIDE),
        .DUTY0(CLKOUT0_DUTY_CYCLE), .DUTY1(CLKOUT1_DUTY_CYCLE), .DUTY2(CLKOUT2_DUTY_CYCLE), .DUTY3(CLKOUT3_DUTY_CYCLE),
        .DUTY4(CLKOUT4_DUTY_CYCLE), .DUTY5(CLKOUT5_DUTY_CYCLE), .DUTY6(CLKOUT6_DUTY_CYCLE),
        .PHASE0(CLKOUT0_PHASE), .PHASE1(CLKOUT1_PHASE), .PHASE2(CLKOUT2_PHASE), .PHASE3(CLKOUT3_PHASE),
        .PHASE4(CLKOUT4_PHASE), .PHASE5(CLKOUT5_PHASE), .PHASE6(CLKOUT6_PHASE),
        .IN_MIN(10.0), .IN_MAX(1066.0), .PFD_MIN(10.0), .PFD_MAX(550.0), .VCO_MIN(600.0), .VCO_MAX(1600.0)) core (
        .clkin(CLKIN1), .clkfbin(CLKFBIN), .rst(RST === 1'bz ? 1'b0 : RST), .pwrdwn(PWRDWN === 1'bz ? 1'b0 : PWRDWN), .clkfbout(CLKFBOUT), .clkout(co),
        .clkoutb(cb), .locked(LOCKED), .clkinstopped(nc_in), .clkfbstopped(nc_fb));
    assign {CLKOUT6, CLKOUT5, CLKOUT4, CLKOUT3, CLKOUT2, CLKOUT1, CLKOUT0} = co;
    assign {CLKFBOUTB, CLKOUT3B, CLKOUT2B, CLKOUT1B, CLKOUT0B} = {cb[7], cb[3:0]};
endmodule

module PLLE2_ADV(CLKFBOUT, CLKOUT0, CLKOUT1, CLKOUT2, CLKOUT3, CLKOUT4, CLKOUT5, DRDY, LOCKED, DO, CLKFBIN, CLKIN1,
                 CLKIN2, CLKINSEL, DCLK, DEN, DWE, PWRDWN, RST, DI, DADDR);
    parameter BANDWIDTH = "OPTIMIZED";
    parameter COMPENSATION = "ZHOLD";
    parameter STARTUP_WAIT = "FALSE";
    parameter real CLKOUT0_DIVIDE = 1.000;
    parameter real CLKOUT1_DIVIDE = 1.000;
    parameter real CLKOUT2_DIVIDE = 1.000;
    parameter real CLKOUT3_DIVIDE = 1.000;
    parameter real CLKOUT4_DIVIDE = 1.000;
    parameter real CLKOUT5_DIVIDE = 1.000;
    parameter real DIVCLK_DIVIDE = 1.000;
    parameter real CLKFBOUT_MULT = 5.000;
    parameter real CLKFBOUT_PHASE = 0.000;
    parameter real CLKIN1_PERIOD = 0.000;
    parameter real CLKIN2_PERIOD = 0.000;
    parameter real CLKOUT0_DUTY_CYCLE = 0.500;
    parameter real CLKOUT0_PHASE = 0.000;
    parameter real CLKOUT1_DUTY_CYCLE = 0.500;
    parameter real CLKOUT1_PHASE = 0.000;
    parameter real CLKOUT2_DUTY_CYCLE = 0.500;
    parameter real CLKOUT2_PHASE = 0.000;
    parameter real CLKOUT3_DUTY_CYCLE = 0.500;
    parameter real CLKOUT3_PHASE = 0.000;
    parameter real CLKOUT4_DUTY_CYCLE = 0.500;
    parameter real CLKOUT4_PHASE = 0.000;
    parameter real CLKOUT5_DUTY_CYCLE = 0.500;
    parameter real CLKOUT5_PHASE = 0.000;
    parameter [0:0] IS_CLKINSEL_INVERTED = 1'b0;
    parameter [0:0] IS_PWRDWN_INVERTED = 1'b0;
    parameter [0:0] IS_RST_INVERTED = 1'b0;
    parameter real REF_JITTER1 = 0.010;
    parameter real REF_JITTER2 = 0.010;
    parameter real VCOCLK_FREQ_MAX = 2133.000;
    parameter real VCOCLK_FREQ_MIN = 800.000;
    parameter real CLKIN_FREQ_MAX = 1066.000;
    parameter real CLKIN_FREQ_MIN = 19.000;
    parameter real CLKPFD_FREQ_MAX = 550.0;
    parameter real CLKPFD_FREQ_MIN = 19.0;
    output CLKFBOUT;
    output CLKOUT0;
    output CLKOUT1;
    output CLKOUT2;
    output CLKOUT3;
    output CLKOUT4;
    output CLKOUT5;
    output DRDY;
    output LOCKED;
    output [15:0] DO;
    input CLKFBIN;
    input CLKIN1;
    input CLKIN2;
    input CLKINSEL;
    input DCLK;
    input DEN;
    input DWE;
    input PWRDWN;
    input RST;
    input [15:0] DI;
    input [6:0] DADDR;

    ofx_choice #(.NAME("PLLE2_ADV"), .PARAM("BANDWIDTH"), .V(BANDWIDTH), .A("OPTIMIZED"), .B("HIGH"), .C("LOW"), .ALLOWED("OPTIMIZED, HIGH or LOW")) e_bw ();
    ofx_choice #(.NAME("PLLE2_ADV"), .PARAM("COMPENSATION"), .V(COMPENSATION), .A("ZHOLD"), .B("BUF_IN"), .C("EXTERNAL"), .D("INTERNAL"), .ALLOWED("ZHOLD, BUF_IN, EXTERNAL or INTERNAL")) e_comp ();
    ofx_clkgen_refuse #(.NAME("PLLE2_ADV"), .FEATURE("dynamic reconfiguration (DRP: DEN high)"), .PIN("DEN")) drp (.pin(DEN),
        .en(1'b1));
    ofx_clkgen_refuse #(.NAME("PLLE2_ADV"), .FEATURE("input clock switching (CLKINSEL low selects CLKIN2)"), .PIN("CLKINSEL"),
        .BAD(1'b0)) sel (.pin((CLKINSEL === 1'bz ? 1'b1 : CLKINSEL) ^ IS_CLKINSEL_INVERTED), .en(1'b1));
    wire nc_in, nc_fb, co6;
    wire [7:0] cb;
    ofx_clkgen_core #(.NAME("PLLE2_ADV"), .NOUT(6), .MULT(CLKFBOUT_MULT), .MULT_STEP(1.0), .FRAC0(0), .DIVCLK(DIVCLK_DIVIDE),
        .DIVCLK_MAX(56), .CLKIN_PERIOD(CLKIN1_PERIOD), .FB_PHASE(CLKFBOUT_PHASE),
        .DIV0(CLKOUT0_DIVIDE), .DIV1(CLKOUT1_DIVIDE), .DIV2(CLKOUT2_DIVIDE), .DIV3(CLKOUT3_DIVIDE),
        .DIV4(CLKOUT4_DIVIDE), .DIV5(CLKOUT5_DIVIDE), .DIV6(1),
        .DUTY0(CLKOUT0_DUTY_CYCLE), .DUTY1(CLKOUT1_DUTY_CYCLE), .DUTY2(CLKOUT2_DUTY_CYCLE), .DUTY3(CLKOUT3_DUTY_CYCLE),
        .DUTY4(CLKOUT4_DUTY_CYCLE), .DUTY5(CLKOUT5_DUTY_CYCLE),
        .PHASE0(CLKOUT0_PHASE), .PHASE1(CLKOUT1_PHASE), .PHASE2(CLKOUT2_PHASE), .PHASE3(CLKOUT3_PHASE),
        .PHASE4(CLKOUT4_PHASE), .PHASE5(CLKOUT5_PHASE),
        .IN_MIN(CLKIN_FREQ_MIN), .IN_MAX(CLKIN_FREQ_MAX), .PFD_MIN(CLKPFD_FREQ_MIN), .PFD_MAX(CLKPFD_FREQ_MAX),
        .VCO_MIN(VCOCLK_FREQ_MIN), .VCO_MAX(VCOCLK_FREQ_MAX)) core (
        .clkin(CLKIN1), .clkfbin(CLKFBIN), .rst((RST === 1'bz ? 1'b0 : RST) ^ IS_RST_INVERTED),
        .pwrdwn((PWRDWN === 1'bz ? 1'b0 : PWRDWN) ^ IS_PWRDWN_INVERTED),
        .clkfbout(CLKFBOUT), .clkout({co6, CLKOUT5, CLKOUT4, CLKOUT3, CLKOUT2, CLKOUT1, CLKOUT0}), .clkoutb(cb),
        .locked(LOCKED), .clkinstopped(nc_in), .clkfbstopped(nc_fb));
    assign DO = 16'h0000;
    assign DRDY = 1'b0;
endmodule

module PLLE2_BASE(CLKFBOUT, CLKOUT0, CLKOUT1, CLKOUT2, CLKOUT3, CLKOUT4, CLKOUT5, LOCKED, CLKFBIN, CLKIN1, PWRDWN, RST);
    parameter BANDWIDTH = "OPTIMIZED";
    parameter real CLKFBOUT_MULT = 5.000;
    parameter real CLKFBOUT_PHASE = 0.000;
    parameter real CLKIN1_PERIOD = 0.000;
    parameter real CLKOUT0_DIVIDE = 1.000;
    parameter real CLKOUT0_DUTY_CYCLE = 0.500;
    parameter real CLKOUT0_PHASE = 0.000;
    parameter real CLKOUT1_DIVIDE = 1.000;
    parameter real CLKOUT1_DUTY_CYCLE = 0.500;
    parameter real CLKOUT1_PHASE = 0.000;
    parameter real CLKOUT2_DIVIDE = 1.000;
    parameter real CLKOUT2_DUTY_CYCLE = 0.500;
    parameter real CLKOUT2_PHASE = 0.000;
    parameter real CLKOUT3_DIVIDE = 1.000;
    parameter real CLKOUT3_DUTY_CYCLE = 0.500;
    parameter real CLKOUT3_PHASE = 0.000;
    parameter real CLKOUT4_DIVIDE = 1.000;
    parameter real CLKOUT4_DUTY_CYCLE = 0.500;
    parameter real CLKOUT4_PHASE = 0.000;
    parameter real CLKOUT5_DIVIDE = 1.000;
    parameter real CLKOUT5_DUTY_CYCLE = 0.500;
    parameter real CLKOUT5_PHASE = 0.000;
    parameter real DIVCLK_DIVIDE = 1.000;
    parameter real REF_JITTER1 = 0.010;
    parameter STARTUP_WAIT = "FALSE";
    output CLKFBOUT;
    output CLKOUT0;
    output CLKOUT1;
    output CLKOUT2;
    output CLKOUT3;
    output CLKOUT4;
    output CLKOUT5;
    output LOCKED;
    input CLKFBIN;
    input CLKIN1;
    input PWRDWN;
    input RST;

    ofx_choice #(.NAME("PLLE2_BASE"), .PARAM("BANDWIDTH"), .V(BANDWIDTH), .A("OPTIMIZED"), .B("HIGH"), .C("LOW"), .ALLOWED("OPTIMIZED, HIGH or LOW")) e_bw ();
    wire nc_in, nc_fb, co6;
    wire [7:0] cb;
    ofx_clkgen_core #(.NAME("PLLE2_BASE"), .NOUT(6), .MULT(CLKFBOUT_MULT), .MULT_STEP(1.0), .FRAC0(0), .DIVCLK(DIVCLK_DIVIDE),
        .DIVCLK_MAX(56), .CLKIN_PERIOD(CLKIN1_PERIOD), .FB_PHASE(CLKFBOUT_PHASE),
        .DIV0(CLKOUT0_DIVIDE), .DIV1(CLKOUT1_DIVIDE), .DIV2(CLKOUT2_DIVIDE), .DIV3(CLKOUT3_DIVIDE),
        .DIV4(CLKOUT4_DIVIDE), .DIV5(CLKOUT5_DIVIDE), .DIV6(1),
        .DUTY0(CLKOUT0_DUTY_CYCLE), .DUTY1(CLKOUT1_DUTY_CYCLE), .DUTY2(CLKOUT2_DUTY_CYCLE), .DUTY3(CLKOUT3_DUTY_CYCLE),
        .DUTY4(CLKOUT4_DUTY_CYCLE), .DUTY5(CLKOUT5_DUTY_CYCLE),
        .PHASE0(CLKOUT0_PHASE), .PHASE1(CLKOUT1_PHASE), .PHASE2(CLKOUT2_PHASE), .PHASE3(CLKOUT3_PHASE),
        .PHASE4(CLKOUT4_PHASE), .PHASE5(CLKOUT5_PHASE),
        .IN_MIN(19.0), .IN_MAX(1066.0), .PFD_MIN(19.0), .PFD_MAX(550.0), .VCO_MIN(800.0), .VCO_MAX(2133.0)) core (
        .clkin(CLKIN1), .clkfbin(CLKFBIN), .rst(RST === 1'bz ? 1'b0 : RST), .pwrdwn(PWRDWN === 1'bz ? 1'b0 : PWRDWN), .clkfbout(CLKFBOUT),
        .clkout({co6, CLKOUT5, CLKOUT4, CLKOUT3, CLKOUT2, CLKOUT1, CLKOUT0}), .clkoutb(cb),
        .locked(LOCKED), .clkinstopped(nc_in), .clkfbstopped(nc_fb));
endmodule
