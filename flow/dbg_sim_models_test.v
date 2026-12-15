module m_tdp18 (input clk, input wea, web, input [9:0] aa, ab, input [17:0] da, db, output reg [17:0] qa, qb);
    reg [17:0] m [0:1023];
    integer i;
    initial for (i = 0; i < 1024; i = i + 1) m[i] = i * 37 + 5;
    always @(posedge clk) begin
        if (wea) m[aa] <= da;
        qa <= m[aa];
    end
    always @(posedge clk) begin
        if (web) m[ab] <= db;
        qb <= m[ab];
    end
endmodule

module m_sdp36 (input clk, input we, input [8:0] wa, ra, input [35:0] d, output reg [35:0] q);
    reg [35:0] m [0:511];
    always @(posedge clk) begin
        if (we) m[wa] <= d;
        q <= m[ra];
    end
endmodule

module m_sdp72 (input clk, input we, input [8:0] wa, ra, input [71:0] d, output reg [71:0] q);
    reg [71:0] m [0:511];
    integer i;
    initial for (i = 0; i < 512; i = i + 1) m[i] = {i[8:0], 63'h0} ^ (i * 64'h9E3779B97F4A7C15);
    always @(posedge clk) begin
        if (we) m[wa] <= d;
        q <= m[ra];
    end
endmodule

module m_w4 (input clk, input en, we, input [11:0] a, input [3:0] d, output reg [3:0] q);
    reg [3:0] m [0:4095];
    always @(posedge clk) if (en) begin
        if (we) m[a] <= d;
        q <= m[a];
    end
endmodule

module m_wf9 (input clk, input we, input [10:0] a, input [8:0] d, output reg [8:0] q);
    reg [8:0] m [0:2047];
    always @(posedge clk) begin
        if (we) begin m[a] <= d; q <= d; end
        else q <= m[a];
    end
endmodule

module m_be32 (input clk, input [3:0] be, input [9:0] a, input [31:0] d, output reg [31:0] q);
    reg [31:0] m [0:1023];
    integer k;
    always @(posedge clk) begin
        for (k = 0; k < 4; k = k + 1)
            if (be[k]) m[a][8*k +: 8] <= d[8*k +: 8];
        q <= m[a];
    end
endmodule

module m_reg16 (input clk, input we, rst, input [9:0] wa, ra, input [15:0] d, output reg [15:0] q);
    reg [15:0] m [0:1023];
    reg [15:0] r;
    always @(posedge clk) begin
        if (we) m[wa] <= d;
        r <= m[ra];
        if (rst) q <= 16'h1234; else q <= r;
    end
endmodule

module m_w1 (input clk, input we, input [13:0] wa, ra, input d, output reg q);
    reg m [0:16383];
    always @(posedge clk) begin
        if (we) m[wa] <= d;
        q <= m[ra];
    end
endmodule

module m_big (input clk, input we, input [11:0] wa, ra, input [8:0] d, output reg [8:0] q);
    reg [8:0] m [0:4095];
    always @(posedge clk) begin
        if (we) m[wa] <= d;
        q <= m[ra];
    end
endmodule

module m_srst (input clk, input we, rst, en, input [9:0] wa, ra, input [15:0] d, output reg [15:0] q);
    reg [15:0] m [0:1023];
    always @(posedge clk) begin
        if (we) m[wa] <= d;
        if (rst) q <= 16'hBEEF; else if (en) q <= m[ra];
    end
endmodule

module m_srst36 (input clk, input we, rst, input [8:0] wa, ra, input [35:0] d, output reg [35:0] q);
    reg [35:0] m [0:511];
    always @(posedge clk) begin
        if (we) m[wa] <= d;
        if (rst) q <= 36'hA5A5A5A5A; else q <= m[ra];
    end
endmodule

module m_init (input clk, input we, en, input [9:0] wa, ra, input [15:0] d, output reg [15:0] q);
    reg [15:0] m [0:1023];
    initial q = 16'h5A5A;
    always @(posedge clk) begin
        if (we) m[wa] <= d;
        if (en) q <= m[ra];
    end
endmodule

module m_nc (input clk, input we, input [10:0] a, input [8:0] d, output reg [8:0] q);
    reg [8:0] m [0:2047];
    always @(posedge clk) begin
        if (we) m[a] <= d;
        else q <= m[a];
    end
endmodule

module m_w2 (input clk, input we, input [12:0] wa, ra, input [1:0] d, output reg [1:0] q);
    reg [1:0] m [0:8191];
    always @(posedge clk) begin
        if (we) m[wa] <= d;
        q <= m[ra];
    end
endmodule

module m_neg (input clk, input we, input [9:0] wa, ra, input [17:0] d, output reg [17:0] q);
    reg [17:0] m [0:1023];
    always @(negedge clk) begin
        if (we) m[wa] <= d;
        q <= m[ra];
    end
endmodule

module m_2clk (input clk, rclk, input we, input [9:0] wa, ra, input [17:0] d, output reg [17:0] q);
    reg [17:0] m [0:1023];
    always @(posedge clk) if (we) m[wa] <= d;
    always @(posedge rclk) q <= m[ra];
endmodule

module m_be18 (input clk, input [1:0] be, input [9:0] a, input [17:0] d, output reg [17:0] q);
    reg [17:0] m [0:1023];
    always @(posedge clk) begin
        if (be[0]) m[a][8:0] <= d[8:0];
        if (be[1]) m[a][17:9] <= d[17:9];
        q <= m[a];
    end
endmodule
