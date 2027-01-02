![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# RISC-V CPU, to be widened into a GPU

This project is a small RISC-V processor written in SystemVerilog. It is tested in simulation. The plan is to finish the CPU first and then widen it into a GPU.

## What works now

- **ALU.** Add, subtract, shifts, comparisons and logic operations.
- **Immediate extend.** Builds the I, S, B, U and J immediates.
- **Register file.** Two reads and one write. Register 0 always reads as 0.
- **Multicycle CPU.** Runs the register math, immediate math, `lui` and `auipc` instructions. It works with a fast memory and with a slow memory.

The CPU cannot do loads, stores, branches or jumps yet.

## Test results

```
PASS  alu: 10 checks
PASS  extend: 5 checks
PASS  regfile: 1 checks
PASS  first: 16 instructions, with fast and slow memory
PASS  arith: 1832 instructions, with fast and slow memory
5 of 5 tests passed
```

`first` is a program of 8 instructions in [sim/programs/first.S](sim/programs/first.S). `arith` is a longer program of 916 instructions that the test script generates. Each one runs twice, once with fast memory and once with slow memory, so the counts above are doubled. The tests compare what the CPU does against a Python model.

## Waveform

The start of `first` with slow memory. Each instruction steps through the states of the state machine. The CPU holds `mem_valid` high until the memory answers with `mem_ready`.

![Waveform of the CPU running the first program](docs/waveform.png)

## How to run the tests

You need Icarus Verilog, Python with cocotb, and the RISC-V GCC tools. GTKWave is needed to view waveforms.

```
cd sim
source ../.venv/bin/activate
python run.py alu extend regfile first arith
```

To save the signals and view them:

```
python run.py first --wave
gtkwave build/wave.vcd
```

## Chip layout

The CPU has not been laid out yet. The layout flow on GitHub currently builds a 4-bit adder in [src/project.sv](src/project.sv), which was a first trial of the flow from code to layout file. No chip has been manufactured.

## What is next

1. Loads and stores.
2. Branches and jumps.
3. The GPU.

## Credits

- The repository started from the [Tiny Tapeout](https://tinytapeout.com) project template.
- The test runner [sim/run.py](sim/run.py), the testbench [sim/tb_core.sv](sim/tb_core.sv) and the Python model [sim/model.py](sim/model.py) were supplied to the project.
- The multicycle design follows Harris and Harris, *Digital Design and Computer Architecture*.
