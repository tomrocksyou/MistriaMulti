; fakesteam: stands in for the Steam program in the launcher's tests

bits 64
default rel
%include "abi.inc"
extern GetCommandLineW, CommandLineToArgvW, CreateFileW, WriteFile, CloseHandle, ExitProcess, Sleep, GetFileAttributesW, lstrlenW, CreateEventW, GetCurrentProcessId, wsprintfW
section .data
friends_body db '76561190000000001 2 Anna "the" ',0xD0,0x98,0xD0,0xB2,0xD0,0xB0,0xD0,0xBD,0xE6,0x97,0xA5,13,10
    db '1234 0 Not a Steam ID',13,10
    db '76561190000000002 0 Bob',13,10
friends_len equ $ - friends_body
args_name dw __utf16__('steam_args.txt'),0
wait_name dw __utf16__('steam_wait.txt'),0
once_name dw __utf16__('steam_once.txt'),0
fail_name dw __utf16__('steam_fail.txt'),0
ready_format dw __utf16__('Local\MMSteamReady-%u'),0
section .bss
ready_name resw 32
count resd 1
written resd 1
section .text
FN put_file
    mov r12, rdx
    mov r13d, r8d
    mov edx, 0x40000000
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 2
    mov qword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileW
    mov rbx, rax
    mov rcx, rbx
    mov rdx, r12
    mov r8d, r13d
    lea r9, [written]
    mov qword [rsp+32], 0
    call WriteFile
    mov rcx, rbx
    call CloseHandle
END_FN

FN fake_main
    call GetCommandLineW
    mov rsi, rax
    mov rcx, rax
    lea rdx, [count]
    call CommandLineToArgvW
    mov rdi, rax
    cmp dword [count], 4
    jb .quit
    mov rax, [rdi+8]
    cmp word [rax], 'w'
    jne .friends
    mov rcx, rsi
    call lstrlenW
    lea r8d, [rax+rax]
    lea rcx, [wait_name]
    mov rdx, rsi
    call put_file
    jmp .quit
.friends:
    cmp word [rax], 'f'
    jne .session
    mov rcx, [rdi+24]
    lea rdx, [friends_body]
    mov r8d, friends_len
    call put_file
    jmp .quit
.session:
    mov rcx, rsi
    call lstrlenW
    lea r8d, [rax+rax]
    lea rcx, [args_name]
    mov rdx, rsi
    call put_file
    lea rcx, [fail_name]
    call GetFileAttributesW
    cmp eax, -1
    je .stay
    mov ecx, 2
    call ExitProcess
.stay:
    call GetCurrentProcessId
    lea rcx, [ready_name]
    lea rdx, [ready_format]
    mov r8d, eax
    call wsprintfW
    xor ecx, ecx
    mov edx, 1
    mov r8d, 1
    lea r9, [ready_name]
    call CreateEventW
    lea rcx, [once_name]
    call GetFileAttributesW
    cmp eax, -1
    jne .quit
    mov ecx, 60000
    call Sleep
.quit:
    xor ecx, ecx
    call ExitProcess
END_FN
