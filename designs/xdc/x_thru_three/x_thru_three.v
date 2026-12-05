module x_thru_three (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    reg [15:0] s = 16'd0;
    reg [15:0] p = 16'd0;
    always @(posedge clk) begin
        s <= s + {12'd0, sw} + 16'd1;
        p <= p + 16'd3;
    end
    wire [15:0] a0 = (s ^ {s[0:0], s[15:1]}) + s + 16'd0;
    wire [15:0] a1 = (a0 ^ {a0[3:0], a0[15:4]}) + a0 + 16'd31153;
    wire [15:0] m;
    genvar gm;
    generate for (gm = 0; gm < 16; gm = gm + 1) begin : buf_m
        LUT1 #(.INIT(2'b10)) u (.I0(a1[gm]), .O(m[gm]));
    end endgenerate
    wire [15:0] b0 = (m ^ {m[0:0], m[15:1]}) + m + 16'd0;
    wire [15:0] b1 = (b0 ^ {b0[3:0], b0[15:4]}) + b0 + 16'd31153;
    wire [15:0] bp = b1 + p;
    wire [15:0] n;
    genvar gn;
    generate for (gn = 0; gn < 16; gn = gn + 1) begin : buf_n
        LUT1 #(.INIT(2'b10)) u (.I0(bp[gn]), .O(n[gn]));
    end endgenerate
    wire [15:0] c0 = (n ^ {n[0:0], n[15:1]}) + n + 16'd0;
    wire [15:0] c1 = (c0 ^ {c0[3:0], c0[15:4]}) + c0 + 16'd31153;
    reg [15:0] dq = 16'd0;
    always @(posedge clk) dq <= c1;
    assign led = dq[15:12];
endmodule
