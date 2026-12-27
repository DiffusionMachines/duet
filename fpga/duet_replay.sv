// Duet test instrument. Each input record holds one group of levels for N clocks.
// Only inputs go to the DUT. The expected outputs stay in host software.
module duet_replay(
 input wire clk, reset, start,
 input wire [31:0] record, output wire [14:0] raddr,
 output reg [15:0] events, output reg [31:0] cycles,
 output reg busy, done, overflow, output wire capture,
 output wire [23:0] observed);
 reg [2:0] st;
 reg [14:0] ptr;
 reg [13:0] left;
 reg [16:0] pins;
 reg last;
 reg [23:0] prior;
 localparam IDLE=0,PREFETCH=1,ARM=2,PLAY=3,DRAIN=4,FINISH=5;
 assign raddr=ptr+((st==PLAY && left==0 && !last)?15'd1:15'd0);
 wire [7:0] uo,outs,oe;
 wire live=st==PLAY || st==DRAIN;
 tt_um_duet_proto dut(.clk(clk),.ena(live && pins[13]),.rst_n(live && pins[12]),
   .ui_in({1'b0,pins[16:14],pins[11:8]}), .uio_in(pins[7:0]),
   .uo_out(uo),.uio_out(outs),.uio_oe(oe));
 assign observed={oe,outs,uo};
 assign capture=live && (cycles!=0 || st==DRAIN) && (cycles==1 || prior!=observed)
                && !events[15];
 always @(posedge clk) begin
   if(reset) begin
     cycles<=0; events<=0; st<=IDLE; busy<=0; done<=0; overflow<=0;
     prior<=0; left<=0; pins<=0; last<=0; ptr<=0;
   end else begin
     if(live) begin
       prior<=observed;
       if(capture) events<=events+1'b1;
       if(events[15] && prior!=observed) overflow<=1;
     end
     case(st)
       IDLE: if(start) begin
         st<=PREFETCH; busy<=1; done<=0; events<=0; overflow<=0;
         cycles<=0; ptr<=0;
       end
       PREFETCH: begin st<=ARM; ptr<=1; end
       ARM: begin st<=PLAY; ptr<=1; pins<=record[16:0]; last<=record[31]; left<=record[30:17]; end
       PLAY: begin
         cycles<=cycles+1;
         if(left!=0) left<=left-1'b1;
         else if(last || cycles>=32'd99999999) begin
           if(!last) overflow<=1;
           st<=DRAIN;
         end else begin
           pins<=record[16:0]; last<=record[31]; left<=record[30:17]; ptr<=ptr+1'b1;
         end
       end
       DRAIN: st<=FINISH;
       FINISH: begin st<=IDLE; busy<=0; done<=1; end
       default: st<=IDLE;
     endcase
   end
 end
endmodule
