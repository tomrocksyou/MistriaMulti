; Starts the multiplayer launcher with the game. Every version.dll call goes on to Windows' own file.
bits 64
default rel
%define WINDOWS 1
%include "abi.inc"

extern CreateThread, CloseHandle, DisableThreadLibraryCalls, GetModuleFileNameW, GetEnvironmentVariableW, GetCommandLineW
extern GetSystemDirectoryW, LoadLibraryW, GetProcAddress, CreateFileW, ReadFile, CreateProcessW, GetCurrentProcessId
extern GetModuleHandleExW, lstrcatW, lstrcpyW, lstrcmpiW, GetFileAttributesW

%include "lobbyarg.inc"

%macro FUNCTIONS 1
    %1 0, GetFileVersionInfoA
    %1 1, GetFileVersionInfoByHandle
    %1 2, GetFileVersionInfoExA
    %1 3, GetFileVersionInfoExW
    %1 4, GetFileVersionInfoSizeA
    %1 5, GetFileVersionInfoSizeExA
    %1 6, GetFileVersionInfoSizeExW
    %1 7, GetFileVersionInfoSizeW
    %1 8, GetFileVersionInfoW
    %1 9, VerFindFileA
    %1 10, VerFindFileW
    %1 11, VerInstallFileA
    %1 12, VerInstallFileW
    %1 13, VerLanguageNameA
    %1 14, VerLanguageNameW
    %1 15, VerQueryValueA
    %1 16, VerQueryValueW
%endmacro
%macro NAME 2
name_%1 db %str(%2), 0
%endmacro
%macro NAME_PTR 2
    dq name_%1
%endmacro
%macro FORWARD 2
global my_%2
my_%2:
    cmp qword [targets+8*%1], 0
    je %%find
    jmp [targets+8*%1]
%%find:
    mov eax, %1
    jmp find_target
%endmacro

section .data
FUNCTIONS NAME
align 8
names:
FUNCTIONS NAME_PTR
game_name dw __utf16__("FieldsOfMistria.exe"), 0
own_name dw __utf16__("version.dll"), 0
folder_file dw __utf16__("mistrimulti-folder.txt"), 0
launcher_name dw __utf16__("\MistriMultiLauncher.exe"), 0
started_env dw __utf16__("MISTRIMULTI_LAUNCHER"), 0
direct_flag dw __utf16__("--mistrimulti-direct"), 0
backslash dw '\', 0
quote dw '"', 0
attach_text dw __utf16__('" --attach "'), 0
end_text dw __utf16__('" '), 0
space dw ' ', 0

section .bss
alignb 16
targets resq 17
instance resq 1
got resd 1
alignb 8
startup resb 104
process resb 24
system_path resw 600
game_path resw 1100
folder resw 1100
launcher resw 1200
command resw 2600
digits resw 32
lobby resq 1

section .text
FUNCTIONS FORWARD

; eax = function number, the caller's registers stay as they were
find_target:
    push rcx
    push rdx
    push r8
    push r9
    push rbx
    sub rsp, 624
    mov ebx, eax
    lea rcx, [rsp+32]
    mov edx, 280
    call GetSystemDirectoryW
    lea rcx, [rsp+32]
    lea rdx, [backslash]
    call lstrcatW
    lea rcx, [rsp+32]
    lea rdx, [own_name]
    call lstrcatW
    lea rcx, [rsp+32]
    call LoadLibraryW
    test rax, rax
    jz .none
    mov rcx, rax
    lea rdx, [names]
    mov rdx, [rdx+rbx*8]
    call GetProcAddress
    test rax, rax
    jz .none
    lea rcx, [targets]
    mov [rcx+rbx*8], rax
.none:
    add rsp, 624
    pop rbx
    pop r9
    pop r8
    pop rdx
    pop rcx
    test rax, rax
    jz .missing
    jmp rax
.missing:
    ret

global dll_main
FN dll_main
    cmp edx, 1
    jne .ok
    mov [instance], rcx
    call DisableThreadLibraryCalls
    call GetCommandLineW
    mov rcx, rax
    call take_lobby
    mov [lobby], rax
    mov ecx, 5
    lea rdx, [work]
    lea r8, [process]
    call GetModuleHandleExW
    xor ecx, ecx
    xor edx, edx
    lea r8, [work]
    xor r9d, r9d
    mov qword [rsp+32], 0
    mov qword [rsp+40], 0
    call CreateThread
    test rax, rax
    jz .ok
    mov rcx, rax
    call CloseHandle
.ok:
    mov eax, 1
END_FN

; rcx = path, returns the file name in it
FN file_part
    mov rax, rcx
.next:
    movzx edx, word [rcx]
    add rcx, 2
    test edx, edx
    jz .done
    cmp edx, '\'
    jne .next
    mov rax, rcx
    jmp .next
.done:
END_FN

; Adds the number in rcx to the launcher's command line
FN add_number
    mov rax, rcx
    lea rdi, [digits+60]
    mov word [rdi], 0
    mov ecx, 10
.digit:
    xor edx, edx
    div rcx
    add edx, '0'
    sub rdi, 2
    mov [rdi], dx
    test rax, rax
    jnz .digit
    lea rcx, [command]
    mov rdx, rdi
    call lstrcatW
END_FN

FN work
    xor ecx, ecx
    lea rdx, [game_path]
    mov r8d, 1050
    call GetModuleFileNameW
    test eax, eax
    jz .done
    cmp eax, 1050
    jae .done
    lea rcx, [game_path]
    call file_part
    mov rcx, rax
    lea rdx, [game_name]
    call lstrcmpiW
    test eax, eax
    jnz .done
    lea rcx, [started_env]
    lea rdx, [digits]
    mov r8d, 16
    call GetEnvironmentVariableW
    test eax, eax
    jnz .done
    call GetCommandLineW
    mov rsi, rax
.scan:
    cmp word [rsi], 0
    je .not_direct
    xor ecx, ecx
    lea rdi, [direct_flag]
.compare:
    movzx eax, word [rdi+rcx*2]
    test eax, eax
    jz .done
    cmp ax, [rsi+rcx*2]
    jne .scan_next
    inc ecx
    jmp .compare
.scan_next:
    add rsi, 2
    jmp .scan
.not_direct:
    mov rcx, [instance]
    lea rdx, [launcher]
    mov r8d, 1050
    call GetModuleFileNameW
    test eax, eax
    jz .done
    cmp eax, 1050
    jae .done
    lea rcx, [launcher]
    call file_part
    mov rcx, rax
    lea rdx, [folder_file]
    call lstrcpyW
    lea rcx, [launcher]
    mov edx, 0x80000000
    mov r8d, 7
    xor r9d, r9d
    mov qword [rsp+32], 3
    mov qword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileW
    cmp rax, -1
    je .done
    mov rbx, rax
    mov rcx, rax
    lea rdx, [folder]
    mov r8d, 2000
    lea r9, [got]
    mov qword [rsp+32], 0
    call ReadFile
    mov rcx, rbx
    call CloseHandle
    lea rsi, [folder]
    cmp word [rsi], 0xFEFF
    jne .no_mark
    add rsi, 2
.no_mark:
    mov rdi, rsi
.line:
    movzx eax, word [rdi]
    cmp eax, ' '
    jb .line_end
    cmp eax, '"'
    je .done
    add rdi, 2
    jmp .line
.line_end:
    mov word [rdi], 0
    cmp rdi, rsi
    je .done
    cmp word [rdi-2], '\'
    jne .folder_ok
    mov word [rdi-2], 0
.folder_ok:
    lea rcx, [launcher]
    mov rdx, rsi
    call lstrcpyW
    lea rcx, [launcher]
    lea rdx, [launcher_name]
    call lstrcatW
    lea rcx, [launcher]
    call GetFileAttributesW
    cmp eax, -1
    je .done
    lea rbx, [command]
    mov rcx, rbx
    lea rdx, [quote]
    call lstrcpyW
    mov rcx, rbx
    lea rdx, [launcher]
    call lstrcatW
    mov rcx, rbx
    lea rdx, [attach_text]
    call lstrcatW
    mov rcx, rbx
    lea rdx, [game_path]
    call lstrcatW
    mov rcx, rbx
    lea rdx, [end_text]
    call lstrcatW
    call GetCurrentProcessId
    mov ecx, eax
    call add_number
    cmp qword [lobby], 0
    je .start
    mov rcx, rbx
    lea rdx, [space]
    call lstrcatW
    mov rcx, rbx
    lea rdx, [lobby_flag]
    call lstrcatW
    mov rcx, [lobby]
    call add_number
.start:
    mov dword [startup], 104
    lea rcx, [launcher]
    mov rdx, rbx
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 0
    mov qword [rsp+40], 0
    mov qword [rsp+48], 0
    mov qword [rsp+56], 0
    lea rax, [startup]
    mov [rsp+64], rax
    lea rax, [process]
    mov [rsp+72], rax
    call CreateProcessW
    test eax, eax
    jz .done
    mov rcx, [process]
    call CloseHandle
    mov rcx, [process+8]
    call CloseHandle
.done:
    xor eax, eax
END_FN
