module x_clk_redef_one (input wire rxc, input wire rxd, output wire [1:0] led);
    wire rxc_g;
    BUFG u_bufg (.I(rxc), .O(rxc_g));
    reg qp = 1'b0, qn = 1'b0;
    reg [1:0] r = 2'd0;
    always @(posedge rxc_g) qp <= rxd;
    always @(negedge rxc_g) qn <= rxd;
    always @(posedge rxc_g) r <= {qn, qp};
    assign led = r;
endmodule
