module dsp_clkpol #(parameter REG_NEG = 0, parameter DSP_INV = 1) (
    input wire clk,
    input wire [7:0] x,
    input wire [7:0] y,
    output wire [15:0] pa,
    output wire [15:0] pp,
    output wire [15:0] pc
);
    reg [7:0] ra = 8'd0;
    reg [15:0] rp = 16'd0;
    reg [7:0] rc = 8'd0;
    wire [47:0] p_a, p_p, p_c;
    generate
        if (REG_NEG) begin : g_neg
            always @(negedge clk) begin
                ra <= x;
                rp <= p_p[15:0];
                rc <= x ^ y;
            end
        end else begin : g_pos
            always @(posedge clk) begin
                ra <= x;
                rp <= p_p[15:0];
                rc <= x ^ y;
            end
        end
    endgenerate

    DSP48E1 #(.IS_CLK_INVERTED(DSP_INV), .AREG(0), .BREG(0), .CREG(0), .DREG(0), .ADREG(0), .MREG(0), .PREG(1),
              .ACASCREG(0), .BCASCREG(0), .ALUMODEREG(0), .CARRYINREG(0), .CARRYINSELREG(0), .INMODEREG(0),
              .OPMODEREG(0), .USE_DPORT("FALSE"), .USE_MULT("MULTIPLY"))
        u_a (.CLK(clk), .A({22'd0, ra}), .B({10'd0, y}), .C(48'd0), .D(25'd0), .OPMODE(7'b0000101),
             .ALUMODE(4'b0000), .INMODE(5'b00000), .CARRYIN(1'b0), .CARRYINSEL(3'b000), .CEP(1'b1), .CEA1(1'b0),
             .CEA2(1'b0), .CEB1(1'b0), .CEB2(1'b0), .CEC(1'b0), .CED(1'b0), .CEAD(1'b0), .CEM(1'b0), .CECTRL(1'b0),
             .CEINMODE(1'b0), .CEALUMODE(1'b0), .CECARRYIN(1'b0), .RSTP(1'b0), .RSTA(1'b0), .RSTB(1'b0),
             .RSTC(1'b0), .RSTD(1'b0), .RSTM(1'b0), .RSTCTRL(1'b0), .RSTINMODE(1'b0), .RSTALUMODE(1'b0),
             .RSTALLCARRYIN(1'b0), .ACIN(30'd0), .BCIN(18'd0), .PCIN(48'd0), .CARRYCASCIN(1'b0),
             .MULTSIGNIN(1'b0), .P(p_a));

    DSP48E1 #(.IS_CLK_INVERTED(DSP_INV), .AREG(0), .BREG(0), .CREG(0), .DREG(0), .ADREG(0), .MREG(0), .PREG(0),
              .ACASCREG(0), .BCASCREG(0), .ALUMODEREG(0), .CARRYINREG(0), .CARRYINSELREG(0), .INMODEREG(0),
              .OPMODEREG(0), .USE_DPORT("FALSE"), .USE_MULT("MULTIPLY"))
        u_p (.CLK(clk), .A({22'd0, x}), .B({10'd0, y}), .C(48'd0), .D(25'd0), .OPMODE(7'b0000101),
             .ALUMODE(4'b0000), .INMODE(5'b00000), .CARRYIN(1'b0), .CARRYINSEL(3'b000), .CEP(1'b0), .CEA1(1'b0),
             .CEA2(1'b0), .CEB1(1'b0), .CEB2(1'b0), .CEC(1'b0), .CED(1'b0), .CEAD(1'b0), .CEM(1'b0), .CECTRL(1'b0),
             .CEINMODE(1'b0), .CEALUMODE(1'b0), .CECARRYIN(1'b0), .RSTP(1'b0), .RSTA(1'b0), .RSTB(1'b0),
             .RSTC(1'b0), .RSTD(1'b0), .RSTM(1'b0), .RSTCTRL(1'b0), .RSTINMODE(1'b0), .RSTALUMODE(1'b0),
             .RSTALLCARRYIN(1'b0), .ACIN(30'd0), .BCIN(18'd0), .PCIN(48'd0), .CARRYCASCIN(1'b0),
             .MULTSIGNIN(1'b0), .P(p_p));

    DSP48E1 #(.IS_CLK_INVERTED(DSP_INV), .AREG(0), .BREG(0), .CREG(0), .DREG(0), .ADREG(0), .MREG(0), .PREG(1),
              .ACASCREG(0), .BCASCREG(0), .ALUMODEREG(0), .CARRYINREG(0), .CARRYINSELREG(0), .INMODEREG(0),
              .OPMODEREG(0), .USE_DPORT("FALSE"), .USE_MULT("MULTIPLY"))
        u_c (.CLK(clk), .A({22'd0, x}), .B({10'd0, y}), .C({40'd0, rc}), .D(25'd0), .OPMODE(7'b0110101),
             .ALUMODE(4'b0000), .INMODE(5'b00000), .CARRYIN(1'b0), .CARRYINSEL(3'b000), .CEP(1'b1), .CEA1(1'b0),
             .CEA2(1'b0), .CEB1(1'b0), .CEB2(1'b0), .CEC(1'b0), .CED(1'b0), .CEAD(1'b0), .CEM(1'b0), .CECTRL(1'b0),
             .CEINMODE(1'b0), .CEALUMODE(1'b0), .CECARRYIN(1'b0), .RSTP(1'b0), .RSTA(1'b0), .RSTB(1'b0),
             .RSTC(1'b0), .RSTD(1'b0), .RSTM(1'b0), .RSTCTRL(1'b0), .RSTINMODE(1'b0), .RSTALUMODE(1'b0),
             .RSTALLCARRYIN(1'b0), .ACIN(30'd0), .BCIN(18'd0), .PCIN(48'd0), .CARRYCASCIN(1'b0),
             .MULTSIGNIN(1'b0), .P(p_c));

    assign pa = p_a[15:0];
    assign pp = rp;
    assign pc = p_c[15:0];
endmodule
