"""Functional check of `[build] dsp_pipeline` (docs/wip/dsp-pipeline-default.md): small designs for every corner of
xilinx_dsp_qor -pipeline (register merge, two-register A/B cascade, register moved behind the adder tree into PREG)
and of the DSP register absorption it shares with the default pass (reset, enable, INIT 1, shared fanout,
signed / unsigned, pre-adder, accumulator, falling edge, two clocks, an instantiated DSP with an inverted clock).

Each case is synthesized with ofx's yosys script (this tree's ofx/defaults.py, the plugins of --prefix or --plugins,
synth_depth "auto" with ofx's redo) with dsp_pipeline off (the default path: xilinx_dsp_init) and on, then
  sim     Icarus, RTL / off netlist / on netlist with yosys's cells_sim.v (DSP48E1 model clocked by
          CLK ^ IS_CLK_INVERTED, docs/drafts/yosys-xilinx-dsp-clk-polarity/mk_sim_lib.py); random stimulus, every
          output sampled 0.5 ns before every edge of every clock, from power-up (sample 0 is before the first edge).
          Netlist flip-flops without INIT start at the configured value (FDRE / FDCE 0, FDSE / FDPE 1). off vs on:
          every bit of every sample. RTL vs netlist: bits where the RTL is not x (RTL registers without INIT).
  seq     strict sequential equivalence off vs on from power-up, every output every cycle, with the DSP48E1 MODELLED
          (yosys's cells_sim.v DSP48E1 behavioural model mapped in, registers at their power-up value 0), via
          flow/synth_timing_equiv.py check_seq; one implicit clock (two-clock and falling-edge cases: sim only).
          When the unbounded proof stays undecided, the same miter goes through ABC bmc3 (BMC_FRAMES cycles); its clean
          cycles are reported ("bounded<N>"), never as a proof.
Each case: PASS (simulations equal and off / on netlists identical or strictly proven equal), SIM-ONLY (simulations
equal, the strict proof undecided, bounded or not: not a PASS), FAIL (a simulation differs, the strict proof fails,
or a side does not synthesize).

  python3 flow/dsp_pipeline_check.py [--cases NAME ...] [--prefix DIR] [--plugins DIR] [--tag TAG | --out DIR]
                                     [--no-seq] [--cycles N]
Out: build/dq/check<TAG>/<case>/... (or --out DIR), summary <out>/summary.json ("status" per case); exit 0 only when
every case is PASS.
"""
import argparse
import hashlib
import json
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "flow"))
sys.path.insert(0, str(ROOT))
from ofx import defaults
import synth_timing_equiv as eq

def set_prefix(prefix):
    global PREFIX, YOSYS, CELLS_SIM, BIN
    PREFIX = Path(prefix).resolve()
    BIN = PREFIX / "opt" / "oss-cad-suite" / "bin"
    YOSYS = BIN / "yosys"
    CELLS_SIM = PREFIX / "opt" / "oss-cad-suite" / "share" / "yosys" / "xilinx" / "cells_sim.v"


set_prefix(Path.home() / "ofx-test" / "prefix")
MK_SIM_LIB = ROOT / "docs" / "drafts" / "yosys-xilinx-dsp-clk-polarity" / "mk_sim_lib.py"

DSP_TAIL = (".ALUMODE(4'b0000), .INMODE(5'b00000), .CARRYIN(1'b0), .CARRYINSEL(3'b000), .CEA1(1'b0), .CEA2(1'b0), "
            ".CEB1(1'b0), .CEB2(1'b0), .CEC(1'b0), .CED(1'b0), .CEAD(1'b0), .CEM(1'b0), .CECTRL(1'b0), .CEINMODE(1'b0), "
            ".CEALUMODE(1'b0), .CECARRYIN(1'b0), .RSTP(1'b0), .RSTA(1'b0), .RSTB(1'b0), .RSTC(1'b0), .RSTD(1'b0), "
            ".RSTM(1'b0), .RSTCTRL(1'b0), .RSTINMODE(1'b0), .RSTALUMODE(1'b0), .RSTALLCARRYIN(1'b0), .ACIN(30'd0), "
            ".BCIN(18'd0), .PCIN(48'd0), .CARRYCASCIN(1'b0), .MULTSIGNIN(1'b0)")
DSP_PAR = (".AREG(0), .BREG(0), .CREG(0), .DREG(0), .ADREG(0), .MREG(0), .ACASCREG(0), .BCASCREG(0), .ALUMODEREG(0), "
           ".CARRYINREG(0), .CARRYINSELREG(0), .INMODEREG(0), .OPMODEREG(0), .USE_DPORT(\"FALSE\"), .USE_MULT(\"MULTIPLY\")")
CLKPOL = """
module {name}(input clk, input [7:0] x, y, output [15:0] pa, pp, pc);
  reg [7:0] ra = 8'd0; reg [15:0] rp = 16'd0; reg [7:0] rc = 8'd0;
  wire [47:0] p_a, p_p, p_c;
  always @({edge} clk) begin ra <= x; rp <= p_p[15:0]; rc <= x ^ y; end
  DSP48E1 #(.IS_CLK_INVERTED({inv}), .PREG(1), PAR) u_a (.CLK(clk), .A({{22'd0, ra}}), .B({{10'd0, y}}), .C(48'd0),
    .D(25'd0), .OPMODE(7'b0000101), .CEP(1'b1), TAIL, .P(p_a));
  DSP48E1 #(.IS_CLK_INVERTED({inv}), .PREG(0), PAR) u_p (.CLK(clk), .A({{22'd0, x}}), .B({{10'd0, y}}), .C(48'd0),
    .D(25'd0), .OPMODE(7'b0000101), .CEP(1'b0), TAIL, .P(p_p));
  DSP48E1 #(.IS_CLK_INVERTED({inv}), .PREG(1), PAR) u_c (.CLK(clk), .A({{22'd0, x}}), .B({{10'd0, y}}),
    .C({{40'd0, rc}}), .D(25'd0), .OPMODE(7'b0110101), .CEP(1'b1), TAIL, .P(p_c));
  assign pa = p_a[15:0]; assign pp = rp; assign pc = p_c[15:0];
endmodule""".replace("PAR", DSP_PAR).replace("TAIL", DSP_TAIL)

CASES = {
    "basic_u": ("""
module basic_u(input clk, input [15:0] a, b, output reg [31:0] p);
  reg [15:0] ar, br;
  always @(posedge clk) begin ar <= a; br <= b; p <= ar * br; end
endmodule""", "unsigned 16x16, input and output registers"),
    "signed_pipe": ("""
module signed_pipe(input clk, input signed [23:0] a, input signed [16:0] b, output reg signed [40:0] p);
  reg signed [23:0] a1, a2; reg signed [16:0] b1, b2; reg signed [40:0] m;
  always @(posedge clk) begin a1 <= a; a2 <= a1; b1 <= b; b2 <= b1; m <= a2 * b2; p <= m; end
endmodule""", "signed 24x17, A1/A2, B1/B2, M, P"),
    "wide_mixed": ("""
module wide_mixed(input clk, input en, input [31:0] x, y, input [1:0] sgn, output reg [63:0] rd);
  reg [32:0] rs1, rs2;
  always @(posedge clk) begin
    if (en) begin
      rs1 <= sgn[0] ? {x[31], x} : {1'b0, x};
      rs2 <= sgn[1] ? {y[31], y} : {1'b0, y};
    end
    rd <= $signed(rs1) * $signed(rs2);
  end
endmodule""", "picorv32 fast-mul shape: sign bit with its own reset (merge), 4 DSPs, rd behind the adder tree (retime)"),
    "wide_en": ("""
module wide_en(input clk, input en, en2, input [31:0] x, y, input [1:0] sgn, output reg [63:0] rd);
  reg [32:0] rs1, rs2;
  always @(posedge clk) begin
    if (en) begin
      rs1 <= sgn[0] ? {x[31], x} : {1'b0, x};
      rs2 <= sgn[1] ? {y[31], y} : {1'b0, y};
    end
    if (en2) rd <= $signed(rs1) * $signed(rs2);
  end
endmodule""", "as wide_mixed with an enable on rd (retimed $dffe)"),
    "wide_rst": ("""
module wide_rst(input clk, input rst, input [31:0] x, y, input [1:0] sgn, output reg [63:0] rd);
  reg [32:0] rs1, rs2;
  always @(posedge clk) begin
    if (rst) begin rs1 <= 0; rs2 <= 0; rd <= 0; end
    else begin
      rs1 <= sgn[0] ? {x[31], x} : {1'b0, x};
      rs2 <= sgn[1] ? {y[31], y} : {1'b0, y};
      rd <= $signed(rs1) * $signed(rs2);
    end
  end
endmodule""", "resets everywhere (rd with reset is not retimed)"),
    "wide_rst1": ("""
module wide_rst1(input clk, input rst, input [31:0] x, y, input [1:0] sgn, output reg [63:0] rd);
  reg [32:0] rs1, rs2;
  always @(posedge clk) begin
    if (rst) begin rs1 <= 33'h0_0000_00ff; rs2 <= 33'h1_0000_0000; end
    else begin
      rs1 <= sgn[0] ? {x[31], x} : {1'b0, x};
      rs2 <= sgn[1] ? {y[31], y} : {1'b0, y};
    end
    rd <= $signed(rs1) * $signed(rs2);
  end
endmodule""", "input registers with a non-zero reset value (DSP registers reset to 0)"),
    "wide_init": ("""
module wide_init(input clk, input [31:0] x, y, input [1:0] sgn, output reg [63:0] rd = 64'h0123_4567_89ab_cdef);
  reg [32:0] rs1 = 33'h1_0000_0001, rs2 = 0;
  always @(posedge clk) begin
    rs1 <= sgn[0] ? {x[31], x} : {1'b0, x};
    rs2 <= sgn[1] ? {y[31], y} : {1'b0, y};
    rd <= $signed(rs1) * $signed(rs2);
  end
endmodule""", "INIT != 0 on input and output registers"),
    "wide_const": ("""
module wide_const(input clk, input en, input [31:0] x, y, input [1:0] sgn, output reg [63:0] rd);
  reg [32:0] rs1, rs2;
  always @(posedge clk) begin
    rs1 <= sgn[0] ? {x[31], x} : {1'b0, x};
    rs2 <= sgn[1] ? {y[31], y} : {1'b0, y};
    if (en) rd <= $signed(rs1) * $signed(rs2) + 64'd12345;
  end
endmodule""", "constant addend in the adder tree behind the DSPs, enabled output register"),
    "wide_fanout": ("""
module wide_fanout(input clk, input [31:0] x, y, input [1:0] sgn, output reg [63:0] rd, output [32:0] s, output big);
  reg [32:0] rs1, rs2;
  always @(posedge clk) begin
    rs1 <= sgn[0] ? {x[31], x} : {1'b0, x};
    rs2 <= sgn[1] ? {y[31], y} : {1'b0, y};
    rd <= $signed(rs1) * $signed(rs2);
  end
  assign s = rs1 ^ rs2;
  assign big = rd > 64'h0000_1000_0000_0000;
endmodule""", "input registers and rd also read by fabric logic"),
    "init1_slice": ("""
module init1_slice(input clk, input [15:0] a, b, output reg [31:0] p, output q0);
  reg [31:0] q = 32'h1;
  reg [15:0] br;
  always @(posedge clk) begin q <= {a, q[31:16]}; br <= b; p <= q[31:16] * br; end
  assign q0 = q[0];
endmodule""", "register cell with a 1-init bit outside the slice that feeds the DSP (the dsp-init case)"),
    "init1_in": ("""
module init1_in(input clk, input [15:0] a, b, output reg [31:0] p);
  reg [15:0] ar = 16'h0001, br;
  always @(posedge clk) begin ar <= a; br <= b; p <= ar * br; end
endmodule""", "1 init inside the A register"),
    "fanout": ("""
module fanout(input clk, input [15:0] a, b, output reg [31:0] p, output [15:0] o1, output [31:0] o2);
  reg [15:0] ar, br;
  always @(posedge clk) begin ar <= a; br <= b; p <= ar * br; end
  assign o1 = ar ^ br;
  assign o2 = p + 32'd1;
endmodule""", "input and product registers shared with fabric logic"),
    "ab_shared": ("""
module ab_shared(input clk, input signed [15:0] a, b, c, output reg signed [31:0] p1, p2);
  reg signed [15:0] ar, br, cr;
  always @(posedge clk) begin ar <= a; br <= b; cr <= c; p1 <= cr * ar; p2 <= br * cr; end
endmodule""", "one register on A of one DSP and B of another"),
    "enable": ("""
module enable(input clk, input en, en2, en3, input [17:0] a, input [24:0] b, output reg [42:0] p);
  reg [17:0] ar; reg [24:0] br; reg [42:0] m;
  always @(posedge clk) begin
    if (en) ar <= a;
    if (en2) br <= b;
    if (en3) m <= ar * br;
    p <= m;
  end
endmodule""", "different enables per register"),
    "rst_en": ("""
module rst_en(input clk, input rst, en, input signed [24:0] a, input signed [17:0] b, output reg signed [42:0] p);
  reg signed [24:0] ar; reg signed [17:0] br;
  always @(posedge clk) begin
    if (rst) ar <= 0; else if (en) ar <= a;
    if (en) begin if (rst) br <= 0; else br <= b; end
    if (rst) p <= 0; else p <= ar * br;
  end
endmodule""", "reset over enable and enable over reset"),
    "async_rst": ("""
module async_rst(input clk, input rst, input [15:0] a, b, output reg [31:0] p);
  reg [15:0] ar, br;
  always @(posedge clk or posedge rst) if (rst) begin ar <= 0; br <= 0; end else begin ar <= a; br <= b; end
  always @(posedge clk) p <= ar * br;
endmodule""", "asynchronous reset on the input registers"),
    "preadd": ("""
module preadd(input clk, input signed [23:0] a, d, input signed [17:0] b, output reg signed [42:0] p);
  reg signed [23:0] ar, dr; reg signed [17:0] br; reg signed [24:0] ad;
  always @(posedge clk) begin ar <= a; dr <= d; br <= b; ad <= ar + dr; p <= ad * br; end
endmodule""", "pre-adder with AD register"),
    "preadd_shared": ("""
module preadd_shared(input clk, input [3:0] sw, output [3:0] led);
  reg [7:0] a = 8'd0;
  always @(posedge clk) a <= a + {4'd0, sw} + 8'd1;
  reg [15:0] p = 16'd0;
  always @(posedge clk) p <= a * a;
  reg [7:0] c = 8'd0;
  always @(posedge clk) c <= p[15:8] + c;
  assign led = c[7:4] ^ c[3:0];
endmodule""", "a register that is the pre-adder's input and a multiplier operand (pre-adder bug shape)"),
    "acc": ("""
module acc(input clk, input rst, en, input signed [15:0] a, b, output reg signed [47:0] acc);
  reg signed [15:0] ar, br;
  always @(posedge clk) begin
    ar <= a; br <= b;
    if (rst) acc <= 0; else if (en) acc <= acc + ar * br;
  end
endmodule""", "multiply-accumulate (P feedback) with reset and enable"),
    "macc_c": ("""
module macc_c(input clk, input signed [15:0] a, b, input signed [40:0] c, output reg signed [47:0] p);
  reg signed [15:0] ar, br; reg signed [40:0] cr; reg signed [31:0] m;
  always @(posedge clk) begin ar <= a; br <= b; cr <= c; m <= ar * br; p <= m + cr; end
endmodule""", "post-adder with the C register"),
    "neg_edge": ("""
module neg_edge(input clk, input [15:0] a, b, output reg [31:0] p);
  reg [15:0] ar, br;
  always @(negedge clk) begin ar <= a; br <= b; p <= ar * br; end
endmodule""", "falling-edge registers"),
    "mixed_edge": ("""
module mixed_edge(input clk, input [31:0] x, y, output reg [63:0] rd, output reg [31:0] q);
  reg [32:0] rs1, rs2; reg [15:0] ar, br;
  always @(posedge clk) begin rs1 <= {1'b0, x}; rs2 <= {y[31], y}; ar <= x[15:0]; br <= y[15:0]; end
  always @(negedge clk) begin rd <= $signed(rs1) * $signed(rs2); q <= ar * br; end
endmodule""", "rising-edge input registers, falling-edge product registers"),
    "two_clk": ("""
module two_clk(input clk, clk2, input [31:0] x, y, output reg [63:0] rd, output reg [31:0] q);
  reg [32:0] rs1, rs2; reg [15:0] ar, br;
  always @(posedge clk) begin rs1 <= {1'b0, x}; rs2 <= {y[31], y}; ar <= x[15:0]; br <= y[15:0]; end
  always @(posedge clk2) begin rd <= $signed(rs1) * $signed(rs2); q <= ar * br; end
endmodule""", "input registers on clk, product registers on clk2"),
    "two_clk_in": ("""
module two_clk_in(input clk, clk2, input [31:0] x, y, output reg [63:0] rd);
  reg [32:0] rs1, rs2;
  always @(posedge clk) rs1 <= {x[31], x};
  always @(posedge clk2) rs2 <= {1'b0, y};
  always @(posedge clk) rd <= $signed(rs1) * $signed(rs2);
endmodule""", "the two operands' registers on different clocks"),
    "cascade2": ("""
module cascade2(input clk, input signed [15:0] x, input signed [15:0] c0, c1, c2, c3, output reg signed [47:0] y);
  reg signed [15:0] x1 [0:3], x2 [0:3];
  reg signed [47:0] p [0:3];
  wire signed [15:0] c [0:3];
  assign c[0] = c0; assign c[1] = c1; assign c[2] = c2; assign c[3] = c3;
  integer i;
  always @(posedge clk) begin
    x1[0] <= x; x2[0] <= x1[0];
    for (i = 1; i < 4; i = i + 1) begin x1[i] <= x2[i-1]; x2[i] <= x1[i]; end
    p[0] <= x2[0] * c[0];
    for (i = 1; i < 4; i = i + 1) p[i] <= p[i-1] + x2[i] * c[i];
    y <= p[3];
  end
endmodule""", "systolic FIR, two registers per tap on the A path (ACASCREG = 2), P cascade"),
    "inv_dsp": ("""
module inv_dsp(input clk, input [24:0] a, input [17:0] b, input [24:0] a2, input [17:0] b2, output reg [63:0] s);
  wire [47:0] p1, p2;
  DSP48E1 #(.IS_CLK_INVERTED(1'b1), .AREG(0), .BREG(0), .CREG(0), .DREG(0), .ADREG(0), .MREG(0), .PREG(0),
            .ACASCREG(0), .BCASCREG(0), .ALUMODEREG(0), .CARRYINREG(0), .CARRYINSELREG(0), .INMODEREG(0),
            .OPMODEREG(0), .USE_DPORT("FALSE"), .USE_MULT("MULTIPLY"))
    u1 (.CLK(clk), .A({5'd0, a}), .B(b), .C(48'd0), .D(25'd0), .OPMODE(7'b0000101), .ALUMODE(4'b0000),
        .INMODE(5'b00000), .CARRYIN(1'b0), .CARRYINSEL(3'b000), .CEP(1'b1), .CEA1(1'b0), .CEA2(1'b0),
        .CEB1(1'b0), .CEB2(1'b0), .CEC(1'b0), .CED(1'b0), .CEAD(1'b0), .CEM(1'b0), .CECTRL(1'b0),
        .CEINMODE(1'b0), .CEALUMODE(1'b0), .CECARRYIN(1'b0), .RSTP(1'b0), .RSTA(1'b0), .RSTB(1'b0),
        .RSTC(1'b0), .RSTD(1'b0), .RSTM(1'b0), .RSTCTRL(1'b0), .RSTINMODE(1'b0), .RSTALUMODE(1'b0),
        .RSTALLCARRYIN(1'b0), .ACIN(30'd0), .BCIN(18'd0), .PCIN(48'd0), .CARRYCASCIN(1'b0),
        .MULTSIGNIN(1'b0), .P(p1));
  DSP48E1 #(.IS_CLK_INVERTED(1'b1), .AREG(0), .BREG(0), .CREG(0), .DREG(0), .ADREG(0), .MREG(0), .PREG(0),
            .ACASCREG(0), .BCASCREG(0), .ALUMODEREG(0), .CARRYINREG(0), .CARRYINSELREG(0), .INMODEREG(0),
            .OPMODEREG(0), .USE_DPORT("FALSE"), .USE_MULT("MULTIPLY"))
    u2 (.CLK(clk), .A({5'd0, a2}), .B(b2), .C(48'd0), .D(25'd0), .OPMODE(7'b0000101), .ALUMODE(4'b0000),
        .INMODE(5'b00000), .CARRYIN(1'b0), .CARRYINSEL(3'b000), .CEP(1'b1), .CEA1(1'b0), .CEA2(1'b0),
        .CEB1(1'b0), .CEB2(1'b0), .CEC(1'b0), .CED(1'b0), .CEAD(1'b0), .CEM(1'b0), .CECTRL(1'b0),
        .CEINMODE(1'b0), .CEALUMODE(1'b0), .CECARRYIN(1'b0), .RSTP(1'b0), .RSTA(1'b0), .RSTB(1'b0),
        .RSTC(1'b0), .RSTD(1'b0), .RSTM(1'b0), .RSTCTRL(1'b0), .RSTINMODE(1'b0), .RSTALUMODE(1'b0),
        .RSTALLCARRYIN(1'b0), .ACIN(30'd0), .BCIN(18'd0), .PCIN(48'd0), .CARRYCASCIN(1'b0),
        .MULTSIGNIN(1'b0), .P(p2));
  always @(posedge clk) s <= {16'd0, p1} + {p2, 16'd0};
endmodule""", "instantiated DSP48E1 with IS_CLK_INVERTED=1, PREG=0, P outputs summed into a rising-edge register"),
    "clkpol_inv": (CLKPOL.format(name="clkpol_inv", edge="posedge", inv="1'b1"),
                   "rising-edge A, P and C registers next to instantiated DSP48E1s with IS_CLK_INVERTED=1 "
                   "(docs/drafts/yosys-xilinx-dsp-clk-polarity: absorbed, they would capture on the falling edge)"),
    "clkpol_neg_inv": (CLKPOL.format(name="clkpol_neg_inv", edge="negedge", inv="1'b1"),
                       "falling-edge A, P and C registers next to DSP48E1s with IS_CLK_INVERTED=1 (same edge: may be "
                       "absorbed)"),
    "clkpol_rise": (CLKPOL.format(name="clkpol_rise", edge="posedge", inv="1'b0"),
                    "rising-edge A, P and C registers next to DSP48E1s with IS_CLK_INVERTED=0 (absorbed as before)"),
    "xneg_inv": ("""
module xneg_inv(input clk, input [3:0] sw, output [3:0] led);
  reg [7:0] a = 8'd0;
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
  reg [7:0] c = 8'd0;
  always @(posedge clk) c <= p[15:8] + c;
  assign led = c[7:4] ^ c[3:0];
endmodule""", "designs/xdc/x_neg_dsp without its keep attributes (IS_CLK_INVERTED=1, pre-adder and clock-edge shape)"),
}


def synth_script(dsp, plugins):
    """(options, defaults.auto_scripts: the scripts `ofx build` chooses between)"""
    opts = dict(defaults.CONFIG["defaults"], dsp_pipeline=dsp)
    return opts, defaults.auto_scripts(opts, Path("/dev/null"), plugins)


def synth_key(src, auto, plugins):
    """what a netlist in an --out directory was made from: yosys, the scripts (and the timing gate), the source and the
    sha256 of every plugin file (a netlist of other plugin bytes at the same path is synthesized again)"""
    plug = sorted(p for p in Path(plugins).glob("*.so"))
    return hashlib.sha256(json.dumps({"yosys": str(YOSYS), "script": auto["synth"], "fallback": auto["synth_fallback"],
                                      "timing": auto.get("synth_timing"), "gate": auto.get("synth_gate"),
                                      "src": hashlib.sha256(Path(src).read_bytes()).hexdigest(),
                                      "plugins": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in plug}},
                                     sort_keys=True).encode()).hexdigest()


def synth(src, top, out, dsp, plugins):
    js, v, kf = out / "net.json", out / "net.v", out / "synth.key"
    opts, auto = synth_script(dsp, plugins)
    key = synth_key(src, auto, plugins)
    if v.exists() and kf.exists() and kf.read_text().strip() == key:
        return True, None
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)

    class Failed(Exception):
        pass

    def run(s, mapping="first"):
        dj, dv = out / f"net.{mapping}.json", out / f"net.{mapping}.v"
        ys = f"read_verilog -sv {src}; {(s or defaults.SYNTH).replace('{top}', top)}; write_json {dj}; " \
             f"write_verilog -noattr {dv}"
        r = subprocess.run([str(YOSYS), "-p", ys], capture_output=True, text=True, cwd=str(out))
        (out / "yosys.log").write_text(r.stdout + r.stderr)
        if r.returncode != 0 or not dj.exists():
            raise Failed()
        (out / "yosys.log").rename(out / f"yosys_{mapping}.log")
        return dj
    try:
        first = run(auto["synth"])
        chosen, _, _, _ = defaults.auto_mapping(auto, defaults.netlist_info(first, top)["types"], top, first, run)
        shutil.copyfile(chosen, js)
        shutil.copyfile(chosen.with_suffix(".v"), v)
        ok = True
    except Failed:
        ok = False
    if not ok:
        v.unlink(missing_ok=True)
        err = [l for l in (out / "yosys.log").read_text(errors="replace").splitlines() if "ERROR" in l]
        return False, (err[-1] if err else "yosys failed")[:300]
    kf.write_text(key + "\n")
    return True, None


def dsp_regs(js):
    j = json.loads(Path(js).read_text())
    m = eq._top(j)
    out = []
    for n, c in sorted(m["cells"].items()):
        if c["type"] != "DSP48E1":
            continue
        p = c.get("parameters", {})

        def iv(k):
            x = str(p.get(k, "0"))
            return int(x, 2) if set(x) <= {"0", "1"} and x else x
        out.append({k: iv(k) for k in ("AREG", "BREG", "ACASCREG", "BCASCREG", "ADREG", "DREG", "CREG", "MREG", "PREG",
                                       "IS_CLK_INVERTED") if k in p} | {"name": n.split(".")[-1][-24:]})
    return out


def pipeline_log(out):
    t = (out / "yosys.log").read_text(errors="replace") if (out / "yosys.log").exists() else ""
    return {"merged": len(re.findall(r"^\s+merged \d+ registers", t, re.M)),
            "moved": len(re.findall(r"^\s+moved register", t, re.M)),
            "packed_preg": len(re.findall(r"^\s+packed moved register into PREG", t, re.M))}


def configured_init(src, dst):
    """netlist as configured: a flip-flop with INIT x starts at its primitive's default (nextpnr fasm.cc)"""
    t = Path(src).read_text()

    def fix(m):
        one = m.group(1).startswith(("FDSE", "FDPE"))
        return re.sub(r"\.INIT\(1'hx\)", ".INIT(1'h%d)" % one, m.group(0))
    Path(dst).write_text(re.sub(r"\b(FD[RSCP]E(?:_1)?) #\((.*?)\)", fix, t, flags=re.S))


def ports(js, top):
    j = json.loads(Path(js).read_text())
    m = j["modules"][top]
    return [(n, p["direction"], len(p["bits"])) for n, p in m["ports"].items()]


def testbench(top, plist, cycles, seed):
    """inputs change 2 ns after each rising edge of clk (period 10 ns, rising at 5 + 10k); clk2 (if any) has a 13 ns
    period starting at 1.7 ns, so no edge of clk2 meets an edge of clk, an input change or a sample. Every output is
    printed 0.5 ns before every clock edge (both edges of clk, rising edge of clk2)."""
    rnd = random.Random(seed)
    ins = [(n, w) for n, d, w in plist if d == "input" and n not in ("clk", "clk2")]
    outs = [(n, w) for n, d, w in plist if d == "output"]
    has2 = any(n == "clk2" for n, d, w in plist)
    L = ["`timescale 1ns / 100ps", "module tb;", "  reg clk = 1'b0;"]
    if has2:
        L.append("  reg clk2 = 1'b0;")
    for n, w in ins:
        L.append(f"  reg [{w - 1}:0] {n} = {w}'d0;")
    for n, w in outs:
        L.append(f"  wire [{w - 1}:0] {n};")
    conns = ", ".join(f".{n}({n})" for n, d, w in plist)
    L.append(f"  {top} dut ({conns});")
    L.append("  always #5 clk = ~clk;")
    if has2:
        L.append("  initial begin #1.7 clk2 = 1'b1; forever #6.5 clk2 = ~clk2; end")
    fmt = " ".join(["%b"] * len(outs))
    sig = ", ".join(n for n, w in outs)
    L.append("  integer k = 0;")
    L.append(f"  always @(clk) begin #4.5 $display(\"%0d c%b {fmt}\", k, clk, {sig}); k = k + 1; end")
    L.append(f"  initial #4.5 $display(\"%0d c0 {fmt}\", -1, {sig});")
    if has2:
        L.append(f"  always @(posedge clk2) begin #6 $display(\"%0d c2 {fmt}\", k, {sig}); end")
    L.append("  initial begin")
    L.append("    #7;")
    for c in range(cycles):
        sets = []
        for n, w in ins:
            if n == "rst":
                v = 1 if (c > 4 and rnd.random() < 0.06) else 0
            elif n == "resetn":
                v = 0 if (c > 4 and rnd.random() < 0.06) else 1
            elif n.startswith("en"):
                v = 0 if c < 4 else int(rnd.random() < 0.75)
            elif n == "sgn":
                v = rnd.getrandbits(w)
            else:
                r = rnd.random()
                v = (1 << w) - 1 if r < 0.05 else (1 << (w - 1)) if r < 0.1 else 0 if r < 0.13 else rnd.getrandbits(w)
            sets.append(f"{n} = {w}'h{v:x};")
        L.append("    " + " ".join(sets) + " #10;")
    L.append("    $finish;")
    L.append("  end")
    L.append("endmodule")
    return "\n".join(L) + "\n"


def expected_samples(plist, cycles):
    """samples testbench() prints until $finish at 7 + 10 * cycles ns: the power-up one, one 4.5 ns after each of the
    2 * cycles edges of clk, and with clk2 one 6 ns after each of its rising edges (1.7 + 13 n ns)"""
    n = 1 + 2 * cycles
    if any(p[0] == "clk2" for p in plist):
        n += (100 * cycles - 7) // 130 + 1
    return n


def simulate(tb, dut, simlib, out, tag):
    vvp = out / f"{tag}.vvp"
    r = subprocess.run([str(BIN / "iverilog"), "-g2012", "-o", str(vvp), str(tb), str(dut), str(simlib)],
                       capture_output=True, text=True)
    if r.returncode:
        (out / f"{tag}.iverilog.err").write_text(r.stdout + r.stderr)
        return None
    r = subprocess.run([str(BIN / "vvp"), "-n", str(vvp)], capture_output=True, text=True)
    txt = [l for l in r.stdout.splitlines() if re.match(r"^-?\d+ c", l)]
    (out / f"{tag}.trace").write_text("\n".join(txt) + "\n")
    vvp.unlink(missing_ok=True)
    return txt


def cmp_traces(ref, got, ref_x_ok):
    """(number of samples, first mismatch or None); with ref_x_ok, ref bits that are x are not compared"""
    if ref is None or got is None:
        return 0, "no trace"
    if not ref or not got:
        return 0, "empty trace"
    if len(ref) != len(got):
        return 0, f"trace length {len(ref)} vs {len(got)}"
    for a, b in zip(ref, got):
        if a == b:
            continue
        if ref_x_ok and len(a) == len(b) and all(x == y or x in "xz" for x, y in zip(a, b)):
            continue
        return len(ref), f"{a[:160]} | {b[:160]}"
    return len(ref), None


def lower_mul(il):
    """the DSP48E1 model's $mul (and the rest of its word-level cells) to gates: the AIGER writer has no $mul.
    Written next to the prepared side under the same module name; eq.check_seq finds the side's hw.json by stem."""
    il = Path(il)
    if "$mul" not in il.read_text(errors="replace"):
        return il
    dst = il.parent / "lowered" / il.name
    if not dst.exists():
        dst.parent.mkdir(exist_ok=True)
        ys = f"read_rtlil {il}; techmap; opt_clean; write_rtlil {dst}"
        rc = eq.run([eq.tool("yosys"), "-p", ys], il.parent / f"{il.stem}.lower.log")
        if rc != 0:
            sys.exit(f"lowering {il} failed")
        for f in il.parent.glob(f"{il.stem}.hw*"):
            (dst.parent / f.name).write_bytes(f.read_bytes())
    return dst


def seq_check(out, off_js, on_js):
    """strict power-up equivalence off vs on with DSP48E1 modelled (cells_sim.v), eq.check_seq's miter"""
    hard, flat = list(eq.CONFIG["hard"]), list(eq.CONFIG["flat"])
    try:
        eq.CONFIG["hard"] = [t for t in hard if t != "DSP48E1"]
        eq.CONFIG["flat"] = flat + ["DSP48E1"]
        sd = out / "seq"
        key = hashlib.sha256(Path(off_js).read_bytes() + b"\0" + Path(on_js).read_bytes()).hexdigest()
        kf = sd / "netlists.sha256"
        if not (kf.exists() and kf.read_text().strip() == key):
            shutil.rmtree(sd, ignore_errors=True)
        sd.mkdir(parents=True, exist_ok=True)
        kf.unlink(missing_ok=True)
        g = lower_mul(eq.prep_side(off_js, "gold", sd))
        h = lower_mul(eq.prep_side(on_js, "gate", sd))
        r = eq.check_seq(sd, g, h)
        if r.get("undecided") and not r.get("failed"):
            r["bmc"] = eq.check_seq_bounded(sd, g, h, BMC_FRAMES, timeout_s=BMC_TIMEOUT_S).get("bmc")
        kf.write_text(key + "\n")
    finally:
        eq.CONFIG["hard"], eq.CONFIG["flat"] = hard, flat
    keep = ("proven", "failed", "undecided", "cut_diff", "cex_frame", "cex", "caveat_clock", "x_init", "error", "timeout",
            "bmc")
    return {k: r.get(k) for k in keep if k in r}


BMC_FRAMES, BMC_MIN_FRAMES, BMC_TIMEOUT_S = 16, 8, 900


def seq_bounded_ok(sq):
    b = sq.get("bmc") or {}
    return bool(sq.get("undecided") and not sq.get("failed") and not b.get("failed") and
                (b.get("frames_clean") or 0) >= BMC_MIN_FRAMES)


def run_case(name, plugins, base, cycles, do_seq):
    src_txt, note = CASES[name]
    top = re.search(r"module\s+(\w+)", src_txt).group(1)
    out = base / name
    out.mkdir(parents=True, exist_ok=True)
    src = out / f"{name}.v"
    src.write_text(src_txt.lstrip() + "\n")
    res = {"note": note}
    for side, dsp in (("off", False), ("on", True)):
        ok, err = synth(src, top, out / side, dsp, plugins)
        res[side] = {"ok": ok, "error": err}
        if ok:
            res[side]["dsp"] = dsp_regs(out / side / "net.json")
            res[side]["pipeline"] = pipeline_log(out / side)
            configured_init(out / side / "net.v", out / side / "net_cfg.v")
    simlib = base / "cells_sim_inv.v"
    pl = ports(out / "off" / "net.json", top) if res["off"]["ok"] else (ports(out / "on" / "net.json", top) if res["on"]["ok"] else None)
    if pl:
        tb = out / "tb.v"
        tb.write_text(testbench(top, pl, cycles, 7))
        rtl = simulate(tb, src, simlib, out, "rtl")
        traces = {s: simulate(tb, out / s / "net_cfg.v", simlib, out, s) if res[s]["ok"] else None for s in ("off", "on")}
        sim = {"samples": len(rtl or []), "expected_samples": expected_samples(pl, cycles)}
        if res["off"]["ok"] and res["on"]["ok"]:
            sim["off_vs_on"] = cmp_traces(traces["off"], traces["on"], False)[1] or "EQUAL"
        for s in ("off", "on"):
            if res[s]["ok"]:
                sim[f"rtl_vs_{s}"] = cmp_traces(rtl, traces[s], True)[1] or "EQUAL"
        res["sim"] = sim
    if do_seq and res["off"]["ok"] and res["on"]["ok"]:
        if (out / "off" / "net.json").read_bytes() == (out / "on" / "net.json").read_bytes():
            res["seq"] = {"identical_netlists": True}
        else:
            res["seq"] = seq_check(out, out / "off" / "net.json", out / "on" / "net.json")
    return res


def verdict(r):
    bad = []
    if not r["off"]["ok"]:
        bad.append("off does not synthesize")
    if not r["on"]["ok"]:
        bad.append("on does not synthesize" + (" (off does)" if r["off"]["ok"] else ""))
    sim = r.get("sim", {})
    if sim.get("samples") != sim.get("expected_samples"):
        bad.append(f"sim RTL trace has {sim.get('samples')} samples, not {sim.get('expected_samples')}")
    want = [k for k, ok in (("off_vs_on", r["off"]["ok"] and r["on"]["ok"]), ("rtl_vs_off", r["off"]["ok"]),
                            ("rtl_vs_on", r["on"]["ok"])) if ok]
    for k in want:
        if sim.get(k) != "EQUAL":
            bad.append(f"sim {k}" + ("" if k in sim else " missing"))
    sq = r.get("seq")
    if sq and sq.get("failed"):
        bad.append("seq FAILED")
    return bad


def status(r):
    """PASS, SIM-ONLY or FAIL (module docstring): without a problem, PASS needs identical off / on netlists or a strict
    proof; an undecided proof (bounded<N> or not) or no seq check leaves the case simulation-only."""
    if r["problems"]:
        return "FAIL"
    sq = r.get("seq") or {}
    return "PASS" if sq.get("identical_netlists") or sq.get("proven") else "SIM-ONLY"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cases", nargs="*")
    ap.add_argument("--prefix", default=str(PREFIX), help="ofx install: yosys, cells_sim.v and (default) plugins")
    ap.add_argument("--plugins", help="plugin directory (default: <prefix>/share/ofx/yosys-plugins)")
    ap.add_argument("--tag", default="")
    ap.add_argument("--out", help="output directory (default build/dq/check<TAG>)")
    ap.add_argument("--no-seq", action="store_true")
    ap.add_argument("--cycles", type=int, default=1500)
    ap.add_argument("--pair", nargs=3, metavar=("OFF_JSON", "ON_JSON", "OUT"),
                    help="only the strict sequential check of two given netlists (DSP48E1 modelled)")
    ap.add_argument("--simpair", nargs=4, metavar=("OFF_JSON", "ON_JSON", "TOP", "OUT"),
                    help="only the random-stimulus lockstep simulation of two given netlists, every output every cycle")
    a = ap.parse_args()
    if a.cycles < 100:
        ap.error("--cycles below 100 is too short a simulation to carry a verdict")
    set_prefix(a.prefix)
    a.plugins = a.plugins or str(PREFIX / defaults.CONFIG["plugins"])
    if a.simpair:
        out = Path(a.simpair[3]).resolve()
        out.mkdir(parents=True, exist_ok=True)
        simlib = out / "cells_sim_inv.v"
        subprocess.run([sys.executable, str(MK_SIM_LIB), str(CELLS_SIM), str(simlib)], check=True, capture_output=True)
        top = a.simpair[2]
        tr = {}
        for side, js in (("off", a.simpair[0]), ("on", a.simpair[1])):
            raw = out / f"{side}_raw.v"
            r = subprocess.run([str(YOSYS), "-q", "-p", f"read_json {Path(js).resolve()}; delete t:$scopeinfo; "
                                f"write_verilog -noattr {raw}"], capture_output=True, text=True)
            if r.returncode:
                sys.exit(f"write_verilog {side}: {r.stderr[-500:]}")
            configured_init(raw, out / f"{side}.v")
        tb = out / "tb.v"
        tb.write_text(testbench(top, ports(a.simpair[0], top), a.cycles, 7))
        for side in ("off", "on"):
            tr[side] = simulate(tb, out / f"{side}.v", simlib, out, side)
        n, err = cmp_traces(tr["off"], tr["on"], False)
        exp = expected_samples(ports(a.simpair[0], top), a.cycles)
        if not err and n != exp:
            err = f"{n} samples, not {exp}"
        xs = sum(l.count("x") for l in (tr["off"] or []))
        vals = len(set(l.split(" ", 2)[-1] for l in (tr["off"] or [])))
        res = {"samples": n, "off_vs_on": err or "EQUAL", "x_bits_in_off_trace": xs, "distinct_output_values": vals}
        (out / "simpair.json").write_text(json.dumps(res, indent=1) + "\n")
        print(json.dumps(res))
        sys.exit(0 if not err else 1)
    if a.pair:
        out = Path(a.pair[2]).resolve()
        out.mkdir(parents=True, exist_ok=True)
        r = seq_check(out, Path(a.pair[0]).resolve(), Path(a.pair[1]).resolve())
        (out / "seq_result.json").write_text(json.dumps(r, indent=1, default=str) + "\n")
        print(json.dumps(r, indent=1, default=str)[:3000])
        sys.exit(0 if r.get("proven") else 1)
    base = Path(a.out).resolve() if a.out else ROOT / "build" / "dq" / f"check{a.tag}"
    base.mkdir(parents=True, exist_ok=True)
    simlib = base / "cells_sim_inv.v"
    subprocess.run([sys.executable, str(MK_SIM_LIB), str(CELLS_SIM), str(simlib)], check=True, capture_output=True)
    summ = {}
    sp = base / "summary.json"
    if sp.exists():
        summ = json.loads(sp.read_text())
    stats = {}
    for name in a.cases or list(CASES):
        r = run_case(name, Path(a.plugins).resolve(), base, a.cycles, not a.no_seq)
        r["problems"] = verdict(r)
        r["status"] = stats[name] = status(r)
        summ[name] = r
        sp.write_text(json.dumps(summ, indent=1) + "\n")
        dsp = lambda s: ";".join(",".join(f"{k}={v}" for k, v in d.items() if k != "name" and v) for d in r[s].get("dsp", [])) or "-"
        sq = r.get("seq") or {}
        sqs = "identical" if sq.get("identical_netlists") else ("PROVEN" if sq.get("proven") else
                                                                  ("FAILED" if sq.get("failed") else
                                                                   (f"bounded{(sq.get('bmc') or {}).get('frames_clean')}"
                                                                    if seq_bounded_ok(sq) else
                                                                    ("undecided" if sq else "-"))))
        print(f"{name:14s} {r['status']:8s} sim {r.get('sim', {}).get('off_vs_on', '-')[:40]:40s} "
              f"seq {sqs:9s} pipe {r['on'].get('pipeline')} | off [{dsp('off')}] on [{dsp('on')}] {'; '.join(r['problems'])}",
              flush=True)
    fail = [n for n, s in stats.items() if s == "FAIL"]
    sim = [n for n, s in stats.items() if s == "SIM-ONLY"]
    print("== dsp_pipeline_check:", "FAIL" if fail else ("SIM-ONLY" if sim else "PASS"),
          f"({len(stats) - len(fail) - len(sim)} PASS, {len(sim)} SIM-ONLY{': ' + ' '.join(sim) if sim else ''}, "
          f"{len(fail)} FAIL{': ' + ' '.join(fail) if fail else ''})")
    sys.exit(0 if not fail and not sim else 1)


if __name__ == "__main__":
    main()
