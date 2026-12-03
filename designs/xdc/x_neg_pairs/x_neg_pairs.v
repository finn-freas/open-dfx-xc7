module x_neg_pairs (input wire clk, input wire [3:0] sw, output wire [3:0] led);

    reg [7:0] a = 8'd0, b = 8'd0, b2 = 8'd0, c = 8'd0;
    always @(posedge clk) a <= {sw, sw} + a;
    always @(negedge clk) b <= (a ^ {a[2:0], a[7:3]}) + a + 8'd77;
    always @(negedge clk) b2 <= (b ^ {b[4:0], b[7:5]}) + b + 8'd19;
    always @(posedge clk) c <= b2 + 8'd1;
    assign led = c[7:4] ^ c[3:0];
endmodule
