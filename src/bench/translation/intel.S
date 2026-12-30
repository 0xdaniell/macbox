.intel_syntax noprefix
.text
.p2align 4
.globl mb_integer
mb_integer:
    mov eax, 17
1:
    imul rax, rax, 251
    add rax, rdi
    mov rdx, rax
    shr rdx, 23
    xor rax, rdx
    sub rdi, 1
    jnz 1b
    ret

.globl mb_branch
mb_branch:
    mov edx, 17
    xor eax, eax
1:
    mov rcx, rdx
    shl rcx, 13
    xor rdx, rcx
    mov rcx, rdx
    shr rcx, 7
    xor rdx, rcx
    mov rcx, rdx
    shl rcx, 17
    xor rdx, rcx
    test edx, 2097152
    jz 2f
    add rax, rdi
2:
    sub rdi, 1
    jnz 1b
    ret

.globl mb_load
mb_load:
    xor eax, eax
1:
    mov eax, [rsi+rax*4]
    sub rdi, 1
    jnz 1b
    ret

.globl mb_fp64
mb_fp64:
    vmovsd xmm0, [rip+one]
    vmovsd xmm1, [rip+half]
    vmovsd xmm2, [rip+factor]
1:
    vfmadd231sd xmm0, xmm1, xmm2
    vfmadd231sd xmm0, xmm1, xmm2
    sub rdi, 1
    jnz 1b
    vcvttsd2si rax, xmm0
    ret

.globl mb_neon
mb_neon:
    vpbroadcastd xmm0, DWORD PTR [rip+lanes]
    vpbroadcastd xmm1, DWORD PTR [rip+lanes+4]
    vpbroadcastd xmm2, DWORD PTR [rip+lanes+8]
    vpbroadcastd xmm3, DWORD PTR [rip+lanes+12]
1:
    vpaddd xmm0, xmm0, xmm1
    vpxor xmm2, xmm2, xmm3
    vpaddd xmm1, xmm1, xmm2
    vpxor xmm3, xmm3, xmm0
    sub rdi, 1
    jnz 1b
    vpaddd xmm0, xmm0, xmm2
    vphaddd xmm0, xmm0, xmm0
    vphaddd xmm0, xmm0, xmm0
    vmovd eax, xmm0
    ret
.globl mb_end
mb_end:
    ret
.section .rodata
.p2align 3
one: .double 1.0
half: .double 0.5
factor: .double 1.5
lanes: .int 1,3,7,11
.section .note.GNU-stack,"",@progbits
