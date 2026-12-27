`timescale 1ns/1ps

module tb;
  localparam INPUTS = 'h20000, TIMES = 'h40000, EVENTS = 'h60000;
  localparam START = 4, STATUS = 8, COUNT = 12;

  reg clk = 0, dclk = 0, reset_n = 0;
  reg awvalid = 0, wvalid = 0, arvalid = 0;
  reg [31:0] data, addr, rdaddr;
  wire bvalid, rvalid;
  wire [31:0] rd;

  always #2 clk = !clk;
  always #10.417 dclk = !dclk;

  duet_bar bridge (
    .clk(clk), .core_clk(dclk), .reset_n(reset_n), .locked(reset_n),
    .awaddr(addr), .awvalid(awvalid), .wdata(data), .wstrb(4'hf),
    .wvalid(wvalid), .bready(1'b1), .bvalid(bvalid),
    .araddr(rdaddr), .arvalid(arvalid), .rready(1'b1), .rvalid(rvalid), .rdata(rd)
  );

  // One transaction at a time, with both write channels asserted together.
  task automatic put(input [31:0] address, value);
    @(negedge clk);
    addr = address;
    data = value;
    wvalid = 1;
    awvalid = 1;
    @(negedge clk);
    awvalid = 0;
    wvalid = 0;
    wait (bvalid);
    @(negedge clk);
  endtask

  task automatic fetch(input [31:0] address, output [31:0] value);
    @(negedge clk);
    rdaddr = address;
    arvalid = 1;
    @(negedge clk);
    arvalid = 0;
    wait (rvalid);
    value = rd;
    @(negedge clk);
  endtask

  integer stimulus, trace, count, i;
  reg [31:0] value, tick;
  initial begin
    repeat (15) @(negedge clk);
    reset_n = 1;
    repeat (80) @(negedge clk);
    stimulus = $fopen("uart.stim", "r");
    if (!stimulus) $fatal(1, "Missing UART stimulus");
    i = 0;
    while ($fscanf(stimulus, "%h", value) == 1) begin
      put(INPUTS + 4 * i, value);
      i = i + 1;
    end
    $fclose(stimulus);
    put(START, 1);
    wait (bridge.busy);
    wait (bridge.done);
    repeat (12) @(negedge clk);
    fetch(STATUS, value);
    if (value !== 26) $fatal(1, "Bad playback status %x", value);
    fetch(COUNT, count);
    trace = $fopen("uart.capture", "w");
    if (!trace) $fatal(1, "Cannot open trace");
    for (i = 0; i < count; i = i + 1) begin
      fetch(TIMES + 4 * i, tick);
      fetch(EVENTS + 4 * i, value);
      if (^value === 1'bx || ^tick === 1'bx) $fatal;
      $fdisplay(trace, "%0d %06x", tick, value[23:0]);
    end
    $fclose(trace);
    $finish;
  end
endmodule
