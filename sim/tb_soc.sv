// Loads a program through the loader pins, runs the whole chip, saves memory.
`timescale 1ns/1ps
module tb_soc;
  localparam BYTES = 4 * `MEM_WORDS;
  logic clk = 0, rst = 1, load_en = 1, load_valid = 0;
  logic [7:0] load_byte = 0;
  wire [7:0] out_pins;
  wire finished;
  logic [7:0] image [0:BYTES-1];

`ifdef GPU_LANES
  soc #(.GPU_LANES(`GPU_LANES), .NREGS(16), .MEM_WORDS(`MEM_WORDS)) dut (
`else
  soc #(.NREGS(16), .MEM_WORDS(`MEM_WORDS)) dut (
`endif
    .clk(clk), .rst(rst), .load_en(load_en), .load_valid(load_valid),
    .load_byte(load_byte), .out_pins(out_pins), .finished(finished));

  always #5 clk = ~clk;

  integer i, cycles = 0, limit;
  logic [1023:0] hex, dump, vcd;
  initial begin
    i = $value$plusargs("hex=%s", hex);
    i = $value$plusargs("dump=%s", dump);
    if (!$value$plusargs("limit=%d", limit)) limit = 20000;
    if ($value$plusargs("vcd=%s", vcd)) begin
      $dumpfile(vcd);
      $dumpvars(0, tb_soc);
    end
    $readmemh(hex, image);
    repeat (3) @(negedge clk);
    rst = 0;
    for (i = 0; i < BYTES; i = i + 1) begin
      load_valid = 1;
      load_byte = image[i];
      @(negedge clk);
    end
    load_valid = 0;
    @(negedge clk) load_en = 0;
    while (finished !== 1'b1 && cycles < limit) begin
      @(negedge clk);
      cycles = cycles + 1;
    end
    $display("DONE finished=%b out=%h cycles=%0d", finished, out_pins, cycles);
    $writememh(dump, dut.u_ram.mem);
    $finish;
  end
endmodule
