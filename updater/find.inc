; find the game through Steam

extern RegOpenKeyExW, RegQueryValueExW, RegCloseKey, MultiByteToWideChar

section .data
WSTR fg_e_game, "MISTRIMULTI_GAME_DIR"
WSTR fg_e_steam, "MISTRIMULTI_STEAM_DIR"
WSTR fg_key_user, "Software\Valve\Steam"
WSTR fg_key_machine, "SOFTWARE\WOW6432Node\Valve\Steam"
WSTR fg_v_user, "SteamPath"
WSTR fg_v_machine, "InstallPath"
WSTR fg_f_game, "%s\steamapps\common\Fields of Mistria"
WSTR fg_f_vdf, "%s\steamapps\libraryfolders.vdf"
fg_path db '"path"'
fg_path_len equ $ - fg_path

section .bss
fg_only resd 1
fg_size resd 1
fg_hkey resq 1
fg_steam resw 520
fg_lib resw 520
fg_text resb 1040

section .text
FN game_here
    lea rcx, [game_dir]
    lea rdx, [suffix_maybe]
    lea r8, [path_tmp]
    call join_wide
    lea rcx, [path_tmp]
    call file_exists
END_FN

; rcx = Steam library folder
FN library_try
    mov r12, rcx
    call lstrlenW
    cmp eax, 460
    ja .no
    lea rcx, [game_dir]
    lea rdx, [fg_f_game]
    mov r8, r12
    call wsprintfW
    call game_here
    jmp .d
.no:
    xor eax, eax
.d:
END_FN

; looks in fg_steam and in every library it lists
FN steam_libraries
    lea rcx, [fg_steam]
    call library_try
    test eax, eax
    jnz .d
    lea rcx, [fg_steam]
    call lstrlenW
    cmp eax, 460
    ja .no
    lea rcx, [path_tmp]
    lea rdx, [fg_f_vdf]
    lea r8, [fg_steam]
    call wsprintfW
    lea rcx, [path_tmp]
    lea rdx, [http_buf]
    mov r8d, HTTP_MAX
    call read_file
    cmp rax, 0
    jle .no
    lea r12, [http_buf]
    lea r13, [r12+rax]
    mov byte [r13], 0
.next:
    cmp r12, r13
    jae .no
    mov rcx, r12
    mov rdx, r13
    sub rdx, r12
    lea r8, [fg_path]
    mov r9d, fg_path_len
    call find_bytes
    test rax, rax
    jz .no
    lea r12, [rax+fg_path_len]
.gap:
    mov al, [r12]
    inc r12
    cmp al, ' '
    je .gap
    cmp al, 9
    je .gap
    cmp al, '"'
    jne .next
    lea rdi, [fg_text]
    xor ecx, ecx
.char:
    mov al, [r12]
    cmp al, 32
    jb .next
    inc r12
    cmp al, '"'
    je .end
    cmp al, '\'
    jne .put
    cmp byte [r12], '\'
    jne .put
    inc r12
.put:
    mov [rdi+rcx], al
    inc ecx
    cmp ecx, 1000
    jb .char
    jmp .next
.end:
    mov byte [rdi+rcx], 0
    mov ecx, 65001
    xor edx, edx
    lea r8, [fg_text]
    mov r9d, -1
    lea rax, [fg_lib]
    mov [rsp+32], rax
    mov qword [rsp+40], 500
    call MultiByteToWideChar
    test eax, eax
    jz .next
    lea rcx, [fg_lib]
    call library_try
    test eax, eax
    jz .next
    jmp .d
.no:
    xor eax, eax
.d:
END_FN

; rcx = root key, rdx = key, r8 = value
FN steam_registry
    mov r12, r8
    xor r8d, r8d
    mov r9d, 0x20019
    lea rax, [fg_hkey]
    mov [rsp+32], rax
    call RegOpenKeyExW
    test eax, eax
    jnz .no
    lea rdi, [fg_steam]
    xor eax, eax
    mov ecx, 520
    rep stosw
    mov dword [fg_size], 1000
    mov rcx, [fg_hkey]
    mov rdx, r12
    xor r8d, r8d
    xor r9d, r9d
    lea rax, [fg_steam]
    mov [rsp+32], rax
    lea rax, [fg_size]
    mov [rsp+40], rax
    call RegQueryValueExW
    mov r12d, eax
    mov rcx, [fg_hkey]
    call RegCloseKey
    test r12d, r12d
    jnz .no
    cmp word [fg_steam], 0
    je .no
    call steam_libraries
    jmp .d
.no:
    xor eax, eax
.d:
END_FN

FN steam_search
    mov dword [fg_only], 0
    lea rcx, [fg_e_game]
    lea rdx, [game_dir]
    mov r8d, 500
    call GetEnvironmentVariableW
    test eax, eax
    jz .steam
    cmp eax, 500
    jae .steam
    call game_here
    test eax, eax
    jnz .d
.steam:
    lea rcx, [fg_e_steam]
    lea rdx, [fg_steam]
    mov r8d, 500
    call GetEnvironmentVariableW
    test eax, eax
    jz .registry
    cmp eax, 500
    jae .registry
    mov dword [fg_only], 1
    call steam_libraries
    jmp .d
.registry:
    mov ecx, 0x80000001
    lea rdx, [fg_key_user]
    lea r8, [fg_v_user]
    call steam_registry
    test eax, eax
    jnz .d
    mov ecx, 0x80000002
    lea rdx, [fg_key_machine]
    lea r8, [fg_v_machine]
    call steam_registry
.d:
END_FN
