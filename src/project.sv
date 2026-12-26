`default_nettype none

module tt_um_austinzhai8_adder (
    input  logic [7:0] ui_in,
    output logic [7:0] uo_out,
    input  logic [7:0] uio_in,
    output logic [7:0] uio_out,
    output logic [7:0] uio_oe,
    input  logic       ena,
    input  logic       clk,
    input  logic       rst_n
);

  logic [4:0] sum;
  logic       _unused;

  always_comb begin
    sum     = ui_in[3:0] + ui_in[7:4];
    uo_out  = {3'b0, sum};
    uio_out = 8'b0;
    uio_oe  = 8'b0;
    _unused = &{ena, clk, rst_n, uio_in};
  end

endmodule
