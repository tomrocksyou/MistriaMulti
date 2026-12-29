; Log lines

%macro LOG_BEGIN 1
    mov ecx, %1
    call log_begin
%endmacro
%macro LOG_TEXT 1
    section .rdata rdata
%%text: db %1,0
    section .text
    lea rcx, [%%text]
    call log_z
%endmacro
%macro LOG_NUM 1
    mov rcx, %1
    call log_num
%endmacro
%macro LOG_END 0
    call log_end
%endmacro

section .data
align 2
ring_name_format dw __utf16__('Local\MMSteam-%u'),0
hex_digits db '0123456789abcdef'
section .bss
alignb 16
line_buf resb 4096
line_at resq 1
line_type resd 1
ring resq 1
log_file resq 1
log_written resd 1
local_time resw 8
ring_name resw 64

section .text
FN log_open
    call GetCurrentProcessId
    lea rcx, [ring_name]
    lea rdx, [ring_name_format]
    mov r8d, eax
    call wsprintfW
    mov rcx, -1
    xor edx, edx
    mov r8d, 4
    xor r9d, r9d
    mov qword [rsp+32], RING_SIZE+RING_HEAD
    lea rax, [ring_name]
    mov [rsp+40], rax
    call CreateFileMappingW
    test rax, rax
    jz .done
    mov rcx, rax
    mov edx, 2
    xor r8d, r8d
    xor r9d, r9d
    mov qword [rsp+32], 0
    call MapViewOfFile
    mov [ring], rax
.done:
END_FN

FN open_log_file
    mov edx, 0x40000000
    mov r8d, 3
    xor r9d, r9d
    mov qword [rsp+32], 2
    mov qword [rsp+40], 0x80
    mov qword [rsp+48], 0
    call CreateFileW
    cmp rax, -1
    je .done
    mov [log_file], rax
.done:
END_FN

FN log_begin
    mov [line_type], ecx
    lea rdi, [line_buf]
    mov [rdi], cl
    inc rdi
    mov [line_at], rdi
    cmp ecx, 'm'
    je .done
    lea rcx, [local_time]
    call GetLocalTime
    mov cl, '['
    call log_char
    movzx ecx, word [local_time+8]
    call log_two
    mov cl, ':'
    call log_char
    movzx ecx, word [local_time+10]
    call log_two
    mov cl, ':'
    call log_char
    movzx ecx, word [local_time+12]
    call log_two
    mov cl, ']'
    call log_char
    mov cl, ' '
    call log_char
.done:
END_FN

FN log_char
    mov rax, [line_at]
    lea rdx, [line_buf+4000]
    cmp rax, rdx
    jae .done
    mov [rax], cl
    inc rax
    mov [line_at], rax
.done:
END_FN

FN log_two
    mov eax, ecx
    xor edx, edx
    mov ecx, 10
    div ecx
    lea ebx, [rdx+'0']
    lea ecx, [rax+'0']
    call log_char
    mov ecx, ebx
    call log_char
END_FN

FN log_z
    mov rsi, rcx
.next:
    mov cl, [rsi]
    test cl, cl
    jz .done
    call log_char
    inc rsi
    jmp .next
.done:
END_FN

FN log_num
    mov rax, rcx
    lea rdi, [rsp+80]
    mov rsi, rdi
    mov ebx, 10
.digits:
    xor edx, edx
    div rbx
    add dl, '0'
    dec rdi
    mov [rdi], dl
    test rax, rax
    jnz .digits
.print:
    cmp rdi, rsi
    jae .done
    mov cl, [rdi]
    call log_char
    inc rdi
    jmp .print
.done:
END_FN

FN log_byte
    movzx ebx, cl
    lea rsi, [hex_digits]
    mov eax, ebx
    shr eax, 4
    mov cl, [rsi+rax]
    call log_char
    and ebx, 15
    mov cl, [rsi+rbx]
    call log_char
END_FN

FN log_hex32
    mov ebx, ecx
    mov esi, 4
.next:
    rol ebx, 8
    mov cl, bl
    call log_byte
    dec esi
    jnz .next
END_FN

FN log_end
    mov cl, 10
    call log_char
    lea rsi, [line_buf]
    mov rdi, [line_at]
    sub rdi, rsi
    mov rbx, [ring]
    test rbx, rbx
    jz .file
    mov rax, [rbx+R_POS]
    xor ecx, ecx
.copy:
    mov rdx, rax
    and edx, RING_SIZE-1
    mov r8b, [rsi+rcx]
    lea r9, [rbx+RING_HEAD]
    mov [r9+rdx], r8b
    inc rax
    inc rcx
    cmp rcx, rdi
    jb .copy
    mov [rbx+R_POS], rax
.file:
    mov rcx, [log_file]
    test rcx, rcx
    jz .done
    lea rdx, [rsi+1]
    lea r8d, [rdi-1]
    lea r9, [log_written]
    mov qword [rsp+32], 0
    call WriteFile
.done:
END_FN

; Is the machine view on?
FN machine_on
    mov eax, [force_machine]
    test eax, eax
    jnz .done
    mov rcx, [ring]
    test rcx, rcx
    jz .done
    mov eax, [rcx+R_MACHINE]
.done:
END_FN
