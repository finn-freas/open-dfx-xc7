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
for d in x_neg_half x_neg_none; do
  mkdir -p $d
  E=negedge; [ $d = x_neg_none ] && E=posedge
  cat > $d/$d.v <<V
// Falling-edge registers between rising-edge ones: a -> b and b -> c are half-period paths (x_neg_half). x_neg_none
// is the same logic with every register on the rising edge (whole-period paths), the control.
module $d (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    reg [7:0] a = 8'd0, b = 8'd0, c = 8'd0;
    always @(posedge clk) a <= {sw, sw} + a;
    wire [7:0] t = (a ^ {a[2:0], a[7:3]}) + a + 8'd77;
    always @($E clk) b <= t;
    always @(posedge clk) c <= b + 8'd1;
    assign led = c[7:4] ^ c[3:0];
endmodule
V
  echo "$XDC" > $d/$d.xdc
done
mkdir -p x_neg_srl
cat > x_neg_srl/x_neg_srl.v <<V
// A shift register on the falling edge (an SRL with an inverted clock) between rising-edge registers.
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
V
echo "$XDC" > x_neg_srl/x_neg_srl.xdc
ls x_neg_half x_neg_none x_neg_srl
