// The registers: small storage slots inside the processor.
module regfile #(
    parameter NREGS = 32
) (
    input  logic        clk,
    input  logic        we,
    input  logic [4:0]  rd,
    input  logic [4:0]  rs1,
    input  logic [4:0]  rs2,
    input  logic [31:0] wdata,
    output logic [31:0] rdata1,
    output logic [31:0] rdata2
);

    localparam BITS = $clog2(NREGS);   // 5 bits for 32 registers, 4 for 16

    logic [31:0] regs [NREGS];

    // Keep only the bits of each register number that count.
    logic [BITS-1:0] w, r1, r2;

    always_comb begin
        w  = rd[BITS-1:0];
        r1 = rs1[BITS-1:0];
        r2 = rs2[BITS-1:0];

        // Reading has no clock delay. Register 0 always reads as 0.
        rdata1 = (r1 == 0) ? 32'd0 : regs[r1];
        rdata2 = (r2 == 0) ? 32'd0 : regs[r2];
    end

    // Writing happens on the clock edge.
    always_ff @(posedge clk) begin
        if (we && w != 0)
            regs[w] <= wdata;
    end
endmodule