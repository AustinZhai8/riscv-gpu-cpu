## How it works

This design adds two 4-bit numbers. The first number goes in on
ui[3:0] and the second on ui[7:4]. The 5-bit sum comes out on
uo[4:0]. The logic is combinational, so it does not use the clock.

## How to test

Set the two numbers on the input pins and read the sum on the
outputs. For example, a = 9 and b = 8 should give 17.

## External hardware

None
