module x_neg_bram (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    (* keep *) reg [10:0] a = 11'd0;
    always @(posedge clk) a <= a + {7'd0, sw} + 11'd1;
    wire [15:0] do_a;
    RAMB18E1 #(.RAM_MODE("TDP"), .READ_WIDTH_A(9), .WRITE_WIDTH_A(9), .READ_WIDTH_B(0), .WRITE_WIDTH_B(0),
               .DOA_REG(0), .DOB_REG(0), .IS_CLKARDCLK_INVERTED(1'b1),
               .INIT_00(256'h0123456789ABCDEF0F1E2D3C4B5A69788796A5B4C3D2E1F0FEDCBA9876543210),
               .INIT_01(256'h1111222233334444555566667777888899990000AAAABBBBCCCCDDDDEEEEFFFF))
        u_ram (.CLKARDCLK(clk), .ENARDEN(1'b1), .REGCEAREGCE(1'b0), .RSTRAMARSTRAM(1'b0), .RSTREGARSTREG(1'b0),
               .WEA(2'b00), .ADDRARDADDR({a, 3'b000}), .DIADI(16'd0), .DIPADIP(2'b00), .DOADO(do_a),
               .CLKBWRCLK(1'b0), .ENBWREN(1'b0), .REGCEB(1'b0), .RSTRAMB(1'b0), .RSTREGB(1'b0), .WEBWE(4'b0000),
               .ADDRBWRADDR(14'd0), .DIBDI(16'd0), .DIPBDIP(2'b00));
    (* keep *) reg [7:0] c = 8'd0;
    always @(posedge clk) c <= do_a[7:0] + c;
    assign led = c[7:4] ^ c[3:0];
endmodule
