.text
.globl _start
_start:
    ldr x0, [sp]
    cmp x0, #1
    b.eq 1f
    hlt #0x7a11
    b 2f
1:
    hlt #0x7a12
2:
    mov x0, #0
    mov x8, #93
    svc #0
