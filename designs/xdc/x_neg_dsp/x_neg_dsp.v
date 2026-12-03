module x_neg_dsp (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    (* keep *) reg [7:0] a = 8'd0;
    always @(posedge clk) a <= a + {4'd0, sw} + 8'd1;
    wire [47:0] p;
    DSP48E1 #(.IS_CLK_INVERTED(1'b1), .AREG(0), .BREG(0), .CREG(0), .DREG(0), .ADREG(0), .MREG(0), .PREG(1),
              .ACASCREG(0), .BCASCREG(0), .ALUMODEREG(0), .CARRYINREG(0), .CARRYINSELREG(0), .INMODEREG(0),
              .OPMODEREG(0), .USE_DPORT("FALSE"), .USE_MULT("MULTIPLY"))
        u_dsp (.CLK(clk), .A({22'd0, a}), .B({10'd0, a}), .C(48'd0), .D(25'd0), .OPMODE(7'b0000101), .ALUMODE(4'b0000),
               .INMODE(5'b00000), .CARRYIN(1'b0), .CARRYINSEL(3'b000), .CEP(1'b1), .CEA1(1'b0), .CEA2(1'b0),
               .CEB1(1'b0), .CEB2(1'b0), .CEC(1'b0), .CED(1'b0), .CEAD(1'b0), .CEM(1'b0), .CECTRL(1'b0),
               .CEINMODE(1'b0), .CEALUMODE(1'b0), .CECARRYIN(1'b0), .RSTP(1'b0), .RSTA(1'b0), .RSTB(1'b0),
               .RSTC(1'b0), .RSTD(1'b0), .RSTM(1'b0), .RSTCTRL(1'b0), .RSTINMODE(1'b0), .RSTALUMODE(1'b0),
               .RSTALLCARRYIN(1'b0), .ACIN(30'd0), .BCIN(18'd0), .PCIN(48'd0), .CARRYCASCIN(1'b0),
               .MULTSIGNIN(1'b0), .P(p));
    (* keep *) reg [7:0] c = 8'd0;
    always @(posedge clk) c <= p[15:8] + c;
    assign led = c[7:4] ^ c[3:0];
endmodule
