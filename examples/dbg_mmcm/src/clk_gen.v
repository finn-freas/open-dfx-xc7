module clk_gen (
    input  wire clk_in1,
    output wire clk_out1,
    input  wire reset,
    output wire locked
);
    wire clkfbout, clkfbin;
    wire clkout0_raw;
    MMCME2_ADV #(
        .DIVCLK_DIVIDE(1),
        .CLKFBOUT_MULT_F(12.000),
        .CLKFBOUT_PHASE(0.000),
        .CLKIN1_PERIOD(10.000),
        .BANDWIDTH("OPTIMIZED"),
        .COMPENSATION("ZHOLD"),
        .STARTUP_WAIT("FALSE"),
        .CLKOUT4_CASCADE("FALSE"),
        .CLKFBOUT_USE_FINE_PS("FALSE"),
        .REF_JITTER1(0.010),
        .CLKOUT0_DIVIDE_F(15.000),
        .CLKOUT0_PHASE(0.000),
        .CLKOUT0_DUTY_CYCLE(0.500),
        .CLKOUT0_USE_FINE_PS("FALSE")
    ) u_mmcme2_adv (
        .CLKIN1(clk_in1),
        .CLKIN2(1'b0),
        .CLKINSEL(1'b1),
        .CLKFBIN(clkfbin),
        .CLKFBOUT(clkfbout),
        .RST(reset),
        .PWRDWN(1'b0),
        .LOCKED(locked),
        .DADDR(7'h0),
        .DCLK(1'b0),
        .DEN(1'b0),
        .DI(16'h0),
        .DWE(1'b0),
        .DO(),
        .DRDY(),
        .PSCLK(1'b0),
        .PSEN(1'b0),
        .PSINCDEC(1'b0),
        .PSDONE(),
        .CLKINSTOPPED(),
        .CLKFBSTOPPED(),
        .CLKFBOUTB(),
        .CLKOUT0(clkout0_raw),
        .CLKOUT0B(),
        .CLKOUT1(),
        .CLKOUT1B(),
        .CLKOUT2(),
        .CLKOUT2B(),
        .CLKOUT3(),
        .CLKOUT3B(),
        .CLKOUT4(),
        .CLKOUT5(),
        .CLKOUT6()
    );
    BUFG u_fb_bufg (.I(clkfbout), .O(clkfbin));
    BUFG u_out0_bufg (.I(clkout0_raw), .O(clk_out1));
endmodule
