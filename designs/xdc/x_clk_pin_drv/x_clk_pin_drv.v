module x_clk_pin_drv (input wire clk, input wire [3:0] sw, output wire [3:0] led);
    wire clk_g;
    BUFG u_bufg (.I(clk), .O(clk_g));
    reg [3:0] a = 4'd0, b = 4'd0;
    always @(posedge clk_g) begin
        a <= sw;
        b <= a + 4'd1;
    end
    assign led = b;
endmodule
