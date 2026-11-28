; BANK01-only inventory helpers and source-derived starting ammo.
.include "weapon_modes.inc"
.import aw_map_mark
.export aw_tot
wp_startmag: .byte WM_STARTMAG
wp_startres: .byte WM_STARTRES
; Starting quantities come from extracted initial-ammunition fields.

; aw_all bit0 = match-global override. Bits1..4 = hidden total bit8 for
; human0 AR/flame, human1 AR/flame. No new persistent RAM. The generator and
; source regression fail closed if another class needs a ninth bit.
aw_hi_mask: .byte 2,0,0,0,0,0,0,0,4,0, 8,0,0,0,0,0,0,0,16,0
aw_keep:    .byte $F9,$E7

; X human, tmp4=X*10, Y weapon -> Y inventory index. Preserve A AND carry:
; callers pass a nine-bit total in C:A, including exact 256 (C=1,A=0).
aw_index:
        php
        pha
        tya
        clc
        adc tmp4
        tay
        pla
        plp
        rts

; Y inventory index, C:A total -> hidden storage. Preserve A, X, Y.
aw_store:
        php
        pha
        lda aw_hi_mask,y
        eor #$FF
        and aw_all
        sta aw_all
        pla
        plp
        bcc :+
        pha
        lda aw_all
        ora aw_hi_mask,y
        sta aw_all
        pla
:       sta aw_tot,y
        rts

; Y inventory index -> C:A total. Z describes LOW byte only; test C as well.
aw_load:
        lda aw_all
        and aw_hi_mask,y
        cmp #1
        lda aw_tot,y
        rts

; Indexed desired C:A -> max(existing, desired), clobbers tmp2,tmp7.
; Used only by grants, not switching. Repeated grants cannot reduce ammo.
aw_grant:
        sta tmp7
        lda #0
        adc #0
        sta tmp2
        jsr aw_load
        lda #0
        adc #0
        cmp tmp2
        bcc @set
        bne @done
        lda aw_tot,y
        cmp tmp7
        bcs @done
@set:   lsr tmp2
        lda tmp7
        jmp aw_store
@done:  rts

; Y weapon -> C:A total. Map cycle uses source pickup ammo, sandbox/override
; uses maximum reserve. Energy stays 100 percent, never a high-bit quantity.
aw_round:
        lda aw_all
        and #1
        bne @debug
        lda aw_on
        cmp #2
        beq @debug
        lda wp_pickres,y
        jmp @sum
@debug: lda wp_energy,y
        beq :+
        lda #100
        clc
        rts
:       lda wp_resmax,y
@sum:   clc
        adc wp_mag,y
        rts

; Equipped pickup reserve cap: identical in normal and arsenal modes.
aw_pickcap:
        lda wp_resmax,y
        sta tmp2
        rts

; Global normal -> ALL GUNS transition migrates every active human's second
; slot without a loadout/reset. Equipped ammo, health, reload/charge/timers
; remain untouched. Caller restores X from cur. tmp2,4,5,6,7 are scratch.
aw_promote_humans:
        ldx #1
@human: lda a_flags,x
        and #AF_INGAME|AF_HUMAN
        cmp #AF_INGAME|AF_HUMAN
        bne @next
        jsr aw_base
        jsr aw_every
        ldy a_w1,x
        cpy #10
        bcs @hand
        lda a_mag1,x
        clc
        adc a_res1,x
        jsr aw_index
        jsr aw_store
@hand:  lda #W_NONE
        sta a_w1,x
        ldy a_w0,x
        lda #0
        clc
        jsr aw_index
        jsr aw_store
@next:  dex
        bpl @human
aw_promote_done:
        rts

; Sandbox starts the equipped gun generously too. Reserve subtraction is
; modulo256: for a high total the full magazine leaves a byte-sized reserve.
aw_debug_hand:
        ldy a_w0,x
        jsr aw_round
        sta tmp7
        lda wp_mag,y
        sta a_mag0,x
        lda tmp7
        sec
        sbc a_mag0,x
        sta a_res0,x
        rts
