; fakesteamapi: stands in for steam_api64.dll. FAKE_STEAM lists the connection events: "state code state code ..."
; "333 L" is an accepted invite to lobby L, "505 N" the answer about lobby N/2 (odd: it still exists), "513 0" the host's own lobby

bits 64
default rel
%include "abi.inc"
extern GetEnvironmentVariableA, GetStdHandle, WriteFile
section .data
v_events db 'FAKE_STEAM',0
friend_name db 'Anna',0
name_12 db 'Bo"b ',0xC3,0xA9,0xE6,0x97,0xA5,0
name_13 db 'Cleo',0
v_who db 'FAKE_WHO',0
v_password db 'FAKE_PASSWORD',0
invite_line db 'invite',10
text_at dq 0
section .bss
events resb 256
taken resd 1
change resb 712
value resb 64
written resd 1
section .text
%macro FAKE 2
export SteamAPI_%1
global SteamAPI_%1
SteamAPI_%1:
    mov eax, %2
    ret
%endmacro
FAKE InitFlat, 0
FAKE Shutdown, 0
FAKE GetHSteamPipe, 1
FAKE ManualDispatch_Init, 0
FAKE ManualDispatch_FreeLastCallback, 0
FAKE SteamNetworkingIdentity_SetSteamID64, 0
FAKE SteamNetworkingMessage_t_Release, 0
FAKE ISteamNetworkingUtils_InitRelayNetworkAccess, 0
FAKE ISteamNetworkingUtils_SetGlobalConfigValueInt32, 1
FAKE ISteamNetworkingSockets_CreateListenSocketP2P, 1
FAKE ISteamNetworkingSockets_ConnectP2P, 1
FAKE ISteamNetworkingSockets_AcceptConnection, 1
FAKE ISteamNetworkingSockets_CloseConnection, 1
FAKE ISteamNetworkingSockets_SendMessageToConnection, 1
FAKE ISteamNetworkingSockets_ReceiveMessagesOnConnection, 0
FAKE ISteamNetworkingSockets_GetConnectionRealTimeStatus, 1
FAKE ISteamFriends_GetFriendRelationship, 3
FAKE ISteamFriends_GetFriendCount, 3
FAKE ISteamUser_GetSteamID, 2
FAKE ISteamMatchmaking_CreateLobby, 9
FAKE ISteamMatchmaking_RequestLobbyData, 1
FAKE ISteamMatchmaking_SetLobbyData, 1
FAKE ISteamMatchmaking_LeaveLobby, 0
FAKE ISteamMatchmaking_AddRequestLobbyListStringFilter, 0
FAKE ISteamMatchmaking_AddRequestLobbyListDistanceFilter, 0
FAKE ISteamMatchmaking_AddRequestLobbyListResultCountFilter, 0
FAKE ISteamMatchmaking_RequestLobbyList, 0
FAKE ISteamMatchmaking_GetLobbyByIndex, 0
FAKE SteamNetworkingSockets_SteamAPI_v001, 1
FAKE SteamNetworkingUtils_SteamAPI_v001, 1
FAKE SteamFriends_v001, 1
FAKE SteamUser_v001, 1
FAKE SteamMatchmaking_v001, 1

export SteamAPI_ISteamFriends_GetFriendPersonaName
global SteamAPI_ISteamFriends_GetFriendPersonaName
SteamAPI_ISteamFriends_GetFriendPersonaName:
    lea rax, [name_12]
    cmp dl, FRIENDS+1 & 255
    je .done
    lea rax, [name_13]
    cmp dl, FRIENDS+2 & 255
    je .done
    lea rax, [friend_name]
.done:
    ret

FRIENDS equ 76561190000000011

export SteamAPI_ISteamFriends_GetFriendByIndex
global SteamAPI_ISteamFriends_GetFriendByIndex
SteamAPI_ISteamFriends_GetFriendByIndex:
    mov rax, FRIENDS
    add rax, rdx
    ret

; Friend 11 is offline, 12 online, 13 in the game
export SteamAPI_ISteamFriends_GetFriendPersonaState
global SteamAPI_ISteamFriends_GetFriendPersonaState
SteamAPI_ISteamFriends_GetFriendPersonaState:
    xor eax, eax
    cmp dl, FRIENDS & 255
    setne al
    ret

export SteamAPI_ISteamFriends_GetFriendGamePlayed
global SteamAPI_ISteamFriends_GetFriendGamePlayed
SteamAPI_ISteamFriends_GetFriendGamePlayed:
    xor eax, eax
    cmp dl, FRIENDS & 255
    je .done
    mov qword [r8], 440
    cmp dl, FRIENDS+1 & 255
    je .yes
    mov qword [r8], 2142790
.yes:
    mov eax, 1
.done:
    ret

export SteamAPI_ISteamMatchmaking_GetLobbyData
FN SteamAPI_ISteamMatchmaking_GetLobbyData
    lea rcx, [v_who]
    cmp byte [r8], 'w'
    je .read
    lea rcx, [v_password]
.read:
    lea rdx, [value]
    mov byte [rdx], 0
    mov r8d, 63
    call GetEnvironmentVariableA
    lea rax, [value]
END_FN

; Says so on the screen
export SteamAPI_ISteamMatchmaking_InviteUserToLobby
FN SteamAPI_ISteamMatchmaking_InviteUserToLobby
    mov ecx, -11
    call GetStdHandle
    mov rcx, rax
    lea rdx, [invite_line]
    mov r8d, 7
    lea r9, [written]
    mov qword [rsp+32], 0
    call WriteFile
    mov eax, 1
END_FN

export SteamAPI_ManualDispatch_GetAPICallResult
global SteamAPI_ManualDispatch_GetAPICallResult
SteamAPI_ManualDispatch_GetAPICallResult:
    mov dword [r8], 1
    mov qword [r8+8], 77
    mov rax, [rsp+48]
    mov byte [rax], 0
    mov eax, 1
    ret

; One event for each frame
export SteamAPI_ManualDispatch_RunFrame
FN SteamAPI_ManualDispatch_RunFrame
    mov dword [taken], 0
    cmp qword [text_at], 0
    jne .done
    lea rcx, [v_events]
    lea rdx, [events]
    mov r8d, 255
    call GetEnvironmentVariableA
    lea rax, [events]
    mov [text_at], rax
.done:
END_FN

FN next_number
    mov rcx, [text_at]
    xor eax, eax
.next:
    movzx edx, byte [rcx]
    test edx, edx
    jz .done
    inc rcx
    sub edx, '0'
    cmp edx, 9
    ja .done
    imul eax, eax, 10
    add eax, edx
    jmp .next
.done:
    mov [text_at], rcx
END_FN

export SteamAPI_ManualDispatch_GetNextCallback
FN SteamAPI_ManualDispatch_GetNextCallback
    mov rbx, rdx
    cmp dword [taken], 0
    jne .none
    call next_number
    test eax, eax
    jz .none
    mov dword [taken], 1
    cmp eax, 333
    jae .other
    mov dword [change], 1
    mov qword [change+16], 5
    mov dword [change+152], 1
    mov [change+184], eax
    call next_number
    mov [change+188], eax
    mov dword [rbx], 1
    mov dword [rbx+4], 1221
    lea rax, [change]
    mov [rbx+8], rax
    mov dword [rbx+16], 712
    mov eax, 1
    jmp .done
.other:
    mov r12d, eax
    call next_number
    lea rcx, [change]
    mov [rbx+4], r12d
    mov [rbx+8], rcx
    mov dword [rbx+16], 24
    mov [rcx], rax
    cmp r12d, 505
    jb .shown
    ja .created
    mov edx, eax
    and edx, 1
    mov [rcx+16], dl
    shr rax, 1
    mov [rcx], rax
    mov [rcx+8], rax
    jmp .shown
.created:
    mov dword [rbx+4], 703
    mov qword [rcx], 9
    mov dword [rcx+8], 513
    mov dword [rcx+12], 16
.shown:
    mov eax, 1
    jmp .done
.none:
    xor eax, eax
.done:
END_FN
