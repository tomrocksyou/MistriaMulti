; This computer's side: the game's own connection program and the world download

LOCAL_IP equ 0x0100007F
STEAM_IP equ 0x01004D7F
WORLD_PORT equ 0x5F1E
GAME_PORT equ 0x611E
WORLD_CHUNK equ 8192
WORLD_QUEUE equ 32768

section .bss
wsa_info resb 512
listen_socket resq 1
address resb 16
address_length resd 1
one resd 1
poll_list resb 32*16
alignb 16
frame resb 65536

section .text
FN local_open
    mov ecx, 1
    call timeBeginPeriod
    mov dword [one], 1
    mov qword [listen_socket], -1
    mov ecx, 0x202
    lea rdx, [wsa_info]
    call WSAStartup
    lea rbx, [peers]
    mov esi, MAX_PEERS
    lea rdi, [pend_bufs]
.clear:
    mov qword [rbx+P_UDP], -1
    mov qword [rbx+P_TCP], -1
    mov [rbx+P_PENDBUF], rdi
    add rdi, FRAME_MAX+16
    add rbx, P_SIZE
    dec esi
    jnz .clear
    cmp dword [hosting], 0
    jne .ok
    mov ecx, STEAM_IP
    mov edx, GAME_PORT
    call udp_open
    mov [peers+P_UDP], rax
    cmp rax, -1
    je .bad
    mov ecx, 2
    mov edx, 1
    mov r8d, 6
    call socket
    mov [listen_socket], rax
    mov ecx, STEAM_IP
    mov edx, WORLD_PORT
    call set_address
    mov rcx, [listen_socket]
    lea rdx, [address]
    mov r8d, 16
    call bind
    test eax, eax
    jnz .bad
    mov rcx, [listen_socket]
    mov edx, 4
    call listen
    mov rcx, [listen_socket]
    call no_wait
.ok:
    mov eax, 1
    jmp .done
.bad:
    xor eax, eax
.done:
END_FN

FN set_address
    mov word [address], 2
    mov [address+2], dx
    mov [address+4], ecx
    mov qword [address+8], 0
END_FN

FN no_wait
    mov edx, 0x8004667e
    lea r8, [one]
    call ioctlsocket
END_FN

FN udp_open
    call set_address
    mov ecx, 2
    mov edx, 2
    mov r8d, 17
    call socket
    mov rbx, rax
    cmp rax, -1
    je .done
    mov rcx, rbx
    lea rdx, [address]
    mov r8d, 16
    call bind
    test eax, eax
    jz .ready
    mov rcx, rbx
    call closesocket
    mov rax, -1
    jmp .done
.ready:
    mov rcx, rbx
    call no_wait
    mov rax, rbx
.done:
END_FN

; Sleeps until something local arrives, 2 ms at most
FN local_wait
    lea rdi, [poll_list]
    xor esi, esi
    lea rbx, [peers]
    mov r12d, MAX_PEERS
.next:
    mov rax, [rbx+P_UDP]
    cmp rax, -1
    je .tcp
    mov [rdi], rax
    mov dword [rdi+8], 0x100
    add rdi, 16
    inc esi
.tcp:
    mov rax, [rbx+P_TCP]
    cmp rax, -1
    je .skip
    cmp dword [rbx+P_PEND], 0
    jne .skip
    cmp dword [rbx+P_FULL], 0
    jne .skip
    mov [rdi], rax
    mov dword [rdi+8], 0x100
    add rdi, 16
    inc esi
.skip:
    add rbx, P_SIZE
    dec r12d
    jnz .next
    test esi, esi
    jz .sleep
    lea rcx, [poll_list]
    mov edx, esi
    mov r8d, 2
    call WSAPoll
    jmp .done
.sleep:
    mov ecx, 2
    call Sleep
.done:
END_FN

FN local_receive
    lea rbx, [peers]
    mov r12d, MAX_PEERS
.next:
    cmp qword [rbx+P_UDP], -1
    je .skip
    mov rcx, rbx
    call game_receive
    cmp dword [rbx+P_STATE], 3
    jne .skip
    mov rcx, rbx
    call world_accept
    mov rcx, rbx
    call world_receive
.skip:
    add rbx, P_SIZE
    dec r12d
    jnz .next
END_FN

; Game packets: this computer to Steam
FN game_receive
    mov rbx, rcx
    mov r15d, 64
.next:
    dec r15d
    jz .done
    mov dword [address_length], 16
    mov rcx, [rbx+P_UDP]
    lea rdx, [frame+1]
    mov r8d, 4096
    xor r9d, r9d
    lea rax, [address]
    mov [rsp+32], rax
    lea rax, [address_length]
    mov [rsp+40], rax
    call recvfrom
    test eax, eax
    jg .got
    jz .next
    call WSAGetLastError
    cmp eax, 10054
    je .next
    jmp .done
.got:
    mov r14d, eax
    cmp byte [address+4], 127
    jne .next
    cmp dword [hosting], 0
    jne .send
    mov rax, [address]
    mov [rbx+P_FROM], rax
    mov qword [rbx+P_FROM+8], 0
    mov dword [rbx+P_HASFROM], 1
.send:
    cmp dword [rbx+P_STATE], 3
    jne .next
    mov byte [frame], 'U'
    mov rcx, rbx
    lea rdx, [frame]
    lea r8d, [r14+1]
    mov r9d, 1
    call send_frame
    jmp .next
.done:
END_FN

; Game packets: Steam to this computer
FN game_deliver
    mov rbx, rcx
    mov rsi, rdx
    mov edi, r8d
    cmp dword [hosting], 0
    je .guest
    mov eax, [target]
    xchg al, ah
    movzx edx, ax
    mov ecx, LOCAL_IP
    call set_address
    lea rax, [address]
    jmp .send
.guest:
    cmp dword [rbx+P_HASFROM], 0
    je .done
    lea rax, [rbx+P_FROM]
.send:
    mov [rsp+32], rax
    mov qword [rsp+40], 16
    mov rcx, [rbx+P_UDP]
    mov rdx, rsi
    mov r8d, edi
    xor r9d, r9d
    call sendto
.done:
END_FN

; World download: a new one starts on the guest
FN world_accept
    mov rbx, rcx
    cmp dword [rbx+P_TCPSTATE], 0
    jne .done
    mov rcx, [listen_socket]
    cmp rcx, -1
    je .done
    xor edx, edx
    xor r8d, r8d
    call accept
    cmp rax, -1
    je .done
    mov [rbx+P_TCP], rax
    mov rcx, rax
    call no_wait
    mov dword [rbx+P_TCPSTATE], 1
    mov dword [rbx+P_PEND], 0
    mov qword [rbx+P_WORLD], 0
    inc byte [rbx+P_WORLDNO]
    mov rcx, rbx
    mov edx, 'O'
    call world_signal
    LOG_BEGIN 'i'
    LOG_TEXT "Downloading the world..."
    LOG_END
.done:
END_FN

FN world_signal
    mov [rsp+48], dl
    mov al, [rcx+P_WORLDNO]
    mov [rsp+49], al
    lea rdx, [rsp+48]
    mov r8d, 2
    mov r9d, 9
    call send_frame
END_FN

; World download: this computer to Steam
FN world_receive
    mov rbx, rcx
    mov dword [rbx+P_FULL], 0
    mov r15d, 5
.next:
    dec r15d
    jz .done
    cmp dword [rbx+P_TCPSTATE], 1
    jne .done
    cmp dword [rbx+P_PEND], 0
    jne .send
    mov rcx, rbx
    call reliable_waiting
    cmp eax, WORLD_QUEUE
    ja .full
    mov rsi, [rbx+P_PENDBUF]
    mov rcx, [rbx+P_TCP]
    lea rdx, [rsi+2]
    mov r8d, WORLD_CHUNK
    xor r9d, r9d
    call recv
    test eax, eax
    jg .got
    jz .ended
    call WSAGetLastError
    cmp eax, 10035
    je .done
.ended:
    mov rcx, rbx
    mov edx, 'C'
    call world_signal
    mov rcx, rbx
    call world_close
    jmp .done
.got:
    mov byte [rsi], 'D'
    mov cl, [rbx+P_WORLDNO]
    mov [rsi+1], cl
    add eax, 2
    mov [rbx+P_PEND], eax
.send:
    mov rcx, rbx
    mov rdx, [rbx+P_PENDBUF]
    mov r8d, [rbx+P_PEND]
    mov r9d, 9
    call send_frame
    cmp eax, 1
    jne .done
    mov eax, [rbx+P_PEND]
    add [rbx+P_WORLD], rax
    mov dword [rbx+P_PEND], 0
    jmp .next
.full:
    mov dword [rbx+P_FULL], 1
.done:
END_FN

FN world_close
    mov rbx, rcx
    mov rcx, [rbx+P_TCP]
    cmp rcx, -1
    je .clear
    call closesocket
.clear:
    mov qword [rbx+P_TCP], -1
    mov dword [rbx+P_TCPSTATE], 0
    mov dword [rbx+P_PEND], 0
END_FN

; World download: the host opens its side
FN world_open
    mov rbx, rcx
    mov [rbx+P_WORLDNO], dl
    mov rcx, rbx
    call world_close
    call GetTickCount64
    mov rcx, rax
    sub rcx, [rbx+P_OPENED]
    cmp rcx, 500
    jb .bad
    mov [rbx+P_OPENED], rax
    mov ecx, 2
    mov edx, 1
    mov r8d, 6
    call socket
    mov rsi, rax
    cmp rax, -1
    je .bad
    mov rcx, rsi
    call no_wait
    mov ecx, LOCAL_IP
    mov edx, WORLD_PORT
    call set_address
    mov rcx, rsi
    lea rdx, [address]
    mov r8d, 16
    call connect
    mov [poll_list], rsi
    mov dword [poll_list+8], 0x10
    lea rcx, [poll_list]
    mov edx, 1
    mov r8d, 50
    call WSAPoll
    cmp eax, 1
    jne .refused
    cmp word [poll_list+10], 0x10
    jne .refused
    mov [rbx+P_TCP], rsi
    mov dword [rbx+P_TCPSTATE], 1
    mov qword [rbx+P_WORLD], 0
    LOG_BEGIN 'i'
    lea rcx, [rbx+P_NAME]
    call log_z
    LOG_TEXT " asks for the world"
    LOG_END
    jmp .done
.refused:
    mov rcx, rsi
    call closesocket
.bad:
    mov rcx, rbx
    mov edx, 'C'
    call world_signal
.done:
END_FN

; World download: Steam to this computer
FN world_deliver
    mov rbx, rcx
    mov rsi, rdx
    mov edi, r8d
    mov eax, r8d
    add [rbx+P_WORLD], rax
    mov r15d, 5000
    cmp dword [hosting], 0
    je .next
    mov r15d, 1
    cmp edi, 1024
    ja .failed
.next:
    test edi, edi
    jz .done
    mov rcx, [rbx+P_TCP]
    mov rdx, rsi
    mov r8d, edi
    xor r9d, r9d
    call send
    test eax, eax
    jle .wait
    movsxd rax, eax
    add rsi, rax
    sub edi, eax
    jmp .next
.wait:
    call WSAGetLastError
    cmp eax, 10035
    jne .failed
    dec r15d
    jz .failed
    mov ecx, 1
    call Sleep
    jmp .next
.failed:
    mov rcx, rbx
    mov edx, 'C'
    call world_signal
    mov rcx, rbx
    call world_close
.done:
END_FN
