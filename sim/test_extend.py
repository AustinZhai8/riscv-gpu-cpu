import random

import cocotb
from cocotb.triggers import Timer

from model import immediate

KINDS = {"I": [0x13, 0x03, 0x67], "S": [0x23], "B": [0x63], "U": [0x37, 0x17],
         "J": [0x6F]}
IMMSRC = {"I": 0b000, "S": 0b001, "B": 0b010, "J": 0b011, "U": 0b100}

@cocotb.test()
@cocotb.parametrize(kind=list(KINDS))
async def imm_format(dut, kind):
    for _ in range(300):
        instr = (random.getrandbits(25) << 7) | random.choice(KINDS[kind])
        dut.Instr.value = instr >> 7            # bits 31:7
        dut.ImmSrc.value = IMMSRC[kind]
        await Timer(1, unit="ns")
        want = immediate(instr)
        assert dut.ImmExt.value.is_resolvable, f"ImmExt is {dut.ImmExt.value}"
        got = int(dut.ImmExt.value)
        assert got == want, (f"{kind} format, instr 0x{instr:08x}: "
                             f"gave 0x{got:08x}, expected 0x{want:08x}")