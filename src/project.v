// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module tt_um_duet_proto (
    input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [7:0] uio_in, output wire [7:0] uio_out, output wire [7:0] uio_oe,
    input wire ena, input wire clk, input wire rst_n
);
  // UI4 identifies a fitted flash. UI6 bypasses it without rewiring.
  // Both straps must be stable around the final clock of hardware reset.
  wire hard_reset = !rst_n || !ena;
  reg fitted, was_booting, boot_fault;
  reg [3:0] h1,h2;
  reg [7:0] p1,p2;
  reg flash_meta, flash_in;
  always @(posedge clk) begin
    if (hard_reset) begin
      fitted <= ui_in[4];
      h1 <= 4'b0100; h2 <= 4'b0100; p1 <= 0; p2 <= 0;
      flash_meta <= 0; flash_in <= 0;
    end else begin
      h1 <= ui_in[3:0]; h2 <= h1; p1 <= uio_in; p2 <= p1;
      flash_meta <= ui_in[5]; flash_in <= flash_meta;
    end
  end

  wire [15:0] sa,sb,ss;
  wire [7:0] ra,rb,reply;
  wire [1:0] pages_a,pages_b;
  wire va,vb,space_a,space_b,busy_a,busy_b,done_a,done_b,err_a,err_b;
  wire link,take,send;
  wire booting,boot_valid,rollback,flash_cs,flash_sck,flash_out;
  wire host_valid,can_pop,miso;
  wire [31:0] boot_word,host_word;
  wire reset = hard_reset || h2[3] || rollback;

  // The first 15 bits of the host header are available before the 16th edge.
  wire [15:11] header=host_word[14:10];
  wire readable=header[11]?vb:(va && !link);
  wire [15:0] snapshot=header[15:12]==7 ? {readable,7'd0,header[11]?rb:ra} :
                      header[15:12]==8 ? ss : header[11]?(sb & (link ? 16'hefff : 16'hffff)):(sa & (link ? 16'hf7ff : 16'hffff));
  pe_host host(.clk(clk), .hold(reset || booting || was_booting),
      .cs_n(h2[2]), .sck(h2[0]), .mosi(h2[1]), .miso(miso),
      .command(host_word), .valid(host_valid), .snapshot(snapshot), .can_pop(can_pop));

  // One decoder for both sources. Setup is staged with engines idle. A failed
  // image resets both banks and the relay before the host can send commands.
  wire [31:0] command = booting ? boot_word : host_word;
  wire [3:0] cmd=command[31:28];
  wire dest=command[27];
  wire [5:0] addr=command[26:21];
  wire [15:0] arg=command[15:0];
  wire commit = !reset && (booting ? boot_valid : host_valid);
  wire bad_start = (arg[0] && !pages_a[arg[8]]) || (arg[1] && !pages_b[arg[9]]);
  wire reject = err_a || err_b || (cmd==5 && bad_start) ||
                (cmd==4 && (dest ? link || !space_b : !space_a));
  pe_boot loader(.clk(clk), .reset(hard_reset), .abort(h2[3]),
      .enabled(ui_in[4] && !ui_in[6]), .flash_in(flash_in),
      .cs_n(flash_cs), .sck(flash_sck), .flash_out(flash_out),
      .busy(booting), .valid(boot_valid), .command(boot_word),
      .reject(reject), .rollback(rollback));

  wire clear_a=commit && cmd==0 && !dest;
  wire clear_b=commit && cmd==0 && dest;
  wire load=commit && (cmd==1 || cmd==9);
  wire go=commit && cmd==5;
  wire config_we=commit && cmd==8 && !busy_a && !busy_b;
  wire pop=commit && cmd==7 && can_pop;
  wire put=commit && cmd==4;
  wire setmode=commit && cmd==2;
  wire setlimit=commit && cmd==3;
  pe_service service(clk,reset||clear_a||clear_b,config_we,addr,arg,
       va,space_b,ra,take,send,reply,link,ss);
  pe_bank #(5,5) a(clk,reset,clear_a,load&&!dest,cmd[3],setmode&&!dest,setlimit&&!dest,
       go&&arg[0],arg[8],addr,arg,p2[3:0],put&&!dest,link?take:(pop&&!dest),
       arg[7:0],ra,uio_out[3:0],uio_oe[3:0],sa,space_a,va,busy_a,done_a,err_a,pages_a);
  pe_bank #(5,5) b(clk,reset,clear_b,load&&dest,cmd[3],setmode&&dest,setlimit&&dest,
       go&&arg[1],arg[9],addr,arg,p2[7:4],link?send:(put&&dest),pop&&dest,
       link?reply:arg[7:0],rb,uio_out[7:4],uio_oe[7:4],sb,space_b,vb,busy_b,done_b,err_b,pages_b);

  always @(posedge clk) begin
    was_booting <= !hard_reset && booting;
    if (hard_reset || h2[3] || clear_a || clear_b) boot_fault <= 0;
    else if (rollback) boot_fault <= 1;
  end
  // Keep SCK idle through CS release. With a flash attached, CS stays high
  // during host control. The B TX-space flag remains readable via STATUS.
  wire flash_pins = booting || was_booting;
  assign uo_out = {fitted ? flash_cs : (space_b && !link),
                   flash_pins ? flash_sck : space_a, flash_pins ? flash_out : vb,
                   va && !link, boot_fault || err_a || err_b, done_b, done_a, miso};
  wire _unused = &{ui_in[7],command[20:16],1'b0};
endmodule
