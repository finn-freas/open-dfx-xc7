module x_thru_cap (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    reg [8:0] sel = 9'd0;
    reg r = 1'b0, q = 1'b0;
    wire [9:0] x;
    wire [8:0] b;
    assign x[0] = r;
    genvar g;
    generate for (g = 0; g < 9; g = g + 1) begin : st
        LUT1 #(.INIT(2'b10)) u (.I0(x[g]), .O(b[g]));
        assign x[g + 1] = sel[g] ? b[g] : x[g];
    end endgenerate
    always @(posedge clk) begin
        sel <= {sel[7:0], sw[0]};
        r <= sw[1];
        q <= x[9];
    end
    assign led = {4{q}};
endmodule
