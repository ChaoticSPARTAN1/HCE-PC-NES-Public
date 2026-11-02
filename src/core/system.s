; HaloCE-NES system core: reset, NMI, IRQ chain, framebuffer uploader,
; VRAM queue and controller input. Lives in the fixed $E000 bank.
.include "defs.inc"
.include "engine.inc"
.include "zapper.inc"
.import zap_poll, zap_sample_trigger
.ifdef SOURCE_MENU_AUDIO
.import zap_poll_cached
.endif

.import audio_init, audio_update
.ifdef SOURCE_MENU_AUDIO
.include "../audio/menu_stream.inc"
.endif
.ifdef MENU_DMC_TRANSPORT
.include "../audio/menu_irq.inc"
.endif
.import main_entry
.import look_sample

.export wait_nmi, ppu_off, ppu_on_menu, vram_queue_reset, vram_flush_now
.export load_palette_32, clear_nametables, set_chr_bg, set_chr_sprites
.export game_display_begin, game_display_end, submit_frame, buffer_free, pick_oam_page
.export pal_buffer, split_pal, attr_dirty, wpal_job
.import flk_rot


.segment "ZEROPAGE"
up_active:   .res 1   ; uploader busy with a job
up_ctrl:     .res 1   ; PPUCTRL base used during VRAM writes (NMI bit as wanted)
up_page:     .res 1   ; staging page the copy vectors point at
vblank_done: .res 1   ; IRQ already did this frame's VRAM work
irq_budget:  .res 1
up_buf:      .res 1   ; 0/1 staging buffer being uploaded
up_col:      .res 1   ; next column (2..29), 30 = attribute phase
up_nt_hi:    .res 1   ; $20 or $24: back nametable
up_budget:   .res 1
h0vec:       .res 2
h1vec:       .res 2
front_nt:    .res 1   ; 0/1
job_ready:   .res 1   ; main -> NMI: buffer job_buf ready
job_buf:     .res 1
flip_count:  .res 1   ; increments when a frame becomes visible
oam_page:    .res 1   ; page used for OAM DMA
job_oam:     .res 1
up_oam:      .res 1
pal_dirty:   .res 1

.segment "BSS"
pal_buffer:  .res 32
split_pal:   .res 6    ; player 2 SP0/SP1 colours 1-3
disp_chr:    .res 8   ; displayed CHR: font0,font1,combo0,combo1,p1w0,p1w1,p2w0,p2w1
                      ; (single view: +6 = R3 page below the switch, +7 = switch latch)
job_chr:     .res 8   ; main-thread metadata for the frame being drawn
job_sp:      .res 2   ; contiguous with job_chr for atomic queue publication
disp_sp:     .res 2   ; R4,R5 actor/fx pages
queued_chr:  .res 8   ; published metadata; owned by the queued frame
queued_sp:   .res 2
.assert job_sp = job_chr+8, error, "frame metadata must be contiguous"
.assert queued_sp = queued_chr+8, error, "queued metadata must be contiguous"
.export disp_chr, job_chr, disp_sp, job_sp
.exportzp flip_count, front_nt, oam_page, pal_dirty

.segment "FIXED"

; ---------------------------------------------------------------------------
reset:
        sei
        cld
        ldx #$40
        stx JOY2            ; disable APU frame IRQ
        ldx #$FF
        txs
        inx
        stx PPUCTRL
        stx PPUMASK
        stx $4010           ; no DMC IRQ
        stx MMC3_IRQOFF
        bit PPUSTATUS
@vb1:   bit PPUSTATUS
        bpl @vb1
        ; clear RAM
        lda #0
@clr:   sta $00,x
        sta $0100,x
        sta $0300,x
        sta $0400,x
        sta $0600,x
        sta $0700,x
        inx
        bne @clr
        lda #$FF            ; hide sprites
@clro:  sta OAM_PAGE0,x
        sta OAM_PAGE1,x
        sta $0500,x
        inx
        bne @clro
@vb2:   bit PPUSTATUS
        bpl @vb2
        ; MMC3 init
        lda #0
        sta MMC3_MIRROR      ; vertical mirroring: $2000/$2400 distinct
        lda #$80
        sta MMC3_WRAM        ; enable WRAM, writable
        ; battery WRAM powers up random: clear everything but the save page
        lda #$60
        sta $01
        lda #0
        sta $00
        tay
@wc:    sta ($00),y
        iny
        bne @wc
        inc $01
        ldx $01
        cpx #$7F
        bne @wc
        sta $01
        ldx #$3F             ; and the engine bytes after the save data ($7FC0-$7FFF)
@we:    sta $7FC0,x
        dex
        bpl @we
        ldx #7               ; linker-owned scratch gap after checksum ($7FB8-$7FBF)
@wg:    sta $7FB8,x
        dex
        bpl @wg
        BANK_A000 #0
        MMC3_W R_PRG_C000, #48
        lda #2
        sta oam_page
        jsr audio_init
        cli
        jmp main_entry

; ---------------------------------------------------------------------------
; Wait for the next NMI.
wait_nmi:
        lda nmi_count
@w:     cmp nmi_count
        beq @w
        rts

ppu_off:
        jsr wait_nmi
        lda #0
        sta ppu_mask_shadow
        sta PPUMASK
        sta ppu_mode
        rts

; Menu display: plain NMI, no IRQ chain. A = PPUCTRL extra bits.
ppu_on_menu:
        ora #$80
        sta ppu_ctrl_shadow
        lda #0
        sta ppu_mode
        lda #$1E
        sta ppu_mask_shadow
        jmp wait_nmi

vram_queue_reset:
        lda #0
        sta nmi_ready
        sta vram_queue_len
        rts

; Copy the VRAM queue to the PPU immediately (rendering must be off).
vram_flush_now:
        jsr vram_drain
        jmp vram_queue_reset

; Load 32 bytes at (ptr0) into pal_buffer and mark for upload.
load_palette_32:
        ldy #31
@l:     lda (ptr0),y
        sta pal_buffer,y
        dey
        bpl @l
        lda #1
        sta pal_dirty
        rts

; Clear both nametables + attributes (rendering off). Fills with tile 0.
clear_nametables:
        lda PPUSTATUS
        lda #$20
        sta PPUADDR
        lda #0
        sta PPUADDR
        ldy #8
        tax
@o:     sta PPUDATA
        inx
        bne @o
        dey
        bne @o
        rts

; A = first 1 KB page for BG (uses 4 KB: R0 = A, R1 = A+2)
set_chr_bg:
        sta disp_chr+0
        clc
        adc #2
        sta disp_chr+1
        rts

; Static sprite banks for menus: A = page for R2..R5 (4 consecutive pages)
set_chr_sprites:
        sta disp_chr+4
        clc
        adc #1
        sta disp_chr+5
        adc #1
        sta disp_sp+0
        adc #1
        sta disp_sp+1
        rts

; ---------------------------------------------------------------------------
; Gameplay display. A = mode (1 single, 2 split). Rendering is enabled at
; the next NMI with the IRQ chain for that mode.
game_display_begin:
        sta ppu_mode
        tax
        lda up_row0_tab-1,x
        sta up_row0
        lda #0
        sta up_active
        sta job_ready
        sta front_nt
        lda #$A0 | $08 | $20   ; NMI, sprites 8x16 (table via tile bit), BG $0000
        sta ppu_ctrl_shadow
        lda #$1E
        sta ppu_mask_shadow
        rts

game_display_end:
        jsr wait_nmi
        lda #0
        sta ppu_mask_shadow
        sta PPUMASK          ; rendering off now (the NMI skips PPUMASK at shadow 0)
        sta ppu_mode
        sta MMC3_IRQOFF
        lda #>OAM_PAGE0      ; menus draw into $0200: DMA that page again
        sta oam_page
        jmp wait_nmi

; Returns A=1 when staging buffer X may be written (not queued, not uploading).
buffer_free:
        lda job_ready
        beq @nq
        cpx job_buf
        beq @busy
@nq:    lda up_active
        beq @free
        cpx up_buf
        beq @busy
@free:  lda #1
        rts
@busy:  lda #0
        rts

; Returns A = an OAM page ($02, $03, $05) that is neither displayed nor
; attached to a queued/uploading job.
pick_oam_page:
        ldy #0
@try:   lda oam_pages,y
        cmp oam_page
        beq @next
        ldx job_ready
        beq @nj
        cmp job_oam
        beq @next
@nj:    ldx up_active
        beq @ok
        cmp up_oam
        beq @next
@ok:    ; An upload may have flipped in an IRQ since the first oam_page read,
        ; clearing up_active and making its page look free. Recheck the display
        ; owner last. A genuinely free page cannot be published by interrupts.
        cmp oam_page
        beq @next
        rts
@next:  iny
        cpy #3
        bne @try
        lda #$05             ; unreachable with 2 staging buffers
        rts
oam_pages: .byte $02, $03, $05

; Main thread: staging buffer X and OAM page Y are complete. Waits until the
; previous job has been taken by the uploader, then queues this one.
; Freeze the graphics pages before publishing job_ready. The main thread can
; then draw the next frame without changing a pending frame's weapon tiles.
; Clobbers X.
submit_frame:
@w:     lda job_ready
        bne @w
        sty job_oam
        stx job_buf
        ldx #9
@meta:  lda job_chr,x
        sta queued_chr,x
        dex
        bpl @meta
        lda #1
        sta job_ready
        rts

; ---------------------------------------------------------------------------
; NMI
nmi:
        pha
        txa
        pha
        tya
        pha
        lda bank_select_shadow ; the audio driver's bank switch rewrites it: put
        pha                    ; the interrupted code's value back on exit
        lda ppu_mask_shadow
        bne @live
        ; rendering disabled by the main thread: count, pads, audio
        inc nmi_count
        jsr zap_poll
        jsr read_pads
        jmp @tail_audio
@live:
        lda ppu_mode
        beq @menu
.ifdef LIVE_OVERVIEW
        cmp #3
        beq @menu
.endif
        ; ---- gameplay vblank ----
        lda vblank_done
        beq @fallback
        lda #0
        sta vblank_done
        ; palettes in true vblank: written with rendering off inside the visible
        ; frame (the bottom blank) they show as colour streaks
        jsr pal_upload
        lda ppu_mode
        cmp #2
        bne :+
        jsr pal_sp01          ; restore player 1's weapon palette
:       jsr pal_hud           ; top HUD rows: Halo blue in BG palette 0
        jmp @common         ; DMA in true vblank: early blank uploads can decay OAM
@fallback:                    ; IRQ blank did not run (first frame): do it here
        lda #0
        sta PPUMASK
        lda ppu_ctrl_shadow
        sta up_ctrl
        jsr hud_queue_drain
        jsr pal_upload
        lda #2
        jsr upload_step
        jmp @common
@menu:
        lda ppu_ctrl_shadow
        sta up_ctrl
        lda nmi_ready
        beq @nomq
        jsr vram_drain
        lda #0
        sta vram_queue_len
        sta nmi_ready
@nomq:  jsr zap_poll
        jsr pal_upload
@common:
        ldx #0
        lda ppu_mode
        beq @dma
.ifdef LIVE_OVERVIEW
        cmp #3
        beq @dma
.endif
        lda nmi_count
        lsr a
        bcc @dma
        lda oam_page
        and #3
        tay
        lda flk_rot,y
        tax
@dma:   stx OAMADDR           ; preserve the fire-only OAM priority rotation
.ifdef SOURCE_MENU_AUDIO
        lda ms_state
        beq @ordinary_dma
        jmp @display          ; restore scroll/CHR before the long aligned read
@ordinary_dma:
.endif
        lda oam_page
        sta OAMDMA
.ifdef SOURCE_MENU_AUDIO
@dma_done:
.endif
        lda #0
        sta OAMADDR
@display:
        ; scroll + control
        lda ppu_ctrl_shadow
        ldx ppu_mode
        beq @c0
.ifdef LIVE_OVERVIEW
        cpx #3
        beq @c0
.endif
        ora front_nt
@c0:    sta PPUCTRL
        lda #0
        sta PPUSCROLL
        sta PPUSCROLL
        ; CHR banks for the top of the frame
        MMC3_W R_BG0, disp_chr+0
        MMC3_W R_BG1, disp_chr+1
        MMC3_W R_SP0, disp_chr+4
        MMC3_W R_SP1, disp_chr+5
        MMC3_W R_SP2, disp_sp+0
        MMC3_W R_SP3, disp_sp+1
        ; IRQ chain
        sta MMC3_IRQOFF
        ldx ppu_mode
        beq @noirq
        lda #0
        sta irq_step
        jsr irq_arm_first
@noirq:
        lda ppu_mask_shadow
        sta PPUMASK
.ifdef SOURCE_MENU_AUDIO
        lda ms_state
        beq :+
        jsr read_pads          ; DMA + aligned ports after critical PPU writes
:
        ; Four software pushes follow the hardware NMI frame. Preserve the
        ; interrupted I bit: an NMI inside the DMC ISR must not re-enable it
        ; before the pending sample IRQ has been acknowledged/rearmed.
        tsx
        lda $0105,x
        and #$04
        bne @keep_irq_mask
.endif
        cli                  ; the frame's IRQ chain may now interrupt the rest (pads,
                             ; rumble, audio): an NMI that started late (long blank
                             ; upload, DMC pad re-read) no longer delays the view IRQ
.ifdef SOURCE_MENU_AUDIO
@keep_irq_mask:
.endif
        inc nmi_count
.ifdef SOURCE_MENU_AUDIO
        lda ms_state
        bne :+                 ; already sampled immediately after menu OAM DMA
.endif
        jsr read_pads
:       jsr look_sample
        jsr rumble_out
@tail_audio:
        lda zap_active
        beq :+
        jsr zap_sample_trigger
:       jsr audio_update
        pla
        sta bank_select_shadow
        sta MMC3_SELECT
        pla
        tay
        pla
        tax
        pla
        rti

pal_upload:
        lda pal_dirty
        beq @r
        lsr a
        bcs @full
        lda #0               ; bit 1 only: a frame flip changed SP0/SP1 colours 1-3
        sta pal_dirty        ; (8 bytes, not 32: flip blanks run the longest)
        lda ppu_mode
        cmp #2
        beq @r               ; split: pal_sp01 follows anyway
        jmp pal_sp01
@full:  lda #$3F
        sta PPUADDR
        lda #0
        sta PPUADDR
        ldx #0
@l:     lda pal_buffer,x
        sta PPUDATA
        inx
        cpx #32
        bne @l
        lda #0
        sta pal_dirty
        lda #$3F            ; move VRAM address off the palette
        sta PPUADDR
        lda #0
        sta PPUADDR
        sta PPUADDR
        sta PPUADDR
@r:     rts

; BG palette 0 colours 1-3 = Halo HUD colours (the view swaps its own back in)
pal_hud:
        lda #$3F
        sta PPUADDR
        lda #$01
        sta PPUADDR
        lda hud_pal+0
        sta PPUDATA
        lda hud_pal+1
        sta PPUDATA
        lda hud_pal+2
        sta PPUDATA
        lda #$3F
        sta PPUADDR
        lda #0
        sta PPUADDR
        sta PPUADDR
        sta PPUADDR
        rts

; Halo CE HUD blue, its dark outline blue, white highlight
hud_pal: .byte $21, $11, $30

; SP0/SP1 colours 1-3 from pal_buffer (split screen reloads them every frame)
pal_sp01:
        lda #$3F
        sta PPUADDR
        lda #$11
        sta PPUADDR
        ldx #17
@l:     lda pal_buffer,x
        sta PPUDATA
        inx
        cpx #24
        bne @l
        lda #$3F
        sta PPUADDR
        lda #0
        sta PPUADDR
        sta PPUADDR
        sta PPUADDR
        rts

; VRAM queue: [hi, lo, len, data*len] ... hi with bit 7 set terminates.
; len bit 7 = vertical (increment 32).
vram_drain:
        ldx #0
@next:  cpx vram_queue_len
        bcs @done
        lda vram_queue,x
        sta PPUADDR
        lda vram_queue+1,x
        sta PPUADDR
        lda vram_queue+2,x
        tay
        lda up_ctrl
        and #$FB
        cpy #$80
        bcc @h
        ora #$04
@h:     sta PPUCTRL
        tya
        and #$7F
        tay
        inx
        inx
        inx
@d:     lda vram_queue,x
        sta PPUDATA
        inx
        dey
        bne @d
        jmp @next
@done:  lda up_ctrl
        sta PPUCTRL
        rts

; Gameplay HUD queue: the same entries are written to both nametables.
hud_queue_drain:
        lda nmi_ready
        beq @r
        jsr vram_drain       ; entries address $20xx
        ldx #0               ; patch hi bytes to $24xx and replay
@p:     cpx vram_queue_len
        bcs @again
        lda vram_queue,x
        ora #$04
        sta vram_queue,x
        lda vram_queue+2,x
        and #$7F
        clc
        adc #3
        sta nmi_tmp
        txa
        adc nmi_tmp
        tax
        jmp @p
@again: jsr vram_drain
        lda #0
        sta vram_queue_len
        sta nmi_ready
@r:     rts

; ---------------------------------------------------------------------------
; Controllers, DMC-safe (re-read until two reads agree).
; Limited Run SNES rumble controller (docs: LimitedRunGames-Tech/snes-rumble,
; RumbleTech.pdf), on both players' ports. After the pad read, each pad gets
; 16 bits on its IO Bit, each followed by a clock: sentry %01110010, then
; right/left motor 0-15. The NES controller ports have no IO Bit, so the bits
; go out on the expansion port outputs, clocked per port like a pad read:
;   port 1: OUT1 ($4016 bit 1), clock = a $4016 read (/OE CTRL1)
;   port 2: OUT2 ($4016 bit 2), clock = a $4017 read (/OE CTRL2)
; The NES Hub's controller add-on port carries OUT0-2 and both /OE lines, so an
; SNES add-on that wires OUT1/OUT2 to the pads' IO Bit (pin 6) drives the LRG
; pad exactly as on a Super NES (docs/RUMBLE.md). Experimental.
rumble_out:
        ldx #1
@p:     lda #0
        sta rw_hi,x
        sta rw_lo,x
        lda rum_lvl,x
        beq @n
        lda #%01110010       ; sentry
        sta rw_hi,x
        lda rum_t,x
        beq @n
        dec rum_t,x
        lda rum_val,x
        sta rw_lo,x
@n:     dex
        bpl @p
        lda rw_hi
        ora rw_hi+1
        beq @r               ; rumble off on both ports
        ldx #16
@b:     lda #0
        asl rw_lo
        rol rw_hi
        bcc :+
        ora #2               ; port 1 bit -> OUT1
:       asl rw_lo+1
        rol rw_hi+1
        bcc :+
        ora #4               ; port 2 bit -> OUT2
:       sta JOY1
        lda JOY1             ; clock port 1
        lda JOY2             ; clock port 2
        dex
        bne @b
        lda #0
        sta JOY1             ; OUT0-2 low again
@r:     rts

; Start a rumble effect for player X (0/1): A = right << 4 | left (0-15
; each), Y = frames. Scaled by that player's setting; a stronger effect
; running is kept. Preserves X.
rumble_kick:
        cpx #2
        bcs @r
        pha
        lda rum_lvl,x
        bne :+
        pla
@r:     rts
:       cmp #3
        beq @full
        cmp #2
        pla
        bcs @med
        lsr a                ; low: half
        and #$77
        jmp @set
@med:   sta rk_tmp           ; medium: 3/4
        lsr a
        lsr a
        and #$33
        eor #$FF
        sec
        adc rk_tmp
        jmp @set
@full:  pla
@set:   pha
        lda rum_t,x
        beq :+
        pla
        cmp rum_val,x
        bcc @r               ; a stronger effect is running
        pha
:       pla
        sta rum_val,x
        tya
        sta rum_t,x
        rts

; Both ports, 16 bits each: an SNES pad (through an adapter) reports
; B Y Sel St U D L R (= the NES pad's 8 bits) then A X L R and the signature
; 0000; an official NES pad reads 1s after its 8 bits. Read twice until two
; reads agree (DPCM fetches can corrupt a read).
read_pads:
.ifdef SOURCE_MENU_AUDIO
        lda ms_state             ; NEVER read APU status while source DMA owns R6
        beq :+
        jsr read_stream_pads
        jsr zap_poll_cached
        jmp @ok
:
.endif
        lda $4015            ; no DMC sample playing: one read is exact (a read
        and #$10             ; pair costs ~10 scanlines of the NMI)
        bne :+
        jsr read_once
        jmp @ok
:       lda #2               ; at most two tries: DMC sample fetches corrupt reads
        sta rd_tmp           ; (kill/pickup sounds), and unbounded retries ran the
@again: jsr read_once        ; NMI tens of lines into the frame, past the view IRQ
        lda nmi_tmp
        pha
        lda nmi_tmp+1
        pha
        lda rd_ext
        pha
        lda rd_ext+1
        pha
        jsr read_once
        ldy #0
        pla
        cmp rd_ext+1
        beq :+
        iny
:       pla
        cmp rd_ext
        beq :+
        iny
:       pla
        cmp nmi_tmp+1
        beq :+
        iny
:       pla
        cmp nmi_tmp
        beq :+
        iny
:       tya
        beq @ok
        dec rd_tmp
        bne @again
        rts                  ; still disagreeing: keep last frame's buttons
@ok:    lda zap_device
        beq :+
        lda #0
        sta nmi_tmp+1
        sta rd_ext+1
        sta pad_new+1
        sta pad_xnew+1
        sta pad_ext+1
        sta snes_pad+1
:       ldx #1
@e:     lda nmi_tmp,x
        tay
        eor pad_held,x
        and nmi_tmp,x
        ora pad_new,x        ; latched until the main thread clears it
        sta pad_new,x
        sty pad_held,x
        ; SNES extension byte: A X L R | signature (bit 7..4 | 3..0)
        lda rd_ext,x
        tay
        and #$0F
        beq @sig0
        cmp #$0F
        bne @nx
        lda #0               ; NES pad (reads 1s past bit 8)
        sta snes_pad,x
        sta pad_ext,x
        beq @nx
@sig0:  tya                  ; signature 0000 + an extra button down: SNES pad
        and #$F0             ; (third-party NES pads read 0s: never detected)
        beq :+
        lda #1
        sta snes_pad,x
:       lda snes_pad,x
        beq @nx
        tya
        and #$F0
        tay
        eor pad_ext,x
        and #$F0
        sta rd_tmp
        tya
        and rd_tmp
        ora pad_xnew,x
        sta pad_xnew,x
        tya
        sta pad_ext,x
@nx:    dex
        bpl @e
.ifdef LIVE_OVERVIEW
        jmp overview_latch
.else
        rts
.endif

.ifdef LIVE_OVERVIEW
.segment "BSS2"
.export overview_request
overview_request: .res 1     ; viewer + 1; preserves a short chord across rendering
.segment "CODE"
overview_latch:
        lda ppu_mode
        beq @r
        cmp #3
        bcs @r
        ldx #1
@port:  lda pad_new,x
        and #BTN_START
        beq @next
        lda pad_held,x
        and #BTN_SELECT|BTN_START
        cmp #BTN_SELECT|BTN_START
        bne @next
        txa
        clc
        adc #1
        sta overview_request
@next:  dex
        bpl @port
@r:     rts
.segment "FIXED"
.endif
read_once:
        lda #1
        sta JOY1
        sta nmi_tmp+1        ; ring counter in P2 byte
        sta rd_ext+1
        lsr a
        sta JOY1
@l:     lda JOY1
        and #3
        cmp #1
        rol nmi_tmp
        lda JOY2
        and #3
        cmp #1
        rol nmi_tmp+1
        bcc @l
@l2:    lda JOY1             ; bits 9-16
        and #3
        cmp #1
        rol rd_ext
        lda JOY2
        and #3
        cmp #1
        rol rd_ext+1
        bcc @l2
        rts

.ifdef SOURCE_MENU_AUDIO
.segment "MENUPADS"
; Source playback: every $4016/$4017 read must be on an APU GET cycle.
; No IRQ may insert an odd-cycle handler between OAM DMA and the final read.
; OAM normally resumes with an opcode fetch on GET. After DMA: LDA #0 (2),
; STA zp (3), STA JOY1 (4, release on GET), JMP (3), BIT zp (3): first LDA
; abs's data read is GET. Writes end on GET, so a halt delayed by a write
; retries on PUT without inverting phase. No JSR stack writes in the window.
; Each port costs 4+2+2+6=14 cycles (force ABS ROL, not ZP). BIT zp (3) +
; taken BCC (3) makes each pair 34, even. The untaken branch loses one cycle;
; BIT zp (3) restores parity between loops. No taken branch may cross a page.
; The 9 Zapper reads cost 38 cycles each (WRAM/absolute fields), all on GET.
; Last I/O read is <1000 cycles after DMA, below rate-0 byte period 3424. If a DMC/OAM
; end collision inverts the resumed phase, that fetch has just filled the
; buffer and no subsequent fetch can overlap this bounded input window.
; RMW port accumulators write on PUT then GET, also retrying a delayed halt on
; the next PUT opcode. All subsequent absolute scratch stores end on GET.
; Put the branch-bounded loops first in the aligned segment (no dead padding).
stream_pad_bits:
        bit nmi_tmp             ; balances the 3-cycle JMP from the DMA setup
@low:   lda JOY1
        and #3
        cmp #1
        rol a:nmi_tmp
        lda JOY2
        and #3
        cmp #1
        rol a:nmi_tmp+1
        bit nmi_tmp             ; ZP, exactly 3 cycles (rd_tmp is WRAM!)
        bcc @low
        .assert >@low = >*, lderror, "DMA-safe low loop crosses page"
        bit nmi_tmp             ; compensate untaken BCC: 2+3 is odd
        ; Fall through: no alignment padding may execute between the loops.
@high:  lda JOY1
        and #3
        cmp #1
        rol a:rd_ext
        lda JOY2
        and #3
        cmp #1
        rol a:rd_ext+1
        bit nmi_tmp
        bcc @high
        .assert >@high = >*, lderror, "DMA-safe high loop crosses page"
        bit nmi_tmp             ; untaken BCC parity compensation
        jmp stream_zap

read_stream_pads:
        php
        sei
        lda #1
        sta JOY1
        sta nmi_tmp+1
        sta rd_ext+1
        lda #$18
        sta zap_scan
        lda #0
        sta zap_any
        lda oam_page
        sta OAMDMA
        lda #0
        sta nmi_tmp             ; 3 cycles: value shifted out in 8 reads
        sta JOY1               ; release on GET: delayed halt retries on PUT
        jmp stream_pad_bits     ; no JSR stack write on PUT after synchronization
stream_zap:
        bit nmi_tmp             ; balances JMP, no writes that can delay DMC halt
        ldy #9                  ; even, does not change phase
@zap:   lda JOY2
        and #$18
        sta rd_tmp
        ora zap_any
        sta zap_any
        lda rd_tmp
        and zap_scan
        sta zap_scan
        bit nmi_tmp             ; absolute Zapper/temp fields above cost 4 each
        dey
        bne @zap
        .assert >@zap = >*, lderror, "DMA-safe Zapper loop crosses page"
        plp
        rts
.segment "FIXED"
.endif

; ---------------------------------------------------------------------------
; Framebuffer uploader. A = column budget. Uses back nametable.
; Staging buffer b at $6000 + b*$400: column c bytes at c*32 + row (0..23);
; attributes (64 bytes) at offset 0 (columns 0/1 are border and unused).
upload_step:
        sta up_budget
        tax
        bne @hasb
        rts
@hasb:  lda up_active
        bne @go
        lda job_ready
        bne @start
        rts
@start: lda job_buf
        sta up_buf
        lda job_oam
        sta up_oam
        lda #0
        sta job_ready
        lda #2
        sta up_col
        lda front_nt
        eor #1
        asl a
        asl a
        ora #$20
        sta up_nt_hi
        ldx #7
@cc:    lda queued_chr,x
        sta job_chr_latch,x
        dex
        bpl @cc
        lda queued_sp
        sta job_sp_latch
        lda queued_sp+1
        sta job_sp_latch+1
        lda #1
        sta up_active
        lda #$FF
        sta up_page
@go:    lda up_ctrl
        ora #$04             ; increment 32
        sta PPUCTRL
@col:   ldx up_col
        cpx #30
        bcs @attr
        ; copy vectors only change every 8 columns (staging page)
        txa
        lsr a
        lsr a
        lsr a
        cmp up_page
        beq @samepg
        sta up_page
        sta nmi_tmp
        lda up_buf
        asl a
        asl a
        ora nmi_tmp
        ldy ppu_mode
        cpy #2
        bne @vs
        ora #8
@vs:    asl a
        asl a
        tay
        lda copy_vectors,y
        sta h0vec
        lda copy_vectors+1,y
        sta h0vec+1
        lda copy_vectors+2,y
        sta h1vec
        lda copy_vectors+3,y
        sta h1vec+1
@samepg:
        txa
        and #7
        asl a
        asl a
        asl a
        asl a
        asl a
        tay                  ; Y = (c & 7) * 32
        lda up_nt_hi
        sta PPUADDR
        txa
        ora up_row0          ; first view row: 4 single, 2 split
        sta PPUADDR
        jsr @call0
        lda ppu_mode
        cmp #2
        bne @cont
        lda up_nt_hi
        ora #$02             ; row 16 = $200
        sta PPUADDR
        stx PPUADDR
@cont:  jsr @call1
        inc up_col
        dec up_budget
        bne @col
        jmp @out
@attr:  ldx up_buf
        lda attr_dirty,x
        bne :+
        jmp @flip            ; attributes unchanged since this buffer's last frame
:       ldy ppu_mode
        lda up_budget
        cmp attr_need-1,y
        bcs :+
        jmp @out             ; attribute pass + flip need a few column slots
:
        lda #0
        sta attr_dirty,x
        lda up_ctrl
        sta PPUCTRL
        lda up_nt_hi
        ora #$03
        sta PPUADDR
        lda #$C0
        sta PPUADDR
        lda up_buf
        bne @a1
        ldx #0
@al0:   lda STAGE0,x
        sta PPUDATA
        lda STAGE0+1,x
        sta PPUDATA
        inx
        inx
        cpx #64
        bne @al0
        beq @flip
@a1:    ldx #0
@al1:   lda STAGE1,x
        sta PPUDATA
        lda STAGE1+1,x
        sta PPUDATA
        inx
        inx
        cpx #64
        bne @al1
@flip:  lda #0
        sta up_active
        lda front_nt
        eor #1
        sta front_nt
        lda up_oam
        sta oam_page
        ldx #7
@fc:    lda job_chr_latch,x
        sta disp_chr,x
        dex
        bpl @fc
        lda job_sp_latch
        sta disp_sp
        lda job_sp_latch+1
        sta disp_sp+1
        ; this frame's first-person palettes (uploaded below in the same blank)
        ldx #0
        lda up_buf
        beq :+
        ldx #14
:       ldy #0
@wp:    lda wpal_job,x
        cmp pal_buffer+16,y
        beq @wsame
        sta pal_buffer+16,y
        lda #2               ; colours 1-3: the NMI's short SP0/SP1 upload
        cpy #0
        bne @wsp
        lda #1               ; colour 0 ($3F10 mirrors the backdrop): full upload
@wsp:   ora pal_dirty
        sta pal_dirty
@wsame: inx
        iny
        cpy #8
        bne @wp
        ldy #0
@sp:    lda wpal_job,x
        sta split_pal,y
        inx
        iny
        cpy #6
        bne @sp
        inc flip_count
@out:   lda up_ctrl
        sta PPUCTRL
        rts
@call0: jmp (h0vec)
@call1: jmp (h1vec)
up_row0_tab: .byte $80, $40
; column slots the attribute pass (64 bytes, ~7 lines) + flip (~4 lines) need:
; single 5 (~2.2 lines a column), split 3 (its blank ends earlier, 5-column budget)
attr_need:   .byte 5, 3

.segment "BSS"
job_chr_latch: .res 8
attr_dirty:    .res 2   ; per staging buffer: attribute bytes changed
job_sp_latch:  .res 2

.segment "WBSS3"
snes_pad:  .res 2       ; per port: an SNES pad is connected (detected)
pad_ext:   .res 2       ; SNES A X L R held (bits 7-4)
pad_xnew:  .res 2       ; newly pressed, latched like pad_new
rd_ext:    .res 2       ; read_pads scratch: bits 9-16 per port
rd_tmp:    .res 1
rk_tmp:    .res 1       ; rumble_kick scratch (main thread: rd_tmp belongs to the NMI)
rum_lvl:   .res 2       ; per player: rumble setting 0 off, 1 low, 2 medium, 3 high
rum_val:   .res 2       ; current effect: right (low freq) << 4 | left (high freq)
rum_t:     .res 2       ; frames left
rw_hi:     .res 2       ; packet being sent per port (sentry, data)
rw_lo:     .res 2
.export rum_lvl, rumble_kick
.export snes_pad, pad_ext, pad_xnew
.segment "BSS"
wpal_job:      .res 28  ; per staging buffer: P1 SP0/SP1 (8), P2 SP0/SP1 colours 1-3 (6)
up_row0:       .res 1   ; low byte of the first view row's address ($80 single, $40 split)

.segment "FIXED"
.macro COPYROWS base, kind
        .if kind < 2
N .set 10
        .else
N .set 12
        .endif
        .repeat N, I
        .if kind = 0
        lda base+I,y           ; single (HR 10), top half: identity
        .elseif kind = 1
        lda base+19-I,y        ; single, bottom half: stored mirrored
        .elseif kind = 2
        .if I < 6
        lda base+I,y           ; split view 0
        .else
        lda base+17-I,y
        .endif
        .else
        .if I < 6
        lda base+12+I,y        ; split view 1
        .else
        lda base+29-I,y
        .endif
        .endif
        sta PPUDATA
        .endrepeat
        rts
.endmacro

; Staging rows: each view stores its top half in screen order and its bottom
; half mirrored (row offset HR+k holds the k-th row up from the bottom).
copy_vectors:
        .repeat 2, M
        .repeat 2, B
        .repeat 4, P
        .word .ident(.sprintf("cp_%d_%d_%d_0", M, B, P))
        .word .ident(.sprintf("cp_%d_%d_%d_1", M, B, P))
        .endrepeat
        .endrepeat
        .endrepeat

.repeat 2, M
.repeat 2, B
.repeat 4, P
.ident(.sprintf("cp_%d_%d_%d_0", M, B, P)):
        COPYROWS STAGE0+B*$400+P*$100, M*2
.ident(.sprintf("cp_%d_%d_%d_1", M, B, P)):
        COPYROWS STAGE0+B*$400+P*$100, M*2+1
.endrepeat
.endrepeat
.endrepeat

; ---------------------------------------------------------------------------
; IRQ chain. Each step: handler vector, then lines until the next IRQ.
; Mode 1 (single): blank 0-1 | HUD rows 2-3 | combo rows 4-23 | band rows 24-27 | blank 28-29
; Mode 2 (split):  font 0-1 | combo 2-13 (to line 107) | font 14-15 (+P2 weapon) | combo 16-27 | blank
.ifdef LIVE_OVERVIEW
.segment "CODE"
.endif
irq_arm_first:
        ldx ppu_mode
        lda irq_first_latch-1,x
        sta MMC3_IRQLATCH
        sta MMC3_IRQRELOAD
        sta MMC3_IRQON
        lda irq_first_vec_lo-1,x
        sta irq_vec
        lda irq_first_vec_hi-1,x
        sta irq_vec+1
        rts
.ifdef LIVE_OVERVIEW
.segment "FIXED"
.endif

; IRQ fires in hblank at the end of scanline (latch); CHR writes land in
; that hblank so the change applies from the next scanline.
irq_first_latch:  .byte 32, 16
.ifdef LIVE_OVERVIEW
        .byte 40
.endif
SPLIT_W0    = 18       ; divider palette delay after evaluation-safe shutdown
SPLIT_W1    = 22
SPLIT_W2    = 76
SPLIT_W3    = 26       ; resume before line 111's sprite fetch
PAL_WAIT    = 0        ; palette writes remain in the first blank line's hblank
BAND_WAIT   = 19       ; resume before the second blank line's sprite fetch
SPLIT_NEXT  = 18       ; lines to the second view (rendering-off lines don't clock MMC3)
; columns uploaded in the bottom blank: single blanks from line 225, split from 233
irq_upload_cols:  .byte 10, 5
irq_first_vec_lo: .byte <irq_s_combo, <irq_d_combo1
.ifdef LIVE_OVERVIEW
        .byte <irq_map_combo
.endif
irq_first_vec_hi: .byte >irq_s_combo, >irq_d_combo1
.ifdef LIVE_OVERVIEW
        .byte >irq_map_combo
.endif

irq:
.ifdef MENU_DMC_TRANSPORT
        MENU_DMC_IRQ_ROUTE @mapper
@mapper:
.endif
        jmp (irq_vec)

.macro IRQ_ENTER
        pha
        sta MMC3_IRQOFF
.endmacro
.macro IRQ_BLANK_ENTER
        ; Hide the background but keep sprite evaluation alive until the
        ; wider evaluation window, after secondary-OAM clear has finished.
        pha
        lda #$10
        sta PPUMASK
        sta MMC3_IRQOFF
.endmacro
.macro IRQ_NEXT lines, vec
        ; reload too: an IRQ serviced late (CPU latency jitter) can let the counter
        ; reload from the old latch before this write, which fired the next IRQ
        ; tens of lines early (split screen broke every second or so)
        lda #lines-1
        sta MMC3_IRQLATCH
        sta MMC3_IRQRELOAD
        sta MMC3_IRQON
        lda #<vec
        sta irq_vec
        lda #>vec
        sta irq_vec+1
.endmacro
.macro IRQ_LEAVE
        lda bank_select_shadow
        sta MMC3_SELECT
        pla
        rti
.endmacro
.macro BG_TO va, vb
        lda #PRG_MODE | R_BG0
        sta MMC3_SELECT
        lda va
        sta MMC3_DATA
        lda #PRG_MODE | R_BG1
        sta MMC3_SELECT
        lda vb
        sta MMC3_DATA
.endmacro

.ifdef LIVE_OVERVIEW
; Live map CHR timing must keep running while bots and collision use the CPU.
.segment "CODE"                  ; always mapped $8000 bank; $E000 is full
irq_map_combo:
        IRQ_ENTER
        lda #PRG_MODE | R_BG0
        sta MMC3_SELECT
        lda #CHR_COMBO
        sta MMC3_DATA
        lda #PRG_MODE | R_BG1
        sta MMC3_SELECT
        lda #CHR_COMBO+2
        sta MMC3_DATA
        IRQ_NEXT 136, irq_map_font
        IRQ_LEAVE
irq_map_font:
        IRQ_ENTER
        BG_TO disp_chr+0, disp_chr+1
        IRQ_LEAVE
.segment "FIXED"
.endif

; Busy-wait exactly n CPU cycles (n >= 2), branch-free so the timing never
; depends on where the code lands (a taken branch across a page costs a cycle).
.macro DLY n
.if n & 1
        bit $00
        .repeat (n - 3) / 2
        nop
        .endrepeat
.else
        .repeat n / 2
        nop
        .endrepeat
.endif
.endmacro

; Compact fixed delays where A/flags are dead. Keep branches on the same page
; so the delay remains exact; palette and CHR timing must not depend on layout.
.macro DLY_A n
        .local spin
        .assert n = 60 .or n = 76, error, "unsupported accumulator delay"
        lda #((n-3)/5)
        sec
spin:   sbc #1
        bne spin
        .assert >spin = >*, error, "delay branch crosses page"
        DLY n-(((n-3)/5)*5+3)
.endmacro

.macro BAND_START resume, next_lines, next_vec, pal_wait, bank0, bank1, pal, spr_mask
        ; Switch between the 3D view (combo tiles, map palette 0) and a HUD band
        ; (HUD tiles, Halo HUD palette 0): rendering off for two lines, CHR bank,
        ; BG palette 0 colours 1-3 written inside the first blank line's hblank
        ; (palette writes with rendering off show as colour streaks), v set to
        ; line `resume`, rendering back on in the second line's hblank so the
        ; first band line's tiles are prefetched (cycle-timed).
        IRQ_BLANK_ENTER
        BG_TO bank0, bank1
        lda #0
        sta PPUMASK
        .if next_lines = 0
        DLY 26
        .else
        DLY 24
        .endif
        ; Bank setup places shutdown after secondary-OAM clear (dot 65+).
        txa
        pha
        tya
        pha
        lda #$3F
        sta PPUADDR          ; t only: v changes on the second write
        ldx pal+1
        ldy pal+2
        .repeat pal_wait
        nop
        .endrepeat
        lda #$01
        sta PPUADDR          ; v = $3F01, in hblank
        lda pal+0
        sta PPUDATA
        stx PPUDATA
        sty PPUDATA
        lda front_nt
        asl a
        asl a
        sta PPUADDR
        lda #resume
        sta PPUSCROLL
        lda #0
        sta PPUSCROLL
        sta OAMADDR          ; repair the evaluation address before rendering
        lda #(((resume & $F8) << 2) & $FF)
        sta PPUADDR          ; v = the band's first line (rendering still off)
        ; Resume before sprite fetch (dot 257), so the MMC3 sees a complete,
        ; repeatable A12 fetch interval rather than a partial one.
        DLY BAND_WAIT
        pla
        tay
        pla
        tax
        lda ppu_mask_shadow
        and #spr_mask
        sta PPUMASK
        ; Ignore palette-address clocks and the partial first sprite fetch.
        ; Re-arm on the resume line, before its complete sprite-fetch interval.
        DLY 60
        .if next_lines = 0
        lda disp_chr+7
        sec
        sbc #2               ; target is line 32+latch; resume is line 34
        sta MMC3_IRQLATCH
        sta MMC3_IRQRELOAD
        sta MMC3_IRQON
        lda #<next_vec
        sta irq_vec
        lda #>next_vec
        sta irq_vec+1
        .else
        IRQ_NEXT next_lines, next_vec
        .endif
        IRQ_LEAVE
.endmacro
.macro VIEW_START r, n, v
        BAND_START r, n, v, PAL_WAIT, disp_chr+2, disp_chr+3, pal_buffer+1, $FF
.endmacro
; HUD bands come back with sprites off: the first line after rendering was
; switched off mid-frame shows garbage sprites (interrupted sprite fetches).
; SPR_ON turns them back on a couple of lines later.
.macro HUD_START r, n, v
        BAND_START r, n, v, PAL_WAIT, disp_chr+0, disp_chr+1, hud_pal, $EF
.endmacro
.macro SPR_ON n, v
        IRQ_ENTER
        lda ppu_mask_shadow
        sta PPUMASK
        ; The palette-driven IRQ can arrive near the start OR end of its line.
        ; Reload after this line's A12 edge and before the next one's, in both
        ; cases. Otherwise an early entry counts this line and blanks one early.
        DLY 60
        IRQ_NEXT n, v
        IRQ_LEAVE
.endmacro

; Single view (TV-safe: everything within lines 16-224): HUD rows 2-3 |
; view rows 4-23 | HUD band rows 24-27 (motion tracker, score, timer) | blank
irq_s_combo:
        VIEW_START 34, 0, irq_s_r3
irq_s_r3:
        ; R3: pickup page -> the first-person frame's second page (frames over
        ; 32 cells keep those cells at their bottom). Fires at line 32 + latch.
        IRQ_ENTER
        lda #PRG_MODE | R_SP1
        sta MMC3_SELECT
        lda disp_chr+6
        sta MMC3_DATA
        lda #156             ; to the HUD band IRQ at line 189
        sec
        sbc disp_chr+7
        sta MMC3_IRQLATCH
        sta MMC3_IRQRELOAD
        sta MMC3_IRQON
        lda #<irq_s_hud
        sta irq_vec
        lda #>irq_s_hud
        sta irq_vec+1
        IRQ_LEAVE
irq_s_hud:
        HUD_START 192, 1, irq_s_spr
irq_s_spr:
        SPR_ON 31, irq_blank

; Split view: P1 HUD row 1 | P1 view rows 2-13 | P1 band row 14 + P2 HUD row 15 |
; P2 view rows 16-27 | P2 band row 28 | blank
irq_d_combo1:
        VIEW_START 18, 90, irq_d_font
irq_d_font:
        ; Screen split, rendering off for lines 108-111 (P1's view ends at 107).
        ; Palette writes with rendering off show as colour streaks, so each
        ; group of three goes in one line's hblank: 108 HUD BG palette 0,
        ; 109 P2 weapon SP0, 110 P2 weapon SP1; rendering back on in 111's
        ; hblank at line 112 (cycle-timed, ~114 CPU cycles per line).
        IRQ_BLANK_ENTER
        txa
        pha
        tya
        pha
        lda #$3F
        sta PPUADDR          ; t only
        ldx hud_pal+1
        ldy hud_pal+2
        DLY 4
        lda #0
        sta PPUMASK
        sta OAMADDR
        ; Keep this palette timing, but leave the counter disabled while $3Fxx
        ; writes and the partial resume fetch can clock A12 unpredictably.
        DLY 26              ; same cycles as the old IRQ_NEXT setup
        DLY SPLIT_W0
        lda #$01
        sta PPUADDR          ; hblank 108
        lda hud_pal+0
        sta PPUDATA
        stx PPUDATA
        sty PPUDATA
        BG_TO disp_chr+0, disp_chr+1
        lda #$3F
        sta PPUADDR
        ldx split_pal+1
        ldy split_pal+2
        lda #PRG_MODE | R_SP0
        sta MMC3_SELECT
        lda disp_chr+6
        sta MMC3_DATA
        lda #PRG_MODE | R_SP1
        sta MMC3_SELECT
        lda disp_chr+7
        sta MMC3_DATA
        DLY SPLIT_W1
        lda #$11
        sta PPUADDR          ; hblank 109
        lda split_pal+0
        sta PPUDATA
        stx PPUDATA
        sty PPUDATA
        lda #$3F
        sta PPUADDR
        ldx split_pal+4
        ldy split_pal+5
        DLY_A SPLIT_W2
        lda #$15
        sta PPUADDR          ; hblank 110
        lda split_pal+3
        sta PPUDATA
        stx PPUDATA
        sty PPUDATA
        lda front_nt
        asl a
        asl a
        sta PPUADDR
        lda #112
        sta PPUSCROLL
        lda #0
        sta PPUSCROLL
        DLY SPLIT_W3
        pla
        tay
        pla
        tax
        lda #$C0             ; coarse Y 14, fine Y 0 -> v; hblank of line 111
        sta PPUADDR
        lda ppu_mask_shadow
        and #$EF             ; sprites back two lines later (see HUD_START)
        sta PPUMASK
        ; Re-arm on line 112 before its complete fetch interval. Arming before
        ; the palette writes could count line 111's partial fetch and move the
        ; entire second view one line early under a different CPU/DMC phase.
        DLY_A 60
        IRQ_NEXT 1, irq_d_spr1
        IRQ_LEAVE
irq_d_spr1:
        SPR_ON SPLIT_NEXT-3, irq_d_combo2
irq_d_combo2:
        VIEW_START 130, 92, irq_d_hud
irq_d_hud:
        HUD_START 224, 1, irq_d_spr2
irq_d_spr2:
        SPR_ON 7, irq_blank

; Bottom of the picture: turn rendering off and use the extra blank lines
; for framebuffer uploads (ends well before the NMI at line 241).
irq_blank:
        IRQ_BLANK_ENTER
        DLY 28
        lda #0
        sta PPUMASK
        sta OAMADDR
        lda ppu_ctrl_shadow   ; mask NMI while this does the vblank VRAM work
        and #$7F
        sta PPUCTRL
        sta up_ctrl
        txa
        pha
        tya
        pha
        lda nmi_tmp
        pha
        lda nmi_tmp+2
        pha
        ldx ppu_mode
        lda irq_upload_cols-1,x
        sta irq_budget
        lda nmi_ready         ; HUD bytes go to both nametables: ~1 column per 2 bytes
        beq @nohud            ; (any less and kill/pickup frames run the upload past
        lda vram_queue_len    ; vblank: the NMI comes late and the next frame's
        lsr a                 ; split chain misfires)
        clc
        adc #1
        sta nmi_tmp+2
        jsr hud_queue_drain
        lda irq_budget
        sec
        sbc nmi_tmp+2
        bcs @hb
        lda #0
@hb:    sta irq_budget
@nohud: lda irq_budget
        jsr upload_step       ; (palettes follow in the NMI, in vblank)
        ; OAM DMA belongs in the NMI, after uploads, close to rendering.
        lda #1
        sta vblank_done
        pla
        sta nmi_tmp+2
        pla
        sta nmi_tmp
        pla
        tay
        pla
        tax
        lda ppu_ctrl_shadow   ; NMI back on: fires now if vblank already began
        ora front_nt
        ; Uploads and saved scratch are retired. Let a delayed NMI inherit I=0:
        ; otherwise its RTI masks the new frame's first IRQ until this old
        ; blanking handler finishes its own return, occasionally one line late.
        cli
        sta PPUCTRL
        IRQ_LEAVE
irq_blank_end:

.segment "ZEROPAGE"
irq_vec: .res 2

.segment "VECTORS"
        .word nmi, reset, irq
