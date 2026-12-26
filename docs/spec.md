# Processor spec

## 1. Steps of one instruction
1. FETCH: read the instruction from memory. Waits until memory replies.
2. EXECUTE: decode it and run the ALU. One cycle.
3. MEMORY: loads and stores only. One turn for each lane.
4. WRITEBACK: loads and stores only. One cycle.

If memory replies at once, a normal CPU instruction takes 2 cycles
and a load or store takes 4.

## 2. Instructions that skip a step
Everything except loads and stores skips MEMORY and WRITEBACK.

## 3. Start address
After reset the CPU starts at address 0.

## 4. Talking to memory
The CPU raises mem_valid and gives the address. For a store it also
gives the data and which bytes to change. It waits until mem_ready
is 1. For a load, it takes the data in that same cycle.

## 5. Unsupported instructions
The CPU ignores it and moves on to the next instruction.

## 6. Own parts and shared parts
The CPU and GPU each have their own program counter, decoder, control,
registers and ALU. The GPU has one set of registers and one ALU per
lane, and its lanes share a program counter and decoder.
Both share one memory and take turns when they want it together.
The GPU is designed for up to 4 lanes. The planned layout uses 2.

## 7. Starting the GPU
The CPU writes the address of the GPU program to 0x40000000. To wait,
it reads 0x40000004. Memory holds the reply until the GPU has run its
done instruction. The value read is 1 if the GPU hit an error.
