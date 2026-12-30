; An accepted Steam invite starts the game with "+connect_lobby <number>". The game would refuse to start with it.

section .data
align 2
lobby_flag dw __utf16__('+connect_lobby '),0

section .text
; rcx = command line, replaces the option with spaces and returns its number, or 0
FN take_lobby
    lea rdx, [lobby_flag]
.search:
    cmp word [rcx], 0
    je .none
    xor r8d, r8d
.compare:
    movzx eax, word [rdx+r8*2]
    test eax, eax
    jz .found
    cmp ax, [rcx+r8*2]
    jne .search_next
    inc r8d
    jmp .compare
.search_next:
    add rcx, 2
    jmp .search
.found:
    mov word [rcx], ' '
    add rcx, 2
    dec r8d
    jnz .found
    xor eax, eax
.digit:
    movzx edx, word [rcx]
    sub edx, '0'
    cmp edx, 9
    ja .done
    imul rax, rax, 10
    add rax, rdx
    mov word [rcx], ' '
    add rcx, 2
    jmp .digit
.none:
    xor eax, eax
.done:
END_FN
