module x_fwdclk_comb (input wire clk, input wire [1:0] sw, output wire ck_out, output wire d_out, output wire led);
    wire clk_g;
    BUFG u_bufg (.I(clk), .O(clk_g));
    reg [1:0] r = 2'd0;
    reg d = 1'b0;
    always @(posedge clk_g) begin
        r <= sw;
        d <= r[0] ^ r[1];
    end
    assign ck_out = clk_g;
    assign d_out = d;
    assign led = r[0];
endmodule
