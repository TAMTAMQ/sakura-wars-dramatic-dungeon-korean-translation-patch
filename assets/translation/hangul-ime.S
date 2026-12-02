.syntax unified
.cpu arm946e-s
.section .text.gates,"ax",%progbits
.thumb
.macro gate name, function, key=0
.global \name
.type \name,%function
.thumb_func
\name:
  push {r0-r3,r5-r7,lr}
  .if \key
    ldrh r1,[r0]
    ldrh r2,[r0,#2]
  .endif
  movs r0,r4
  blx \function
  pop {r0-r3,r5-r7,pc}
.size \name,.-\name
.endm
gate insert_gate,ime_insert,1
gate erase_gate,ime_backspace
gate page_gate,ime_page
.global glyph_gate
.type glyph_gate,%function
.thumb_func
glyph_gate:
  push {r1-r7,lr}
  blx ime_glyph
  pop {r1-r7,pc}
.size glyph_gate,.-glyph_gate
.global tick_gate
.type tick_gate,%function
.thumb_func
tick_gate:
  push {r1-r3,lr}
  ldr r3,=0x02000e45
  blx r3
  push {r0,r4}
  movs r0,r4
  blx ime_tick
  pop {r0,r4}
  pop {r1-r3,pc}
.size tick_gate,.-tick_gate
.global reset_gate
.type reset_gate,%function
.thumb_func
reset_gate:
  push {r2-r3,lr}
  sub sp,sp,#4
  blx ime_reset
  add sp,sp,#4
  pop {r2-r3}
  pop {r0}
  mov lr,r0
  movs r0,r4
  movs r1,#0
  bx lr
.size reset_gate,.-reset_gate
.ltorg
