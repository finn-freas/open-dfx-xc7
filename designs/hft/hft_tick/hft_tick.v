module hft_tick #(
    parameter SYM_W = 6,
    parameter NCH = 4
) (
    input  wire       clk,
    input  wire       uart_txd_in,
    output wire       uart_rxd_out,
    output wire [3:0] led
);
    localparam [31:0] PX_BASE = 32'h0001_0000;

    reg [63:0] lfsr = 64'h1234_5678_9abc_def1;
    reg [1:0]  in_s = 2'b11;
    always @(posedge clk) begin
        in_s <= {in_s[0], uart_txd_in};
        lfsr <= {lfsr[62:0], lfsr[63] ^ lfsr[62] ^ lfsr[60] ^ lfsr[59] ^ ~in_s[1]};
    end

    reg [4:0] rst_cnt = 5'd0;
    wire      rst = ~rst_cnt[4];
    always @(posedge clk) if (rst) rst_cnt <= rst_cnt + 1'b1;

    reg [SYM_W+1:0] cfg_cnt = {(SYM_W+2){1'b0}};
    reg             cfg_done = 1'b0;
    reg [7:0]       cfg_div = 8'd0;
    reg             cfg_we = 1'b0;
    reg [1:0]       cfg_sel = 2'd0;
    reg [SYM_W-1:0] cfg_sym = {SYM_W{1'b0}};
    reg [31:0]      cfg_data = 32'd0;
    always @(posedge clk) begin
        cfg_we <= 1'b0;
        if (!rst) begin
            cfg_div <= cfg_div + 1'b1;
            if (!cfg_done || cfg_div == 8'd0) begin
                cfg_cnt <= cfg_cnt + 1'b1;
                if (&cfg_cnt) cfg_done <= 1'b1;
                cfg_we <= 1'b1;
                cfg_sel <= cfg_cnt[SYM_W+1:SYM_W];
                cfg_sym <= cfg_cnt[SYM_W-1:0];
                case (cfg_cnt[SYM_W+1:SYM_W])
                    2'd0: cfg_data <= PX_BASE + 32'd3072 + {22'd0, lfsr[9:0]};
                    2'd1: cfg_data <= PX_BASE + 32'd12288 + {22'd0, lfsr[9:0]};
                    2'd2: case (cfg_cnt[1:0])
                        2'd0: cfg_data <= {15'd0, 1'b1, 16'h1234};
                        2'd1: cfg_data <= 32'd1000;
                        2'd2: cfg_data <= 32'd2500;
                        default: cfg_data <= {15'd0, 1'b1, 16'h1234};
                    endcase
                    default: cfg_data <= {lfsr[31:0]};
                endcase
            end
        end
    end

    function [7:0] hdr(input [5:0] i);
        case (i)
            6'd0: hdr = 8'h01; 6'd1: hdr = 8'h00; 6'd2: hdr = 8'h5e; 6'd3: hdr = 8'h01; 6'd4: hdr = 8'h02; 6'd5: hdr = 8'h03;
            6'd6: hdr = 8'h02; 6'd11: hdr = 8'h01;
            6'd12: hdr = 8'h08; 6'd13: hdr = 8'h00;
            6'd14: hdr = 8'h45; 6'd17: hdr = 8'h64; 6'd20: hdr = 8'h40; 6'd22: hdr = 8'h40; 6'd23: hdr = 8'h11;
            6'd26: hdr = 8'h0a; 6'd29: hdr = 8'h01;
            6'd30: hdr = 8'hef; 6'd31: hdr = 8'h01; 6'd32: hdr = 8'h02; 6'd33: hdr = 8'h03;
            6'd34: hdr = 8'h30; 6'd35: hdr = 8'h39; 6'd36: hdr = 8'h12; 6'd37: hdr = 8'h34;
            6'd39: hdr = 8'h50;
            default: hdr = 8'h00;
        endcase
    endfunction

    localparam G_IDLE = 2'd0, G_HDR = 2'd1, G_MSG = 2'd2;
    reg [1:0] gs = G_IDLE;
    reg [5:0] gi = 6'd0;
    reg [4:0] gm = 5'd0;
    reg [1:0] gn = 2'd0;
    reg [3:0] gap = 4'd0;
    reg       bad_port = 1'b0;
    reg       load = 1'b0;
    reg       rx_valid = 1'b0, rx_sof = 1'b0, rx_eof = 1'b0, rx_hdr = 1'b0;
    reg [7:0] rx_hdr_data = 8'd0;
    always @(posedge clk) begin
        rx_valid <= 1'b0; rx_sof <= 1'b0; rx_eof <= 1'b0; rx_hdr <= 1'b0; load <= 1'b0;
        if (rst || !cfg_done) begin
            gs <= G_IDLE; gap <= 4'd0;
        end else case (gs)
            G_IDLE: begin
                gap <= gap + 1'b1;
                if (gap == 4'd11) begin
                    gs <= G_HDR; gi <= 6'd0; gn <= lfsr[9:8]; bad_port <= lfsr[15:12] == 4'd0;
                end
            end
            G_HDR: begin
                rx_valid <= 1'b1; rx_hdr <= 1'b1;
                rx_sof <= gi == 6'd0;
                rx_hdr_data <= hdr(gi) ^ {7'd0, (gi == 6'd37) & bad_port};
                gi <= gi + 1'b1;
                if (gi == 6'd41) begin gs <= G_MSG; gm <= 5'd0; load <= 1'b1; end
            end
            G_MSG: begin
                rx_valid <= 1'b1;
                gm <= gm + 1'b1;
                if (gm == 5'd19) begin
                    gm <= 5'd0;
                    if (gn == 2'd0) begin gs <= G_IDLE; gap <= 4'd0; rx_eof <= 1'b1; end
                    else begin gn <= gn - 1'b1; load <= 1'b1; end
                end
            end
            default: gs <= G_IDLE;
        endcase
    end

    wire [NCH-1:0] sig_bit;
    wire [4*NCH-1:0] sig_led;
    genvar c;
    generate for (c = 0; c < NCH; c = c + 1) begin : ch
        localparam ROT = (c * 23) % 63 + 1;
        localparam [63:0] INV = (c % 2) ? {64{1'b1}} : 64'd0;
        wire [63:0] r = {lfsr[63-ROT:0], lfsr[63:64-ROT]} ^ INV;
        wire [7:0]  mtype = (r[3:0] == 4'd0) ? 8'h44 : (r[3:0] <= 4'd2) ? 8'h4D : (r[3:0] == 4'd3) ? 8'h58 : 8'h41;
        wire [15:0] msym = {{(16-SYM_W){1'b0}}, r[5+:SYM_W]};
        wire [159:0] new_msg = {mtype, 7'd0, r[4], msym, 20'd0, r[27:16], r ^ {r[31:0], r[63:32]},
                                PX_BASE + {18'd0, r[45:38], 6'd0}};
        reg [159:0] msh = 160'd0;
        reg [7:0]   rx_data = 8'd0;
        reg         rx_v = 1'b0, rx_s = 1'b0, rx_e = 1'b0;
        always @(posedge clk) begin
            if (load) msh <= new_msg;
            else if (rx_valid && !rx_hdr) msh <= {msh[151:0], 8'h00};
            rx_data <= rx_hdr ? rx_hdr_data : msh[159:152];
            rx_v <= rx_valid; rx_s <= rx_sof; rx_e <= rx_eof;
        end

        wire [7:0]  tx_data, lat;
        wire        tx_valid, tx_sof, tx_eof, lat_valid;
        wire [15:0] s_msgs, s_orders, s_rejects, s_drops;
        hft_core #(.SYM_W(SYM_W)) u_core (
            .clk(clk), .rst(rst),
            .rx_data(rx_data), .rx_valid(rx_v), .rx_sof(rx_s), .rx_eof(rx_e),
            .cfg_we(cfg_we), .cfg_sel(cfg_sel), .cfg_sym(cfg_sym), .cfg_data(cfg_data),
            .tx_data(tx_data), .tx_valid(tx_valid), .tx_sof(tx_sof), .tx_eof(tx_eof),
            .lat_cycles(lat), .lat_valid(lat_valid),
            .stat_msgs(s_msgs), .stat_orders(s_orders), .stat_rejects(s_rejects), .stat_drops(s_drops)
        );

        reg [31:0] sig = 32'd0;
        reg [7:0]  lat_max = 8'd0;
        reg [15:0] st = 16'd0;
        reg [3:0]  l = 4'd0;
        reg        b = 1'b0;
        always @(posedge clk) begin
            if (tx_valid) sig <= {sig[30:0], sig[31]} ^ {22'd0, tx_sof, tx_eof, tx_data};
            if (lat_valid && lat > lat_max) lat_max <= lat;
            st <= s_msgs ^ s_orders ^ s_rejects ^ s_drops;
            l <= sig[3:0] ^ sig[11:8] ^ sig[19:16] ^ sig[27:24] ^ lat_max[3:0] ^ st[3:0] ^ st[11:8];
            b <= ^sig ^ ^lat_max ^ ^st;
        end
        assign sig_bit[c] = b;
        assign sig_led[4*c+3:4*c] = l;
    end endgenerate

    reg [3:0] led_r = 4'd0;
    reg       tx_r = 1'b1;
    integer j;
    reg [3:0] lx;
    always @* begin
        lx = 4'd0;
        for (j = 0; j < NCH; j = j + 1) lx = lx ^ sig_led[4*j+:4];
    end
    always @(posedge clk) begin
        led_r <= lx;
        tx_r <= ^sig_bit;
    end
    assign led = led_r;
    assign uart_rxd_out = tx_r;
endmodule
