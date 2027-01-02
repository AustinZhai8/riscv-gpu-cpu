// The multicycle processor. Each instruction takes a few short steps.
module core #(
    parameter NREGS = 32,
    parameter RESET_PC = 0
) (
    input  logic        clk,
    input  logic        rst,

    // The memory port
    output logic        mem_valid,
    output logic        mem_we,
    output logic [3:0]  mem_be,
    output logic [31:0] mem_addr,
    output logic [31:0] mem_wdata,
    input  logic        mem_ready,
    input  logic [31:0] mem_rdata,

    // The report the tests read
    output logic        ret_valid,
    output logic [31:0] ret_pc,
    output logic [4:0]  ret_rd,
    output logic [31:0] ret_data
);

    // ---- Main FSM states ----
    typedef enum logic [3:0] {
        S_Fetch, S_Decode, S_ExecuteR, S_ExecuteI, S_ALUWB,     
        S_LUI, S_Special                                        
    } state_t;
    state_t state, nextstate;

    // ---- Registers that hold values between cycles ----
    logic [31:0] PC;      // address of the next instruction to fetch
    logic [31:0] OldPC;   // address of the current instruction
    logic [31:0] Instr;   // the current instruction
    logic [31:0] A, WriteData, ALUOut;   // rs1, rs2, last ALU result

    // ---- Control signals ----
    logic       PCWrite, IRWrite, RegWrite, PCUpdate;
    logic [1:0] ALUSrcA, ALUSrcB, ALUOp, ResultSrc;
    logic [2:0] ImmSrc;
    logic [3:0] ALUControl;

    // ---- The parts of the instruction ----
    logic [6:0] op;
    logic [2:0] funct3;
    logic [4:0] rd, rs1, rs2;
    always_comb begin
        op     = Instr[6:0];
        rd     = Instr[11:7];
        funct3 = Instr[14:12];
        rs1    = Instr[19:15];
        rs2    = Instr[24:20];
    end

    // ---- Instruction decoder: makes ImmSrc from the opcode ----
    always_comb begin
        case (op)
            7'b0110111, 7'b0010111: ImmSrc = 3'b100;   // U: lui, auipc
            default:    ImmSrc = 3'b000;               // I: everything else
        endcase
    end

    logic [31:0] ImmExt;
    extend u_extend (.Instr(Instr[31:7]), .ImmSrc(ImmSrc), .ImmExt(ImmExt));

    // ---- ALU decoder: makes ALUControl ----
    always_comb begin
        case (ALUOp)
            2'b00: ALUControl = 4'b0000;                  // add
            default:                                      // math: look at funct3
                case (funct3)
                    3'b000:  ALUControl = (op[5] && Instr[30]) ? 4'b0001 : 4'b0000;   // sub, add
                    3'b001:  ALUControl = 4'b0110;                        // sll
                    3'b010:  ALUControl = 4'b0101;                        // slt
                    3'b011:  ALUControl = 4'b1001;                        // sltu
                    3'b100:  ALUControl = 4'b0100;                        // xor
                    3'b101:  ALUControl = Instr[30] ? 4'b1000 : 4'b0111;  // sra, srl
                    3'b110:  ALUControl = 4'b0011;                        // or
                    default: ALUControl = 4'b0010;                        // and
                endcase
        endcase
    end

    // ---- The datapath: registers, two muxes, the ALU, the result mux ----
    logic [31:0] RD1, RD2, SrcA, SrcB, ALUResult, Result;
    logic        Zero;

    regfile #(.NREGS(NREGS)) u_regs (
        .clk(clk), .we(RegWrite),
        .rd(rd), .rs1(rs1), .rs2(rs2),
        .wdata(Result), .rdata1(RD1), .rdata2(RD2)
    );

    always_comb begin
        case (ALUSrcA)
            2'b00:   SrcA = PC;
            2'b01:   SrcA = OldPC;
            2'b10:   SrcA = A;
            default: SrcA = 32'd0;          // extra, for lui
        endcase
        case (ALUSrcB)
            2'b00:   SrcB = WriteData;
            2'b01:   SrcB = ImmExt;
            default: SrcB = 32'd4;
        endcase
    end

    alu u_alu (.a(SrcA), .b(SrcB), .op(ALUControl), .y(ALUResult), .Zero(Zero));

    always_comb begin
        case (ResultSrc)
            2'b00:   Result = ALUOut;
            default: Result = ALUResult;
        endcase
    end

    always_comb PCWrite = PCUpdate;

    // ---- Memory: one shared memory for instructions and data ----

    always_comb begin
        mem_valid = (state == S_Fetch);
        mem_addr  = PC;
    end

    assign mem_we    = 1'b0;          // nothing to write until session 4
    assign mem_wdata = 32'd0;
    assign mem_be    = 4'b1111;

    // ---- Main FSM, part 1: which state comes next ----
    always_comb begin
        nextstate = S_Fetch;            // after the last state, fetch again
        case (state)
            S_Fetch: if (mem_ready) nextstate = S_Decode;
                     else           nextstate = S_Fetch;
            S_Decode:
                case (op)
                    7'b0110011: nextstate = S_ExecuteR;              // R-type
                    7'b0010011: nextstate = S_ExecuteI;              // I-type math
                    7'b0110111: nextstate = S_LUI;                   // lui
                    7'b0010111: nextstate = S_ALUWB;                 // auipc
                    default:    nextstate = S_Special;
                endcase
            S_ExecuteR, S_ExecuteI, S_LUI: nextstate = S_ALUWB;
            default: nextstate = S_Fetch;
        endcase
    end

    // ---- Main FSM, part 2: the control signals for each state ----
    // Any signal not listed for a state is 0.
    always_comb begin
        ALUSrcA   = 2'b00;
        ALUSrcB   = 2'b00;
        ALUOp     = 2'b00;
        ResultSrc = 2'b00;
        IRWrite   = 1'b0;
        PCUpdate  = 1'b0;
        RegWrite  = 1'b0;
        case (state)
            S_Fetch: begin
                ALUSrcB   = 2'b10;          // PC + 4
                ResultSrc = 2'b10;
                IRWrite   = mem_ready;      // wait until memory answers
                PCUpdate  = mem_ready;
            end
            S_Decode: begin                 // OldPC + imm, early
                ALUSrcA = 2'b01;
                ALUSrcB = 2'b01;
            end
            S_ExecuteR: begin
                ALUSrcA = 2'b10;
                ALUOp   = 2'b10;
            end
            S_ExecuteI: begin
                ALUSrcA = 2'b10;
                ALUSrcB = 2'b01;
                ALUOp   = 2'b10;
            end
            S_ALUWB: RegWrite = 1'b1;
            S_LUI: begin                    // 0 + imm
                ALUSrcA = 2'b11;
                ALUSrcB = 2'b01;
            end
            default: ;
        endcase
    end

    logic finish;      // 1 on the last cycle of an instruction
    always_comb begin
        finish = (state == S_ALUWB) || (state == S_Special);
    end

    // ---- The clocked part: everything that remembers ----
    always_ff @(posedge clk) begin
        if (rst) begin
            state     <= S_Fetch;
            PC        <= RESET_PC;
            ret_valid <= 1'b0;
        end else begin
            state <= nextstate;

            if (PCWrite) PC <= {Result[31:1], 1'b0};
            if (IRWrite) begin
                Instr <= mem_rdata;
                OldPC <= PC;
            end

            A         <= RD1;
            WriteData <= RD2;
            ALUOut    <= ALUResult;

            ret_valid <= finish;
            if (finish) begin
                ret_pc   <= OldPC;
                ret_rd   <= RegWrite ? rd : 5'd0;
                ret_data <= Result;
            end
        end
    end
endmodule