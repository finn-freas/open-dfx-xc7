module x_mcp_start (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    wire clk_ibuf, fb, c1_mmcm, c2_mmcm, c1, c2;
    IBUF u_ibuf (.I(clk), .O(clk_ibuf));
    MMCME2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0), .DIVCLK_DIVIDE(1),
                  .CLKOUT0_DIVIDE_F(10.0), .CLKOUT1_DIVIDE(5))
        u_mmcm (.CLKIN1(clk_ibuf), .CLKFBIN(fb), .CLKFBOUT(fb), .CLKOUT0(c1_mmcm), .CLKOUT1(c2_mmcm),
                .RST(1'b0), .PWRDWN(1'b0), .LOCKED());
    BUFG u_bg1 (.I(c1_mmcm), .O(c1));
    BUFG u_bg2 (.I(c2_mmcm), .O(c2));
    reg [15:0] a = 16'd0;
    always @(posedge c1) a <= a + {12'd0, sw} + 16'd1;
    wire [15:0] ta0 = (a ^ {a[0:0], a[15:1]}) + a + 16'd0;
    wire [15:0] ta1 = (ta0 ^ {ta0[3:0], ta0[15:4]}) + ta0 + 16'd31153;
    reg [15:0] bq = 16'd0;
    always @(posedge c2) bq <= ta1;
    reg [15:0] b = 16'd0;
    always @(posedge c2) b <= b + bq;
    wire [15:0] tb0 = (b ^ {b[0:0], b[15:1]}) + b + 16'd0;
    wire [15:0] tb1 = (tb0 ^ {tb0[3:0], tb0[15:4]}) + tb0 + 16'd31153;
    reg [15:0] aq = 16'd0;
    always @(posedge c1) aq <= tb1;
    assign led = aq[15:12];
endmodule
