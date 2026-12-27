// SPDX-License-Identifier: Apache-2.0
`default_nettype none

// Mode-0 SPI target. Inputs have already crossed two synchronizer stages.
// Require deselection after ownership changes. A partial frame cannot straddle boot.
module pe_host (
    input wire clk, hold, cs_n, sck, mosi,
    output reg miso, output reg [31:0] command, output wire valid,
    input wire [15:0] snapshot, output reg can_pop
);
    reg prev_cs, prev_sck, armed;
    reg [5:0] bits;
    reg [15:0] reply;
    assign valid = !hold && armed && cs_n && !prev_cs && bits == 32
                   && command[20:16] == 0;
    always @(posedge clk) begin
        prev_cs <= cs_n;
        prev_sck <= sck;
        if (hold || cs_n) begin
            armed <= !hold && cs_n;
            bits <= 0;
            command <= 0;
            reply <= 0;
            miso <= 0;
            can_pop <= 0;
        end else if (armed && sck && !prev_sck) begin
            if (bits < 33) bits <= bits + 1'b1;
            command <= {command[30:0],mosi};
            if (bits == 15) begin
                reply <= snapshot;
                can_pop <= snapshot[15];
            end
        end else if (armed && !sck && prev_sck && bits >= 16) begin
            miso <= reply[15];
            reply <= {reply[14:0],1'b0};
        end
    end
endmodule
