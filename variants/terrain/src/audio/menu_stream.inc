; Optional fixed-code DMC descriptor transport. No source-menu readiness claim.
.ifndef MENU_STREAM_INC
MENU_STREAM_INC = 1
; Existing audio ZP reservation only. No music RAM, BSS, WBSS or Zapper state.
ms_next     = $E7                 ; 2: next fixed-window descriptor, 0 = end
ms_state    = $E9                 ; 0 released, 1 fetching, 2 final output draining
ms_rate     = $EA                 ; NTSC rate, constant throughout one stream
ms_boundary = $EB                 ; request: finish current fetch run, do not rearm
ms_link_lo  = $EC                 ; private load scratch (IRQ/main serialized)

; All entry points clobber A/X/Y; start/stop preserve caller's interrupt mask.
; start: A/X = descriptor lo/hi, Y = rate 0..15. DAC is NOT reset.
; Caller must first acquire exclusive audio ownership (no legacy music/update R6
; reads), run from fixed code, and keep tables fixed for the entire lifetime.
; stop: abort fetches, disable/ack DMC IRQ, discard chain; buffered output may drain.
; finish: stop at next final-fetch IRQ, retaining rate/DAC for the buffered tail.
; state 2 still owns audio until explicit stop; bytesRemaining=0 is NOT silence.
; IRQ: call only after $4015 bit 7; preserves mapper selector, not CPU registers.
.global menu_stream_start, menu_stream_stop, menu_stream_finish, menu_stream_irq

; Immutable linked descriptors: physical R6 bank, $4012, $4013, next pointer.
; next=0 ends; a back-link repeats without software looping or rate/DAC writes.
; Tables and code must be in $8000-$9FFF or $E000-$FFF9, never R6/R7.
.macro MENU_DMC_RUN name, bank, address, bytes, next
name:
        .assert bank >= 0 .and bank < 62, error, "invalid physical R6 bank"
        .assert address >= $C000 .and address < $E000, error, "sample outside R6"
        .assert (address & 63) = 0, error, "DMC address must be 64 aligned"
        .assert bytes >= 65 .and bytes <= 4081, error, "stream run must be 65..4081 bytes"
        .assert (bytes & 15) = 1, error, "DMC run must be 16n+1 bytes"
        .assert address + bytes <= $E000, error, "DMC run crosses fixed code"
        .assert (name >= $8000 .and name+4 < $A000) .or (name >= $E000 .and name+4 < $FFFA), lderror, "descriptor must be fixed"
        .assert next = 0 .or (next >= $8000 .and next+4 < $A000) .or (next >= $E000 .and next+4 < $FFFA), lderror, "next descriptor must be fixed"
        .byte bank, (address-$C000)/64, (bytes-1)/16
        .word next
.endmacro
.endif
