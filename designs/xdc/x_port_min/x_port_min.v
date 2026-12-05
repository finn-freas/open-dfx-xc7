module x_port_min (input wire clk, input wire [3:0] sw, output wire [3:0] led, output wire [1:0] y);
    reg [3:0] r = 4'd0, o = 4'd0;
    always @(posedge clk) begin
        r <= sw[3] ? 4'd0 : {1'b0, sw[2:0]};
        o <= r + 4'd5;
    end
    assign led = o;
    assign y = sw[1:0] ^ 2'b01;
endmodule
