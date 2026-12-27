// SPDX-License-Identifier: Apache-2.0
`default_nettype none

// Read-only SPI NOR master. 03h + address zero, MSB first, mode 0.
// Image = D606 | word count | setup words | START | CRC-16 (all big endian).
// Setup writes go to idle banks. Only a verified image can issue START.
module pe_boot (
    input wire clk, reset, abort, enabled, flash_in,
    output reg cs_n, sck, output wire flash_out,
    output wire busy, valid, output wire [31:0] command,
    input wire reject, output wire rollback
);
    localparam PREP=3'd0, READ=3'd1, HEADER=3'd2, BODY=3'd3,
               CHECK=3'd4, RELEASE=3'd5, FAILED=3'd6, IDLE=3'd7;
    reg [2:0] state;
    reg [4:0] divider, bit_no;
    reg [31:0] shift;
    reg [8:0] left;
    reg [9:0] start_arg;
    reg [15:0] crc;
    wire tick = divider == 23;  // 48 MHz / (2 * 24) = 1 MHz
    wire boundary = tick && sck && bit_no == 0;
    wire last = left == 1;
    wire [3:0] op = shift[31:28];
    wire [15:0] arg = shift[15:0];

    // The loader accepts only setup writes and exactly one final START.
    // The decoder also checks queue space, page availability and bank faults.
    reg legal;
    always @* begin
        case (op)
            0: legal = shift[26:0] == 0;
            1,9: legal = 1'b1;
            2: legal = shift[26:10] == 0;
            3: legal = shift[26:16] == 0;
            4: legal = shift[26:8] == 0;
            5: legal = shift[27:10] == 0 && arg[7:2] == 0 && |arg[1:0];
            8: legal = shift[27:1] == 0;
            default: legal = 1'b0;
        endcase
    end
    wire well_formed = legal && shift[20:16] == 0 && (op == 5) == last;
    assign busy = state != IDLE;
    assign rollback = state == FAILED;
    assign flash_out = state == READ && shift[31];
    assign command = state == RELEASE ? {4'h5,18'b0,start_arg} : shift;
    assign valid = (state == BODY && boundary && !last && well_formed && !reject)
                   || (state == RELEASE && tick);

    always @(posedge clk) begin
        if (reset || abort) begin
            // An abort always hands control back to the host, even with flash fitted.
            state <= reset && enabled ? PREP : IDLE;
            cs_n <= 1;
            sck <= 0;
            divider <= 0;
            bit_no <= 31;
            shift <= 32'h03000000;
            crc <= 16'hffff;
            left <= 0;
            start_arg <= 0;
        end else if (state == FAILED) begin
            cs_n <= 1;
            state <= IDLE;
        end else if (state != IDLE) begin
            divider <= tick ? 0 : divider + 1'b1;
            if (tick) begin
                if (state == PREP) begin
                    cs_n <= 0;
                    state <= READ;
                end else if (state == RELEASE) begin
                    cs_n <= 1;
                    state <= IDLE;
                end else if (!sck) begin
                    sck <= 1;
                    if (state != READ) begin
                        shift <= {shift[30:0],flash_in};
                        // CRC-16/CCITT-FALSE. A correct trailer gives zero residue.
                        crc <= {crc[14:0],1'b0} ^
                               ((crc[15] ^ flash_in) ? 16'h1021 : 16'h0000);
                    end
                end else begin
                    sck <= 0;
                    if (state == READ) shift <= {shift[30:0],1'b0};
                    bit_no <= bit_no - 1'b1; // wraps to 31 for each new word
                    if (bit_no == 0) case (state)
                        READ: state <= HEADER;
                        HEADER: begin
                            left <= arg[8:0];
                            state <= shift[31:16] == 16'hd606 && arg >= 2 && arg <= 510
                                     ? BODY : FAILED;
                        end
                        BODY: begin
                            if (!well_formed || reject) state <= FAILED;
                            else if (last) begin
                                start_arg <= arg[9:0];
                                bit_no <= 15;
                                state <= CHECK;
                            end else left <= left - 1'b1;
                        end
                        CHECK: state <= crc == 0 ? RELEASE : FAILED;
                        default: state <= FAILED;
                    endcase
                end
            end
        end
    end
endmodule
