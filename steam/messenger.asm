; Steam messenger

extern GetTickCount64, CreateFileW, CloseHandle, Sleep, GetLocalTime, CreateEventW, SetEvent, ResetEvent
extern GetCurrentProcessId, CreateFileMappingW, OpenFileMappingW, MapViewOfFile, OpenProcess, WaitForSingleObject
extern GetModuleFileNameW, GetSystemDirectoryW, CreateProcessW, AllocConsole, SetConsoleMode, GetConsoleMode, SetConsoleTitleW
extern SetConsoleOutputCP, PeekConsoleInputW, ReadConsoleInputW, GetConsoleWindow, SetWindowPos, SetForegroundWindow, GetForegroundWindow, FindWindowW, wsprintfW
extern WSAStartup, WSAGetLastError, socket, bind, listen, accept, connect, send, recv, sendto, recvfrom
extern ioctlsocket, closesocket, WSAPoll, timeBeginPeriod, ReadFile, DeleteFileW, MoveFileExW

%include "layout.inc"
%include "log.inc"
%include "letters.inc"
%include "api.inc"
%include "local.inc"
%include "peers.inc"
%include "lobby.inc"
%include "friends.inc"
%include "invite.inc"
%include "window.inc"

section .data
align 2
mode_host_w dw __utf16__('host'),0
mode_join_w dw __utf16__('join'),0
mode_view_w dw __utf16__('view'),0
mode_friends_w dw __utf16__('friends'),0
mode_wait_w dw __utf16__('wait'),0
stop_name_format dw __utf16__('Local\MMSteamStop-%u'),0
ready_name_format dw __utf16__('Local\MMSteamReady-%u'),0

section .text

; Start
FN messenger_main
    call GetCommandLineW
    mov rcx, rax
    lea rdx, [argc]
    call CommandLineToArgvW
    mov [argv], rax
    test rax, rax
    jz .usage
    cmp dword [argc], 3
    jb .usage
    mov rbx, rax
    mov rcx, [rbx+8]
    lea rdx, [mode_view_w]
    call same_w
    test eax, eax
    jnz .view
    cmp dword [argc], 4
    jb .usage
    mov rcx, [rbx+8]
    lea rdx, [mode_friends_w]
    call same_w
    test eax, eax
    jnz .friends
    mov rcx, [rbx+8]
    lea rdx, [mode_wait_w]
    call same_w
    test eax, eax
    jnz .wait
    mov rcx, [rbx+8]
    lea rdx, [mode_host_w]
    call same_w
    mov [hosting], eax
    test eax, eax
    jnz .run
    mov rcx, [rbx+8]
    lea rdx, [mode_join_w]
    call same_w
    test eax, eax
    jz .usage
.run:
    mov rcx, [rbx+24]
    call number_w
    mov [target], rax
    cmp dword [argc], 5
    jb .started
    mov rcx, [rbx+32]
    call read_flags
    cmp dword [argc], 6
    jb .started
    mov rcx, [rbx+40]
    call open_log_file
    mov rcx, [rbx+40]
    call invite_open
    cmp dword [argc], 7
    jb .started
    mov rcx, [rbx+48]
    call number_w
    mov ecx, 0x100000
    xor edx, edx
    mov r8d, eax
    call OpenProcess
    mov [parent], rax
    test rax, rax
    jnz .started
    xor ecx, ecx
    call ExitProcess
.started:
    call log_open
    call stop_event_open
    call window_start
    call session
    mov ecx, eax
    call ExitProcess
.view:
    mov rcx, [rbx+16]
    call window_main
    xor ecx, ecx
    call ExitProcess
.friends:
    mov rcx, [rbx+24]
    call friends_main
    mov ecx, eax
    call ExitProcess
.wait:
    cmp dword [argc], 6
    jb .usage
    call wait_main
    mov ecx, eax
    call ExitProcess
.usage:
    call steam_identity_main
END_FN

FN stop_event_open
    lea rcx, [stop_name_format]
    call event_open
    mov [stop_event], rax
    lea rcx, [ready_name_format]
    call event_open
    mov [ready_event], rax
END_FN

FN event_open
    mov rbx, rcx
    call GetCurrentProcessId
    lea rcx, [ring_name]
    mov rdx, rbx
    mov r8d, eax
    call wsprintfW
    xor ecx, ecx
    mov edx, 1
    xor r8d, r8d
    lea r9, [ring_name]
    call CreateEventW
END_FN

FN same_w
.next:
    mov ax, [rcx]
    cmp ax, [rdx]
    jne .no
    add rcx, 2
    add rdx, 2
    test ax, ax
    jnz .next
    mov eax, 1
    jmp .done
.no:
    xor eax, eax
.done:
END_FN

FN number_w
    xor eax, eax
.next:
    movzx edx, word [rcx]
    sub edx, '0'
    cmp edx, 9
    ja .done
    imul rax, rax, 10
    add rax, rdx
    add rcx, 2
    jmp .next
.done:
END_FN

; Flags: w window, a anyone may join, m machine lines in the log, p the game has a password
FN read_flags
.next:
    movzx eax, word [rcx]
    add rcx, 2
    test eax, eax
    jz .done
    cmp eax, 'w'
    jne .a
    mov dword [want_window], 1
.a:
    cmp eax, 'a'
    jne .m
    mov dword [anyone], 1
.m:
    cmp eax, 'm'
    jne .p
    mov dword [force_machine], 1
.p:
    cmp eax, 'p'
    jne .next
    mov dword [has_password], 1
    jmp .next
.done:
END_FN

; Main loop
FN session
    call api_open
    test eax, eax
    jnz .failed
    call local_open
    test eax, eax
    jz .local_failed
    call peers_open
.loop:
    call steam_events
    call peers_receive
    call local_wait
    call local_receive
    call peers_report
    call peers_reconnect
    call invite_look
    cmp dword [steam_gone], 0
    jne .steam_closed
    mov rcx, [stop_event]
    xor edx, edx
    call WaitForSingleObject
    test eax, eax
    jz .ended
    mov rcx, [parent]
    test rcx, rcx
    jz .loop
    xor edx, edx
    call WaitForSingleObject
    test eax, eax
    jnz .loop
.ended:
    call peers_close
    LOG_BEGIN 'i'
    LOG_TEXT "Session ended."
    LOG_END
    xor eax, eax
    jmp .done
.steam_closed:
    LOG_BEGIN 'e'
    LOG_TEXT "Steam was closed."
    LOG_END
    jmp .failed
.local_failed:
    LOG_BEGIN 'e'
    LOG_TEXT "Another program is using the port the messenger needs."
    LOG_END
    mov eax, 3
    jmp .done
.failed:
    mov eax, 2
.done:
END_FN
