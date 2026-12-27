`timescale 1ns/1ps
module tb;
 reg clk=0, dclk=0, reset_n=0,awvalid=0, wvalid=0,arvalid=0;
 reg [31:0] data, addr,rdaddr;
 wire awready,wready,arready,bvalid,rvalid;
 wire [31:0] rd;
 always #2 clk=!clk;
 always #10.417 dclk=!dclk;
 duet_bar b(.clk(clk),.core_clk(dclk),.reset_n(reset_n),.locked(reset_n),
 .awaddr(addr),.awvalid(awvalid),.awready(awready),.wdata(data),.wstrb(4'hf),.wvalid(wvalid),.wready(wready),.bready(1'b1),.bvalid(bvalid),
 .araddr(rdaddr),.arvalid(arvalid),.arready(arready),.rready(1'b1),.rvalid(rvalid),.rdata(rd));
 task automatic put(input [31:0] a,v);
  begin
    @(negedge clk); addr=a;data=v;wvalid=1;awvalid=1;
    @(negedge clk);awvalid=0;wvalid=0;
    wait(bvalid===1);@(negedge clk);
  end
 endtask
 task automatic fetch(input [31:0] a,output [31:0] val);
  begin
   @(negedge clk);rdaddr=a;arvalid=1;
   @(negedge clk);arvalid=0;
   wait(rvalid===1);val=rd;@(negedge clk);
  end
 endtask
 string src;
 integer f,g,n,m,i,k;
 reg [31:0] x,y,v,t,first;
 initial begin
  repeat(15)@(negedge clk);reset_n=1;repeat(80)@(negedge clk);
  if(!$value$plusargs("SRC=%s",src))$fatal;
  f=$fopen({src,".stim"},"r");if(!$test$plusargs("RECORD")) g=$fopen({src,".expect"},"r");
  n=0;
  while($fscanf(f,"%h",x)==1)begin put('h20000+4*n,x);n=n+1; end
  put(4,1);
  wait(b.busy);wait(b.done);
  repeat(12)@(negedge clk);
  fetch(8,x); if(x!==26)$fatal(1,"bad status %x",x);
  fetch(12,m);fetch(16,k);
  if($test$plusargs("RECORD")) begin
   g=$fopen({src,".expect"},"w");
   for(i=0;i<m;i=i+1)begin
    fetch('h40000+i*4,x);fetch('h60000+i*4,y);
    if (^y===1'bx || ^x===1'bx) $fatal;
    $fdisplay(g,"%0d %06x",x,y[23:0]);
   end
   $fclose(g);$finish;
  end
  i=0;
  while($fscanf(g,"%d %h",t,v)==2)begin
   fetch('h40000+i*4,x);fetch('h60000+i*4,y);
   if(x!==t || y!==v)$fatal(1,"%s event %d expected %d %x got %d %x",src,i,t,v,x,y);
   i=i+1;
  end
  if(i!=m)$fatal;
  $display("PASS %s clocks=%0d vectors=%0d events=%0d",src,k,n,i);
  $finish;
 end
endmodule
