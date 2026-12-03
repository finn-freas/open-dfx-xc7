#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/../../designs/xdc"
XDC='set_property -dict { PACKAGE_PIN E3 IOSTANDARD LVCMOS33 } [get_ports clk]
create_clock -period 10.000 [get_ports clk]
set_property -dict { PACKAGE_PIN A8 IOSTANDARD LVCMOS33 } [get_ports {sw[0]}]
set_property -dict { PACKAGE_PIN C11 IOSTANDARD LVCMOS33 } [get_ports {sw[1]}]
set_property -dict { PACKAGE_PIN C10 IOSTANDARD LVCMOS33 } [get_ports {sw[2]}]
set_property -dict { PACKAGE_PIN A10 IOSTANDARD LVCMOS33 } [get_ports {sw[3]}]
set_property -dict { PACKAGE_PIN H5 IOSTANDARD LVCMOS33 } [get_ports {led[0]}]
set_property -dict { PACKAGE_PIN J5 IOSTANDARD LVCMOS33 } [get_ports {led[1]}]
set_property -dict { PACKAGE_PIN T9 IOSTANDARD LVCMOS33 } [get_ports {led[2]}]
set_property -dict { PACKAGE_PIN T10 IOSTANDARD LVCMOS33 } [get_ports {led[3]}]'
for d in x_neg_pairs x_neg_bufg; do
  mkdir -p $d
  CK=clk; BUF=""
  [ $d = x_neg_bufg ] && { CK=clk_g; BUF="    wire clk_g;
    BUFG u_bufg (.I(clk), .O(clk_g));"; }
  cat > $d/$d.v <<V
// a (rising) -> b (falling): half period; b -> b2 (falling -> falling): whole period; b2 -> c (falling -> rising):
// half period. 10 ns clock: 5 / 10 / 5 ns (UG903: the setup requirement is the time from the launch edge to the next
// capture edge of the clock's waveform).
module $d (input wire clk, input wire [3:0] sw, output wire [3:0] led);
$BUF
    reg [7:0] a = 8'd0, b = 8'd0, b2 = 8'd0, c = 8'd0;
    always @(posedge $CK) a <= {sw, sw} + a;
    always @(negedge $CK) b <= (a ^ {a[2:0], a[7:3]}) + a + 8'd77;
    always @(negedge $CK) b2 <= (b ^ {b[4:0], b[7:5]}) + b + 8'd19;
    always @(posedge $CK) c <= b2 + 8'd1;
    assign led = c[7:4] ^ c[3:0];
endmodule
V
  echo "$XDC" > $d/$d.xdc
done
mkdir -p x_neg_inv
cat > x_neg_inv/x_neg_inv.v <<V
// As x_neg_pairs, but the falling-edge registers are rising-edge FDRE cells on an inverted copy of the clock (an
// INV cell): the packer folds the inverter into the registers' clock pins (IS_C_INVERTED).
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
V
echo "$XDC" > x_neg_inv/x_neg_inv.xdc
mkdir -p x_neg_bram
cat > x_neg_bram/x_neg_bram.v <<V
// A block RAM (RAMB18E1, port A, no output register) clocked on the falling edge (IS_CLKARDCLK_INVERTED), between
// rising-edge registers: address -> RAM and RAM -> c are half-period paths. (yosys does not infer a block RAM for
// a falling-edge read, so the cell is instantiated; the registers are kept so that synthesis leaves them.)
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
V
echo "$XDC" > x_neg_bram/x_neg_bram.xdc
mkdir -p x_neg_dsp
cat > x_neg_dsp/x_neg_dsp.v <<V
// A DSP48E1 with its clock inverted (IS_CLK_INVERTED, P register only), between rising-edge registers: a -> DSP and
// DSP -> c are half-period paths. Timed with -o hardblock-timing.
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
V
echo "$XDC" > x_neg_dsp/x_neg_dsp.xdc
ls -d x_neg_*
