`timescale 1ns / 1ps
module tb;
    reg clk = 1'b0;
    reg [3:0] sw = 4'd0;
    wire [3:0] led;
    x_neg_dsp dut (.clk(clk), .sw(sw), .led(led));
    integer i;
    reg [15:0] lfsr = 16'hace1;
    initial begin
        for (i = 0; i < 400; i = i + 1) begin
            #2 lfsr = {lfsr[14:0], lfsr[15] ^ lfsr[13] ^ lfsr[12] ^ lfsr[10]};
            sw = lfsr[3:0];
            #2 $display("%0d %h", i, led);
            #1 clk = ~clk;
        end
        $finish;
    end
endmodule
