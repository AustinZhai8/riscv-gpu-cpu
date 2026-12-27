// Runs one program on the core and prints everything it does.
`timescale 1ns/1ps
`ifndef LANES
`define LANES 1
`endif
module tb_core;
  localparam LANES = `LANES;
  localparam WORDS = 16384;
  logic clk = 0, rst = 1;
  wire mem_valid, mem_we, ret_valid;
  wire [3:0] mem_be;
  wire [31:0] mem_addr, mem_wdata, ret_pc;
  wire [4:0] ret_rd;
  wire [LANES-1:0] ret_mask;
  wire [32*LANES-1:0] ret_data;
  logic [31:0] mem [0:WORDS-1];
  wire [13:0] index = mem_addr[15:2];

  // Memory answers after "delay" extra cycles, 0 to 3, to test the handshake.
  logic [1:0] delay = 0;
  wire mem_ready = mem_valid && delay == 0;
  wire [31:0] mem_rdata = mem_ready ? mem[index] : 32'hxxxxxxxx;

`ifdef GPU
  logic start = 0;
  wire busy, error;
  core #(.LANES(LANES), .GPU(1), .NREGS(`NREGS), .RESET_PC(`RESET_PC)) dut (
    .start(start), .start_pc(32'd0), .busy(busy), .error(error),
    .ret_mask(ret_mask),
`else
  assign ret_mask = 1'b1;
  core #(.NREGS(`NREGS), .RESET_PC(`RESET_PC)) dut (
`endif
    .clk(clk), .rst(rst),
    .mem_valid(mem_valid), .mem_we(mem_we), .mem_be(mem_be),
    .mem_addr(mem_addr), .mem_wdata(mem_wdata),
    .mem_ready(mem_ready), .mem_rdata(mem_rdata),
    .ret_valid(ret_valid), .ret_pc(ret_pc), .ret_rd(ret_rd), .ret_data(ret_data));

  always #5 clk = ~clk;

  integer cycles = 0, seen = 0, want, slow, seed, b;
  logic [1023:0] hex, vcd;
  initial begin
    b = $value$plusargs("hex=%s", hex);
    if (!$value$plusargs("want=%d", want)) want = 1000;
    if (!$value$plusargs("slow=%d", slow)) slow = 0;
    if (!$value$plusargs("seed=%d", seed)) seed = 1;
    if ($value$plusargs("vcd=%s", vcd)) begin
      $dumpfile(vcd);
      $dumpvars(0, tb_core);
    end
    $readmemh(hex, mem);
    repeat (3) @(negedge clk);
    rst = 0;
`ifdef GPU
    start = 1;
    @(negedge clk) start = 0;
`endif
  end

  always @(posedge clk) if (!rst) begin
    cycles = cycles + 1;
    if (mem_valid) begin
      if (delay != 0) delay <= delay - 1;
      else begin
        if (slow != 0) delay <= $random(seed);
        if (mem_we) begin
          for (b = 0; b < 4; b = b + 1)
            if (mem_be[b]) mem[index][8*b +: 8] <= mem_wdata[8*b +: 8];
          $display("S %h %b %h", mem_addr, mem_be, mem_wdata);
        end
      end
    end
  end

  // Read the report just after the clock edge, once the outputs have settled.
  always @(negedge clk) if (!rst) begin
    if (ret_valid === 1'b1) begin
      $display("I %h %b %d %h", ret_pc, ret_mask, ret_rd, ret_data);
      seen = seen + 1;
    end
`ifdef GPU
    if (error === 1'b1) begin
      $display("E error");
      $display("C %0d", cycles);
      $finish;
    end
`endif
    if (seen >= want) begin
      $display("C %0d", cycles);
      $finish;
    end
    if (cycles > 40 * want + 2000) begin
      $display("T timeout");
      $finish;
    end
  end
endmodule
