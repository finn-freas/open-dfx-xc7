module hft_core #(
    parameter SYM_W = 6
) (
    input  wire             clk,
    input  wire             rst,
    input  wire [7:0]       rx_data,
    input  wire             rx_valid,
    input  wire             rx_sof,
    input  wire             rx_eof,
    input  wire             cfg_we,
    input  wire [1:0]       cfg_sel,
    input  wire [SYM_W-1:0] cfg_sym,
    input  wire [31:0]      cfg_data,
    output wire [7:0]       tx_data,
    output wire             tx_valid,
    output wire             tx_sof,
    output wire             tx_eof,
    output wire [7:0]       lat_cycles,
    output wire             lat_valid,
    output wire [15:0]      stat_msgs,
    output wire [15:0]      stat_orders,
    output wire [15:0]      stat_rejects,
    output wire [15:0]      stat_drops
);
    localparam NSYM = 1 << SYM_W;

    function [31:0] crc32_byte(input [31:0] c, input [7:0] d);
        integer i;
        reg [31:0] x;
        begin
            x = c ^ {24'd0, d};
            for (i = 0; i < 8; i = i + 1)
                x = x[0] ? ((x >> 1) ^ 32'hEDB88320) : (x >> 1);
            crc32_byte = x;
        end
    endfunction

    reg        en = 1'b0;
    reg [15:0] dport = 16'd0;
    reg [31:0] max_qty = 32'd0;
    reg [30:0] pos_lim = 31'd0;
    always @(posedge clk) begin
        if (rst) en <= 1'b0;
        else if (cfg_we && cfg_sel == 2'd2) begin
            case (cfg_sym[1:0])
                2'd0: begin dport <= cfg_data[15:0]; en <= cfg_data[16]; end
                2'd1: max_qty <= cfg_data;
                2'd2: pos_lim <= cfg_data[30:0];
                default: ;
            endcase
        end
    end

    reg [7:0] d_r = 8'd0;
    reg       v_r = 1'b0, sof_r = 1'b0, eof_r = 1'b0;
    always @(posedge clk) begin
        d_r <= rx_data;
        v_r <= rx_valid & ~rst;
        sof_r <= rx_sof;
        eof_r <= rx_eof;
    end

    reg       in_frame = 1'b0, in_pl = 1'b0, hdr_ok = 1'b0;
    reg [5:0] pos = 6'd0;
    reg [4:0] mcnt = 5'd0;
    wire first = v_r & sof_r;
    wire hdr_b = v_r & ~sof_r & in_frame & ~in_pl;
    wire pl_b = v_r & ~sof_r & in_pl;

    reg bad;
    always @* begin
        case (pos)
            6'd12: bad = d_r != 8'h08;
            6'd13: bad = d_r != 8'h00;
            6'd14: bad = d_r != 8'h45;
            6'd23: bad = d_r != 8'h11;
            6'd36: bad = d_r != dport[15:8];
            6'd37: bad = d_r != dport[7:0];
            default: bad = 1'b0;
        endcase
    end

    reg [15:0] n_drops = 16'd0;
    always @(posedge clk) begin
        if (rst) begin
            in_frame <= 1'b0; in_pl <= 1'b0; hdr_ok <= 1'b0; pos <= 6'd0; mcnt <= 5'd0; n_drops <= 16'd0;
        end else if (v_r) begin
            if (first) begin
                in_frame <= 1'b1; in_pl <= 1'b0; hdr_ok <= 1'b1; pos <= 6'd1; mcnt <= 5'd0;
            end else if (hdr_b) begin
                if (bad) begin
                    hdr_ok <= 1'b0;
                    if (hdr_ok) n_drops <= n_drops + 1'b1;
                end
                pos <= pos + 1'b1;
                if (pos == 6'd41) in_pl <= 1'b1;
            end else if (pl_b) begin
                mcnt <= (mcnt == 5'd19) ? 5'd0 : mcnt + 1'b1;
            end
            if (eof_r) begin in_frame <= 1'b0; in_pl <= 1'b0; end
        end
    end

    reg [23:0] sh = 24'd0;
    always @(posedge clk) if (v_r) sh <= {sh[15:0], d_r};

    reg [7:0]       type_r = 8'd0;
    reg             t_add = 1'b0, t_mod = 1'b0, t_del = 1'b0, side_r = 1'b0, sym_ok = 1'b0;
    reg [SYM_W-1:0] sym_r = {SYM_W{1'b0}};
    reg [31:0]      qty_r = 32'd0;
    wire [15:0]     sym_w = {sh[7:0], d_r};
    always @(posedge clk) begin
        if (pl_b && mcnt == 5'd0) begin
            type_r <= d_r;
            t_add <= d_r == 8'h41;
            t_mod <= d_r == 8'h4D;
            t_del <= d_r == 8'h44;
        end
        if (pl_b && mcnt == 5'd1) side_r <= d_r[0];
        if (pl_b && mcnt == 5'd3) begin
            sym_r <= sym_w[SYM_W-1:0];
            sym_ok <= sym_w[15:SYM_W] == {(16-SYM_W){1'b0}};
        end
        if (pl_b && mcnt == 5'd7) qty_r <= {sh, d_r};
    end

    (* ram_style = "distributed" *) reg [64:0] bid_ram [0:NSYM-1];
    (* ram_style = "distributed" *) reg [64:0] ask_ram [0:NSYM-1];
    (* ram_style = "distributed" *) reg [31:0] pos_ram [0:NSYM-1];
    (* ram_style = "distributed" *) reg [31:0] thb_ram [0:NSYM-1];
    (* ram_style = "distributed" *) reg [31:0] ths_ram [0:NSYM-1];
    integer k;
    initial begin
        for (k = 0; k < NSYM; k = k + 1) begin
            bid_ram[k] = 65'd0; ask_ram[k] = 65'd0; pos_ram[k] = 32'd0; thb_ram[k] = 32'd0; ths_ram[k] = 32'd0;
        end
    end
    always @(posedge clk) begin
        if (cfg_we && cfg_sel == 2'd0) thb_ram[cfg_sym] <= cfg_data;
        if (cfg_we && cfg_sel == 2'd1) ths_ram[cfg_sym] <= cfg_data;
    end

    reg        b_bid_v = 1'b0, b_ask_v = 1'b0;
    reg [31:0] b_bid_p = 32'd0, b_bid_q = 32'd0, b_ask_p = 32'd0, b_ask_q = 32'd0;
    reg [31:0] pos_r = 32'd0, thb_r = 32'd0, ths_r = 32'd0;
    reg [31:0] bidq_sum = 32'd0, askq_sum = 32'd0;
    reg [31:0] oq_n = 32'd0, oq_ab = 32'd0, oq_aa = 32'd0;
    reg [31:0] pos_buy_n = 32'd0, pos_buy_a = 32'd0, pos_sell_n = 32'd0, pos_sell_a = 32'd0;
    reg        ok_buy_n = 1'b0, ok_buy_a = 1'b0, ok_sell_n = 1'b0, ok_sell_a = 1'b0;
    reg        nz_n = 1'b0, nz_ab = 1'b0, nz_aa = 1'b0;
    wire signed [31:0] lim_p = {1'b0, pos_lim};
    wire signed [31:0] lim_n = -lim_p;
    always @(posedge clk) begin
        {b_bid_v, b_bid_p, b_bid_q} <= bid_ram[sym_r];
        {b_ask_v, b_ask_p, b_ask_q} <= ask_ram[sym_r];
        pos_r <= pos_ram[sym_r];
        thb_r <= thb_ram[sym_r];
        ths_r <= ths_ram[sym_r];
        bidq_sum <= b_bid_q + qty_r;
        askq_sum <= b_ask_q + qty_r;
        oq_n <= (qty_r > max_qty) ? max_qty : qty_r;
        oq_ab <= (bidq_sum > max_qty) ? max_qty : bidq_sum;
        oq_aa <= (askq_sum > max_qty) ? max_qty : askq_sum;
        pos_buy_n <= pos_r + oq_n;
        pos_buy_a <= pos_r + oq_aa;
        pos_sell_n <= pos_r - oq_n;
        pos_sell_a <= pos_r - oq_ab;
        ok_buy_n <= $signed(pos_buy_n) <= lim_p;
        ok_buy_a <= $signed(pos_buy_a) <= lim_p;
        ok_sell_n <= $signed(pos_sell_n) >= lim_n;
        ok_sell_a <= $signed(pos_sell_a) >= lim_n;
        nz_n <= |oq_n;
        nz_ab <= |oq_ab;
        nz_aa <= |oq_aa;
    end

    wire        last = pl_b & (mcnt == 5'd19);
    wire [31:0] price = {sh, d_r};
    wire        msg_ok = last & hdr_ok & en & sym_ok & (t_add | t_mod | t_del);
    wire        ask_best = t_mod | (t_add & (~b_ask_v | (price < b_ask_p)));
    wire        bid_best = t_mod | (t_add & (~b_bid_v | (price > b_bid_p)));
    wire        ask_agg = t_add & b_ask_v & (price == b_ask_p);
    wire        bid_agg = t_add & b_bid_v & (price == b_bid_p);
    wire        thb_ok = price <= thb_r;
    wire        ths_ok = price >= ths_r;
    wire        want_buy = msg_ok & side_r & thb_ok & ((ask_best & nz_n) | (ask_agg & nz_aa));
    wire        want_sell = msg_ok & ~side_r & ths_ok & ((bid_best & nz_n) | (bid_agg & nz_ab));
    wire        risk_buy = ask_agg ? ok_buy_a : ok_buy_n;
    wire        risk_sell = bid_agg ? ok_sell_a : ok_sell_n;
    wire        fire_buy = want_buy & risk_buy;
    wire        fire_sell = want_sell & risk_sell;
    wire        fire = fire_buy | fire_sell;
    wire        reject = (want_buy & ~risk_buy) | (want_sell & ~risk_sell);
    wire [31:0] oq = side_r ? (ask_agg ? oq_aa : oq_n) : (bid_agg ? oq_ab : oq_n);

    always @(posedge clk) begin
        if (msg_ok && side_r && (ask_best || ask_agg || t_del))
            ask_ram[sym_r] <= {~t_del, ask_best ? price : b_ask_p, ask_best ? qty_r : (ask_agg ? askq_sum : b_ask_q)};
        if (msg_ok && !side_r && (bid_best || bid_agg || t_del))
            bid_ram[sym_r] <= {~t_del, bid_best ? price : b_bid_p, bid_best ? qty_r : (bid_agg ? bidq_sum : b_bid_q)};
        if (fire)
            pos_ram[sym_r] <= fire_buy ? (ask_agg ? pos_buy_a : pos_buy_n) : (bid_agg ? pos_sell_a : pos_sell_n);
    end

    reg [15:0] n_msgs = 16'd0, n_orders = 16'd0, n_rejects = 16'd0;
    always @(posedge clk) begin
        if (rst) begin
            n_msgs <= 16'd0; n_orders <= 16'd0; n_rejects <= 16'd0;
        end else begin
            if (msg_ok) n_msgs <= n_msgs + 1'b1;
            if (fire) n_orders <= n_orders + 1'b1;
            if (reject) n_rejects <= n_rejects + 1'b1;
        end
    end

    reg [7:0]   tx_data_r = 8'd0;
    reg         tx_valid_r = 1'b0, tx_sof_r = 1'b0, tx_eof_r = 1'b0;
    reg [119:0] osh = 120'd0;
    reg [4:0]   ocnt = 5'd0;
    reg [31:0]  crc = 32'd0;
    reg [15:0]  seq = 16'd0;
    wire [31:0] crc_n = crc32_byte(tx_sof_r ? 32'hFFFFFFFF : crc, tx_data_r);
    always @(posedge clk) begin
        tx_sof_r <= 1'b0;
        tx_eof_r <= 1'b0;
        crc <= crc_n;
        if (rst) begin
            tx_valid_r <= 1'b0; ocnt <= 5'd0; seq <= 16'd0;
        end else if (fire) begin
            tx_data_r <= 8'h4F;
            tx_valid_r <= 1'b1;
            tx_sof_r <= 1'b1;
            ocnt <= 5'd1;
            osh <= {8'h52, seq, {(16-SYM_W){1'b0}}, sym_r, fire_buy ? 8'h42 : 8'h53, type_r, price, oq};
            seq <= seq + 1'b1;
        end else if (tx_valid_r) begin
            if (ocnt == 5'd20) begin
                tx_valid_r <= 1'b0;
            end else begin
                ocnt <= ocnt + 1'b1;
                tx_eof_r <= ocnt == 5'd19;
                if (ocnt == 5'd16) begin
                    tx_data_r <= ~crc_n[7:0];
                    osh[119:96] <= ~{crc_n[15:8], crc_n[23:16], crc_n[31:24]};
                end else begin
                    tx_data_r <= osh[119:112];
                    osh <= {osh[111:0], 8'h00};
                end
            end
        end
    end
    assign tx_data = tx_data_r;
    assign tx_valid = tx_valid_r;
    assign tx_sof = tx_sof_r;
    assign tx_eof = tx_eof_r;

    reg [7:0] lat_cnt = 8'd0, lat_r = 8'd0;
    reg       lat_run = 1'b0, lat_v = 1'b0;
    always @(posedge clk) begin
        lat_v <= 1'b0;
        if (rst) begin
            lat_run <= 1'b0;
        end else begin
            if (last) begin
                lat_cnt <= 8'd2;
                lat_run <= 1'b1;
            end else if (lat_run && lat_cnt != 8'hFF) begin
                lat_cnt <= lat_cnt + 1'b1;
            end
            if (tx_sof_r && lat_run) begin
                lat_r <= lat_cnt;
                lat_v <= 1'b1;
                if (!last) lat_run <= 1'b0;
            end
        end
    end
    assign lat_cycles = lat_r;
    assign lat_valid = lat_v;
    assign stat_msgs = n_msgs;
    assign stat_orders = n_orders;
    assign stat_rejects = n_rejects;
    assign stat_drops = n_drops;
endmodule
