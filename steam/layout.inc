; Shared layout

MAX_PEERS equ 8
FRAME_MAX equ 32768

; One player
P_CONN equ 0
P_STATE equ 4
P_ID equ 8
P_UDP equ 16
P_TCP equ 24
P_FROM equ 32
P_PEND equ 48
P_WORLDNO equ 52
P_SENT equ 56
P_RECV equ 64
P_BYTES_S equ 72
P_BYTES_R equ 80
P_HASFROM equ 88
P_TCPSTATE equ 92
P_WORLD equ 96
P_LAST_S equ 104
P_LAST_R equ 112
P_PENDBUF equ 120
P_NAME equ 128
P_OPENED equ 192
P_FULL equ 200
P_SIZE equ 208

; Log memory
RING_SIZE equ 1048576
RING_HEAD equ 64
R_POS equ 0
R_MACHINE equ 8

section .bss
argc resd 1
argv resq 1
hosting resd 1
want_window resd 1
anyone resd 1
force_machine resd 1
has_password resd 1
stop_event resq 1
ready_event resq 1
steam_gone resd 1
target resq 1
parent resq 1
alignb 16
peers resb MAX_PEERS*P_SIZE
pend_bufs resb MAX_PEERS*(FRAME_MAX+16)
