module x_xdc_nomatch_sub (input wire clk, input wire [3:0] sw, output reg [3:0] cnt, output wire [3:0] o);
    initial cnt = 4'd0;
    always @(posedge clk) cnt <= cnt + 4'd1;
    reg [15:0] z = 16'd0;
    always @(posedge cnt[3]) z <= (z ^ {z[11:0], z[15:12]}) + {12'd0, sw} + 16'd7;
    assign o = z[15:12];
endmodule

module x_xdc_nomatch (input wire clk, input wire [3:0] sw, output wire [3:0] led, output reg sclk);
    wire clk_g;
    BUFG ub (.I(clk), .O(clk_g));
    reg div = 1'b0;
    always @(posedge clk_g) div <= ~div;
    reg [3:0] cnt = 4'd0;
    always @(posedge clk_g) cnt <= cnt + 4'd1;
    initial sclk = 1'b0;
    always @(posedge clk_g) sclk <= ~sclk;
    reg [15:0] a = 16'd0;
    always @(posedge clk_g) a <= a + {12'd0, sw} + 16'd1;
    reg [15:0] x = 16'd0;
    always @(posedge div) x <= (x ^ {x[12:0], x[15:13]}) + a + 16'd3;
    reg [15:0] w = 16'd0;
    always @(posedge cnt[3]) w <= (w ^ {w[9:0], w[15:10]}) + x + 16'd5;
    wire [3:0] uo, ucnt;
    x_xdc_nomatch_sub u0 (.clk(clk_g), .sw(sw), .cnt(ucnt), .o(uo));
    reg [15:0] y = 16'd0;
    always @(posedge clk_g) y <= (x + w) ^ {y[14:0], y[15]};
    assign led = y[15:12] ^ y[3:0] ^ uo;
endmodule
