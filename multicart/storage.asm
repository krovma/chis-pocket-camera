; MX29GL640E byte mode. Only banks $3b, $3f and $40-$7f are writable.
; Record: version, serial, mask, pending source ($ff=none), fallback,
; 8 little-endian CRC16s, last recovered slot, record CRC16, commit byte programmed last.
DEF IDX0 EQU $3b
DEF IDX1 EQU $3f
DEF VERSION EQU $c1
DEF COMMIT EQU $5a
DEF BUF EQU $c800
ASSERT RECORD_SIZE == 25
DEF INDEX_ADDR EQU $8000 - RECORD_SIZE

SECTION "Storage", ROM0
; A=slot. Return bit mask in B, Z for empty.
IsSaved:
    ld b,1
    and a
    jr z,.done
.shift
    sla b
    dec a
    jr nz,.shift
.done
    ld a,[wMask]
    and b
    ret

CheckPtr:
    ld a,[wTarget]
    add a
    ld hl,wChecks
    add l
    ld l,a
    ret
ASSERT HIGH(wChecks) == HIGH(wChecks+15)

; CRC-16/CCITT-FALSE. HL=source, BC=length, DE=running CRC.
Crc:
    ld a,[hli]
    xor d
    push hl
    ld l,a
    ld h,HIGH(CrcTable)
    ld a,[hl]
    xor e
    ld d,a
    inc h
    ld e,[hl]
    pop hl
    dec bc
    ld a,b
    or c
    jr nz,Crc
    ret

LoadIndex:
    xor a
    ld [wIndexBank],a
    ld [wSeq],a
    ld [wInvalid],a
    ld [wMask],a
    ld a,$ff
    ld [wPending],a
    ld [wLastSlot],a
    ld a,IDX0
    call TryIndex
    ld a,IDX1
    call TryIndex
    ld a,[wIndexBank]
    and a
    jr nz,.loaded
    ld a,[wInvalid]
    and a
    ret z
    scf
    ret
.loaded
    ld a,[wPending]
    cp $ff
    ret z
    cp 8
    jr nc,.bad
    call IsSaved
    jr z,.bad
    ld a,[wFallback]
    cp $ff
    ret z
    cp 8
    jr nc,.bad
    ld hl,wPending
    cp [hl]
    jr z,.bad
    call IsSaved
    ret nz
.bad
    scf
    ret

TryIndex:
    ld [ROMSEL],a
    ld [wNextBank],a
    ld a,[INDEX_ADDR+RECORD_SIZE-1]
    cp $ff
    ret z
    cp COMMIT
    jr nz,.invalid
    ld a,[INDEX_ADDR]
    cp VERSION
    jr nz,.invalid
    ld hl,INDEX_ADDR
    ld bc,RECORD_SIZE-3
    ld de,$ffff
    call Crc
    ld a,[hli]
    cp e
    jr nz,.invalid
    ld a,[hl]
    cp d
    jr nz,.invalid
    ld a,[wIndexBank]
    and a
    jr z,.take
    ld a,[INDEX_ADDR+1]
    ld hl,wSeq
    sub [hl]
    cp 1                     ; serial wraps from 255 to 0
    ret nz
.take
    ld a,[wNextBank]
    ld [wIndexBank],a
    ld hl,INDEX_ADDR
    ld de,wRecord
    ld bc,RECORD_SIZE
    jp Copy
.invalid
    ld a,1
    ld [wInvalid],a
    ret

SaveIndex:
    ld a,4
    call BusyPage
    ld a,VERSION
    ld [wFormat],a
    ld hl,wSeq
    inc [hl]
    ld hl,wRecord
    ld bc,RECORD_SIZE-3
    ld de,$ffff
    call Crc
    ld [hl],e
    inc hl
    ld [hl],d
    ld a,COMMIT
    ld [wCommit],a
    ld a,[wIndexBank]
    cp IDX0
    ld a,IDX0
    jr nz,.next
    ld a,IDX1
.next
    ld [wNextBank],a
    call EraseSector
    ret c
    ld hl,INDEX_ADDR
    ld de,wRecord
    ld bc,RECORD_SIZE
    call Program
    ret c
    ld a,[wNextBank]
    ld [wIndexBank],a
    ret

BusyPage:
    ld c,a
    ld a,BUSY
    jp Draw

StartParts:
    call BusyPage
    ld a,$ff
    ld [wCrc],a
    ld [wCrc+1],a
    xor a
    ld [wPart],a
    ret

; A single part = 8 KiB. Returns HL=flash window, A=FRAM bank.
MapPart:
    ld a,[wTarget]
    add a
    add a
    add a
    add $40
    ld b,a
    ld a,[wPart]
    srl a
    add b
    ld [ROMSEL],a
    ld a,[wPart]
    ld hl,$4000
    bit 0,a
    ret z
    ld h,$60
    ret

NextPart:
    call Frame
    ld hl,wPart
    ld a,[hl]
    inc [hl]
    ld hl,$9962
    add l
    ld l,a
    ld [hl],1
    ld a,[wPart]
    cp 16
    ret

; Preserve a valid old directory while a replacement slot is being erased.
SaveCurrent:
    ld a,[wDest]
    ld [wTarget],a
    call IsSaved
    jr z,.empty
    ld a,b
    cpl
    ld hl,wMask
    and [hl]
    ld [hl],a
    call SaveIndex
    ret c
.empty
    ld a,1
    call StartParts
    ld a,[wTarget]
    add a
    add a
    add a
    add $40
    push af
    call EraseSector
    pop bc
    ret c
    ld a,b
    add 4
    call EraseSector
    ret c
.part
    call MapPart
    ld de,FRAM_BASE
    call BurnHalf
    ret c
    call BurnHalf
    ret c
    call NextPart
    jr c,.part
    call CheckPtr
    ld a,[wCrc]
    ld [hli],a
    ld a,[wCrc+1]
    ld [hl],a
    ld a,[wTarget]
    call IsSaved
    ld hl,wMask
    ld a,[hl]
    or b
    ld [hl],a
    jp SaveIndex

; Read FRAM before issuing any command. NOR writes in $4000-$5fff also
; change the RAM bank. Reselect FRAM at the start of every 4 KiB chunk.
BurnHalf:
    push hl
    ld a,[wPart]
    ld [RAMSEL],a
    ld a,$0a
    ld [RAMEN],a
    ld h,d
    ld l,e
    ld de,BUF
    ld bc,$1000
    call Copy
    xor a
    ld [RAMEN],a
    push hl
    ld hl,BUF
    ld bc,$1000
    call Accumulate
    pop de
    pop hl
    push de
    ld de,BUF
    ld bc,$1000
    call Program
    pop de
    ret

Accumulate:
    ld a,[wCrc]
    ld e,a
    ld a,[wCrc+1]
    ld d,a
    call Crc
    ld a,e
    ld [wCrc],a
    ld a,d
    ld [wCrc+1],a
    ret

; Read and check the source before touching the rollback slot or FRAM.
CheckSource:
    ld [wTarget],a
    xor a
    call StartParts
.loop
    call MapPart
    ld bc,$2000
    call Accumulate
    call NextPart
    jr c,.loop
    call CheckPtr
    ld a,[wCrc]
    cp [hl]
    jr nz,.bad
    inc hl
    ld a,[wCrc+1]
    cp [hl]
    ret z
.bad
    scf
    ret

CopyToFram:
    call StartParts
.loop
    call MapPart
    ld [RAMSEL],a
    ld a,$0a
    ld [RAMEN],a
    push hl
    ld de,FRAM_BASE
    ld bc,$2000
    call Copy
    xor a
    ld [RAMEN],a
    pop hl
    ld de,FRAM_BASE
.verify
    ld a,[de]
    cp [hl]
    jr nz,.bad
    inc hl
    inc de
    ld a,d
    cp $c0
    jr nz,.verify
    call NextPart
    jr c,.loop
    ret
.bad
    scf
    ret

; No fetches from ROM until the device is back in read-array mode.
DriverImage:
    LOAD "Flash routines", WRAM0[$c100]
Driver:
Unlock:
    ld a,$aa
    ld [$0aaa],a
    ld a,$55
    ld [$0555],a
    ret

EraseSector:
    ld [ROMSEL],a
    ld a,$f0
    ld [$4000],a
    call Unlock
    ld a,$80
    ld [$0aaa],a
    call Unlock
    ld a,$30
    ld [$4000],a
    ld b,8
    ld de,0
.poll
    ld a,[$4000]
    cp $ff
    jr nz,.again
    ld a,[$4000]
    cp $ff
    ret z
.again
    dec de
    ld a,d
    or e
    jr nz,.poll
    dec b
    jr nz,.poll
    jr FlashFail

; HL = NOR destination, DE = WRAM source, BC = bytes.
Program:
    ld a,[de]
    cp $ff
    jr z,.verify
    call Unlock
    ld a,$a0
    ld [$0aaa],a
    ld a,[de]
    ld [hl],a
    push bc
    ld b,0
.poll
    cp [hl]
    jr z,.ready
    dec b
    jr nz,.poll
    pop bc
    jr FlashFail
.ready
    pop bc
.verify
    cp [hl]
    jr nz,FlashFail
    inc hl
    inc de
    dec bc
    ld a,b
    or c
    jr nz,Program
    ret
FlashFail:
    ld a,$f0
    ld [$4000],a
    scf
    ret
DriverEnd:
    ENDL
ASSERT DriverEnd < BUF
SECTION "CRC", ROM0, ALIGN[8]
CrcTable:
    INCBIN "asset/crc.bin"
