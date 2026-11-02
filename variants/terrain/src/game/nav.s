; Bot navigation lookup (fixed bank): next waypoint toward a goal cell using
; the per-map waypoint graph from tools/assets/build_nav.py (src/gen/nav.s).
.include "../core/defs.inc"
.include "../core/engine.inc"

.export nav_target
.exportzp nav_sx, nav_sy, nav_gx, nav_gy, nav_home

.segment "ZEROPAGE"
nav_sx: .res 1         ; in: bot cell
nav_sy: .res 1
nav_gx: .res 1         ; in: goal cell / out: next target cell
nav_gy: .res 1
nav_home: .res 1       ; in: non-zero = return the bot's own node instead (unstick)

.ifdef HAVE_NAV
.segment "CODE"              ; (imports made under ZEROPAGE would be zero-page)
.import nav_table, nav_banks, mul8
.importzp map_id

.segment "CODE"
; Replaces (nav_gx, nav_gy) with the next waypoint on the way there.
; C set when the map has no data for these cells (keep the original goal).
; Leaves BANK03 (bot code) mapped on return.
nav_target:
        ldx map_id
        lda nav_banks,x
        sta tmp7
        BANK_A000 tmp7
        lda map_id
        asl a
        tax
        lda nav_table,x
        sta ptr1
        lda nav_table+1,x
        sta ptr1+1
        ldy #0
        lda (ptr1),y
        sta tmp6             ; node count
        ; cells pointer -> ptr2
        ldy #3
        lda (ptr1),y
        sta ptr2
        iny
        lda (ptr1),y
        sta ptr2+1
        lda nav_sx
        ldx nav_sy
        jsr cell_node
        cmp #$FF
        beq @none
        sta tmp4             ; my node
        lda nav_home
        beq :+
        lda tmp4             ; unstick: back to my own node, straight-line
        jmp @node            ; reachable from every cell it owns
:       lda nav_gx
        ldx nav_gy
        jsr cell_node
        cmp #$FF
        beq @none
        sta tmp5             ; goal node
        cmp tmp4
        beq @direct
        ; hop[my * count + goal]
        lda tmp4
        ldy tmp6
        jsr mul8
        lda m_lo
        clc
        adc tmp5
        sta tmp0
        lda m_hi
        adc #0
        sta tmp1
        ldy #5
        lda (ptr1),y
        clc
        adc tmp0
        sta ptr2
        iny
        lda (ptr1),y
        adc tmp1
        sta ptr2+1
        ldy #0
        lda (ptr2),y         ; next node on the path
        cmp #$FF
        beq @none
@node:  asl a
        sta tmp0
        ldy #1               ; nodes pointer
        lda (ptr1),y
        sta ptr2
        iny
        lda (ptr1),y
        sta ptr2+1
        ldy tmp0
        lda (ptr2),y
        sta nav_gx
        iny
        lda (ptr2),y
        sta nav_gy
@direct:
        BANK_A000 #3
        clc
        rts
@none:  BANK_A000 #3
        sec
        rts

; A = cell x, X = cell y -> A = node index of that 2x2 block (ptr2 = cells)
cell_node:
        lsr a
        sta tmp0
        txa
        lsr a                ; block row
        sta tmp1
        lda #0
        lsr tmp1
        ror a
        lsr tmp1
        ror a
        lsr tmp1
        ror a                ; row * 32
        ora tmp0
        clc
        adc ptr2
        sta tmp2
        lda tmp1
        adc ptr2+1
        sta tmp3
        ldy #0
        lda (tmp2),y
        rts
.else
.segment "CODE"
nav_target:
        sec
        rts
.endif
