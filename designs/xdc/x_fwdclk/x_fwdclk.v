module x_fwdclk (input wire clk, input wire [1:0] sw, output wire ck_out, output wire d_out, output wire led);
    reg [1:0] r = 2'd0;
    always @(posedge clk) r <= sw;
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE")) u_ck (.C(clk), .CE(1'b1), .D1(1'b1), .D2(1'b0), .R(1'b0), .S(1'b0), .Q(ck_out));
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE")) u_d (.C(clk), .CE(1'b1), .D1(r[0]), .D2(r[1]), .R(1'b0), .S(1'b0), .Q(d_out));
    assign led = r[0];
endmodule
