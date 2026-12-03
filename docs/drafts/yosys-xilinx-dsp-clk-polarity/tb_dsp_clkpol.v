`timescale 1ns / 1ps
module tb;
    reg clk = 1'b0;
    reg [7:0] x = 8'd0, y = 8'd0;
    wire [15:0] pa, pp, pc;
`ifdef NETLIST
    dsp_clkpol dut (.clk(clk), .x(x), .y(y), .pa(pa), .pp(pp), .pc(pc));
`else
    dsp_clkpol #(.REG_NEG(`REG_NEG), .DSP_INV(`DSP_INV)) dut (.clk(clk), .x(x), .y(y), .pa(pa), .pp(pp), .pc(pc));
`endif
    integer i;
    reg [31:0] lfsr = 32'h1234_5678;
    initial begin
        for (i = 0; i < 400; i = i + 1) begin
            #2 lfsr = {lfsr[30:0], lfsr[31] ^ lfsr[21] ^ lfsr[1] ^ lfsr[0]};
            x = lfsr[7:0];
            y = lfsr[15:8];
            #2 $display("%0d %h %h %h", i, pa, pp, pc);
            #1 clk = ~clk;
        end
        $finish;
    end
endmodule
