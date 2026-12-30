.text
.p2align 4
.globl mb_integer
mb_integer:
    mov x2, #17
    mov x3, #251
1:
    madd x2, x2, x3, x0
    eor x2, x2, x2, lsr #23
    subs x0, x0, #1
    b.ne 1b
    mov x0, x2
    ret

.globl mb_branch
mb_branch:
    mov x2, #17
    mov x3, #0
1:
    eor x2, x2, x2, lsl #13
    eor x2, x2, x2, lsr #7
    eor x2, x2, x2, lsl #17
    tbz x2, #21, 2f
    add x3, x3, x0
2:
    subs x0, x0, #1
    b.ne 1b
    mov x0, x3
    ret

.globl mb_load
mb_load:
    mov w2, #0
1:
    ldr w2, [x1, w2, uxtw #2]
    subs x0, x0, #1
    b.ne 1b
    mov w0, w2
    ret

.globl mb_fp64
mb_fp64:
    fmov d0, #1.0
    fmov d1, #1.5
    fmov d2, #0.5
1:
    fmadd d0, d1, d2, d0
    fmadd d0, d1, d2, d0
    subs x0, x0, #1
    b.ne 1b
    fcvtzu x0, d0
    ret

.globl mb_neon
mb_neon:
    movi v0.4s, #1
    movi v1.4s, #3
    movi v2.4s, #7
    movi v3.4s, #11
1:
    add v0.4s, v0.4s, v1.4s
    eor v2.16b, v2.16b, v3.16b
    add v1.4s, v1.4s, v2.4s
    eor v3.16b, v3.16b, v0.16b
    subs x0, x0, #1
    b.ne 1b
    add v0.4s, v0.4s, v2.4s
    addv s0, v0.4s
    fmov w0, s0
    ret
.globl mb_end
mb_end:
    ret
