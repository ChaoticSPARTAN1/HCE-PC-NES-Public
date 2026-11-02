; In-game HUD (BANK14): Halo CE layout from the HUD tile bank (src/ui/hud_tiles.inc).
; Single view, rows 2-3 (art in columns 2-29):
;   [weapon icon 3x2][ammo: 3 big digits][magazine meter 2x8][frag/plasma][shield / health bars]
; Split view, one row per player (P1 row 1, P2 row 15):
;   [icon 2x1][mag]/[reserve] [frag n][plasma n] [shield bar] [health]
; Only changed tiles are queued (diff against what is on screen).
.include "../core/defs.inc"
.include "../core/engine.inc"
.include "game.inc"
.include "../ui/hud_tiles.inc"
.include "hudtrk.inc"
.include "items.inc"
.include "zapper.inc"

.importzp mode
.import rad_on
.export hud_init, hud_update

HUD_BANK = 14
.ifdef TERRAIN_GAME
; Live terrain yields update the HUD frequently; bound both-nametable work.
HUD_QUEUE_MAX = 40
.elseif .defined(BASE_LOD_GAME)
; Slow exterior views can change most HUD fields between submissions. Bound
; the double-nametable drain so it cannot delay the NMI past pre-render.
; Unqueued differences remain uncached and retry on the next HUD update.
HUD_QUEUE_MAX = 48
.else
HUD_QUEUE_MAX = VRAM_QUEUE_MAX
.endif

.segment "BSS2"
hud_line: .res 28

.segment "WBSS"
hud_prev: .res 56        ; tiles currently on screen (two row slots)

.segment "ZEROPAGE"
hrow:   .res 1

.segment "BSS"
band_key: .res 2         ; last score/time key per band
hint_prev: .res 2        ; pickup prompt on screen per player ($FF none)

.segment "CODE"
hud_init:
        ldx #55
        lda #$FF
@l:     sta hud_prev,x
        dex
        bpl @l
        lda #$FF
        sta band_key
        sta band_key+1
        lda #$FE
        sta hint_prev
        sta hint_prev+1
        sta zap_hud_prev
        ; static motion tracker art in the HUD bands (rendering is off here),
        ; both nametables: single 4x4 circle at rows 24-27, split 4x1 at rows 14 / 28
        ldy #0
        lda mode
        cmp #2
        bne @trk
        ldy #trk_split-trk_list
@trk:   lda trk_list,y
        beq @done
        sta PPUADDR
        lda trk_list+1,y
        sta PPUADDR
        ldx #4
@t:     lda trk_list+2,y
        sta PPUDATA
        iny
        dex
        bne @t
        iny
        iny
        bne @trk
@done:  rts

.define TRK_R0 TRK_C0, TRK_C1, TRK_C2, TRK_C3
.define TRK_R1 TRK_C4, TRK_C5, TRK_C6, TRK_C7
.define TRK_R2 TRK_C8, TRK_C9, TRK_C10, TRK_C11
.define TRK_R3 TRK_C12, TRK_C13, TRK_C14, TRK_C15
.define TRK_MINI TILE_BLIP_0, TILE_BLIP_0+1, TILE_BLIP_0+2, TILE_BLIP_0+3
trk_list:
        .byte $23, $02, TRK_R0, $23, $22, TRK_R1, $23, $42, TRK_R2, $23, $62, TRK_R3
        .byte $27, $02, TRK_R0, $27, $22, TRK_R1, $27, $42, TRK_R2, $27, $62, TRK_R3, 0
trk_split:
        .byte $21, $C2, TRK_MINI, $23, $82, TRK_MINI
        .byte $25, $C2, TRK_MINI, $27, $82, TRK_MINI, 0

; Queue changed HUD tiles for this frame (drained in the bottom blank).
hud_update:
        lda nmi_ready
        bne @r               ; previous update not drained yet
        BANK_A000 #HUD_BANK
        lda #0
        sta vram_queue_len
        lda mode
        cmp #2
        beq @split
        lda #0
        sta tmp7
        jsr build_top
        lda #0
        jsr emit_row
        lda #0
        sta tmp7
        jsr build_bottom
        lda #1
        jsr emit_row
        jmp @done
@split: lda #0
        sta tmp7
        jsr build_compact
        lda #0
        jsr emit_row
        lda #1
        sta tmp7
        jsr build_compact
        lda #1
        jsr emit_row
@done:  jsr band_update
        lda vram_queue_len
        beq @r
        lda #1
        sta nmi_ready
@r:     rts

.segment "BANK14"

; ---------------------------------------------------------------------------
; Diff hud_line against hud_prev slot A (0/1) and queue the changed spans.
; Screen row for the slot: single view rows 2/3, split rows 1/15.
emit_row:
        sta hrow
        tax
        lda mode
        cmp #2
        bne @s
        inx
        inx
@s:     lda row_lo,x
        sta tmp3
        lda row_hi,x
        sta tmp2
        lda hrow
        beq @p0
        lda #28
@p0:    sta tmp6             ; offset into hud_prev
        ldx #0
@scan:  cpx #28
        bcc :+
        jmp @done
:
        txa
        clc
        adc tmp6
        tay
        lda hud_line,x
        cmp hud_prev,y
        bne @span
        inx
        bne @scan
@span:  stx tmp5             ; start; extend over changed tiles (bridge 1-tile gaps)
@ext:   inx
        cpx #28
        bcs @emit
        txa
        clc
        adc tmp6
        tay
        lda hud_line,x
        cmp hud_prev,y
        bne @ext
        inx
        cpx #28
        bcs @back
        txa
        clc
        adc tmp6
        tay
        lda hud_line,x
        cmp hud_prev,y
        bne @ext
@back:  dex
@emit:  stx tmp4             ; end (exclusive)
        txa
        sec
        sbc tmp5
        sta tmp1             ; length
        clc
        adc #3
        adc vram_queue_len
        cmp #HUD_QUEUE_MAX
        bcs @done            ; full: the rest goes next frame
        ldy vram_queue_len
        lda tmp2
        sta vram_queue,y
        iny
        lda tmp3
        clc
        adc tmp5
        sta vram_queue,y
        iny
        lda tmp1
        sta vram_queue,y
        iny
        ldx tmp5
@cp:    lda hud_line,x
        sta vram_queue,y
        iny
        pha
        stx tmp0
        txa
        clc
        adc tmp6
        tax
        pla
        sta hud_prev,x       ; now on screen
        ldx tmp0
        inx
        cpx tmp4
        bne @cp
        sty vram_queue_len
        ldx tmp4
        jmp @scan
@done:  rts

; slot rows: single 2, 3 | split 1, 15 (from column 2)
row_lo: .byte $42, $62, $22, $E2
row_hi: .byte $20, $20, $20, $21

; ---------------------------------------------------------------------------
clear_line:
        ldy #27
        lda #TILE_BLANK
@c:     sta hud_line,y
        dey
        bpl @c
        rts

; Dead: "RESPAWN IN n"
dead_text:
        ldy #0
@r:     lda respawn_txt,y
        beq @d
        sta hud_line+1,y
        iny
        bne @r
@d:     ldx tmp7
        lda a_resp,x
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        clc
        adc #'1'
        sta hud_line+12
        rts

; Single view, top row
build_top:
        jsr clear_line
        ldx tmp7
        lda a_flags,x
        bmi @alive
        jmp dead_text
@alive: jsr weapon_id        ; weapon icon (3x2), top half
        jsr icon_base
        sta hud_line+0
        clc
        adc #1
        sta hud_line+1
        adc #1
        sta hud_line+2
        lda #0
        jsr big_digits
        lda #0
        jsr meter
        lda #TILE_FRAG
        sta hud_line+14
        ldx tmp7
        lda a_frag,x
        jsr digit
        sta hud_line+15
        lda a_gsel,x
        bne @nf
        lda #'<'
        sta hud_line+16
@nf:    lda #TILE_ICON_SHIELD
        sta hud_line+17
        lda #TILE_SHIELD_L
        sta hud_line+18
        lda #TILE_SHIELD_R
        sta hud_line+27
        ldx tmp7
        lda a_sh,x
        jsr shield_steps     ; A = 0..64
        ldy #19
        ldx #8
        jmp fill_bar

; Single view, bottom row
build_bottom:
        jsr clear_line
        ldx tmp7
        lda a_flags,x
        bmi @alive
        rts
@alive: jsr weapon_id
        jsr icon_base
        clc
        adc #3
        sta hud_line+0
        adc #1
        sta hud_line+1
        adc #1
        sta hud_line+2
        lda #1
        jsr big_digits
        lda #8
        jsr meter
        lda #TILE_PLASMA_GREN
        sta hud_line+14
        ldx tmp7
        lda a_plas,x
        jsr digit
        sta hud_line+15
        lda a_gsel,x
        beq @np
        lda #'<'
        sta hud_line+16
@np:    lda #TILE_ICON_HEALTH
        sta hud_line+17
        lda #TILE_HEALTH_L
        sta hud_line+18
        lda #TILE_HEALTH_R
        sta hud_line+27
        ldx tmp7
        lda a_hp,x
        jmp health_segments

; Split view: compact single row
build_compact:
        jsr clear_line
        ldx tmp7
        lda a_flags,x
        bmi @alive
        jmp dead_text
@alive: jsr weapon_id
        asl a
        clc
        adc #TILE_WICON_SM_BASE
        sta hud_line+0
        adc #1
        sta hud_line+1
        ldx tmp7
        lda a_mag0,x
        ldy #3
        jsr put3
        lda #'/'
        sta hud_line+6
        ldx tmp7
        lda a_res0,x
        ldy #7
        jsr put3
        lda #TILE_FRAG
        sta hud_line+11
        ldx tmp7
        lda a_frag,x
        jsr digit
        sta hud_line+12
        lda #TILE_PLASMA_GREN
        sta hud_line+13
        lda a_plas,x
        jsr digit
        sta hud_line+14
        lda #TILE_ICON_SHIELD
        sta hud_line+16
        lda #TILE_SHIELD_L
        sta hud_line+17
        lda #TILE_SHIELD_R
        sta hud_line+24
        ldx tmp7
        lda a_sh,x
        jsr shield_steps     ; 0..64 -> 0..48 for 6 tiles
        sta tmp0
        lsr a
        lsr a
        eor #$FF
        sec
        adc tmp0
        ldy #18
        ldx #6
        jsr fill_bar
        lda #TILE_ICON_HEALTH
        sta hud_line+25
        ldx tmp7
        lda a_hp,x
        ldy #26
        jmp put2

; ---------------------------------------------------------------------------
; A = actor tmp7's held weapon (0-9)
weapon_id:
        ldx tmp7
        lda a_w0,x
        cmp #10
        bcc @r
        lda #0
@r:     rts

; A = weapon -> A = first tile of its 3x2 icon
icon_base:
        sta tmp0
        asl a
        clc
        adc tmp0
        asl a
        clc
        adc #TILE_WICON_BASE
        rts

; Magazine count as 3 big 8x16 digits at columns 3-5. A = 0 top halves, 1 bottom.
; Energy weapons show their battery percentage the same way.
big_digits:
        sta tmp1
        ldx tmp7
        lda a_mag0,x
        sta tmp0
        ldx #0
@h:     lda tmp0
        cmp #100
        bcc @t
        sbc #100
        sta tmp0
        inx
        bne @h
@t:     txa
        ldy #3
        jsr bigd
        ldx #0
@tt:    lda tmp0
        cmp #10
        bcc @o
        sbc #10
        sta tmp0
        inx
        bne @tt
@o:     txa
        ldy #4
        jsr bigd
        lda tmp0
        ldy #5
bigd:   asl a
        ora tmp1
        clc
        adc #TILE_DIGIT_BIG_0
        sta hud_line,y
        rts

; Magazine meter, 8 tiles at columns 6-13. A = 0 first row, 8 second row.
; Rounds per tile: AR/needler 4, pistol/shotgun 2, sniper/rocket 1; tiles stop
; at the magazine size. Energy weapons: battery bar (row 1 only).
meter:
        sta tmp5
        jsr weapon_id
        tay
        lda m_base,y
        sta tmp3
        lda m_per,y
        sta tmp2
        bne @rounds
        lda tmp5
        bne @heat
        ldx tmp7
        lda a_mag0,x
        jsr pct_steps
        ldy #6
        ldx #8
        jmp fill_battery
@heat:  ; second row: CE overheat meter (plasma pistol/rifle, flamethrower,
        ; fuel rod); full and blinking while the weapon vents
        cpy #W_PPISTOL
        bcc @r
        ldx tmp7
        lda a_charge,x
        bne @hv
        lda a_cool,x
        cmp #30
        bcc @hv
        lda tick_count
        and #8
        beq @hv
        lda #100
@hv:    jsr pct_steps
        ldy #6
        ldx #8
        jmp fill_heat
@rounds:
        ; tiles in this row = min(8, magazine tiles - row offset)
        lda m_tiles,y
        sec
        sbc tmp5
        bcs @cap
        lda #0
@cap:   cmp #9
        bcc @c8
        lda #8
@c8:    sta tmp1             ; tiles to draw
        ; rounds left for this row
        ldx tmp7
        lda a_mag0,x
        sta tmp4
        lda tmp5
        beq @row
        lda tmp2
        asl a
        asl a
        asl a
        sta tmp0
        lda tmp4
        sec
        sbc tmp0
        bcs @rem
        lda #0
@rem:   sta tmp4
@row:   ldx #0
@t:     cpx tmp1
        bcs @r
        lda tmp4
        cmp tmp2
        bcc @part
        sbc tmp2
        sta tmp4
        lda tmp2
        jmp @put
@part:  ldy #0
        sty tmp4
@put:   clc
        adc tmp3
        sta hud_line+6,x
        inx
        cpx #8
        bne @t
@r:     rts

; rounds per meter tile and tile bases (base + n = n filled)
;          AR  PST SNP RKT SHG PPS PRF NDL FLM FRD
m_tiles: .byte 15, 6,  4,  2,  6,  0,  0,  5,  0,  0     ; magazine / rounds per tile
m_per:  .byte 4,  2,  1,  1,  2,  0,  0,  4,  0,  0
m_base: .byte TILE_AR_0, TILE_PISTOL_0, TILE_SNIPER_0, TILE_ROCKET_0, TILE_SHOTGUN_0
        .byte TILE_BATTERY_0, TILE_BATTERY_0, TILE_NEEDLER_0, TILE_BATTERY_0, TILE_BATTERY_0

; A = shield (0-75, overshield above) -> A = 0..64 (sh - sh/8)
shield_steps:
        cmp #SHIELD_MAX
        bcc @s
        lda #64
        rts
@s:     sta tmp0
        lsr a
        lsr a
        lsr a
        eor #$FF
        sec
        adc tmp0
        cmp #65
        bcc @r
        lda #64
@r:     rts

; A = percent 0-100 -> A = 0..64 (p/2 + p/8 + p/64)
pct_steps:
        sta tmp0
        lsr a
        sta tmp1
        lsr a
        lsr a
        clc
        adc tmp1
        sta tmp1
        lda tmp0
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        clc
        adc tmp1
        cmp #65
        bcc @r
        lda #64
@r:     rts

; Shield bar: A = steps (8 per tile), Y = first column, X = tiles
fill_bar:
        sta tmp0
@l:     lda tmp0
        cmp #8
        bcc @part
        sbc #8
        sta tmp0
        lda #TILE_SHIELD_8
        bne @put
@part:  clc
        adc #TILE_SHIELD_0
        pha
        lda #0
        sta tmp0
        pla
@put:   sta hud_line,y
        iny
        dex
        bne @l
        rts

; Battery / heat bar: A = 0..64 px, Y = first column, X = tiles
fill_heat:
        sta tmp0
        lda #TILE_HEAT_0
        bne fill_px
fill_battery:
        sta tmp0
        lda #TILE_BATTERY_0
fill_px:
        sta tmp6
@l:     lda tmp0
        cmp #8
        bcc @part
        sbc #8
        sta tmp0
        lda #8
        bne @add
@part:  pha
        lda #0
        sta tmp0
        pla
@add:   clc
        adc tmp6
@put:   sta hud_line,y
        iny
        dex
        bne @l
        rts

; Health: A = 0-75 -> 16 half segments over 8 tiles (columns 19-26); under
; 25% the segments switch to the critical tiles.
health_segments:
        sta tmp0
        lda #0
        sta tmp2
        lda tmp0
        cmp #19
        bcs @nc
        inc tmp2
@nc:    lsr a                ; halves ~ hp/4 - hp/64
        lsr a
        sta tmp1
        lda tmp0
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        eor #$FF
        sec
        adc tmp1
        sta tmp0
        ldy #19
@l:     lda tmp0
        cmp #2
        bcc @part
        sbc #2
        sta tmp0
        lda #2
        bne @put
@part:  ldx #0
        stx tmp0
@put:   ldx tmp2
        beq @n
        cmp #0
        beq @n
        clc
        adc #TILE_HEALTH_C0-1
        jmp @w
@n:     clc
        adc #TILE_HEALTH_0
@w:     sta hud_line,y
        iny
        cpy #27
        bne @l
        rts

; A = 0-9 -> digit tile
digit:  cmp #10
        bcc @d
        lda #9
@d:     clc
        adc #'0'
        rts

; A = 0-99 -> 2 digits at hud_line+Y
put2:   ldx #0
@t:     cmp #10
        bcc @o
        sbc #10
        inx
        bne @t
@o:     pha
        txa
        clc
        adc #'0'
        sta hud_line,y
        pla
        clc
        adc #'0'
        sta hud_line+1,y
        ldx tmp7
        rts

; A = 0-255 -> 3 digits at hud_line+Y
put3:   ldx #0
@h:     cmp #100
        bcc @t
        sbc #100
        inx
        bne @h
@t:     pha
        txa
        clc
        adc #'0'
        sta hud_line,y
        pla
        iny
        jmp put2

respawn_txt: .byte "RESPAWN IN", 0

; ---------------------------------------------------------------------------
; HUD bands under the views: score (team: R nn B nn, FFA: own / limit) and the
; match timer, CE bottom-right style. Queued only when they change.
band_update:
        jsr hint_update
        jsr zap_status
        lda mode
        cmp #2
        beq @split
        ldx #0
        jsr band_key_of
        cmp band_key
        beq @r
        sta band_key
        ldx #0
        jsr score_text       ; -> hud_line[0..7]
        lda #$23             ; row 25, column 21
        ldx #$35
        jsr queue8
        jsr timer_text
        lda #$23             ; row 26, column 21
        ldx #$55
        jmp queue8
@split: ldx #0
        jsr band_key_of
        cmp band_key
        beq @p2
        sta band_key
        ldx #0
        jsr score_text
        lda #$21             ; row 14, column 21
        ldx #$D5
        jsr queue8
        jsr timer_text
        lda #$21             ; row 14, column 10
        ldx #$CA
        jsr queue8
@p2:    ldx #1
        jsr band_key_of
        cmp band_key+1
        beq @r
        sta band_key+1
        ldx #1
        jsr score_text
        lda #$23             ; row 28, column 21
        ldx #$95
        jsr queue8
        jsr timer_text
        lda #$23             ; row 28, column 10
        ldx #$8A
        jmp queue8
@r:     rts

; Explicit optical firing readiness in unused space beside the motion tracker.
; Cache only successful writes: a full VRAM queue must not lose a status change.
zap_status:
        lda zap_active
        beq @r
        ldx #5
        lda a_flags
        bpl @label
        ldx #4
        lda a_carry
        bne @label
        ldx #2
        lda a_reload
        bne @label
        ldx #1
        lda a_cool
        ora rad_on
        bne @label
        lda zap_ready
        beq @label
        ldx #3
        lda a_mag0
        beq @label
        ldx #0
@label: txa
        cmp zap_hud_prev
        beq @r
        pha
        asl a
        asl a
        asl a
        clc
        adc #<zap_labels
        sta ptr1
        lda #>zap_labels
        adc #0
        sta ptr1+1
        ldy #7
@text:  lda (ptr1),y
        sta hud_line,y
        dey
        bpl @text
        lda #$23             ; row 27, column 10; clear of score and pickup hint
        ldx #$6A
        jsr queue8
        pla
        bcs @r
        sta zap_hud_prev
@r:     rts
zap_labels:
        .byte "ZAP RDY ", "ZAP WAIT", "RELOAD  ", "NO AMMO ", "CARRYING", "RESPAWN "

; A = a byte that changes when player X's band text changes
band_key_of:
        lda a_score,x        ; changes with the scores or the timer's seconds
        clc
        adc team_score
        adc team_score+1
        asl a
        eor gm_time
        rts

; Append hud_line[0..7] at PPU address A:X to the VRAM queue (if room)
queue8:
        ldy #8
; Append hud_line[0..Y-1] at PPU address A:X to the VRAM queue (if room)
queue_n:
        sty tmp5
        pha
        tya
        clc
        adc #3
        adc vram_queue_len
        cmp #HUD_QUEUE_MAX
        pla
        bcs @r
        ldy vram_queue_len
        sta vram_queue,y
        txa
        sta vram_queue+1,y
        lda tmp5
        sta vram_queue+2,y
        iny
        iny
        iny
        ldx #0
@c:     lda hud_line,x
        sta vram_queue,y
        iny
        inx
        cpx tmp5
        bne @c
        sty vram_queue_len
@r:     rts

; CE pickup prompt: a weapon under the player that needs Select held to swap.
; Single view: "HOLD SELECT" + its icon on band row 24; split: the icon next
; to the player's mini tracker. Queued only when it changes.
hint_update:
        ldx #0
@p:     stx tmp6
        lda pickup_hint,x
        cmp hint_prev,x
        beq @n
        sta hint_prev,x
        sta tmp7
        ldy #15
        lda #TILE_BLANK
@c:     sta hud_line,y
        dey
        bpl @c
        lda tmp7
        cmp #10
        bcs @put             ; no hint: blank it
        asl a
        clc
        adc #TILE_WICON_SM_BASE
        ldy mode
        cpy #2
        beq @si
        sta hud_line+12
        adc #1
        sta hud_line+13
        ldy #10
@t:     lda hold_txt,y
        sta hud_line,y
        dey
        bpl @t
        bmi @put
@si:    sta hud_line+0
        adc #1
        sta hud_line+1
@put:   lda mode
        cmp #2
        beq @sp
        lda #$23             ; row 24, columns 6-21
        ldx #$06
        ldy #16
        jsr queue_n
        jmp @n
@sp:    ldx tmp6
        lda hint_hi,x
        pha
        lda hint_lo,x
        tax
        pla
        ldy #2
        jsr queue_n
@n:     ldx tmp6
        inx
        lda mode
        cmp #2
        bne @r               ; single view: player 1 only
        cpx #2
        bne @p
@r:     rts

hold_txt: .byte "HOLD SELECT"
hint_hi:  .byte $21, $23     ; split: row 14 / row 28, column 6
hint_lo:  .byte $C6, $86

; Player X's score line in hud_line[0..7]
score_text:
        stx tmp7
        ldy #7
        lda #TILE_BLANK
@c:     sta hud_line,y
        dey
        bpl @c
        lda gm_teams
        beq @ffa
        lda #'R'
        sta hud_line+0
        lda team_score
        ldy #1
        jsr put2
        lda #'B'
        sta hud_line+4
        lda team_score+1
        ldy #5
        jmp put2
@ffa:   ldx tmp7
        lda a_score,x
        ldy #0
        jsr put2
        lda #'/'
        sta hud_line+2
        lda gm_limit
        ldy #3
        jmp put3

; Remaining time m:ss (or blank) in hud_line[0..7]
timer_text:
        ldy #7
        lda #TILE_BLANK
@c:     sta hud_line,y
        dey
        bpl @c
        lda gm_time
        ora gm_time+1
        beq @r
        lda #TILE_TIMER
        sta hud_line+0
        ; minutes = time / 60, seconds = time mod 60 (16-bit)
        lda gm_time
        sta tmp0
        lda gm_time+1
        sta tmp1
        ldx #0
@m:     lda tmp0
        sec
        sbc #60
        tay
        lda tmp1
        sbc #0
        bcc @md
        sta tmp1
        sty tmp0
        inx
        bne @m
@md:    txa
        ldy #1
        jsr put2
        lda #':'
        sta hud_line+3
        lda tmp0
        ldy #4
        jmp put2
@r:     rts
