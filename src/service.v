// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// Optional autonomous byte path from bank A RX to bank B TX.
// Idle = host owns both queues. Relay = transparent byte forwarding.

module pe_service(
 input wire clk,reset,config_we,
 input wire [5:0] index,
 input wire [15:0] arg,
 input wire avail,room,
 input wire [7:0] value,
 output wire take,send,
 output wire [7:0] reply,
 output wire active,
 output wire [15:0] status
);

 reg relay;
 always @(posedge clk) begin
    if(reset) relay<=0;
    else if(config_we && index==0 && arg<=1) relay<=arg[0];
 end
 assign active=relay;
 assign take=relay && avail && room && !reset && !(config_we && index==0 && arg<=1);
 assign send=take;
 assign reply=value;
 assign status={9'b0,relay,6'b0};
endmodule
