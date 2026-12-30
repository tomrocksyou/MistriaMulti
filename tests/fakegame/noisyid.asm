; noisyid: a Steam identity program whose library prints lines of its own first
bits 64
default rel
extern GetStdHandle, WriteFile, ExitProcess
section .data
noise db 'Setting breakpad minidump AppID = 2142790', 13, 10, 'Caching Steam ID:  76561190000000009 [API loaded no]', 10
noise_len equ $ - noise
answer db 'steam:76561190000000009', 13, 10
answer_len equ $ - answer
section .bss
written resd 1
section .text
global start
start:
    sub rsp, 8
    and rsp, -16
    sub rsp, 48
    mov ecx, -12
    lea rsi, [noise]
    mov edi, noise_len
    call put
    mov ecx, -11
    lea rsi, [answer]
    mov edi, answer_len
    call put
    xor ecx, ecx
    call ExitProcess
put:
    sub rsp, 56
    call GetStdHandle
    mov rcx, rax
    mov rdx, rsi
    mov r8d, edi
    lea r9, [written]
    mov qword [rsp+32], 0
    call WriteFile
    add rsp, 56
    ret
