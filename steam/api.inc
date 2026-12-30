; Steam functions

%macro API 2
    section .rdata rdata
%%name: db %2,0
    section .apitab data align=8
    dq %%name, %1
    section .bss
    alignb 8
%1 resq 1
%endmacro
%macro CALL_API 1
    call [%1]
%endmacro

section .apitab data align=8
api_table:
API f_init, 'SteamAPI_InitFlat'
API f_shutdown, 'SteamAPI_Shutdown'
API f_pipe, 'SteamAPI_GetHSteamPipe'
API f_manual, 'SteamAPI_ManualDispatch_Init'
API f_frame, 'SteamAPI_ManualDispatch_RunFrame'
API f_next, 'SteamAPI_ManualDispatch_GetNextCallback'
API f_free, 'SteamAPI_ManualDispatch_FreeLastCallback'
API f_set_id, 'SteamAPI_SteamNetworkingIdentity_SetSteamID64'
API f_release, 'SteamAPI_SteamNetworkingMessage_t_Release'
API f_relay, 'SteamAPI_ISteamNetworkingUtils_InitRelayNetworkAccess'
API f_config, 'SteamAPI_ISteamNetworkingUtils_SetGlobalConfigValueInt32'
API f_listen, 'SteamAPI_ISteamNetworkingSockets_CreateListenSocketP2P'
API f_connect, 'SteamAPI_ISteamNetworkingSockets_ConnectP2P'
API f_accept, 'SteamAPI_ISteamNetworkingSockets_AcceptConnection'
API f_close, 'SteamAPI_ISteamNetworkingSockets_CloseConnection'
API f_send, 'SteamAPI_ISteamNetworkingSockets_SendMessageToConnection'
API f_receive, 'SteamAPI_ISteamNetworkingSockets_ReceiveMessagesOnConnection'
API f_status, 'SteamAPI_ISteamNetworkingSockets_GetConnectionRealTimeStatus'
API f_name, 'SteamAPI_ISteamFriends_GetFriendPersonaName'
API f_relation, 'SteamAPI_ISteamFriends_GetFriendRelationship'
API f_count, 'SteamAPI_ISteamFriends_GetFriendCount'
API f_friend, 'SteamAPI_ISteamFriends_GetFriendByIndex'
API f_call_result, 'SteamAPI_ManualDispatch_GetAPICallResult'
API f_my_id, 'SteamAPI_ISteamUser_GetSteamID'
API f_create, 'SteamAPI_ISteamMatchmaking_CreateLobby'
API f_set_data, 'SteamAPI_ISteamMatchmaking_SetLobbyData'
API f_leave, 'SteamAPI_ISteamMatchmaking_LeaveLobby'
API f_filter, 'SteamAPI_ISteamMatchmaking_AddRequestLobbyListStringFilter'
API f_distance, 'SteamAPI_ISteamMatchmaking_AddRequestLobbyListDistanceFilter'
API f_limit, 'SteamAPI_ISteamMatchmaking_AddRequestLobbyListResultCountFilter'
API f_search, 'SteamAPI_ISteamMatchmaking_RequestLobbyList'
API f_lobby, 'SteamAPI_ISteamMatchmaking_GetLobbyByIndex'
API f_get_data, 'SteamAPI_ISteamMatchmaking_GetLobbyData'
API f_ask_data, 'SteamAPI_ISteamMatchmaking_RequestLobbyData'
API f_invite, 'SteamAPI_ISteamMatchmaking_InviteUserToLobby'
API f_state, 'SteamAPI_ISteamFriends_GetFriendPersonaState'
API f_played, 'SteamAPI_ISteamFriends_GetFriendGamePlayed'
section .apitab data align=8
    dq 0
section .data
sockets_name db 'SteamAPI_SteamNetworkingSockets_SteamAPI_v000',0
sockets_name_end:
utils_name db 'SteamAPI_SteamNetworkingUtils_SteamAPI_v000',0
utils_name_end:
friends_name db 'SteamAPI_SteamFriends_v000',0
friends_name_end:
user_name db 'SteamAPI_SteamUser_v000',0
user_name_end:
match_name db 'SteamAPI_SteamMatchmaking_v000',0
match_name_end:
align 2
app_name_w dw __utf16__('SteamAppId'),0
game_name_w dw __utf16__('SteamGameId'),0
app_value_w dw __utf16__('2142790'),0
section .bss
library resq 1
i_sockets resq 1
i_utils resq 1
i_friends resq 1
i_user resq 1
i_match resq 1
steam_pipe resd 1
no_network resd 1
steam_error resb 1024

section .text
; Returns 0 when Steam is ready
FN api_open
    lea rcx, [app_name_w]
    lea rdx, [app_value_w]
    call SetEnvironmentVariableW
    lea rcx, [game_name_w]
    lea rdx, [app_value_w]
    call SetEnvironmentVariableW
    mov rax, [argv]
    mov rcx, [rax+16]
    xor edx, edx
    mov r8d, 0x1100
    call LoadLibraryExW
    mov [library], rax
    test rax, rax
    jz .no_library
    lea rbx, [api_table]
.next:
    mov rdx, [rbx]
    test rdx, rdx
    jz .loaded
    mov rcx, [library]
    call GetProcAddress
    test rax, rax
    jz .old_library
    mov rcx, [rbx+8]
    mov [rcx], rax
    add rbx, 16
    jmp .next
.loaded:
    lea rcx, [steam_error]
    CALL_API f_init
    test eax, eax
    jnz .no_steam
    CALL_API f_manual
    CALL_API f_pipe
    mov [steam_pipe], eax
    lea rcx, [sockets_name_end]
    lea rdx, [sockets_name]
    call api_interface
    mov [i_sockets], rax
    test rax, rax
    jz .old_library
    lea rcx, [utils_name_end]
    lea rdx, [utils_name]
    call api_interface
    mov [i_utils], rax
    test rax, rax
    jz .old_library
    lea rcx, [friends_name_end]
    lea rdx, [friends_name]
    call api_interface
    mov [i_friends], rax
    test rax, rax
    jz .old_library
    lea rcx, [user_name_end]
    lea rdx, [user_name]
    call api_interface
    mov [i_user], rax
    test rax, rax
    jz .old_library
    lea rcx, [match_name_end]
    lea rdx, [match_name]
    call api_interface
    mov [i_match], rax
    test rax, rax
    jz .old_library
    cmp dword [no_network], 0
    jne .ready
    mov rcx, [i_utils]
    CALL_API f_relay
    mov rcx, [i_utils]
    mov edx, 10
    mov r8d, 1048576
    CALL_API f_config
    mov rcx, [i_utils]
    mov edx, 11
    mov r8d, 1048576
    CALL_API f_config
.ready:
    LOG_BEGIN 'g'
    LOG_TEXT "Connected to Steam"
    LOG_END
    xor eax, eax
    jmp .done
.no_library:
    LOG_BEGIN 'e'
    LOG_TEXT "The game's Steam file (steam_api64.dll) was not found."
    LOG_END
    jmp .bad
.old_library:
    LOG_BEGIN 'e'
    LOG_TEXT "This version of the game's Steam file is not supported yet."
    LOG_END
    jmp .bad
.no_steam:
    LOG_BEGIN 'e'
    LOG_TEXT "Steam is not running. Open Steam, sign in, and try again."
    LOG_END
.bad:
    mov eax, 1
.done:
END_FN

; Tries interface versions 60 down to 1
FN api_interface
    mov rsi, rcx
    mov rdi, rdx
    mov ebx, 60
.next:
    mov eax, ebx
    xor edx, edx
    mov ecx, 10
    div ecx
    add al, '0'
    add dl, '0'
    mov [rsi-3], al
    mov [rsi-2], dl
    mov rcx, [library]
    mov rdx, rdi
    call GetProcAddress
    test rax, rax
    jnz .found
    dec ebx
    jnz .next
    xor eax, eax
    jmp .done
.found:
    call rax
.done:
END_FN
