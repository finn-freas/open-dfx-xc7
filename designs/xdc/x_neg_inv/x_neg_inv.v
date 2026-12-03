module x_neg_inv (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    wire clk_g, nclk;
    BUFG u_bufg (.I(clk), .O(clk_g));
    INV u_inv (.I(clk_g), .O(nclk));
    reg [7:0] a = 8'd0, c = 8'd0;
    wire [7:0] b, b2;
    always @(posedge clk_g) a <= {sw, sw} + a;
    wire [7:0] tb = (a ^ {a[2:0], a[7:3]}) + a + 8'd77;
    wire [7:0] tb2 = (b ^ {b[4:0], b[7:5]}) + b + 8'd19;
    genvar i;
    generate
        for (i = 0; i < 8; i = i + 1) begin : g
            FDRE #(.INIT(1'b0)) u_b (.C(nclk), .CE(1'b1), .R(1'b0), .D(tb[i]), .Q(b[i]));
            FDRE #(.INIT(1'b0)) u_b2 (.C(nclk), .CE(1'b1), .R(1'b0), .D(tb2[i]), .Q(b2[i]));
        end
    endgenerate
    always @(posedge clk_g) c <= b2 + 8'd1;
    assign led = c[7:4] ^ c[3:0];
endmodule
