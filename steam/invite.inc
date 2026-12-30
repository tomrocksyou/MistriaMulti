; Steam invites: the host picks a friend, the friend's game hears about it

GAME_ID equ 2142790
INVITE_MAX equ 60

section .data
align 2
f_request dw __utf16__('%smenu\invite.txt'),0
f_friends_out dw __utf16__('%smenu\friends.json'),0
f_new dw __utf16__('%s.new'),0
j_friends db '{"v":1,"friends":[',0
j_friend db '%s{"id":"%I64u","s":%d,"name":"%s"}',0
j_friends_end db ']}',0
j_invited db '{"v":1,"id":"%I64u","flags":%d,"name":"%s"}',0
j_none db 0
j_sep db ',',0
section .bss
alignb 16
folder_w resw 600
request_path resw 640
friends_path resw 640
new_path resw 700
put_handle resq 1
put_done resd 1
request_at resq 1
request_text resb 32
wait_path resq 1
asked_lobby resq 1
asked_until resq 1
played resb 32
j_name resb 64
json_buf resb 12000

section .text
; rcx = path, rdx = text, r8 = length. Readers never see half a file.
FN put_file
    mov rbx, rcx
    mov r12, rdx
    mov r13, r8
    lea rcx, [new_path]
    lea rdx, [f_new]
    mov r8, rbx
    call wsprintfW
    lea rcx, [new_path]
    mov edx, 0x40000000
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 2
    mov qword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileW
    cmp rax, -1
    je .done
    mov [put_handle], rax
    mov rcx, rax
    mov rdx, r12
    mov r8, r13
    lea r9, [put_done]
    mov qword [rsp+32], 0
    call WriteFile
    mov rcx, [put_handle]
    call CloseHandle
    lea rcx, [new_path]
    mov rdx, rbx
    mov r8d, 1
    call MoveFileExW
.done:
END_FN

; A Steam name for the game's menu, one "_" for each character it may not hold
FN json_name
    mov rdx, rcx
    mov rcx, [i_friends]
    CALL_API f_name
    lea rdi, [j_name]
    mov ecx, 31
    test rax, rax
    jz .end
.next:
    mov dl, [rax]
    inc rax
    test dl, dl
    jz .end
    cmp dl, 0xC0
    jae .replace
    cmp dl, 0x80
    jae .next
    cmp dl, 32
    jb .replace
    cmp dl, 127
    je .replace
    cmp dl, '"'
    je .replace
    cmp dl, '\'
    jne .keep
.replace:
    mov dl, '_'
.keep:
    mov [rdi], dl
    inc rdi
    dec ecx
    jnz .next
.end:
    mov byte [rdi], 0
END_FN

; The host's side. rcx = path of steam.log, the menu folder is next to it.
FN invite_open
    cmp dword [hosting], 0
    je .done
    lea rdi, [folder_w]
    mov rsi, rdi
    mov edx, 520
.copy:
    movzx eax, word [rcx]
    mov [rdi], ax
    test eax, eax
    jz .copied
    add rcx, 2
    add rdi, 2
    cmp eax, '\'
    jne .same
    mov rsi, rdi
.same:
    dec edx
    jnz .copy
    jmp .done
.copied:
    mov word [rsi], 0
    lea rcx, [request_path]
    lea rdx, [f_request]
    lea r8, [folder_w]
    call wsprintfW
    lea rcx, [friends_path]
    lea rdx, [f_friends_out]
    lea r8, [folder_w]
    call wsprintfW
    lea rcx, [request_path]
    call DeleteFileW
    lea rcx, [friends_path]
    call DeleteFileW
.done:
END_FN

; The game's request: 0 asks for the friends list, a Steam ID invites that friend
FN invite_look
    cmp word [request_path], 0
    je .done
    call GetTickCount64
    cmp rax, [request_at]
    jb .done
    add rax, 200
    mov [request_at], rax
    lea rcx, [request_path]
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
    mov dword [put_done], 0
    mov rcx, rax
    lea rdx, [request_text]
    mov r8d, 31
    lea r9, [put_done]
    mov qword [rsp+32], 0
    call ReadFile
    mov rcx, rbx
    call CloseHandle
    lea rcx, [request_path]
    call DeleteFileW
    mov eax, [put_done]
    test eax, eax
    jz .done
    lea rcx, [request_text]
    mov byte [rcx+rax], 0
    xor r12d, r12d
.digit:
    movzx eax, byte [rcx]
    sub eax, '0'
    cmp eax, 9
    ja .number
    imul r12, r12, 10
    add r12, rax
    inc rcx
    jmp .digit
.number:
    test r12, r12
    jnz .friend
    call friends_list
    jmp .done
.friend:
    cmp qword [lobby_id], 0
    je .done
    mov rcx, [i_friends]
    mov rdx, r12
    CALL_API f_relation
    cmp eax, 3
    jne .done
    mov rcx, [i_match]
    mov rdx, [lobby_id]
    mov r8, r12
    CALL_API f_invite
    mov ebx, eax
    mov rcx, r12
    call json_name
    test bl, bl
    jz .refused
    LOG_BEGIN 'g'
    LOG_TEXT "Invited "
    lea rcx, [j_name]
    call log_z
    LOG_TEXT "."
    LOG_END
    jmp .done
.refused:
    LOG_BEGIN 'e'
    LOG_TEXT "Steam did not send the invite to "
    lea rcx, [j_name]
    call log_z
    LOG_TEXT "."
    LOG_END
.done:
END_FN

; Friends in this game first, then the others online, then the rest
FN friends_list
    lea rdi, [json_buf]
    mov rcx, rdi
    lea rdx, [j_friends]
    call wsprintfA
    add rdi, rax
    mov rcx, [i_friends]
    mov edx, 4
    CALL_API f_count
    mov r14d, eax
    xor r15d, r15d
    mov esi, 2
.pass:
    xor r13d, r13d
.next:
    cmp r13d, r14d
    jge .pass_done
    cmp r15d, INVITE_MAX
    jae .written
    mov rcx, [i_friends]
    mov edx, r13d
    mov r8d, 4
    CALL_API f_friend
    mov r12, rax
    inc r13d
    mov rcx, r12
    call friend_state
    cmp eax, esi
    jne .next
    mov rcx, r12
    call json_name
    lea r8, [j_none]
    lea rax, [j_sep]
    test r15d, r15d
    cmovnz r8, rax
    mov rcx, rdi
    lea rdx, [j_friend]
    mov r9, r12
    mov [rsp+32], rsi
    lea rax, [j_name]
    mov [rsp+40], rax
    call wsprintfA
    add rdi, rax
    inc r15d
    jmp .next
.pass_done:
    dec esi
    jns .pass
.written:
    mov rcx, rdi
    lea rdx, [j_friends_end]
    call wsprintfA
    lea r8, [rdi+rax]
    lea rdx, [json_buf]
    sub r8, rdx
    lea rcx, [friends_path]
    call put_file
END_FN

; 2 in this game, 1 online, 0 offline
FN friend_state
    mov rbx, rcx
    mov qword [played], 0
    mov rcx, [i_friends]
    mov rdx, rbx
    lea r8, [played]
    CALL_API f_played
    test al, al
    jz .online
    mov eax, [played]
    and eax, 0xFFFFFF
    cmp eax, GAME_ID
    jne .online
    mov eax, 2
    jmp .done
.online:
    mov rcx, [i_friends]
    mov rdx, rbx
    CALL_API f_state
    test eax, eax
    setnz al
    movzx eax, al
.done:
END_FN

; The friend's side: wait <dll> <lobby or 0> <answer file> <parent pid>
FN wait_main
    mov rbx, [argv]
    mov rax, [rbx+32]
    mov [wait_path], rax
    mov rcx, [rbx+40]
    call number_w
    mov ecx, 0x100000
    xor edx, edx
    mov r8d, eax
    call OpenProcess
    mov [parent], rax
    test rax, rax
    jz .done
    mov dword [no_network], 1
    call api_open
    test eax, eax
    jnz .done
    mov rcx, [rbx+24]
    call number_w
    test rax, rax
    jz .loop
    mov rcx, rax
    call invite_accepted
.loop:
    call steam_events
    cmp dword [steam_gone], 0
    jne .close
    cmp qword [asked_lobby], 0
    je .waiting
    call GetTickCount64
    cmp rax, [asked_until]
    jb .waiting
    call invite_gone
.waiting:
    mov rcx, [parent]
    mov edx, 100
    call WaitForSingleObject
    test eax, eax
    jnz .loop
.close:
    CALL_API f_shutdown
.done:
    xor eax, eax
END_FN

; rcx = lobby of an invite the player accepted
FN invite_accepted
    cmp qword [wait_path], 0
    je .done
    mov [asked_lobby], rcx
    mov rbx, rcx
    call GetTickCount64
    add rax, 10000
    mov [asked_until], rax
    mov rcx, [i_match]
    mov rdx, rbx
    CALL_API f_ask_data
    test al, al
    jnz .done
    call invite_gone
.done:
END_FN

; Steam's answer: whose game is it?
FN invite_data
    mov rax, [rcx]
    test rax, rax
    jz .done
    cmp rax, [asked_lobby]
    jne .done
    cmp byte [rcx+16], 0
    je .gone
    mov rcx, [i_match]
    mov rdx, rax
    lea r8, [key_who]
    CALL_API f_get_data
    test rax, rax
    jz .gone
    mov r13, [rax]
    cmp r13b, 0
    je .gone
    mov r14, [rax+8]
    mov rcx, [i_friends]
    mov edx, 4
    CALL_API f_count
    mov ebx, eax
.next:
    dec ebx
    js .gone
    mov rcx, [i_friends]
    mov edx, ebx
    mov r8d, 4
    CALL_API f_friend
    mov r12, rax
    mov rcx, rax
    call friend_code
    cmp r13, [code_text]
    jne .next
    cmp r14, [code_text+8]
    jne .next
    mov rcx, [i_match]
    mov rdx, [asked_lobby]
    lea r8, [key_pass]
    CALL_API f_get_data
    xor r15d, r15d
    test rax, rax
    jz .open
    cmp byte [rax], '1'
    jne .open
    mov r15d, 2
.open:
    mov rcx, r12
    call json_name
    mov rcx, r12
    mov edx, r15d
    call invite_write
    jmp .done
.gone:
    call invite_gone
.done:
END_FN

FN invite_gone
    mov byte [j_name], 0
    xor ecx, ecx
    xor edx, edx
    call invite_write
END_FN

FN invite_write
    mov r8, rcx
    mov r9d, edx
    lea rax, [j_name]
    mov [rsp+32], rax
    lea rcx, [json_buf]
    lea rdx, [j_invited]
    call wsprintfA
    mov r8d, eax
    lea rdx, [json_buf]
    mov rcx, [wait_path]
    call put_file
    mov qword [asked_lobby], 0
END_FN
