; The Steam lobby that lets friends find an open game

section .data
key_mod db 'mistriamulti',0
key_who db 'who',0
key_pass db 'password',0
value_0 db '0',0
value_1 db '1',0
f_code db '%08x%08x',0
section .bss
alignb 16
lobby_id resq 1
lobby_call resq 1
lobby_count resd 1
call_failed resd 1
call_answer resb 64
code_text resb 32

section .text
extern wsprintfA

; Keeps the open game listed
FN lobby_keep
    cmp dword [hosting], 0
    je .done
    cmp qword [lobby_id], 0
    jne .done
    cmp qword [lobby_call], 0
    jne .done
    mov rcx, [i_match]
    mov edx, 2
    mov r8d, 250
    CALL_API f_create
    mov [lobby_call], rax
.done:
END_FN

; Searches for open games
FN lobby_search
    mov dword [lobby_count], -1
    mov rcx, [i_match]
    lea rdx, [key_mod]
    lea r8, [value_1]
    xor r9d, r9d
    CALL_API f_filter
    mov rcx, [i_match]
    mov edx, 3
    CALL_API f_distance
    mov rcx, [i_match]
    mov edx, 1000
    CALL_API f_limit
    mov rcx, [i_match]
    CALL_API f_search
    mov [lobby_call], rax
END_FN

; Steam's answer to either of the two
FN lobby_answer
    mov rsi, rcx
    mov rax, [rsi]
    cmp rax, [lobby_call]
    jne .done
    mov qword [lobby_call], 0
    mov r14d, [rsi+8]
    mov ebx, [rsi+12]
    cmp ebx, 64
    ja .done
    mov ecx, [steam_pipe]
    mov rdx, rax
    lea r8, [call_answer]
    mov r9d, ebx
    mov [rsp+32], r14
    lea rax, [call_failed]
    mov [rsp+40], rax
    CALL_API f_call_result
    test al, al
    jz .failed
    cmp byte [call_failed], 0
    jne .failed
    cmp r14d, 510
    jne .created
    mov eax, [call_answer]
    mov [lobby_count], eax
    jmp .done
.created:
    cmp r14d, 513
    jne .done
    cmp dword [call_answer], 1
    jne .done
    mov rax, [call_answer+8]
    mov [lobby_id], rax
    mov rcx, [i_user]
    CALL_API f_my_id
    mov rcx, rax
    call friend_code
    lea rcx, [key_who]
    lea rdx, [code_text]
    call lobby_set
    lea rcx, [key_pass]
    lea rdx, [value_0]
    cmp dword [has_password], 0
    je .pass
    lea rdx, [value_1]
.pass:
    call lobby_set
    lea rcx, [key_mod]
    lea rdx, [value_1]
    call lobby_set
    mov rcx, [ready_event]
    call SetEvent
    jmp .done
.failed:
    cmp r14d, 510
    jne .done
    mov dword [lobby_count], 0
.done:
END_FN

FN lobby_set
    mov r8, rcx
    mov r9, rdx
    mov rcx, [i_match]
    mov rdx, [lobby_id]
    CALL_API f_set_data
END_FN

FN lobby_close
    mov rdx, [lobby_id]
    test rdx, rdx
    jz .done
    mov rcx, [i_match]
    CALL_API f_leave
    mov qword [lobby_id], 0
.done:
END_FN

; A player's code, compared with the friends list. It is not a secret.
FN friend_code
    mov rax, rcx
    mov rdx, 0x4D69737472694D75
    xor rax, rdx
    mov rcx, 0xBF58476D1CE4E5B9
    mov rdx, 0x94D049BB133111EB
    mov r8, rax
    shr r8, 30
    xor rax, r8
    imul rax, rcx
    mov r8, rax
    shr r8, 27
    xor rax, r8
    imul rax, rdx
    mov r8, rax
    shr r8, 31
    xor rax, r8
    mov r9d, eax
    mov r8, rax
    shr r8, 32
    lea rcx, [code_text]
    lea rdx, [f_code]
    call wsprintfA
END_FN
