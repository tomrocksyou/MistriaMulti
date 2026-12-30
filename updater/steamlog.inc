; the Steam log without names
; Only known lines are copied. * is a name, # is a number.

extern SetFilePointer

SL_MAX equ 1000000

%macro LINE 1
    db %1, 0
%endmacro

section .data
WSTR lg_steam, "%s\FieldsOfMistria\mod_data\mistrimulti\steam.log"
WSTR lgn_steam, "steam.log"
sl_name db 'a friend'
sl_name_len equ $ - sl_name
sl_lines:
    LINE "Connected to Steam"
    LINE "The game's Steam file (steam_api64.dll) was not found."
    LINE "This version of the game's Steam file is not supported yet."
    LINE "Steam is not running. Open Steam, sign in, and try again."
    LINE "Invited *."
    LINE "Steam did not send the invite to *."
    LINE "Downloading the world..."
    LINE "World downloaded (# KB)"
    LINE "Session ended."
    LINE "Steam was closed."
    LINE "Another program is using the port the messenger needs."
    LINE "Hosting. Friends can join through Steam now."
    LINE "The host turned you away: be friends on Steam, or wait for a free place."
    LINE "Someone was turned away: not on your Steam friends list, or the game is full."
    LINE "Joining *..."
    LINE "Connected with *"
    LINE "* is joining..."
    LINE "* asks for the world"
    LINE "* stopped hosting."
    LINE "* left."
    LINE "*: the connection ended (Steam code #)"
    LINE "*: sent #, received # messages, delay # ms"
    db 0

section .bss
sl_star resq 1
sl_out resb 1600000

section .text
; rcx = line from the list, rdx = text, r8 = end of the text
FN sl_match
    mov rsi, rcx
    mov rdi, rdx
    mov r12, r8
.next:
    mov al, [rsi]
    test al, al
    jz .end
    cmp al, '*'
    je .name
    cmp rdi, r12
    jae .no
    cmp al, '#'
    je .number
    cmp al, [rdi]
    jne .no
    inc rsi
    inc rdi
    jmp .next
.number:
    xor ecx, ecx
.digit:
    movzx eax, byte [rdi]
    sub eax, '0'
    cmp eax, 9
    ja .number_end
    inc rdi
    inc ecx
    cmp rdi, r12
    jb .digit
.number_end:
    test ecx, ecx
    jz .no
    cmp ecx, 10
    ja .no
    inc rsi
    jmp .next
.name:
    mov r13, rdi
.try:
    cmp r13, r12
    ja .no
    lea rcx, [rsi+1]
    mov rdx, r13
    mov r8, r12
    call sl_match
    test eax, eax
    jnz .named
    inc r13
    jmp .try
.named:
    mov [sl_star], r13
    jmp .yes
.end:
    cmp rdi, r12
    jne .no
.yes:
    mov eax, 1
    jmp .d
.no:
    xor eax, eax
.d:
END_FN

; rcx = "[12:34:56] "
FN sl_time
    xor edx, edx
    cmp byte [rcx], '['
    jne .no
    cmp word [rcx+9], '] '
    jne .no
.c: inc edx
    cmp edx, 9
    jae .yes
    movzx eax, byte [rcx+rdx]
    cmp edx, 3
    je .colon
    cmp edx, 6
    je .colon
    sub eax, '0'
    cmp eax, 9
    ja .no
    jmp .c
.colon:
    cmp eax, ':'
    je .c
.no:
    xor eax, eax
    jmp .d
.yes:
    mov eax, 1
.d:
END_FN

; http_buf, rcx = length: writes the clean text to sl_out, eax = its length
FN sl_clean
    lea r12, [http_buf]
    lea r13, [r12+rcx]
    lea rdi, [sl_out]
.line:
    cmp r12, r13
    jae .done
    lea rax, [sl_out+1599000]
    cmp rdi, rax
    jae .done
    mov r14, r12
.eol:
    cmp r14, r13
    jae .done
    cmp byte [r14], 10
    je .got
    inc r14
    jmp .eol
.got:
    mov r15, r14
    sub r15, r12
    cmp r15, 12
    jb .skip
    mov rcx, r12
    call sl_time
    test eax, eax
    jz .skip
    mov r15, r14
    cmp byte [r15-1], 13
    jne .no_cr
    dec r15
.no_cr:
    lea rbx, [sl_lines]
.pattern:
    cmp byte [rbx], 0
    je .skip
    mov rcx, rbx
    lea rdx, [r12+11]
    mov r8, r15
    call sl_match
    test eax, eax
    jnz .write
.over:
    inc rbx
    cmp byte [rbx-1], 0
    jne .over
    jmp .pattern
.write:
    mov rsi, r12
    mov ecx, 11
    rep movsb
.w: mov al, [rbx]
    inc rbx
    test al, al
    jz .w_end
    cmp al, '*'
    je .w_name
    cmp al, '#'
    je .w_number
    stosb
    inc rsi
    jmp .w
.w_name:
    lea rsi, [sl_name]
    mov ecx, sl_name_len
    rep movsb
    mov rsi, [sl_star]
    jmp .w
.w_number:
    movzx eax, byte [rsi]
    lea ecx, [rax-'0']
    cmp ecx, 9
    ja .w
    stosb
    inc rsi
    jmp .w_number
.w_end:
    mov ax, 0x0A0D
    stosw
.skip:
    lea r12, [r14+1]
    jmp .line
.done:
    lea rax, [sl_out]
    sub rdi, rax
    mov eax, edi
END_FN

; wpath1 = local app data, wurl = the folder to write to
FN copy_steam_log
    lea rcx, [wpath3]
    lea rdx, [lg_steam]
    lea r8, [wpath1]
    call wsprintfW
    lea rcx, [wpath3]
    mov edx, 0x80000000
    mov r8d, 3
    xor r9d, r9d
    mov qword [rsp+32], 3
    mov qword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileW
    cmp rax, -1
    je .d
    mov rbx, rax
    mov rcx, rbx
    mov edx, -SL_MAX
    xor r8d, r8d
    mov r9d, 2
    call SetFilePointer
    mov dword [q_len], 0
    mov rcx, rbx
    lea rdx, [http_buf]
    mov r8d, SL_MAX
    lea r9, [q_len]
    mov qword [rsp+32], 0
    call ReadFile
    mov rcx, rbx
    call CloseHandle
    mov ecx, [q_len]
    call sl_clean
    test eax, eax
    jz .d
    mov r12d, eax
    lea rcx, [wpath2]
    lea rdx, [fmt_slash]
    lea r8, [wurl]
    lea r9, [lgn_steam]
    call wsprintfW
    lea rcx, [wpath2]
    lea rdx, [sl_out]
    mov r8d, r12d
    call write_file
    test eax, eax
    jz .d
    inc dword [copied]
.d:
END_FN
