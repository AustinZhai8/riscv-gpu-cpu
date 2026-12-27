"""A small, slow, easy-to-read Python version of the processor.

It runs one program on 1 to 4 lanes and returns what should happen, step by
step. The tests compare your hardware with this list.
"""

M32 = 0xFFFFFFFF
NAMES = {0x37: "lui", 0x17: "auipc", 0x6F: "jal", 0x67: "jalr", 0x0B: "gpu"}


class ProgramError(Exception):
    """The program did something the design does not support."""


def signed(value, bits=32):
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


def immediate(instr):
    """The constant stored inside an instruction, as a 32-bit value."""
    op = instr & 0x7F
    if op == 0x23:  # stores
        imm = signed(((instr >> 25) << 5) | ((instr >> 7) & 31), 12)
    elif op == 0x63:  # branches
        imm = signed(
            ((instr >> 31) << 12) | (((instr >> 7) & 1) << 11)
            | (((instr >> 25) & 63) << 5) | (((instr >> 8) & 15) << 1), 13)
    elif op in (0x37, 0x17):  # lui, auipc
        imm = instr & 0xFFFFF000
    elif op == 0x6F:  # jal
        imm = signed(
            ((instr >> 31) << 20) | (((instr >> 12) & 255) << 12)
            | (((instr >> 20) & 1) << 11) | (((instr >> 21) & 1023) << 1), 21)
    else:
        imm = signed(instr >> 20, 12)
    return imm & M32


def alu_code(f3, variant):
    """The ALU decoder. variant is instr[30], which picks sub and sra."""
    if f3 == 0:
        return 0b0001 if variant else 0b0000
    if f3 == 5:
        return 0b1000 if variant else 0b0111
    return {1: 0b0110, 2: 0b0101, 3: 0b1001, 4: 0b0100, 6: 0b0011, 7: 0b0010}[f3]


def alu(a, b, op):
    """op is the same 4-bit code the hardware ALU gets."""
    shift = b & 31
    results = {
        0b0000: a + b, 0b0001: a - b, 0b0010: a & b, 0b0011: a | b,
        0b0100: a ^ b, 0b0101: int(signed(a) < signed(b)),
        0b0110: a << shift, 0b0111: a >> shift, 0b1000: signed(a) >> shift,
        0b1001: int(a < b),
    }
    return results[op] & M32


class Model:
    def __init__(self, memory, pc=0, lanes=1, gpu=False):
        self.mem = memory  # bytearray
        self.pc = pc
        self.lanes = lanes
        self.gpu = gpu
        self.regs = [[0] * 32 for _ in range(lanes)]
        self.on = [True] * lanes
        self.other = [False] * lanes
        self.in_split = False
        self.events = []
        self.stopped = False
        self.error = False

    def _index(self, addr):
        return addr % len(self.mem)

    def _word(self, addr):
        i = self._index(addr & ~3)
        return int.from_bytes(self.mem[i:i + 4], "little")

    def step(self):
        """Run one instruction and record what it changed."""
        pc, instr = self.pc, self._word(self.pc)
        op, rd = instr & 0x7F, (instr >> 7) & 31
        f3, rs1, rs2 = (instr >> 12) & 7, (instr >> 15) & 31, (instr >> 20) & 31
        imm = immediate(instr)
        active = [i for i in range(self.lanes) if self.on[i]]
        x = [self.regs[i][rs1] for i in range(self.lanes)]
        y = [self.regs[i][rs2] for i in range(self.lanes)]
        result, next_pc, mask = None, pc + 4, list(self.on)

        if op == 0x37:
            result = [imm] * self.lanes
        elif op == 0x17:
            result = [pc + imm] * self.lanes
        elif op == 0x6F:
            result, next_pc = [pc + 4] * self.lanes, pc + imm
        elif op == 0x67:
            targets = {(x[i] + imm) & M32 for i in active}
            if len(targets) > 1:
                return self._fail()
            result = [pc + 4] * self.lanes
            next_pc = targets.pop() & ~1 if targets else pc + 4
        elif op == 0x63:
            taken = set()
            for i in active:
                a, b = x[i], y[i]
                test = {0: a == b, 1: a != b, 4: signed(a) < signed(b),
                        5: signed(a) >= signed(b), 6: a < b, 7: a >= b}[f3]
                taken.add(test)
            if len(taken) > 1:
                return self._fail()
            if taken == {True}:
                next_pc = pc + imm
        elif op == 0x03:
            result = [0] * self.lanes
            for i in active:
                addr = (x[i] + imm) & M32
                size = 1 << (f3 & 3)
                if addr % size:
                    raise ProgramError(f"load from {addr:#x} is not aligned")
                word = self._word(addr) >> (8 * (addr & 3))
                value = word & ((1 << (8 * size)) - 1)
                result[i] = value if f3 & 4 else signed(value, 8 * size) & M32
        elif op == 0x23:
            for i in active:
                addr = (x[i] + imm) & M32
                size = 1 << f3
                if addr % size:
                    raise ProgramError(f"store to {addr:#x} is not aligned")
                data = y[i] & ((1 << (8 * size)) - 1)
                at = self._index(addr)
                self.mem[at:at + size] = data.to_bytes(size, "little")
                self.events.append(("store", pc, addr, size, data))
        elif op == 0x13:
            variant = (instr >> 30) & 1 if f3 == 5 else 0
            result = [alu(a, imm, alu_code(f3, variant)) for a in x]
        elif op == 0x33:
            variant = (instr >> 30) & 1
            result = [alu(a, b, alu_code(f3, variant)) for a, b in zip(x, y)]
        elif op == 0x0B and self.gpu:
            if f3 == 0:
                result = list(range(self.lanes))
            elif f3 == 1:
                if self.in_split:
                    return self._fail()
                self.other = [on and not v for on, v in zip(self.on, x)]
                self.on = [bool(on and v) for on, v in zip(self.on, x)]
                self.in_split = True
            elif f3 == 2:
                self.on, self.other = self.other, self.on
            elif f3 == 3:
                self.on, self.in_split = [True] * self.lanes, False
            elif f3 == 4:
                self.stopped = True
        else:
            raise ProgramError(f"unknown instruction {instr:08x} at {pc:#x}")

        changes = {}
        if result is not None and rd:
            for i in active:
                self.regs[i][rd] = result[i] & M32
                changes[i] = result[i] & M32
        self.events.append(("instr", pc, tuple(mask), rd if changes else 0, changes))
        if next_pc & M32 == pc:
            self.stopped = True  # "j ." means the program is finished
        self.pc = next_pc & M32
        return None

    def _fail(self):
        self.error = self.stopped = True

    def run(self, end=None, limit=200000):
        for _ in range(limit):
            if self.stopped or self.pc == end:
                return self.events
            self.step()
        raise ProgramError("the program never finished")
