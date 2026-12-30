; versiongame: loads version.dll like the game, checks it works, runs four seconds. Like the game, it ends with 2 for an unknown "+" option.
bits 64
default rel
extern GetFileVersionInfoSizeA, GetFileVersionInfoA, VerQueryValueA, Sleep, ExitProcess, GetCommandLineW
section .data
file db 'C:\Windows\System32\kernel32.dll', 0
root db '\', 0
section .bss
handle resd 1
alignb 8
info resq 1
length resd 1
data resb 16384
section .text
global start
start:
    sub rsp, 8
    and rsp, -16
    sub rsp, 48
    call GetCommandLineW
    mov ebx, 2
.option:
    movzx ecx, word [rax]
    add rax, 2
    cmp ecx, '+'
    je .end
    test ecx, ecx
    jnz .option
    lea rcx, [file]
    lea rdx, [handle]
    call GetFileVersionInfoSizeA
    mov ebx, 1
    test eax, eax
    jz .end
    lea rcx, [file]
    xor edx, edx
    mov r8d, 16384
    lea r9, [data]
    call GetFileVersionInfoA
    mov ebx, 2
    test eax, eax
    jz .end
    lea rcx, [data]
    lea rdx, [root]
    lea r8, [info]
    lea r9, [length]
    call VerQueryValueA
    mov ebx, 3
    test eax, eax
    jz .end
    mov rax, [info]
    cmp dword [rax], 0xFEEF04BD
    jne .end
    mov ecx, 4000
    call Sleep
    mov ebx, 7
.end:
    mov ecx, ebx
    call ExitProcess
