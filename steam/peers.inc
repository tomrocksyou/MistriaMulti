; Players connected through Steam

%macro LIST_BEGIN 1
    section .rdata rdata
%1:
    section .text
%endmacro
%macro OP 1+
%defstr op_text %1
    section .rdata rdata
    db op_text,0
    section .text
    %1
%endmacro
%macro LIST_END 0
    section .rdata rdata
    db 0
    section .text
%endmacro

section .data
section .bss
alignb 16
identity resb 144
callback resb 32
messages resq 16
link_status resb 128
retry_at resq 1
report_at resq 1
shown_at resq 1
shown_count resd 1
skipped resd 1

section .text
FN peers_open
    cmp dword [hosting], 0
    je .join
    mov rcx, [i_sockets]
    mov edx, 7
    xor r8d, r8d
    xor r9d, r9d
    CALL_API f_listen
    call lobby_keep
    LOG_BEGIN 'i'
    LOG_TEXT "Hosting. Friends can join through Steam now."
    LOG_END
    jmp .done
.join:
    lea rbx, [peers]
    mov rax, [target]
    mov [rbx+P_ID], rax
    mov rcx, rbx
    call peer_name
    call peer_connect
.done:
END_FN

FN peer_connect
    lea rbx, [peers]
    LOG_BEGIN 'i'
    LOG_TEXT "Joining "
    lea rcx, [rbx+P_NAME]
    call log_z
    LOG_TEXT "..."
    LOG_END
    lea rcx, [identity]
    mov rdx, [rbx+P_ID]
    CALL_API f_set_id
    mov rcx, [i_sockets]
    lea rdx, [identity]
    mov r8d, 7
    xor r9d, r9d
    mov qword [rsp+32], 0
    CALL_API f_connect
    mov [rbx+P_CONN], eax
    mov dword [rbx+P_STATE], 1
    test eax, eax
    jnz .done
    call retry_soon
.done:
END_FN

FN retry_soon
    call GetTickCount64
    add rax, 3000
    mov [retry_at], rax
END_FN

; A Steam name, without characters that could control the window
FN peer_name
    mov rbx, rcx
    mov rcx, [i_friends]
    mov rdx, [rbx+P_ID]
    CALL_API f_name
    lea rdi, [rbx+P_NAME]
    mov ecx, 60
    test rax, rax
    jz .end
.next:
    mov dl, [rax]
    test dl, dl
    jz .end
    cmp dl, 0xC2
    je .replace
    cmp dl, 32
    jb .replace
    cmp dl, 127
    jne .keep
.replace:
    mov dl, '?'
.keep:
    mov [rdi], dl
    inc rax
    inc rdi
    dec ecx
    jnz .next
.end:
    mov byte [rdi], 0
END_FN

; What Steam tells us
FN steam_events
    mov ecx, [steam_pipe]
    CALL_API f_frame
.next:
    mov ecx, [steam_pipe]
    lea rdx, [callback]
    CALL_API f_next
    test al, al
    jz .done
    cmp dword [callback+4], 703
    jne .other
    mov rcx, [callback+8]
    call lobby_answer
    jmp .free
.other:
    cmp dword [callback+4], 103
    jne .status
    mov qword [lobby_id], 0
    mov qword [lobby_call], 0
    mov rcx, [ready_event]
    call ResetEvent
.status:
    cmp dword [callback+4], 333
    jne .data
    mov rcx, [callback+8]
    mov rcx, [rcx]
    call invite_accepted
.data:
    cmp dword [callback+4], 505
    jne .closed
    mov rcx, [callback+8]
    call invite_data
.closed:
    cmp dword [callback+4], 704
    jne .change
    mov dword [steam_gone], 1
.change:
    cmp dword [callback+4], 1221
    jne .free
    mov rcx, [callback+8]
    call connection_changed
.free:
    mov ecx, [steam_pipe]
    CALL_API f_free
    jmp .next
.done:
END_FN

FN find_peer
    lea rax, [peers]
    mov edx, MAX_PEERS
.next:
    cmp [rax+P_CONN], ecx
    je .done
    add rax, P_SIZE
    dec edx
    jnz .next
    xor eax, eax
.done:
END_FN

FN connection_changed
    mov rsi, rcx
    mov ecx, [rsi]
    call find_peer
    mov rbx, rax
    mov edi, [rsi+184]
    test rbx, rbx
    jnz .known
    cmp edi, 1
    jne .done
    cmp dword [hosting], 0
    je .done
    cmp dword [rsi+152], 0
    je .done
    mov rcx, rsi
    call friend_arrives
    jmp .done
.known:
    cmp edi, 3
    je .connected
    cmp edi, 4
    je .lost
    cmp edi, 5
    je .lost
    jmp .done
.turned_away:
    LOG_BEGIN 'e'
    LOG_TEXT "The host turned you away: be friends on Steam, or wait for a free place."
    LOG_END
    jmp .drop
.goodbye:
    cmp dword [hosting], 0
    jne .left
    cmp dword [rbx+P_STATE], 3
    jne .turned_away
    LOG_BEGIN 'i'
    lea rcx, [rbx+P_NAME]
    call log_z
    LOG_TEXT " stopped hosting."
    LOG_END
    jmp .drop
.left:
    LOG_BEGIN 'i'
    lea rcx, [rbx+P_NAME]
    call log_z
    LOG_TEXT " left."
    LOG_END
    jmp .drop
.connected:
    mov dword [rbx+P_STATE], 3
    LOG_BEGIN 'g'
    LOG_TEXT "Connected with "
    lea rcx, [rbx+P_NAME]
    call log_z
    LOG_END
    jmp .done
.lost:
    cmp dword [rsi+188], 1000
    je .goodbye
    LOG_BEGIN 'e'
    lea rcx, [rbx+P_NAME]
    call log_z
    LOG_TEXT ": the connection ended (Steam code "
    mov ecx, [rsi+188]
    call log_num
    LOG_TEXT ")"
    LOG_END
.drop:
    mov rcx, rbx
    call peer_drop
.done:
END_FN

FN friend_arrives
    mov rsi, rcx
    mov rdi, [rsi+16]
    cmp dword [anyone], 0
    jne .allowed
    mov rcx, [i_friends]
    mov rdx, rdi
    CALL_API f_relation
    cmp eax, 3
    jne .refuse
.allowed:
    lea rbx, [peers]
    mov r12d, MAX_PEERS
.same:
    cmp dword [rbx+P_CONN], 0
    je .other
    cmp [rbx+P_ID], rdi
    jne .other
    mov rcx, rbx
    call peer_drop
.other:
    add rbx, P_SIZE
    dec r12d
    jnz .same
    xor ecx, ecx
    call find_peer
    test rax, rax
    jz .refuse
    mov rbx, rax
    mov ecx, LOCAL_IP
    xor edx, edx
    call udp_open
    cmp rax, -1
    je .refuse
    mov [rbx+P_UDP], rax
    mov [rbx+P_ID], rdi
    mov eax, [rsi]
    mov [rbx+P_CONN], eax
    mov dword [rbx+P_STATE], 1
    mov rcx, rbx
    call peer_name
    LOG_BEGIN 'i'
    lea rcx, [rbx+P_NAME]
    call log_z
    LOG_TEXT " is joining..."
    LOG_END
    mov rcx, [i_sockets]
    mov edx, [rbx+P_CONN]
    CALL_API f_accept
    jmp .done
.refuse:
    mov rcx, [i_sockets]
    mov edx, [rsi]
    mov r8d, 1000
    xor r9d, r9d
    mov qword [rsp+32], 0
    CALL_API f_close
    LOG_BEGIN 'e'
    LOG_TEXT "Someone was turned away: not on your Steam friends list, or the game is full."
    LOG_END
.done:
END_FN

FN peer_drop
    mov rbx, rcx
    mov rcx, [i_sockets]
    mov edx, [rbx+P_CONN]
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 0
    CALL_API f_close
    mov rcx, rbx
    call world_close
    mov dword [rbx+P_CONN], 0
    mov dword [rbx+P_STATE], 0
    cmp dword [hosting], 0
    je .guest
    mov rcx, [rbx+P_UDP]
    call closesocket
    mov qword [rbx+P_UDP], -1
    mov qword [rbx+P_SENT], 0
    mov qword [rbx+P_RECV], 0
    mov qword [rbx+P_LAST_S], 0
    mov qword [rbx+P_LAST_R], 0
    jmp .done
.guest:
    call retry_soon
.done:
END_FN

FN peers_reconnect
    cmp dword [hosting], 0
    jne .done
    cmp dword [peers+P_CONN], 0
    jne .done
    call GetTickCount64
    cmp rax, [retry_at]
    jb .done
    call peer_connect
.done:
END_FN

; Sends one frame through Steam
FN send_frame
    mov rbx, rcx
    mov rsi, rdx
    mov r12d, r8d
    mov r13d, r9d
    LIST_BEGIN ..@ops_send
    OP mov rcx, [i_sockets]
    OP mov edx, [rbx+P_CONN]
    OP mov r8, rsi
    OP mov r9d, r12d
    OP mov dword [rsp+32], r13d
    OP mov qword [rsp+40], 0
    OP call [f_send]
    LIST_END
    mov r14d, eax
    cmp eax, 1
    jne .show
    inc qword [rbx+P_SENT]
    mov eax, r12d
    add [rbx+P_BYTES_S], rax
.show:
    call machine_on
    test eax, eax
    jz .done
    call show_allowed
    test eax, eax
    jz .done
    LOG_BEGIN 'm'
    LOG_TEXT "SEND  "
    mov ecx, r12d
    call log_num
    LOG_TEXT " bytes to "
    lea rcx, [rbx+P_NAME]
    call log_z
    LOG_END
    mov rcx, rsi
    mov edx, r12d
    call show_bytes
    lea rcx, [..@ops_send]
    call show_ops
    LOG_BEGIN 'm'
    LOG_TEXT "      edx="
    mov ecx, [rbx+P_CONN]
    call log_hex32
    LOG_TEXT "  r9d="
    mov ecx, r12d
    call log_num
    LOG_TEXT "  [rsp+32]="
    mov ecx, r13d
    call log_num
    LOG_TEXT "  returned eax="
    mov ecx, r14d
    call log_num
    LOG_END
.done:
    mov eax, r14d
END_FN

; Takes everything Steam has for us
FN peers_receive
    lea rbx, [peers]
    mov r15d, MAX_PEERS
.peer:
    cmp dword [rbx+P_CONN], 0
    je .skip
    mov r13d, 8
.batch:
    LIST_BEGIN ..@ops_receive
    OP mov rcx, [i_sockets]
    OP mov edx, [rbx+P_CONN]
    OP lea r8, [messages]
    OP mov r9d, 16
    OP call [f_receive]
    LIST_END
    mov r14d, eax
    test eax, eax
    jle .skip
    xor r12d, r12d
.message:
    lea rax, [messages]
    mov rsi, [rax+r12*8]
    mov rcx, rbx
    mov rdx, [rsi]
    mov r8d, [rsi+8]
    call frame_arrived
    mov rcx, rsi
    CALL_API f_release
    inc r12d
    cmp r12d, r14d
    jb .message
    cmp r14d, 16
    jne .skip
    dec r13d
    jnz .batch
.skip:
    add rbx, P_SIZE
    dec r15d
    jnz .peer
END_FN

FN frame_arrived
    mov rbx, rcx
    mov rsi, rdx
    mov r12d, r8d
    cmp r12d, 2
    jb .done
    cmp r12d, FRAME_MAX+2
    ja .done
    inc qword [rbx+P_RECV]
    mov eax, r12d
    add [rbx+P_BYTES_R], rax
    call machine_on
    test eax, eax
    jz .handle
    call show_allowed
    test eax, eax
    jz .handle
    LOG_BEGIN 'm'
    LOG_TEXT "RECV  "
    mov ecx, r12d
    call log_num
    LOG_TEXT " bytes from "
    lea rcx, [rbx+P_NAME]
    call log_z
    LOG_END
    mov rcx, rsi
    mov edx, r12d
    call show_bytes
    lea rcx, [..@ops_receive]
    call show_ops
.handle:
    mov al, [rsi]
    cmp al, 'U'
    je .game
    cmp al, 'O'
    je .open
    mov cl, [rsi+1]
    cmp cl, [rbx+P_WORLDNO]
    jne .done
    cmp dword [rbx+P_TCPSTATE], 1
    jne .done
    cmp al, 'D'
    je .data
    cmp al, 'C'
    jne .done
    mov rcx, rbx
    call world_close
    cmp dword [hosting], 0
    jne .done
    cmp qword [rbx+P_WORLD], 1024
    jb .done
    LOG_BEGIN 'g'
    LOG_TEXT "World downloaded ("
    mov rcx, [rbx+P_WORLD]
    shr rcx, 10
    call log_num
    LOG_TEXT " KB)"
    LOG_END
    jmp .done
.data:
    mov rcx, rbx
    lea rdx, [rsi+2]
    lea r8d, [r12-2]
    call world_deliver
    jmp .done
.open:
    cmp dword [hosting], 0
    je .done
    mov rcx, rbx
    mov dl, [rsi+1]
    call world_open
    jmp .done
.game:
    cmp r12d, 1501
    ja .done
    mov rcx, rbx
    lea rdx, [rsi+1]
    lea r8d, [r12-1]
    call game_deliver
.done:
END_FN

FN reliable_waiting
    mov edx, [rcx+P_CONN]
    mov rcx, [i_sockets]
    lea r8, [link_status]
    xor r9d, r9d
    mov qword [rsp+32], 0
    CALL_API f_status
    mov eax, [link_status+40]
    add eax, [link_status+44]
END_FN

; Every ten seconds: how much went back and forth
FN peers_report
    call GetTickCount64
    cmp rax, [report_at]
    jb .done
    add rax, 10000
    mov [report_at], rax
    call lobby_keep
    lea rbx, [peers]
    mov r15d, MAX_PEERS
.next:
    cmp dword [rbx+P_STATE], 3
    jne .skip
    mov r12, [rbx+P_SENT]
    mov r13, [rbx+P_RECV]
    mov rax, r12
    sub r12, [rbx+P_LAST_S]
    mov [rbx+P_LAST_S], rax
    mov rax, r13
    sub r13, [rbx+P_LAST_R]
    mov [rbx+P_LAST_R], rax
    mov rax, r12
    or rax, r13
    jz .skip
    mov rcx, rbx
    call reliable_waiting
    LOG_BEGIN 'i'
    lea rcx, [rbx+P_NAME]
    call log_z
    LOG_TEXT ": sent "
    LOG_NUM r12
    LOG_TEXT ", received "
    LOG_NUM r13
    LOG_TEXT " messages, delay "
    mov ecx, [link_status+4]
    call log_num
    LOG_TEXT " ms"
    LOG_END
.skip:
    add rbx, P_SIZE
    dec r15d
    jnz .next
.done:
END_FN

FN peers_close
    call lobby_close
    lea rbx, [peers]
    mov r15d, MAX_PEERS
.next:
    mov edx, [rbx+P_CONN]
    test edx, edx
    jz .skip
    mov rcx, [i_sockets]
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 1
    CALL_API f_close
.skip:
    add rbx, P_SIZE
    dec r15d
    jnz .next
    mov ecx, 300
    call Sleep
    CALL_API f_shutdown
END_FN

; Machine view: at most four messages a second
FN show_allowed
    call GetTickCount64
    mov rbx, rax
    sub rax, [shown_at]
    cmp rax, 1000
    jb .same
    mov [shown_at], rbx
    mov dword [shown_count], 0
    cmp dword [skipped], 0
    je .same
    LOG_BEGIN 'm'
    LOG_TEXT "      (and "
    mov ecx, [skipped]
    call log_num
    LOG_TEXT " more)"
    LOG_END
    mov dword [skipped], 0
.same:
    cmp dword [shown_count], 4
    jae .no
    inc dword [shown_count]
    mov eax, 1
    jmp .done
.no:
    inc dword [skipped]
    xor eax, eax
.done:
END_FN

FN show_ops
    mov rsi, rcx
.next:
    cmp byte [rsi], 0
    je .done
    LOG_BEGIN 'm'
    LOG_TEXT "      "
    mov rcx, rsi
    call log_z
    LOG_END
.skip:
    inc rsi
    cmp byte [rsi-1], 0
    jne .skip
    jmp .next
.done:
END_FN

; Up to 96 bytes, as numbers and as text. Login messages stay hidden.
FN show_bytes
    mov rsi, rcx
    mov r12d, edx
    cmp r12d, 5
    jb .show
    cmp dword [rsi+1], 'MSAU'
    jne .show
    LOG_BEGIN 'm'
    LOG_TEXT "      (login message, hidden)"
    LOG_END
    jmp .done
.show:
    mov eax, 96
    cmp r12d, eax
    cmova r12d, eax
    xor r13d, r13d
.row:
    cmp r13d, r12d
    jae .done
    LOG_BEGIN 'm'
    LOG_TEXT "      "
    xor r14d, r14d
.hex:
    lea eax, [r13+r14]
    cmp eax, r12d
    jae .blank
    mov cl, [rsi+rax]
    call log_byte
    mov cl, ' '
    call log_char
    jmp .hex_next
.blank:
    LOG_TEXT "   "
.hex_next:
    inc r14d
    cmp r14d, 16
    jb .hex
    LOG_TEXT " "
    xor r14d, r14d
.text:
    lea eax, [r13+r14]
    cmp eax, r12d
    jae .row_done
    mov cl, [rsi+rax]
    cmp cl, 32
    jb .dot
    cmp cl, 127
    jb .print
.dot:
    mov cl, '.'
.print:
    call log_char
    inc r14d
    cmp r14d, 16
    jb .text
.row_done:
    LOG_END
    add r13d, 16
    jmp .row
.done:
END_FN
