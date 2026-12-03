module x_neg_srl (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    reg [3:0] a = 4'd0;
    always @(posedge clk) a <= sw + a;
    wire d = ^(a + 4'd5);
    reg [11:0] sr = 12'd0;
    always @(negedge clk) sr <= {sr[10:0], d};
    reg [3:0] c = 4'd0;
    always @(posedge clk) c <= {c[2:0], sr[11]} + 4'd1;
    assign led = c;
endmodule
