`timescale 1ns/1ps
module tb_ipfifo;
    reg clk = 0, srst = 0, wr = 0, rd = 0;
    reg [17:0] din = 0;
    wire [17:0] do_s, do_f;
    wire full_s, empty_s, wb_s, rb_s, full_f, empty_f, wb_f, rb_f;
    integer checks = 0, errors = 0, nw = 0, nr_s = 0, nr_f = 0, k, phase = 0;
    reg [17:0] mem [0:99];
    reg exp_valid_s = 0;
    reg [17:0] exp_s;
    ipf_std us (.clk(clk), .srst(srst), .din(din), .wr_en(wr), .rd_en(rd), .dout(do_s), .full(full_s), .empty(empty_s),
                .wr_rst_busy(wb_s), .rd_rst_busy(rb_s));
    ipf_fwft uf (.clk(clk), .srst(srst), .din(din), .wr_en(wr), .rd_en(rd), .dout(do_f), .full(full_f), .empty(empty_f),
                 .wr_rst_busy(wb_f), .rd_rst_busy(rb_f));
    always #5 clk = ~clk;
    task ck(input c, input [255:0] w);
        begin
            checks = checks + 1;
            if (!c) begin errors = errors + 1; $display("FAIL tb_ipfifo at %0t: %0s", $time, w); end
        end
    endtask
    initial begin
        for (k = 0; k < 100; k = k + 1) mem[k] = $random;
        @(negedge clk) srst = 1;
        @(negedge clk) srst = 0;
        repeat (30) @(negedge clk);
        ck(empty_s === 1'b1 && empty_f === 1'b1, "empty after reset");
        ck(wb_s === 1'b0 && rb_s === 1'b0 && wb_f === 1'b0 && rb_f === 1'b0, "reset busy released");
        for (k = 0; k < 40; k = k + 1) begin
            din = mem[k];
            wr = 1;
            @(negedge clk);
        end
        wr = 0;
        repeat (6) @(negedge clk);
        ck(empty_s === 1'b0 && empty_f === 1'b0, "not empty after writes");
        ck(full_s === 1'b0 && full_f === 1'b0, "not full");
        for (k = 0; k < 40; k = k + 1) begin
            ck(empty_f === 1'b0, "FWFT not empty before read");
            ck(do_f === mem[k], "FWFT head word");
            rd = 1;
            @(negedge clk);
            ck(do_s === mem[k], "standard word after the read edge");
        end
        rd = 0;
        repeat (4) @(negedge clk);
        ck(empty_s === 1'b1 && empty_f === 1'b1, "empty after all reads");
        for (k = 0; k < 1040; k = k + 1) begin
            din = k;
            wr = 1;
            @(negedge clk);
        end
        wr = 0;
        repeat (6) @(negedge clk);
        ck(full_s === 1'b1, "standard FIFO full");
        ck(full_f === 1'b1, "FWFT FIFO full");
        $display("RESULT ipfifo checks %0d errors %0d", checks, errors);
        $finish;
    end
endmodule
