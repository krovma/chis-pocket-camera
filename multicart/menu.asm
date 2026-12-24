; CHIS MULTI CAMERA / SM83, DMG and CGB.
INCLUDE "asset/menu.inc"

DEF ROMSEL EQU $2000
DEF RAMSEL EQU $4000
DEF RAMEN EQU $0000
DEF FRAM_BASE EQU $a000
DEF AKEY EQU 1
DEF BKEY EQU 2
DEF SELECTKEY EQU 4
DEF STARTKEY EQU 8

SECTION "Header", ROM0[$100]
    nop
    jp Boot
    ds $150-@,0

SECTION "Variables", WRAM0[$c000]
wGame: ds 1
wSlot: ds 1
wDest: ds 1
wLastKeys: ds 1
wMenu: ds 1
wPage: ds 1
wColor: ds 1
wPrevious: ds 1
wTarget: ds 1
wPart: ds 1
wOperation: ds 1
wCrc: ds 2
wIndexBank: ds 1
wNextBank: ds 1
wInvalid: ds 1
wRecord:
wFormat: ds 1
wSeq: ds 1
wMask: ds 1
wPending: ds 1
wFallback: ds 1
wChecks: ds 16
wLastSlot: ds 1
wSeal: ds 2
wCommit: ds 1
wEnd:
DEF RECORD_SIZE EQU wEnd-wRecord

SECTION "Boot and menu", ROM0[$150]
Boot:
    di
    ld sp,$dfff
    ld b,a
    ld a,$1f
    ld [RAMSEL],a             ; MUST be the very first MBC write
    xor a
    ld [$ffff],a
    ldh [$ff26],a
    ld hl,wGame
    ld c,wEnd-wGame
.zero
    ld [hli],a
    dec c
    jr nz,.zero
    ld a,b
    cp $11
    jr nz,.mono
    ld [wColor],a
.mono
    ld hl,DriverImage
    ld de,Driver
    ld bc,DriverEnd-Driver
    call Copy
    ld hl,LaunchImage
    ld de,Launch
    ld bc,LaunchEnd-Launch
    call Copy
    call LoadIndex
    jp c,IndexFailed
    ld a,[wPending]
    cp $ff
    jp nz,ResumeChoice

MainMenu:
    ld hl,wGame
    ld b,MAIN
    call DrawList
.wait
    call Key
    ld hl,wGame
    ld b,6
    call Move
    jr c,.wait
    and AKEY | STARTKEY
    jr z,.wait
    ld a,[wGame]
    cp 6
    jp z,Manager
    add 2
    call Launch
    ld a,7
    call Message
    jr MainMenu

; The cart removes the menu from both windows on the write to A000.
; On unsupported mappers return to the menu after a short delay.
LaunchImage:
    LOAD "Launch", HRAM[$ff80]
Launch:
    ld b,a
    ld a,$1f
    ld [RAMSEL],a
    ld a,b
    ld [FRAM_BASE],a
    ld bc,0
.wait
    dec bc
    ld a,b
    or c
    jr nz,.wait
    ret
LaunchEnd:
    ENDL

Manager:
    ld hl,wSlot
    ld b,MANAGER
    call DrawList
.wait
    call Key
    ld hl,wSlot
    ld b,8
    call Move
    jr c,.wait
    bit 1,a
    jp nz,MainMenu
    ld b,a
    ld a,[wSlot]
    cp 8
    jr nz,.slot
    bit 0,b
    jp nz,MainMenu
    jr .wait
.slot
    bit 3,b
    jr nz,DoBackup
    bit 2,b
    jr z,.wait
    call IsSaved
    jr nz,SelectDest
    ld a,3
    call Message
    jr Manager

DoBackup:
    ld [wDest],a
    call IsSaved
    ld a,BACKUP
    jr z,.show
    inc a
.show
    ld hl,wDest
    ld c,[hl]
    call Confirm
    jr z,Manager
    call SaveCurrent
    jp c,BackupFailed
    xor a
    call Message
    jr Manager

SelectDest:
    ; Prefer empty F1, then empty F2, then a non-source free slot.
    ld a,[wMask]
    and $40
    ld a,6
    jr z,.selected
    ld a,[wMask]
    and $80
    ld a,7
    jr z,.selected
    ld a,[wSlot]
    cp 6
    ld a,7
    jr z,.selected
    dec a
.selected
    ld [wDest],a
ChooseDest:
    ld hl,wDest
    ld b,CHOOSE
    call DrawList
.wait
    call Key
    ld hl,wDest
    ld b,8
    call Move
    jr c,.wait
    bit 1,a
    jr nz,SkipBackup
    bit 0,a
    jr z,.wait
    ld a,[wDest]
    cp 8
    jp z,Manager
    ld hl,wSlot
    cp [hl]
    jr nz,.distinct
    ld a,6
    call Message
    jr ChooseDest
.distinct
    call IsSaved
    ld a,[wSlot]
    jr z,.empty
    add 8
.empty
    add RECOVER
    ld hl,wDest
    ld c,[hl]
    call Confirm
    jr z,ChooseDest
    ld a,[wSlot]
    call CheckSource
    jp c,BadSource
    call SaveCurrent
    jp c,BackupFailed
    ; The pending record must reach NOR before the first write to FRAM.
    ld a,[wDest]
    jr BeginRecover

SkipBackup:
    ld a,[wSlot]
    ld c,a
    ld a,SKIP
    call Confirm
    jp z,ChooseDest
    ld a,[wSlot]
    call CheckSource
    jp c,BadSource
    ld a,$ff
BeginRecover:
    ld [wFallback],a
    ld a,[wSlot]
    ld [wPending],a
    call SaveIndex
    jp c,IndexFailed
    ld a,[wPending]
    ld [wTarget],a
    jr ApplySource

ResumeChoice:
    ld a,[wFallback]
    cp $ff
    jr nz,.choice
.retryOnly
    ld a,[wPending]
    ld c,a
    ld a,RETRY
    call Confirm
    jr z,.retryOnly
    ld a,[wPending]
    jr .retry
.choice
    ld a,[wPending]
    add RESUME
    ld hl,wFallback
    ld c,[hl]
    call Confirm
    ld a,[wPending]
    jr nz,.retry
    ld a,[wFallback]
.retry
    call CheckSource
    jr c,RecoverFailed
ApplySource:
    ld a,[wTarget]
    ld hl,wPending
    cp [hl]
    ld a,2
    jr z,.go
    inc a
.go
    ld [wOperation],a
    call CopyToFram
    jr c,RecoverFailed
    ld a,[wTarget]
    ld [wLastSlot],a
    ld a,$ff
    ld [wPending],a
    call SaveIndex
    jr c,IndexFailed
    ld a,[wOperation]
    dec a
    call Message
    jp Manager

RecoverFailed:
    ld a,8
    call Message
    jr ResumeChoice
BadSource:
    ld a,4
    call Message
    jp Manager
BackupFailed:
    call LoadIndex
    jr c,IndexFailed
    ld a,5
    call Message
    jp Manager
IndexFailed:
    ld a,9
    call Message
    ld a,[wColor]
    jp Boot

; Return Z on B, NZ on A.
Confirm:
    call Draw
.wait
    call Key
    and AKEY | BKEY
    jr z,.wait
    and AKEY
    ret
Message:
    ld b,RESULT
    cp 4
    jr c,.show
    sub 4
    inc b
    cp 3
    jr c,.show
    sub 3
    ld b,23
.show
    ld c,a
    ld a,b
    jp Confirm

; B = last item, HL = cursor. Carry means the cursor moved.
Move:
    ld c,a
    ld a,[hl]
    ld [wPrevious],a
    ld a,c
    bit 6,a
    jr nz,.up
    bit 7,a
    jr nz,.down
    and a
    ret
.up
    dec [hl]
    bit 7,[hl]
    jr z,.changed
    ld [hl],b
    jr .changed
.down
    ld a,[hl]
    cp b
    jr nz,.next
    ld [hl],0
    jr .changed
.next
    inc [hl]
.changed
    ; Prepare both map addresses before VBlank. The two copies take
    ; at most 120 tiles, including the shared row of a pair of slots.
    ld a,[hl]
    ld c,1
    call Patch
    push hl
    push de
    push bc
    ld a,[wPrevious]
    ld c,0
    call Patch
    call Frame
    call Blit
    pop bc
    pop de
    pop hl
    call Blit
    scf
    ret

Key:
    call Frame
    ld a,$20
    call ReadPad
    swap a
    ld b,a
    ld a,$10
    call ReadPad
    or b
    ld b,a
    ld a,$30
    ldh [$ff00],a
    ld a,[wLastKeys]
    cpl
    and b
    ld c,a
    ld a,b
    ld [wLastKeys],a
    ld a,c
    and a
    jr z,Key
    ret
ReadPad:
    ldh [$ff00],a
    REPT 6
        ldh a,[$ff00]
    ENDR
    cpl
    and $0f
    ret
Frame:
    ldh a,[$ff44]
    cp 144
    jr nc,Frame
.wait
    ldh a,[$ff44]
    cp 144
    jr c,.wait
    ret
Copy:
    ld a,[hli]
    ld [de],a
    inc de
    dec bc
    ld a,b
    or c
    jr nz,Copy
    ret

; The initial page loads the font once. Later moves only replace map IDs.
DrawList:
    ld a,[hl]
    push af
    ld a,b
    ld c,0
    call DrawBase
    xor a
.normal
    push af
    ld c,0
    call Patch
    call Blit
    pop af
    inc a
    ld b,a
    ld a,[wMenu]
    cp MAIN
    ld a,b
    jr nz,.pairs
    cp 7
    jr c,.normal
    jr .focus
.pairs
    inc a
    cp 10
    jr c,.normal
.focus
    pop af
    ld c,1
    call Patch
    call Blit
    jp Enable

; A=item, C=selected. Return HL=ROM patch, DE=map, B=height in tiles.
; Each 64-byte patch holds two or three rows of 20 map IDs.
Patch:
    ld e,a
    ld a,[wMenu]
    cp MAIN
    ld a,e
    jr nz,.slots
    add a
    add c
    ld c,a
    ld l,e
    ld h,0
    REPT 6
        add hl,hl
    ENDR
    ld de,$9840
    add hl,de
    ld d,h
    ld e,l
    ld b,2
    jr .address
.slots
    cp 8
    jr nz,.pair
    ld a,145
    sub c
    ld c,a
    ld de,$99c0
    ld b,2
    jr .address
.pair
    and $fe
    ld d,a                  ; first slot in this pair
    ld b,a
    ld a,[wMask]
    jr z,.shifted
.shift
    srl a
    dec b
    jr nz,.shift
.shifted
    and 3
    ld b,a
    ld a,d
    add a
    add b
    ld b,a
    add a
    add b
    ld b,a                  ; (pair * 4 + saved bits) * 3
    ld a,[wLastSlot]
    sub d
    cp 2
    jr c,.last
    ld a,2
.last
    add b
    ld b,a
    add a
    add b
    ld b,a
    ld a,c
    and a
    ld a,2
    jr z,.selected
    ld a,e
    and 1
.selected
    add b
    ld c,a
    ld l,d
    ld h,0
    ld e,l
    ld d,h
    add hl,hl
    add hl,de
    REPT 4
        add hl,hl
    ENDR
    ld de,$9840
    add hl,de
    ld d,h
    ld e,l
    ld b,3
.address
    ld l,c
    ld h,0
    REPT 6
        add hl,hl
    ENDR
    ld a,h
    add $52
    ld h,a
    ret

Blit:
    REPT 20
        ld a,[hli]
        ld [de],a
        inc de
    ENDR
    ld a,e
    add 12
    ld e,a
    jr nc,.next
    inc d
.next
    dec b
    jr nz,Blit
    ret

Draw:
    call DrawBase
Enable:
    ld a,$91
    ldh [$ff40],a
    ret
DrawBase:
    ld [wMenu],a
    ld [ROMSEL],a
    ld a,c
    ld [wPage],a
    ldh a,[$ff40]
    bit 7,a
    call nz,Frame
    xor a
    ldh [$ff40],a
    ldh [$ff42],a
    ldh [$ff43],a
    ld a,$e4
    ldh [$ff47],a
    ld a,[wColor]
    and a
    jr z,.tiles
    ld a,1
    ldh [$ff4f],a
    xor a
    ld hl,$9800
    ld bc,32*18
.clear
    ld [hli],a
    dec bc
    ld a,b
    or c
    jr z,.palette
    xor a
    jr .clear
.palette
    xor a
    ldh [$ff4f],a
    ld a,$80
    ldh [$ff68],a
    ld hl,Palette
    ld b,8
.pal
    ld a,[hli]
    ldh [$ff69],a
    dec b
    jr nz,.pal
.tiles
    ld hl,$4000
    ld a,[hli]
    ld c,a
    ld b,[hl]
    inc hl
    ld de,$8000
    call Copy
    ld hl,$5000
    ld bc,360
    ld a,[wPage]
    and a
    jr z,.map
.seek
    add hl,bc
    dec a
    jr nz,.seek
.map
    ld de,$9800
    ld a,18
    ld c,20
Rows:
    push af
    ld b,c
.col
    ld a,[hli]
    ld [de],a
    inc de
    dec b
    jr nz,.col
    ld a,32
    sub c
    add e
    ld e,a
    jr nc,.carry
    inc d
.carry
    pop af
    dec a
    jr nz,Rows
    ret
Palette:
    dw $6ffe,$46f4,$35a6,$2082

INCLUDE "storage.asm"
