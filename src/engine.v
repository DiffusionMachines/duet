// SPDX-License-Identifier: Apache-2.0
`default_nettype none
// Byte FIFO. Pre-edge flags qualify each action. No combinational bypass.
module pe_queue #(parameter W=3) (
 input wire clk, clear, put, take,
 input wire [7:0] data,
 output wire [7:0] head,
 output wire valid, space
);
 reg [7:0] mem[0:(1<<W)-1];
 reg [W:0] rd,wr;
 assign valid = wr!=rd;
 assign space = wr!={~rd[W],rd[W-1:0]};
 assign head = valid ? mem[rd[W-1:0]] : 8'd0;
 always @(posedge clk) begin
   if(clear) begin rd<=0; wr<=0; end
   else begin
     if(put && space) begin mem[wr[W-1:0]]<=data; wr<=wr+1'b1; end
     if(take && valid) rd<=rd+1'b1;
   end
 end
endmodule

// Two program pages. Each instruction occupies fetch and execute clocks.
// Input signals have already crossed two system-clock registers.
module pe_bank #(parameter TW=3, RW=3) (
 input wire clk, reset, clear, load, loadpage, mode_we, limit_we, start, startpage,
 input wire [5:0] addr,
 input wire [15:0] arg,
 input wire [3:0] pins,
 input wire tx_put,rx_take,
 input wire [7:0] tx_data,
 output wire [7:0] rx_data,
 output wire [3:0] drive,oe,
 output wire [15:0] status,
 output wire tx_space,rx_valid,
 output reg running,done,fault,
 output wire [1:0] page_valid
);

 reg [6:0] len0,len1;
 assign page_valid = {|len1, |len0};
 reg page,exec;
 reg [5:0] pc;
 wire [15:0] ins;
 reg [7:0] osr,isr,count,result;
 reg [3:0] data,en,od;
 reg [15:0] timer,limit;
 reg [1:0] ev_pin,sel_pin;
 reg edge_en,guard,old_level,pending,pol,armed;
 reg [3:0] pending_data,saved;
 wire selected=!guard || !pins[sel_pin];
 wire event_level=pins[ev_pin];
 wire changed=event_level!=old_level;
 wire [6:0] length=page?len1:len0;
 wire [3:0] op=ins[15:12];
 wire [3:0] mask=ins[7:4];
 wire [1:0] idx=ins[2:1];
 wire last=ins[0];
 wire [3:0] src=ins[3]?saved:pins;
 wire tx_valid,rx_space;
 wire [7:0] tx_head;
 wire step=running && exec && selected && {1'b0,pc}<length;
 wire pop=step && ins==16'h5000 && tx_valid;
 wire push=step && ins==16'h6000 && rx_space;
 pe_queue #(TW) tx(clk,reset||clear,tx_put,pop,tx_data,tx_head,tx_valid,tx_space);
 pe_queue #(RW) rx(clk,reset||clear,push,rx_take,isr,rx_data,rx_valid,rx_space);
 assign status={running,done,fault,tx_space,rx_valid,tx_valid,rx_space,page,result};
 assign oe=(selected && !reset && !fault) ? en & ~(data & od) : 4'b0;
 assign drive=data & oe;
 wire edge_wait=op==10 && ins[3];
 wire got=pending || (armed && changed);
 wire match_level=edge_wait ? (got && (pending?pol:event_level)==last) : pins[idx]==last;
 wire consume=step && edge_wait && match_level;
 wire park_ready=ins[3] ? (ins[2]?rx_space:tx_valid) : pins[ins[1:0]]==ins[2];
 wire [6:0] fill_len=loadpage?len1:len0;
 wire valid_word=(op==0 || op==1) ? ins[11:8]==0 :
    (op==2 || op==4 || op==10 || op==13) ? ins[11:4]==0 :
    (op==3) ? ins[11:3]==0 :
    (op==5 || op==6) ? ins[11:0]==0 :
    (op==7) ? ins[11:8]==0 && ins[7:0]!=0 :
    (op==8 || op==12) ? ins[11:6]==0 :
    (op==9) ? ins[11:9]==0 :
    (op==11) && ins[11:0]!=0;
 task fail;
    input [7:0] reason;
    begin running<=0; fault<=1; done<=1; result<=reason; en<=0; end
 endtask
 wire writemem=load && !running && {1'b0,addr}==fill_len;
 wire fetch=running && !exec;
`ifdef DUET_FPGA
 // FPGA replaces the IHP hard macro with an inferred synchronous memory.
 // A single fetch or write per cycle. Output holds when read is disabled.
 (* ram_style="block" *) reg [15:0] fpga_code[0:127];
 reg [15:0] fpga_ins;
 always @(posedge clk) begin
    if(writemem) fpga_code[{loadpage,addr}]<=arg;
    else if(fetch) fpga_ins<=fpga_code[{page,pc}];
 end
 assign ins=fpga_ins;
`else
 RM_IHPSG13_1P_256x16_c2_bm_bist program_store (
   .A_CLK(clk), .A_MEN(writemem || fetch), .A_WEN(writemem), .A_REN(fetch),
   .A_ADDR({1'b0, writemem?{loadpage,addr}:{page,pc}}), .A_DIN(arg), .A_DOUT(ins),
   .A_DLY(1'b1), .A_BM(16'hffff),
   .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0),
   .A_BIST_REN(1'b0), .A_BIST_DIN(16'b0), .A_BIST_BM(16'b0), .A_BIST_ADDR(8'b0)
 );
`endif
 always @(posedge clk) begin
   if(reset || clear) begin
     running<=0; done<=0; fault<=0; len0<=0; len1<=0; page<=0; exec<=0;
     en<=0; data<=0; od<=0; limit<=16'd60000; timer<=0;
     pc<=0; osr<=0; isr<=0; count<=0; result<=0;
     guard<=0; edge_en<=0; ev_pin<=0; sel_pin<=0; pending<=0; old_level<=0;
     pol<=0; pending_data<=0; saved<=0; armed<=0;
   end else if(!running) begin
     if(load) begin
        if({1'b0,addr}!=fill_len) fail(8'he1);
        else if(loadpage) len1<=len1+1'b1;
        else len0<=len0+1'b1;
     end
     if(mode_we) begin
        en<=0; od<=arg[3:0]; ev_pin<=arg[5:4]; edge_en<=arg[6];
        sel_pin<=arg[8:7]; guard<=arg[9];
     end
     if(limit_we) limit<=arg==0 ? 16'd1 : arg;
     if(start && !fault) begin
        if((startpage?len1:len0)==0) fail(8'he2);
        else begin
          page<=startpage; running<=1; done<=0; exec<=0; pc<=0; result<=0;
          timer<=0; osr<=0; isr<=0; count<=0; pending<=0; armed<=0; saved<=0;
        end
     end
   end else if(!selected) begin
     // A guard high disarms and rewinds the current target byte, keeping FIFOs.
     en<=0; pc<=0; exec<=0; timer<=0; pending<=0; armed<=0; isr<=0; count<=0;
   end else begin
     exec<=!exec;
     old_level<=event_level; armed<=edge_en;
     if(consume) begin
       saved<=pending?pending_data:pins;
       pending<=0;
     end
     if(armed && changed && (!consume || pending)) begin
       pending<=1; pending_data<=pins; pol<=event_level;
     end
     if(exec) begin
       pc<=pc+1'b1;
       if({1'b0,pc}>=length || !valid_word) fail(8'he3);
       else case(op)
         0: begin running<=0; done<=1; result<=ins[7:0]; end
         1: begin en<=en|mask; data<=(data&~mask)|(ins[3:0]&mask); end
         2: en<=en&~ins[3:0];
         3: begin
            en[idx]<=1;
            data[idx]<=last?osr[0]:osr[7];
            osr<=last?{1'b0,osr[7:1]}:{osr[6:0],1'b0};
         end
         4: isr<=last?{src[idx],isr[7:1]}:{isr[6:0],src[idx]};
         5: if(tx_valid) osr<=tx_head; else fail(8'he4);
         6: if(rx_space) isr<=0; else fail(8'he5);
         7: count<=ins[7:0];
         8: begin
            if(count==0) fail(8'he6);
            else begin count<=count-1'b1; if(count!=1) pc<=ins[5:0]; end
         end
         9: if(pins[ins[8:7]]==ins[6]) pc<=ins[5:0];
         10: begin
            if(edge_wait && (!edge_en || ev_pin!=idx || (got && !match_level))) fail(8'he7);
            else if(match_level) timer<=0;
            else if(timer+16'd1>=limit) fail(8'he8);
            else begin timer<=timer+1'b1; pc<=pc; end
         end
         11: if(timer+16'd1=={4'b0,ins[11:0]}) timer<=0;
             else begin timer<=timer+1'b1; pc<=pc; end
         12: pc<=ins[5:0];
         13: if(!park_ready) pc<=pc;
         default: fail(8'he3);
       endcase
       // The last slot must end, branch or stall; never wrap an invalid fetch.
       if(pc==63 && (op==1 || op==2 || op==3 || op==4 || op==5 || op==6 ||
           op==7 || (op==8 && count==1) || (op==9 && pins[ins[8:7]]!=ins[6]) ||
           (op==10 && match_level) || (op==11 && timer+16'd1=={4'b0,ins[11:0]}) ||
           (op==13 && park_ready))) fail(8'he3);
     end
     if(armed && changed && pending && !consume) fail(8'he9);
   end
 end
endmodule
