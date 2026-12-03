`timescale 1ns/1ps
module tb_hft_tick;
    localparam NCH = 4;
    localparam CYCLES = 120000;
    reg clk = 0;
    always #5 clk = ~clk;
    reg rxd = 1;
    wire txd;
    wire [3:0] led;
    hft_tick #(.NCH(NCH)) dut (.clk(clk), .uart_txd_in(rxd), .uart_rxd_out(txd), .led(led));

    integer errors = 0;
    integer n_ord [0:NCH-1];
    integer n_bad [0:NCH-1];
    integer led_toggles = 0;
    reg [3:0] led_q = 0;

    genvar c;
    generate for (c = 0; c < NCH; c = c + 1) begin : mon
        reg [31:0] crc = 32'hFFFFFFFF;
        reg [31:0] x;
        integer i;
        initial begin n_ord[c] = 0; n_bad[c] = 0; end
        always @(posedge clk) if (dut.ch[c].tx_valid) begin
            x = (dut.ch[c].tx_sof ? 32'hFFFFFFFF : crc) ^ {24'd0, dut.ch[c].tx_data};
            for (i = 0; i < 8; i = i + 1) x = x[0] ? ((x >> 1) ^ 32'hEDB88320) : (x >> 1);
            crc = x;
            if (dut.ch[c].tx_eof) begin
                n_ord[c] = n_ord[c] + 1;
                if (crc !== 32'hDEBB20E3) n_bad[c] = n_bad[c] + 1;
            end
        end
        always @(posedge clk) if (dut.ch[c].lat_valid && dut.ch[c].lat !== 8'd2) begin
            errors = errors + 1; $display("FAIL: channel %0d reports %0d cycles", c, dut.ch[c].lat);
        end
    end endgenerate

    always @(posedge clk) begin
        led_q <= led;
        if (led !== led_q) led_toggles = led_toggles + 1;
    end

    integer k;
    initial begin
        repeat (CYCLES) @(posedge clk);
        for (k = 0; k < NCH; k = k + 1) begin
            $display("channel %0d: %0d orders, %0d with a bad CRC", k, n_ord[k], n_bad[k]);
            if (n_ord[k] < 50 || n_bad[k] != 0) errors = errors + 1;
        end
        $display("channel 0 counters: messages %0d orders %0d rejects %0d drops %0d, lat_max %0d",
                 dut.ch[0].s_msgs, dut.ch[0].s_orders, dut.ch[0].s_rejects, dut.ch[0].s_drops, dut.ch[0].lat_max);
        if (dut.ch[0].s_orders != n_ord[0] || dut.ch[0].s_drops == 0 || dut.ch[0].s_rejects == 0 || dut.ch[0].lat_max != 2) errors = errors + 1;
        if (led_toggles < 100 || ^led === 1'bx || txd === 1'bx) errors = errors + 1;
        if (errors == 0) $display("PASS tb_hft_tick");
        else $display("FAIL tb_hft_tick (%0d errors)", errors);
        $finish;
    end
endmodule
