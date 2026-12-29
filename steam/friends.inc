; Friends whose game is open, for the Join menu

FRIENDS_MAX equ 12

section .data
f_line db '%s %d %s',13,10,0
f_id db '%I64u',0
section .bss
alignb 16
out_name resq 1
out_file resq 1
found resd 1
friend_peer resb P_SIZE
id_text resb 32
friend_line resb 512

section .text
FN friends_main
    mov [out_name], rcx
    call api_open
    test eax, eax
    jnz .done
    call lobby_search
    mov r12d, 60
.wait:
    call steam_events
    cmp dword [lobby_count], -1
    jne .answered
    mov ecx, 100
    call Sleep
    dec r12d
    jnz .wait
.answered:
    mov rcx, [out_name]
    mov edx, 0x40000000
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 2
    mov qword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileW
    mov [out_file], rax
    cmp rax, -1
    je .bad
    call friends_write
    mov rcx, [out_file]
    call CloseHandle
    CALL_API f_shutdown
    xor eax, eax
    jmp .done
.bad:
    mov eax, 4
.done:
END_FN

; One line for each friend with an open game
FN friends_write
    cmp dword [lobby_count], 1
    jl .done
    mov rcx, [i_friends]
    mov edx, 4
    CALL_API f_count
    mov r14d, eax
    xor r13d, r13d
.next:
    cmp r13d, r14d
    jge .done
    cmp dword [found], FRIENDS_MAX
    jae .done
    mov rcx, [i_friends]
    mov edx, r13d
    mov r8d, 4
    CALL_API f_friend
    mov r12, rax
    inc r13d
    mov rcx, r12
    call friend_code
    xor r15d, r15d
.lobby:
    cmp r15d, [lobby_count]
    jge .next
    mov rcx, [i_match]
    mov edx, r15d
    CALL_API f_lobby
    mov rsi, rax
    inc r15d
    mov rcx, [i_match]
    mov rdx, rsi
    lea r8, [key_who]
    CALL_API f_get_data
    test rax, rax
    jz .lobby
    mov rcx, [rax]
    cmp rcx, [code_text]
    jne .lobby
    mov rcx, [rax+8]
    cmp rcx, [code_text+8]
    jne .lobby
    mov rcx, [i_match]
    mov rdx, rsi
    lea r8, [key_pass]
    CALL_API f_get_data
    xor ebx, ebx
    test rax, rax
    jz .open
    cmp byte [rax], '1'
    jne .open
    mov ebx, 2
.open:
    inc dword [found]
    mov [friend_peer+P_ID], r12
    lea rcx, [friend_peer]
    call peer_name
    lea rcx, [id_text]
    lea rdx, [f_id]
    mov r8, r12
    call wsprintfA
    lea rcx, [friend_line]
    lea rdx, [f_line]
    lea r8, [id_text]
    mov r9d, ebx
    lea rax, [friend_peer+P_NAME]
    mov [rsp+32], rax
    call wsprintfA
    mov rcx, [out_file]
    lea rdx, [friend_line]
    mov r8d, eax
    lea r9, [log_written]
    mov qword [rsp+32], 0
    call WriteFile
    jmp .next
.done:
END_FN
