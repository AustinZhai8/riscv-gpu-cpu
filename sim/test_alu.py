import random

import cocotb
from cocotb.triggers import Timer

from model import alu

NAMES = {0b0000: "add", 0b0001: "sub", 0b0010: "and", 0b0011: "or",
         0b0100: "xor", 0b0101: "less than", 0b0110: "shift left",
         0b0111: "shift right", 0b1000: "shift right, keep sign",
         0b1001: "less than, unsigned"}
CORNERS = [0, 1, 2, 31, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]

async def check(dut, op):
    pairs = [(a, b) for a in CORNERS for b in CORNERS]
    pairs += [(random.getrandbits(32), random.getrandbits(32)) for _ in range(200)]
    for a, b in pairs:
        dut.a.value, dut.b.value, dut.op.value = a, b, op
        await Timer(1, unit="ns")
        want = alu(a, b, op)
        assert dut.y.value.is_resolvable, f"{NAMES[op]}: y is {dut.y.value}"
        got = int(dut.y.value)
        assert got == want, (f"{NAMES[op]} (op {op:04b}): a=0x{a:08x} b=0x{b:08x} "
                             f"gave 0x{got:08x}, expected 0x{want:08x}")


@cocotb.test()
@cocotb.parametrize(op=list(NAMES))
async def alu_op(dut, op):
    await check(dut, op)
