module x_gen_core (input wire clk, input wire [3:0] d, output reg [3:0] q);
    reg [3:0] d_r = 4'd0;
    initial q = 4'd0;
    always @(posedge clk) begin
        d_r <= d;
        q <= d_r + 4'd3;
    end
endmodule
module x_gen_names (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    wire [3:0] q [0:1];
    genvar i;
    generate
        for (i = 0; i < 2; i = i + 1) begin : ch
            x_gen_core u_core (.clk(clk), .d(i ? ~sw : sw), .q(q[i]));
        end
    endgenerate
    assign led = q[0] ^ q[1];
endmodule
