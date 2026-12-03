module x_neg_half (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    reg [7:0] a = 8'd0, b = 8'd0, c = 8'd0;
    always @(posedge clk) a <= {sw, sw} + a;
    wire [7:0] t = (a ^ {a[2:0], a[7:3]}) + a + 8'd77;
    always @(negedge clk) b <= t;
    always @(posedge clk) c <= b + 8'd1;
    assign led = c[7:4] ^ c[3:0];
endmodule
