module dbg_mmcm (input wire clk, input wire [3:0] sw, output wire [3:0] led, output wire fwd_clk, output wire ddr_q);
    wire clk_sys, locked;
    clk_gen u_clk (.clk_in1(clk), .clk_out1(clk_sys), .reset(sw[3]), .locked(locked));
    (* mark_debug = "true" *) reg [7:0] cnt = 8'd0;
    (* mark_debug = "true" *) reg lk_q = 1'b0;
    (* mark_debug = "true" *) wire [1:0] din;
    always @(posedge clk_sys) begin
        lk_q <= locked;
        if (lk_q)
            cnt <= cnt + 1'b1;
    end
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE")) u_fwd (.Q(fwd_clk), .C(clk_sys), .CE(1'b1), .D1(1'b1), .D2(1'b0), .R(1'b0),
                                              .S(1'b0));
    ODDR #(.DDR_CLK_EDGE("SAME_EDGE")) u_dq (.Q(ddr_q), .C(clk_sys), .CE(1'b1), .D1(cnt[0]), .D2(cnt[1]), .R(1'b0),
                                             .S(1'b0));
    IDDR #(.DDR_CLK_EDGE("SAME_EDGE_PIPELINED")) u_din (.Q1(din[0]), .Q2(din[1]), .C(clk_sys), .CE(1'b1), .D(sw[1]),
                                                        .R(1'b0), .S(1'b0));
    assign led = {locked, din, cnt[7]};
endmodule
