; Live window

section .data
align 2
window_format_10 dw __utf16__('"%s" view %u'),0
window_format dw __utf16__('"%s\conhost.exe" "%s" view %u'),0
window_title dw __utf16__('MistriaMulti - Steam'),0
game_class dw __utf16__('SDL_app'),0
game_title dw __utf16__('Fields of Mistria'),0
console_out dw __utf16__('CONOUT$'),0
console_in dw __utf16__('CONIN$'),0
window_hello db 27,'[96mMistriaMulti - Steam messenger',27,'[0m',13,10
    db 'Press M for the machine view: the real bytes, and the instructions that move them.',13,10
    db 'You can close this window. It does not disconnect anyone.',13,10,13,10
window_hello_end:
machine_on_text db 27,'[93mMachine view ON',27,'[0m',13,10
view_on_text_end:
machine_off_text db 27,'[93mMachine view OFF',27,'[0m',13,10
view_off_text_end:
goodbye_text db 13,10,'The messenger has stopped. This window closes in a few seconds.',13,10
goodbye_end:
color_g db 27,'[92m',0
color_e db 27,'[91m',0
color_m db 27,'[90m',0
color_i db 27,'[0m',0
section .bss
alignb 16
self_path resw 520
system_path resw 520
window_command resw 1200
startup_info resb 112
process_info resb 32
con_out resq 1
con_in resq 1
view_process resq 1
view_at resq 1
view_done resd 1
view_length resd 1
con_mode resd 1
key_record resb 32
key_count resd 1
window_checks resd 1
view_line resb 4200
view_out resb 4400

section .text
; Windows 11 needs conhost to keep the window behind the game, Windows 10 a plain new console.
; It opens hidden: shown at once, it would come to the front. Started from the game, it may still take
; the front; window_back gives it back during the first seconds.
FN window_start
    cmp dword [want_window], 0
    je .done
    xor ecx, ecx
    lea rdx, [self_path]
    mov r8d, 500
    call GetModuleFileNameW
    lea rcx, [system_path]
    mov edx, 500
    call GetSystemDirectoryW
    call GetCurrentProcessId
    mov ecx, 0x7FFE0260
    movzx ecx, word [rcx]
    cmp ecx, 22000
    jb .ten
    xor ebx, ebx
    mov [rsp+32], rax
    lea rcx, [window_command]
    lea rdx, [window_format]
    lea r8, [system_path]
    lea r9, [self_path]
    call wsprintfW
    jmp .start
.ten:
    mov ebx, 0x10
    mov r9d, eax
    lea rcx, [window_command]
    lea rdx, [window_format_10]
    lea r8, [self_path]
    call wsprintfW
.start:
    mov dword [startup_info], 104
    mov dword [startup_info+60], 1
    mov word [startup_info+64], 0
    xor ecx, ecx
    lea rdx, [window_command]
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 0
    mov [rsp+40], rbx
    mov qword [rsp+48], 0
    mov qword [rsp+56], 0
    lea rax, [startup_info]
    mov [rsp+64], rax
    lea rax, [process_info]
    mov [rsp+72], rax
    call CreateProcessW
.done:
END_FN

FN window_main
    call number_w
    mov ebx, eax
    mov ecx, 0x100000
    xor edx, edx
    mov r8d, ebx
    call OpenProcess
    mov [view_process], rax
    lea rcx, [ring_name]
    lea rdx, [ring_name_format]
    mov r8d, ebx
    call wsprintfW
    mov ecx, 6
    xor edx, edx
    lea r8, [ring_name]
    call OpenFileMappingW
    test rax, rax
    jz .done
    mov rcx, rax
    mov edx, 6
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 0
    call MapViewOfFile
    test rax, rax
    jz .done
    mov [ring], rax
    call AllocConsole
    mov ecx, 65001
    call SetConsoleOutputCP
    lea rcx, [window_title]
    call SetConsoleTitleW
    lea rcx, [console_out]
    call console_open
    mov [con_out], rax
    lea rcx, [console_in]
    call console_open
    mov [con_in], rax
    mov rcx, rax
    mov edx, 0x81
    call SetConsoleMode
    mov rcx, [con_out]
    lea rdx, [con_mode]
    call GetConsoleMode
    mov edx, [con_mode]
    or edx, 5
    mov rcx, [con_out]
    call SetConsoleMode
    call GetConsoleWindow
    mov rcx, rax
    mov edx, 1
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 0
    mov qword [rsp+40], 0
    mov qword [rsp+48], 0x53
    call SetWindowPos
    lea rcx, [window_hello]
    mov edx, window_hello_end-window_hello
    call window_write
    mov dword [window_checks], 100
.loop:
    cmp dword [window_checks], 0
    je .settled
    dec dword [window_checks]
    call window_back
.settled:
    call window_lines
    cmp dword [view_done], 0
    jne .goodbye
    call window_keys
    mov ecx, 30
    call Sleep
    mov rcx, [view_process]
    xor edx, edx
    call WaitForSingleObject
    test eax, eax
    jnz .loop
    mov dword [view_done], 1
    jmp .loop
.goodbye:
    lea rcx, [goodbye_text]
    mov edx, goodbye_end-goodbye_text
    call window_write
    mov ecx, 6000
    call Sleep
.done:
END_FN

; In front? Hand it back to the game
FN window_back
    call GetConsoleWindow
    mov rbx, rax
    test rax, rax
    jz .done
    call GetForegroundWindow
    cmp rax, rbx
    jne .done
    lea rcx, [game_class]
    lea rdx, [game_title]
    call FindWindowW
    test rax, rax
    jz .done
    mov rcx, rax
    call SetForegroundWindow
    test eax, eax
    jz .done
    mov dword [window_checks], 0
    mov rcx, rbx
    mov edx, 1
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 0
    mov qword [rsp+40], 0
    mov qword [rsp+48], 0x13
    call SetWindowPos
.done:
END_FN

FN console_open
    mov edx, 0xC0000000
    mov r8d, 3
    xor r9d, r9d
    mov qword [rsp+32], 3
    mov qword [rsp+40], 0
    mov qword [rsp+48], 0
    call CreateFileW
END_FN

FN window_write
    mov r8d, edx
    mov rdx, rcx
    mov rcx, [con_out]
    lea r9, [log_written]
    mov qword [rsp+32], 0
    call WriteFile
END_FN

FN window_keys
.next:
    mov rcx, [con_in]
    lea rdx, [key_record]
    mov r8d, 1
    lea r9, [key_count]
    call PeekConsoleInputW
    test eax, eax
    jz .done
    cmp dword [key_count], 0
    je .done
    mov rcx, [con_in]
    lea rdx, [key_record]
    mov r8d, 1
    lea r9, [key_count]
    call ReadConsoleInputW
    cmp word [key_record], 1
    jne .next
    cmp dword [key_record+4], 0
    je .next
    cmp word [key_record+10], 'M'
    jne .next
    mov rbx, [ring]
    xor dword [rbx+R_MACHINE], 1
    jz .off
    lea rcx, [machine_on_text]
    mov edx, view_on_text_end-machine_on_text
    call window_write
    jmp .next
.off:
    lea rcx, [machine_off_text]
    mov edx, view_off_text_end-machine_off_text
    call window_write
    jmp .next
.done:
END_FN

FN window_lines
    mov rbx, [ring]
    mov r12, [rbx+R_POS]
    mov r13, [view_at]
    mov rax, r12
    sub rax, r13
    cmp rax, RING_SIZE-8192
    jbe .next
    lea r13, [r12-RING_SIZE/2]
    mov dword [view_length], 0
.skip:
    cmp r13, r12
    jae .done
    mov rax, r13
    and eax, RING_SIZE-1
    lea rcx, [rbx+RING_HEAD]
    inc r13
    cmp byte [rcx+rax], 10
    jne .skip
.next:
    cmp r13, r12
    jae .done
    mov rax, r13
    and eax, RING_SIZE-1
    lea rcx, [rbx+RING_HEAD]
    mov dl, [rcx+rax]
    inc r13
    mov eax, [view_length]
    lea rcx, [view_line]
    cmp eax, 4100
    jae .full
    mov [rcx+rax], dl
    inc dword [view_length]
.full:
    cmp dl, 10
    jne .next
    call window_line
    mov dword [view_length], 0
    jmp .next
.done:
    mov [view_at], r13
END_FN

FN window_line
    lea rdi, [view_out]
    mov al, [view_line]
    lea rsi, [color_i]
    cmp al, 'g'
    jne .e
    lea rsi, [color_g]
.e:
    cmp al, 'e'
    jne .m
    lea rsi, [color_e]
.m:
    cmp al, 'm'
    jne .color
    lea rsi, [color_m]
.color:
    lodsb
    test al, al
    jz .text
    stosb
    jmp .color
.text:
    lea rsi, [view_line+1]
    mov ecx, [view_length]
    sub ecx, 2
    jle .end
    rep movsb
.end:
    mov dword [rdi], 0x6D305B1B
    mov word [rdi+4], 0x0A0D
    add rdi, 6
    lea rcx, [view_out]
    mov rdx, rdi
    sub rdx, rcx
    call window_write
END_FN
