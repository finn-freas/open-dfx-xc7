module x_ddr_in (input wire rxc, input wire rxd, output wire [1:0] led);
    wire q1, q2, rxc_g;
    BUFG u_bufg (.I(rxc), .O(rxc_g));
    IDDR #(.DDR_CLK_EDGE("SAME_EDGE_PIPELINED")) u_iddr (.C(rxc_g), .CE(1'b1), .D(rxd), .R(1'b0), .S(1'b0), .Q1(q1), .Q2(q2));
    reg [1:0] r = 2'd0;
    always @(posedge rxc_g) r <= {q2, q1};
    assign led = r;
endmodule
