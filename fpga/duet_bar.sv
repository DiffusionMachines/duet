// The shell's OCL bus runs at 250 MHz. The pin tester runs at 48 MHz.
// One writer. Load a complete vector list, start, then wait for completion.
// Do not access either memory during playback.
module duet_bar(
 input wire clk, core_clk, reset_n, locked,
 input wire [31:0] awaddr,input wire awvalid,output wire awready,
 input wire [31:0] wdata,input wire [3:0] wstrb,input wire wvalid,output wire wready,
 input wire bready,output reg bvalid,output wire [1:0] bresp,
 input wire [31:0] araddr,input wire arvalid,output wire arready,
 input wire rready,output reg rvalid,output reg [31:0] rdata,output wire [1:0] rresp);

 reg hasaddr,hasdata;
 reg [31:0] addr,data;
 reg [3:0] strobe;
 assign awready=!hasaddr && !bvalid;
 assign wready=!hasdata && !bvalid;
 assign bresp=0;assign rresp=0;
 wire write=hasaddr && hasdata && &strobe;
 reg req;
 (* ASYNC_REG="TRUE" *) reg [2:0] start_sync, rst_sync;
 reg started;
 wire [14:0] index;
 wire [15:0] count;
 wire [31:0] ticks;
 wire capture, busy, done, overflow;
 wire [23:0] observed;
 reg [31:0] item;
 (* ram_style="block" *) reg [31:0] stimuli[0:32767];
 (* ram_style="block" *) reg [31:0] times[0:32767];
 (* ram_style="block" *) reg [23:0] values[0:32767];
 wire reset_core=!rst_sync[2];
 always @(posedge core_clk) begin
   rst_sync<={rst_sync[1:0],reset_n && locked};
   start_sync<={start_sync[1:0],req};
   if(reset_core) started<=0;
   else started<=start_sync[2];
   item<=stimuli[index];
   if(capture) begin times[count[14:0]]<=ticks-1; values[count[14:0]]<=observed; end
 end
 duet_replay test(.clk(core_clk),.reset(reset_core),.start(start_sync[2]^started),
  .record(item),.raddr(index),.events(count),.cycles(ticks),.busy(busy),
  .done(done),.overflow(overflow),.capture(capture),.observed(observed));

 // Status snapshot stabilizes before the host reads either result RAM.
 (* ASYNC_REG="TRUE" *) reg [52:0] stat1,stat2;
 reg [52:0] status;
 always @(posedge clk) begin
   stat1<={started,!reset_core,overflow,done,busy,count,ticks};
   stat2<=stat1; status<=stat2;
 end
 always @(posedge clk) begin
   if(write && addr[24:17]==1) stimuli[addr[16:2]]<=data;
   if(!reset_n) begin hasaddr<=0;hasdata<=0;bvalid<=0;req<=0; end
   else begin
     if(awready && awvalid) begin addr<=awaddr;hasaddr<=1;end
     if(wready && wvalid) begin data<=wdata;strobe<=wstrb;hasdata<=1;end
     if(hasaddr && hasdata) begin
       hasdata<=0;hasaddr<=0;bvalid<=1;
       if(write && addr[24:0]==4 && data[0]) req<=~req;
     end else if(bready) bvalid<=0;
   end
 end
 reg [31:0] qt,qt2,qv,qv2;
 reg [31:0] readaddr;
 reg [2:0] waitread;
 assign arready=waitread==0 && !rvalid;
 always @(posedge clk) begin
   qt<=times[readaddr[16:2]];qt2<=qt;
   qv<={8'b0,values[readaddr[16:2]]};qv2<=qv;
   if(!reset_n) begin waitread<=0;rvalid<=0;rdata<=0;readaddr<=0;end
   else begin
     if(arready && arvalid) begin waitread<=4; readaddr<=araddr;end
     else if(waitread>1) waitread<=waitread-1'b1;
     else if(waitread==1) begin
       waitread<=0; rvalid<=1;
       if(readaddr[24:17]==2) rdata<=qt2;
       else if(readaddr[24:17]==3) rdata<=qv2;
       else case(readaddr[24:0])
         0: rdata<=32'h44554554;
         4: rdata<={31'b0,req};
         8: rdata<={27'b0,status[52:48]};
         12: rdata<={16'b0,status[47:32]};
         16: rdata<=status[31:0];
         default: rdata<=32'hdeadbeef;
       endcase
     end else if(rready) rvalid<=0;
   end
 end
endmodule
