module x_hold_ratio (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    wire clk_ibuf, fb, m100, m50, m200, m15, m6, m4, c100, c50, c200, c15, c6, c4;
    IBUF u_ibuf (.I(clk), .O(clk_ibuf));
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .DIVCLK_DIVIDE(1),
                  .CLKOUT0_DIVIDE_F(10.0), .CLKOUT1_DIVIDE(20), .CLKOUT2_DIVIDE(5), .CLKOUT3_DIVIDE(15),
                  .CLKOUT4_DIVIDE(6), .CLKOUT5_DIVIDE(4))
        u_mmcm (.CLKIN1(clk_ibuf), .CLKFBIN(fb), .CLKFBOUT(fb), .CLKOUT0(m100), .CLKOUT1(m50), .CLKOUT2(m200),
                .CLKOUT3(m15), .CLKOUT4(m6), .CLKOUT5(m4), .RST(1'b0), .PWRDWN(1'b0), .LOCKED());
    BUFG u_b100 (.I(m100), .O(c100));
    BUFG u_b50 (.I(m50), .O(c50));
    BUFG u_b200 (.I(m200), .O(c200));
    BUFG u_b15 (.I(m15), .O(c15));
    BUFG u_b6 (.I(m6), .O(c6));
    BUFG u_b4 (.I(m4), .O(c4));
    reg [3:0] a = 4'd1, b = 4'd2, c = 4'd3, d = 4'd4, e = 4'd5, f = 4'd6, g = 4'd7, h = 4'd8;
    always @(posedge c100) a <= a + sw;
    always @(posedge c50) b <= b ^ a;
    always @(posedge c100) c <= c + b;
    always @(posedge c200) d <= d ^ c;
    always @(posedge c100) e <= e + d;
    always @(posedge c15) f <= f ^ e;
    always @(posedge c6) g <= g + f;
    always @(posedge c4) h <= h ^ g;
    assign led = h;
endmodule
