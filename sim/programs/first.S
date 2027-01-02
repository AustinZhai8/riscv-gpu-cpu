// Session 3: adds the numbers 5 and 7, then doubles the answer.
  addi x5, x0, 5
  addi x6, x0, 7
  add  x7, x5, x6      // 12
  slli x7, x7, 1       // 24
  lui  x8, 0x12345
  addi x8, x8, 0x678   // 0x12345678
  sub  x9, x8, x7
  xor  x10, x9, x8