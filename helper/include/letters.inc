; The next letter of a name. rsi = text, moved past it.
; eax = its bytes, edx = how many (1 or 2). "_" for letters the game cannot show.
name_letter:
    movzx eax, byte [rsi]
    inc rsi
    mov edx, 1
    cmp al, 0x80
    jae .wide
    cmp al, 32
    jb .replace
    cmp al, 127
    je .replace
    cmp al, '"'
    je .replace
    cmp al, '\'
    je .replace
    ret
.wide:
    mov ah, [rsi]
    mov edx, eax
    and edx, 0xC000
    cmp edx, 0x8000
    jne .single
    push rcx
    lea rcx, [letter_ranges]
.look:
    mov edx, [rcx]
    add rcx, 3
    and edx, 0xFFFFFF
    jz .unknown
    cmp al, dl
    jne .look
    cmp ah, dh
    jb .look
    shr edx, 16
    cmp ah, dl
    ja .look
    pop rcx
    inc rsi
    mov edx, 2
    ret
.unknown:
    pop rcx
.rest:
    movzx eax, byte [rsi]
    and al, 0xC0
    cmp al, 0x80
    jne .single
    inc rsi
    jmp .rest
.single:
    mov edx, 1
.replace:
    mov eax, '_'
    ret

; First byte, second byte from, to: accents, Russian, Ukrainian
letter_ranges:
    db 0xC3,0x80,0x8F, 0xC3,0x91,0x9D, 0xC3,0x9F,0xAF, 0xC3,0xB1,0xB6, 0xC3,0xB8,0xBD, 0xC3,0xBF,0xBF
    db 0xD0,0x81,0x81, 0xD0,0x84,0x84, 0xD0,0x86,0x87, 0xD0,0x90,0xBF
    db 0xD1,0x80,0x8F, 0xD1,0x91,0x91, 0xD1,0x94,0x94, 0xD1,0x96,0x97, 0xD2,0x90,0x91
    dd 0
