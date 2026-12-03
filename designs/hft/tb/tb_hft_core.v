`timescale 1ns/1ps
module tb_hft_core;
    localparam SYM_W = 6;
    localparam NSYM = 1 << SYM_W;
    localparam LAT = 2;

    reg clk = 0;
    always #5 clk = ~clk;

    reg        rst = 1;
    reg [7:0]  rx_data = 0;
    reg        rx_valid = 0, rx_sof = 0, rx_eof = 0;
    reg        cfg_we = 0;
    reg [1:0]  cfg_sel = 0;
    reg [SYM_W-1:0] cfg_sym = 0;
    reg [31:0] cfg_data = 0;
    wire [7:0] tx_data, lat_cycles;
    wire       tx_valid, tx_sof, tx_eof, lat_valid;
    wire [15:0] stat_msgs, stat_orders, stat_rejects, stat_drops;

    hft_core #(.SYM_W(SYM_W)) dut (
        .clk(clk), .rst(rst), .rx_data(rx_data), .rx_valid(rx_valid), .rx_sof(rx_sof), .rx_eof(rx_eof),
        .cfg_we(cfg_we), .cfg_sel(cfg_sel), .cfg_sym(cfg_sym), .cfg_data(cfg_data),
        .tx_data(tx_data), .tx_valid(tx_valid), .tx_sof(tx_sof), .tx_eof(tx_eof),
        .lat_cycles(lat_cycles), .lat_valid(lat_valid),
        .stat_msgs(stat_msgs), .stat_orders(stat_orders), .stat_rejects(stat_rejects), .stat_drops(stat_drops)
    );

    integer errors = 0;

    reg        m_bid_v [0:NSYM-1];
    reg [31:0] m_bid_p [0:NSYM-1];
    reg [31:0] m_bid_q [0:NSYM-1];
    reg        m_ask_v [0:NSYM-1];
    reg [31:0] m_ask_p [0:NSYM-1];
    reg [31:0] m_ask_q [0:NSYM-1];
    integer    m_pos [0:NSYM-1];
    reg [31:0] m_thb [0:NSYM-1];
    reg [31:0] m_ths [0:NSYM-1];
    reg        m_en;
    reg [15:0] m_port;
    reg [31:0] m_maxq;
    integer    m_lim;
    reg [15:0] m_seq;
    integer    m_msgs, m_orders, m_rejects, m_drops;

    reg [159:0] exp_q [0:4095];
    integer     exp_wr = 0, exp_rd = 0;
    integer     trig_q [0:4095];
    integer     trig_wr = 0, trig_rd = 0;

    function [31:0] crc32_ref(input [127:0] d);
        integer i;
        reg [31:0] c;
        reg [7:0] b;
        integer n;
        begin
            c = 32'hFFFFFFFF;
            for (n = 15; n >= 0; n = n - 1) begin
                b = d[8*n+:8];
                for (i = 0; i < 8; i = i + 1) begin
                    if (c[0] ^ b[i]) c = (c >> 1) ^ 32'hEDB88320;
                    else c = c >> 1;
                end
            end
            crc32_ref = ~c;
        end
    endfunction

    function model_msg(input hdr_ok, input [159:0] m);
        reg [7:0] t;
        reg side;
        reg [15:0] sym;
        reg [31:0] qty, price, oq, lvl;
        reg [127:0] body;
        reg [31:0] c;
        reg cand, is_buy, best;
        integer s, np;
        begin
            model_msg = 0;
            t = m[159:152]; side = m[144]; sym = m[143:128]; qty = m[127:96]; price = m[31:0];
            lvl = qty;
            if (hdr_ok && m_en && sym < NSYM && (t == 8'h41 || t == 8'h4D || t == 8'h44)) begin
                s = sym;
                m_msgs = m_msgs + 1;
                cand = 0;
                if (side) begin
                    best = (t == 8'h4D) || (t == 8'h41 && (!m_ask_v[s] || price < m_ask_p[s]));
                    if (best) begin m_ask_p[s] = price; m_ask_q[s] = qty; m_ask_v[s] = 1; cand = 1; end
                    else if (t == 8'h41 && price == m_ask_p[s]) begin m_ask_q[s] = m_ask_q[s] + qty; lvl = m_ask_q[s]; cand = 1; end
                    else if (t == 8'h44) m_ask_v[s] = 0;
                end else begin
                    best = (t == 8'h4D) || (t == 8'h41 && (!m_bid_v[s] || price > m_bid_p[s]));
                    if (best) begin m_bid_p[s] = price; m_bid_q[s] = qty; m_bid_v[s] = 1; cand = 1; end
                    else if (t == 8'h41 && price == m_bid_p[s]) begin m_bid_q[s] = m_bid_q[s] + qty; lvl = m_bid_q[s]; cand = 1; end
                    else if (t == 8'h44) m_bid_v[s] = 0;
                end
                is_buy = side;
                oq = (lvl > m_maxq) ? m_maxq : lvl;
                if (cand && oq != 0 && (is_buy ? (price <= m_thb[s]) : (price >= m_ths[s]))) begin
                    np = is_buy ? (m_pos[s] + oq) : (m_pos[s] - oq);
                    if (is_buy ? (np <= m_lim) : (np >= -m_lim)) begin
                        m_pos[s] = np;
                        body = {8'h4F, 8'h52, m_seq, sym, is_buy ? 8'h42 : 8'h53, t, price, oq};
                        c = crc32_ref(body);
                        exp_q[exp_wr] = {body, c[7:0], c[15:8], c[23:16], c[31:24]};
                        exp_wr = exp_wr + 1;
                        m_seq = m_seq + 1;
                        m_orders = m_orders + 1;
                        model_msg = 1;
                    end else begin
                        m_rejects = m_rejects + 1;
                    end
                end
            end
        end
    endfunction

    integer     cyc = 0;
    reg         tb_trig = 0;
    reg [159:0] got;
    integer     got_n = 0;
    integer     n_checked = 0, n_lat = 0;
    integer     t0;
    always @(posedge clk) begin
        cyc = cyc + 1;
        if (rx_valid && tb_trig) begin trig_q[trig_wr] = cyc; trig_wr = trig_wr + 1; end
        if (lat_valid) begin
            n_lat = n_lat + 1;
            if (lat_cycles !== LAT) begin errors = errors + 1; $display("FAIL: reported latency %0d, expected %0d", lat_cycles, LAT); end
        end
        if (tx_valid) begin
            if (tx_sof) begin
                if (got_n != 0) begin errors = errors + 1; $display("FAIL: sof inside an order at cycle %0d", cyc); end
                got_n = 0;
                if (trig_rd == trig_wr) begin
                    errors = errors + 1; $display("FAIL: unexpected order at cycle %0d", cyc);
                end else begin
                    t0 = trig_q[trig_rd]; trig_rd = trig_rd + 1;
                    if (cyc - t0 != LAT) begin
                        errors = errors + 1; $display("FAIL: tick-to-trade %0d cycles at cycle %0d, expected %0d", cyc - t0, cyc, LAT);
                    end
                end
            end
            got = {got[151:0], tx_data};
            got_n = got_n + 1;
            if (tx_eof !== (got_n == 20)) begin errors = errors + 1; $display("FAIL: eof at byte %0d, cycle %0d", got_n, cyc); end
            if (got_n == 20) begin
                if (exp_rd == exp_wr) begin
                    errors = errors + 1; $display("FAIL: order without expectation");
                end else begin
                    if (got !== exp_q[exp_rd]) begin
                        errors = errors + 1; $display("FAIL: order %0d\n  got %h\n  exp %h", exp_rd, got, exp_q[exp_rd]);
                    end
                    exp_rd = exp_rd + 1;
                    n_checked = n_checked + 1;
                end
                got_n = 0;
            end
        end else if (got_n != 0) begin
            errors = errors + 1; $display("FAIL: gap inside an order at cycle %0d", cyc); got_n = 0;
        end
    end

    reg gaps = 0;
    integer seed = 32'h5eed1234;

    task cfg(input [1:0] sel, input integer sym, input [31:0] data);
        begin
            @(negedge clk); cfg_we = 1; cfg_sel = sel; cfg_sym = sym; cfg_data = data;
            @(negedge clk); cfg_we = 0;
            if (sel == 0) m_thb[sym] = data;
            if (sel == 1) m_ths[sym] = data;
            if (sel == 2 && (sym & 3) == 0) begin m_port = data[15:0]; m_en = data[16]; end
            if (sel == 2 && (sym & 3) == 1) m_maxq = data;
            if (sel == 2 && (sym & 3) == 2) m_lim = data[30:0];
        end
    endtask

    task send_byte(input [7:0] b, input sof, input eof, input trig);
        begin
            @(negedge clk);
            while (gaps && ($random(seed) & 3) == 0) begin
                rx_valid = 0; rx_sof = 0; rx_eof = 0; tb_trig = 0; rx_data = $random(seed);
                @(negedge clk);
            end
            rx_data = b; rx_valid = 1; rx_sof = sof; rx_eof = eof; tb_trig = trig;
        end
    endtask

    reg [159:0] pkt_msgs [0:7];
    task send_packet(input integer nmsg, input integer kind, input integer tail);
        integer i, j;
        reg [7:0] b;
        reg ok, f;
        reg [15:0] port;
        begin
            ok = (kind == 0);
            port = (kind == 1) ? (m_port ^ 16'h0100) : m_port;
            if (!ok) m_drops = m_drops + 1;
            for (i = 0; i < 42; i = i + 1) begin
                b = $random(seed);
                case (i)
                    12: b = (kind == 2) ? 8'h86 : 8'h08;
                    13: b = 8'h00;
                    14: b = (kind == 4) ? 8'h46 : 8'h45;
                    23: b = (kind == 3) ? 8'h06 : 8'h11;
                    36: b = port[15:8];
                    37: b = port[7:0];
                    default: ;
                endcase
                send_byte(b, i == 0, 0, 0);
            end
            for (j = 0; j < nmsg; j = j + 1) begin
                f = model_msg(ok, pkt_msgs[j]);
                for (i = 19; i >= 0; i = i - 1)
                    send_byte(pkt_msgs[j][8*i+:8], 0, (i == 0) && (j == nmsg - 1) && (tail == 0), f && (i == 0));
            end
            for (i = 0; i < tail; i = i + 1) send_byte($random(seed), 0, i == tail - 1, 0);
            @(negedge clk); rx_valid = 0; rx_sof = 0; rx_eof = 0; tb_trig = 0;
            repeat (3) @(negedge clk);
        end
    endtask

    function [159:0] msg(input [7:0] t, input side, input [15:0] sym, input [31:0] qty, input [31:0] price);
        msg = {t, 7'd0, side, sym, qty, 64'hA5A5_0000_1111_2222 ^ {32'd0, price}, price};
    endfunction

    task one(input [7:0] t, input side, input [15:0] sym, input [31:0] qty, input [31:0] price);
        begin pkt_msgs[0] = msg(t, side, sym, qty, price); send_packet(1, 0, 0); end
    endtask

    task expect_orders(input integer n, input [255:0] what);
        begin
            repeat (30) @(negedge clk);
            if (m_orders != n) begin errors = errors + 1; $display("FAIL: %0s: model has %0d orders, test expects %0d", what, m_orders, n); end
            if (stat_orders != n) begin errors = errors + 1; $display("FAIL: %0s: core sent %0d orders, expected %0d", what, stat_orders, n); end
        end
    endtask

    integer i, n, r, kind;
    initial begin
        for (i = 0; i < NSYM; i = i + 1) begin
            m_bid_v[i] = 0; m_bid_p[i] = 0; m_bid_q[i] = 0; m_ask_v[i] = 0; m_ask_p[i] = 0; m_ask_q[i] = 0;
            m_pos[i] = 0; m_thb[i] = 0; m_ths[i] = 0;
        end
        m_en = 0; m_port = 0; m_maxq = 0; m_lim = 0; m_seq = 0; m_msgs = 0; m_orders = 0; m_rejects = 0; m_drops = 0;
        if (crc32_ref(128'd0) !== 32'hECBB4B55) begin errors = errors + 1; $display("FAIL: testbench CRC model"); end
        repeat (5) @(negedge clk);
        rst = 0;

        cfg(2, 1, 32'd100);
        cfg(2, 2, 32'd250);
        cfg(0, 5, 32'd1000); cfg(1, 5, 32'd2000);
        cfg(2, 0, {15'd0, 1'b0, 16'd4660});
        one("A", 1, 5, 10, 900);
        expect_orders(0, "disabled");
        m_drops = 0;
        cfg(2, 0, {15'd0, 1'b1, 16'd4660});

        one("A", 1, 5, 10, 1500);  expect_orders(0, "ask above threshold");
        one("A", 1, 5, 10, 1000);  expect_orders(1, "ask at threshold -> BUY 10");
        one("A", 1, 5, 10, 1200);  expect_orders(1, "worse ask");
        one("A", 1, 5, 10, 1000);  expect_orders(2, "equal ask adds to the level -> BUY 20");
        one("X", 1, 5, 10, 500);   expect_orders(2, "unknown type");
        one("A", 1, 16'h0105, 10, 500); expect_orders(2, "symbol id out of range");
        one("A", 1, 5, 500, 999);  expect_orders(3, "better ask -> BUY clamped to 100");
        pkt_msgs[0] = msg("A", 1, 5, 10, 100);
        send_packet(1, 1, 0); send_packet(1, 2, 0); send_packet(1, 3, 0); send_packet(1, 4, 0);
        expect_orders(3, "filtered packets");
        one("M", 1, 5, 100, 990);  expect_orders(4, "modify -> BUY 100");
        one("M", 1, 5, 100, 980);  expect_orders(4, "position limit rejects");
        one("M", 1, 5, 20, 980);   expect_orders(5, "BUY 20 up to the limit");
        one("D", 1, 5, 0, 0);      expect_orders(5, "delete");
        one("A", 1, 5, 0, 990);    expect_orders(5, "zero quantity never trades");
        one("A", 0, 5, 60, 1900);  expect_orders(5, "bid below sell threshold");
        one("A", 0, 5, 60, 2000);  expect_orders(6, "bid at threshold -> SELL 60");
        one("A", 0, 5, 60, 1950);  expect_orders(6, "worse bid");
        one("M", 0, 5, 100, 2100); expect_orders(7, "SELL 100");
        pkt_msgs[0] = msg("M", 0, 5, 100, 2200);
        pkt_msgs[1] = msg("M", 1, 5, 30, 900);
        pkt_msgs[2] = msg("M", 0, 5, 100, 2300);
        pkt_msgs[3] = msg("M", 1, 7, 30, 900);
        send_packet(4, 0, 7);
        expect_orders(10, "four messages in one packet");
        if (m_rejects != 1 || m_pos[5] != -80) begin
            errors = errors + 1; $display("FAIL: directed part: rejects %0d position %0d", m_rejects, m_pos[5]);
        end

        cfg(2, 1, 32'd700);
        cfg(2, 2, 32'd1200);
        for (i = 0; i < NSYM; i = i + 1) begin
            cfg(0, i, 32'h0001_0000 + 3000 + ($random(seed) & 1023));
            cfg(1, i, 32'h0001_0000 + 12000 + ($random(seed) & 1023));
        end
        for (n = 0; n < 600; n = n + 1) begin
            gaps = (n >= 300);
            r = $random(seed);
            kind = ((r & 15) == 0) ? 1 + ((r >> 4) & 3) : 0;
            for (i = 0; i < 4; i = i + 1) begin
                r = $random(seed);
                pkt_msgs[i] = msg(((r & 15) == 0) ? "D" : ((r & 15) <= 2) ? "M" : ((r & 15) == 3) ? "X" : "A",
                                  r[4], ((r >> 5) & 255) == 0 ? 16'h0400 : ((r >> 13) & (NSYM / 4 - 1)),
                                  ($random(seed) & 1023), 32'h0001_0000 + 64 * ($random(seed) & 255));
            end
            r = $random(seed);
            send_packet(1 + (r & 3), kind, ((r >> 2) & 7) == 0 ? 1 + ((r >> 5) & 15) : 0);
        end
        repeat (40) @(negedge clk);

        if (exp_rd != exp_wr) begin errors = errors + 1; $display("FAIL: %0d expected orders never appeared", exp_wr - exp_rd); end
        if (n_lat != n_checked) begin errors = errors + 1; $display("FAIL: %0d latency reports for %0d orders", n_lat, n_checked); end
        if (stat_msgs !== m_msgs[15:0] || stat_orders !== m_orders[15:0] || stat_rejects !== m_rejects[15:0] || stat_drops !== m_drops[15:0]) begin
            errors = errors + 1;
            $display("FAIL: counters msgs %0d/%0d orders %0d/%0d rejects %0d/%0d drops %0d/%0d (core/model)",
                     stat_msgs, m_msgs, stat_orders, m_orders, stat_rejects, m_rejects, stat_drops, m_drops);
        end
        $display("messages %0d, orders checked %0d, risk rejects %0d, dropped packets %0d, tick-to-trade %0d cycles",
                 m_msgs, n_checked, m_rejects, m_drops, LAT);
        if (errors == 0 && n_checked > 100) $display("PASS tb_hft_core");
        else $display("FAIL tb_hft_core (%0d errors)", errors);
        $finish;
    end
endmodule
