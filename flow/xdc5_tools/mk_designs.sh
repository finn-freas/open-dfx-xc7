#!/usr/bin/env bash
set -e
cd ~/open-dfx-xc7/designs/xdc
PINS_SW='set_property -dict { PACKAGE_PIN A8 IOSTANDARD LVCMOS33 } [get_ports {sw[0]}]
set_property -dict { PACKAGE_PIN C11 IOSTANDARD LVCMOS33 } [get_ports {sw[1]}]
set_property -dict { PACKAGE_PIN C10 IOSTANDARD LVCMOS33 } [get_ports {sw[2]}]
set_property -dict { PACKAGE_PIN A10 IOSTANDARD LVCMOS33 } [get_ports {sw[3]}]'
PINS_LED='set_property -dict { PACKAGE_PIN H5 IOSTANDARD LVCMOS33 } [get_ports {led[0]}]
set_property -dict { PACKAGE_PIN J5 IOSTANDARD LVCMOS33 } [get_ports {led[1]}]
set_property -dict { PACKAGE_PIN T9 IOSTANDARD LVCMOS33 } [get_ports {led[2]}]
set_property -dict { PACKAGE_PIN T10 IOSTANDARD LVCMOS33 } [get_ports {led[3]}]'
CLK='set_property -dict { PACKAGE_PIN E3 IOSTANDARD LVCMOS33 } [get_ports clk]'

for d in x_clk_pin x_clk_pin_drv x_clk_pin_in; do
mkdir -p $d
cat > $d/$d.v <<V
// create_clock on a cell pin (docs/xdc-coverage.md, xdc5). One RTL for x_clk_pin (a second clock on one register's
// clock pin), x_clk_pin_drv (the only clock, on the BUFG output pin) and x_clk_pin_in (the only clock, on the BUFG
// input pin).
module $d (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    wire clk_g;
    BUFG u_bufg (.I(clk), .O(clk_g));
    reg [3:0] a = 4'd0, b = 4'd0;
    always @(posedge clk_g) begin
        a <= sw;
        b <= a + 4'd1;
    end
    assign led = b;
endmodule
V
done
{ echo "$CLK"; echo 'create_clock -name sys -period 10.000 [get_ports clk]'; echo "$PINS_SW"; echo "$PINS_LED"
  echo '# a tighter clock for one register only: Vivado starts a clock at this pin and keeps the other'
  echo '# registers of the net on sys'
  echo 'create_clock -name hot -period 2.000 [get_pins {a_reg[0]/C}]'; } > x_clk_pin/x_clk_pin.xdc
{ echo "$CLK"; echo "$PINS_SW"; echo "$PINS_LED"
  echo 'create_clock -name sys -period 10.000 [get_pins u_bufg/O]'; } > x_clk_pin_drv/x_clk_pin_drv.xdc
{ echo "$CLK"; echo "$PINS_SW"; echo "$PINS_LED"
  echo 'create_clock -name sys -period 10.000 [get_pins u_bufg/I]'; } > x_clk_pin_in/x_clk_pin_in.xdc

for d in x_clk_redef x_clk_redef_one; do
mkdir -p $d
cat > $d/$d.v <<V
// Input captured on both edges of a clock that the XDC defines on the pad and (x_clk_redef) again on the net behind
// the BUFG, with the input delays against the pad clock. Fabric registers, so the release timer checks the port
// without -o io-timing (designs/xdc/x_ddr_in is the IDDR form). x_clk_redef_one is the control with one definition.
module $d (input wire rxc, input wire rxd, output wire [1:0] led);
    wire rxc_g;
    BUFG u_bufg (.I(rxc), .O(rxc_g));
    reg qp = 1'b0, qn = 1'b0;
    reg [1:0] r = 2'd0;
    always @(posedge rxc_g) qp <= rxd;
    always @(negedge rxc_g) qn <= rxd;
    always @(posedge rxc_g) r <= {qn, qp};
    assign led = r;
endmodule
V
{ echo 'set_property -dict { PACKAGE_PIN E3 IOSTANDARD LVCMOS33 } [get_ports rxc]'
  echo 'create_clock -name rxc -period 8.000 [get_ports rxc]'
  [ $d = x_clk_redef ] && echo 'create_clock -name rxc_buf -period 8.000 [get_nets rxc_g]'
  echo 'set_property -dict { PACKAGE_PIN G13 IOSTANDARD LVCMOS33 } [get_ports rxd]'
  echo 'set_property -dict { PACKAGE_PIN H5 IOSTANDARD LVCMOS33 } [get_ports {led[0]}]'
  echo 'set_property -dict { PACKAGE_PIN J5 IOSTANDARD LVCMOS33 } [get_ports {led[1]}]'
  echo 'set_input_delay -clock rxc -max 3.500 [get_ports rxd]'
  echo 'set_input_delay -clock rxc -min 1.000 [get_ports rxd]'
  echo 'set_input_delay -clock rxc -clock_fall -max 3.500 -add_delay [get_ports rxd]'
  echo 'set_input_delay -clock rxc -clock_fall -min 1.000 -add_delay [get_ports rxd]'; } > $d/$d.xdc
done

mkdir -p x_fwdclk_comb
cat > x_fwdclk_comb/x_fwdclk_comb.v <<V
// Source-synchronous output whose clock leaves through a plain output buffer (no ODDR), so that the release timer
// (no -o io-timing) has every arc of the forwarded clock's path. designs/xdc/x_fwdclk is the ODDR form.
module x_fwdclk_comb (input wire clk, input wire [1:0] sw, output wire ck_out, output wire d_out, output wire led);
    wire clk_g;
    BUFG u_bufg (.I(clk), .O(clk_g));
    reg [1:0] r = 2'd0;
    reg d = 1'b0;
    always @(posedge clk_g) begin
        r <= sw;
        d <= r[0] ^ r[1];
    end
    assign ck_out = clk_g;
    assign d_out = d;
    assign led = r[0];
endmodule
V
cat > x_fwdclk_comb/x_fwdclk_comb.xdc <<X
set_property -dict { PACKAGE_PIN E3 IOSTANDARD LVCMOS33 } [get_ports clk]
create_clock -period 8.000 [get_ports clk]
set_property -dict { PACKAGE_PIN A8 IOSTANDARD LVCMOS33 } [get_ports {sw[0]}]
set_property -dict { PACKAGE_PIN C11 IOSTANDARD LVCMOS33 } [get_ports {sw[1]}]
set_property -dict { PACKAGE_PIN G13 IOSTANDARD LVCMOS33 } [get_ports ck_out]
set_property -dict { PACKAGE_PIN B11 IOSTANDARD LVCMOS33 } [get_ports d_out]
set_property -dict { PACKAGE_PIN H5 IOSTANDARD LVCMOS33 } [get_ports led]
create_generated_clock -name ck_fwd -source [get_pins u_bufg/O] -multiply_by 1 [get_ports ck_out]
set_output_delay -clock ck_fwd -max  1.000 [get_ports d_out]
set_output_delay -clock ck_fwd -min -0.800 [get_ports d_out]
X

mkdir -p x_gen_names
cat > x_gen_names/x_gen_names.v <<V
// Registers inside a generate scope: Vivado calls them ch[0].u_core/d_r_reg[0] (a '.' after the generate block, a
// '/' after the instance); the open flow's own name is ch[0]/u_core/d_r_reg[0].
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
V
{ echo "$CLK"; echo 'create_clock -period 10.000 [get_ports clk]'; echo "$PINS_SW"; echo "$PINS_LED"
  echo '# Vivado names, as report_timing prints them'
  echo 'set_max_delay 3.000 -from [get_cells {ch[0].u_core/d_r_reg[*]}] -to [get_cells {ch[0].u_core/q_reg[*]}]'
  echo 'set_multicycle_path 2 -setup -from [get_pins {ch[1].u_core/d_r_reg[0]/C}] -to [get_cells {ch[1].u_core/q_reg[2]}]'
  echo '# the RTL names, without the _reg that Vivado adds'
  echo 'set_false_path -from [get_cells {ch[1].u_core/d_r[1]}] -to [get_cells {ch[1].u_core/q[1]}]'
  echo 'set_multicycle_path 3 -setup -through [get_nets {ch[1].u_core/d_r[3]}]'; } > x_gen_names/x_gen_names.xdc

mkdir -p x_port_exc
cat > x_port_exc/x_port_exc.v <<V
// Path exceptions that start or end at a port (-from/-to [get_ports]), on ports with I/O delays; group_path.
module x_port_exc (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    reg [3:0] r = 4'd0, o = 4'd0;
    always @(posedge clk) begin
        r <= sw[3] ? 4'd0 : {1'b0, sw[2:0]};
        o <= r + 4'd5;
    end
    assign led = o;
endmodule
V
{ echo "$CLK"; echo 'create_clock -period 10.000 [get_ports clk]'; echo "$PINS_SW"; echo "$PINS_LED"
  echo 'set_input_delay -clock clk 2.000 [get_ports {sw[*]}]'
  echo 'set_output_delay -clock clk 2.000 [get_ports {led[*]}]'
  echo 'set_false_path -from [get_ports {sw[3]}]'
  echo 'set_max_delay 4.000 -from [get_ports {sw[0]}]'
  echo 'set_multicycle_path 2 -setup -from [get_ports {sw[1]}] -to [get_cells {r_reg[1]}]'
  echo 'set_max_delay 9.000 -to [get_ports {led[1]}]'
  echo 'set_false_path -to [get_ports {led[3]}]'
  echo 'group_path -name in_grp -from [get_ports {sw[*]}]'; } > x_port_exc/x_port_exc.xdc
ls x_clk_pin x_gen_names; cat x_clk_redef/x_clk_redef.xdc
