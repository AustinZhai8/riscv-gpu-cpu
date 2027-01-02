import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer


@cocotb.test()
async def reads_and_writes(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    saved = {0: 0}
    dut.we.value = 0
    await FallingEdge(dut.clk)
    
    for step in range(600):
        rd = step if step < 32 else random.randrange(32)
        we = 1 if step < 32 else random.randrange(2)
        value = random.getrandbits(32)
        dut.rd.value, dut.we.value, dut.wdata.value = rd, we, value
        r1, r2 = random.choice(list(saved)), random.choice(list(saved))
        dut.rs1.value, dut.rs2.value = r1, r2
        await Timer(1, unit="ns")
        for port, reg in ((dut.rdata1, r1), (dut.rdata2, r2)):
            assert port.value.is_resolvable, f"x{reg} reads as {port.value}"
            got = int(port.value)
            assert got == saved[reg], (f"x{reg} reads 0x{got:08x}, "
                                       f"expected 0x{saved[reg]:08x}")
        await FallingEdge(dut.clk)
        if we and rd:
            saved[rd] = value