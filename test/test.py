import cocotb
from cocotb.triggers import Timer


@cocotb.test()
async def adds_every_pair(dut):
    """Try all 256 pairs of 4-bit numbers and compare with Python."""
    dut.ena.value = 1
    dut.clk.value = 0
    dut.rst_n.value = 1
    dut.uio_in.value = 0

    pairs = [(9, 8)] + [(a, b) for a in range(16) for b in range(16)]
    for a, b in pairs:
        dut.ui_in.value = (b << 4) | a
        await Timer(20, unit="ns")
        got = int(dut.uo_out.value)
        assert got == a + b, f"{a} + {b} gave {got}, expected {a + b}"
