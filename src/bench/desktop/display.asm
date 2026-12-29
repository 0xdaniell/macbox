; A 32-bit KVM display fixture for all transports. Start from an IDE boot sector.
; Host and guest share a sequence number, acknowledgement and BGRX surface at 8 MiB.
bits 16
org 0x7c00
%define MAIL 0x800000
%define WIDTH 1280
%define HEIGHT 800
    cli
    xor ax, ax
    mov ds, ax
    lgdt [gdtr]
    mov eax, cr0
    or al, 1
    mov cr0, eax
    jmp 8:flat
align 8
gdt:
    dq 0, 0x00cf9a000000ffff, 0x00cf92000000ffff
gdtr: dw 23
      dd gdt
idtr: dw 0x47
      dd idt
align 8
idt: times 8 dq 0
     dw timer, 8, 0x8e00, 0
%macro dispi 2
    mov dx, 0x1ce
    mov ax, %1
    out dx, ax
    inc dx
    mov ax, %2
    out dx, ax
%endmacro
bits 32
flat:
    mov ax, 16
    mov ds, ax
    mov es, ax
    mov ss, ax
    mov esp, 0x7000
    cld
    lidt [idtr]
    ; BIOS maps IRQ0 to vector 8. Wake every 2 ms and poll the emulated keyboard.
    mov al, 0xfe
    out 0x21, al
    mov al, 0x36
    out 0x43, al
    mov ax, 2386
    out 0x40, al
    mov al, ah
    out 0x40, al
    mov dx, 0xcf8
    mov eax, 0x80001010       ; VGA at 00:02.0, BAR0
    out dx, eax
    mov dx, 0xcfc
    in eax, dx
    and eax, -16
    mov ebp, eax
    dispi 4, 0
    dispi 1, WIDTH
    dispi 2, HEIGHT
    dispi 3, 32
    dispi 4, 0x41
    mov [MAIL+12], ebp
    mov dword [MAIL+16], 1
loop1:
    sti
    hlt
    cli
    in al, 0x64
    test al, 1
    jz paint
    in al, 0x60
    cmp al, 0x11              ; W key down
    jne paint
    inc dword [MAIL+8]
    mov eax, [MAIL+8]
    and eax, 1
    neg eax
    mov edi, ebp
    add edi, 64*WIDTH*4
    mov ecx, WIDTH*40
    rep stosd
paint:
    mov ebx, [MAIL]
    cmp ebx, [MAIL+4]
    je loop1
    mov edi, ebp
    mov esi, MAIL+4096
    mov ecx, WIDTH*HEIGHT
    rep movsd
    mov [MAIL+4], ebx
    jmp loop1
timer:
    push eax
    mov al, 0x20
    out 0x20, al
    pop eax
    iretd
times 510-($-$$) db 0
dw 0xaa55
