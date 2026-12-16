; NES PPU, APU, Controller, and MMC5 Hardware Registers

PPUCTRL   = $2000
PPUMASK   = $2001
PPUSTATUS = $2002
OAMADDR   = $2003
OAMDATA   = $2004
PPUSCROLL = $2005
PPUADDR   = $2006
PPUDATA   = $2007

SQ1_VOL   = $4000
SQ1_SWEEP = $4001
SQ1_LO    = $4002
SQ1_HI    = $4003
SQ2_VOL   = $4004
SQ2_SWEEP = $4005
SQ2_LO    = $4006
SQ2_HI    = $4007
TRI_LIN   = $4008
TRI_LO    = $400A
TRI_HI    = $400B
NOISE_VOL = $400C
NOISE_LO  = $400E
NOISE_HI  = $400F
DMC_FREQ  = $4010
DMC_RAW   = $4011
DMC_START = $4012
DMC_LEN   = $4013
OAMDMA    = $4014
APU_STAT  = $4015
JOY1      = $4016
JOY2      = $4017

; MMC5 Registers
MMC5_PRG_MODE  = $5100
MMC5_CHR_MODE  = $5101
MMC5_RAM_PROT1 = $5102
MMC5_RAM_PROT2 = $5103
MMC5_EXRAM_MOD = $5104
MMC5_NT_MAP    = $5105

MMC5_PRG_6000  = $5113
MMC5_PRG_8000  = $5114
MMC5_PRG_A000  = $5115
MMC5_PRG_C000  = $5116
MMC5_PRG_E000  = $5117

; 2 KiB CHR banking ($5101 = $02) + 8x16 sprites (PPUCTRL bit 5 = 1)
MMC5_SPR_BANK0 = $5121  ; $0000-$07FF
MMC5_SPR_BANK1 = $5123  ; $0800-$0FFF
MMC5_SPR_BANK2 = $5125  ; $1000-$17FF
MMC5_SPR_BANK3 = $5127  ; $1800-$1FFF

MMC5_BG_BANK0  = $5129  ; BG tiles $00-$7F
MMC5_BG_BANK1  = $512B  ; BG tiles $80-$FF
MMC5_CHR_UPPER = $5130

MMC5_IRQ_LINE  = $5203
MMC5_IRQ_STAT  = $5204
MMC5_MUL_A     = $5205
MMC5_MUL_B     = $5206
MMC5_EXRAM     = $5C00

CLEAN_NT       = $7400
CLEAN_EXRAM    = $7800
COMP_EXRAM     = $7C00

; Battery-Backed WRAM Calibration & Zapper Telemetry Log ($7200-$73FF, 512B free between SLED_END and CLEAN_NT)
CAL_WRAM_HDR   = $7200  ; 32B checksummed "BCAL" header ($7200-$721F)
CAL_WRAM_LOG   = $7220  ; 480B ring buffer ($7220-$73FF, 60 x 8-byte shot records)
CAL_LOG_CAP    = 60

; Controller 1 bitmasks
BTN_A      = $80
BTN_B      = $40
BTN_SELECT = $20
BTN_START  = $10
BTN_UP     = $08
BTN_DOWN   = $04
BTN_LEFT   = $02
BTN_RIGHT  = $01

; Port 2 Light Sensor & Trigger
ZAP_PORT   = JOY2
ZAP_LIGHT  = $08
ZAP_TRIG   = $10

; MMC5 PRG bank indices (OR with $80 for ROM)
BANK_CODE2     = 88
BANK_META6     = 106
BANK_META7     = 107
BANK_META8     = 108
BANK_META9     = 109
BANK_META10    = 110
BANK_META11    = 111
BANK_DMC_BASE  = 115
BANK_META0     = 120
BANK_META1     = 121
BANK_META2     = 122
BANK_META3     = 123
BANK_META4     = 124
BANK_META5     = 125
BANK_GAMECODE  = 126
BANK_FIXED     = 127
SPLIT_IRQ_LINE = $6F        ; Scanline 111 split-screen ready divider

; WRAM unrolled PPU upload code addresses ($6000-$71E6, 896 slots = 200+100 + 200+100 + 200+96)
SLED_START     = $6000  ; slot   0 (page $60 + 0)
SLED_S1A       = $6400  ; slot 200 (page $64 + 0)
SLED_S1B       = $6600  ; slot 300 (page $66 + 0)
SLED_S2A       = $6A00  ; slot 500 (page $6A + 0)
SLED_S2B       = $6C00  ; slot 600 (page $6C + 0)
SLED_S3A       = $7000  ; slot 800 (page $70 + 0)
SLED_END       = $71E6  ; slot 896 (page $71 + 230)

.globalzp frame_lo, frame_hi, nmi_flag, nmi_enable
.globalzp ppu_ctrl_val, ppu_mask_val, scroll_x, scroll_shake
.globalzp nt_show_bit, nt_back_hi
.globalzp irq_stage
.globalzp stream_state, stream_half_done, stream_ready, stream_commit
.globalzp exram_tail_pending
.globalzp pal_dirty
.globalzp spr_bank0, spr_bank1, spr_bank2, spr_bank3, spr_bank1_hi, spr_bank2_hi, spr_bank3_hi
.globalzp bg_chr_quad
.globalzp wpn_id_shown, wpn_pose_shown, wpn_id_pending, wpn_pose_pending, wpn_id_stamped, wpn_pose_stamped
.globalzp pad1, pad1_prev, pad1_new
.globalzp tmp0, tmp1, tmp2, tmp3, ptr0, ptr1, ptr2
.globalzp dec_bank, dec_src_lo, dec_src_hi

.global pal_buf, pal_buf_a, pal_buf_b, spr_pal_a, spr_pal_b
.globalzp oam_idx, rng_lo, rng_hi
.globalzp zap_mode_en, zap_do_scan, zap_present, zap_valid, zap_lost
.globalzp zap_x, zap_y, zap_raw_x, zap_raw_y, zap_uncal_x, zap_uncal_y
.globalzp zap_last_band, zap_light_span, zap_hw_mode, zap_crt_detected, zap_opt_mode, zap_window
.globalzp zap_pre_x, zap_pre_y, zap_pre_valid
.globalzp zap_cal_x, zap_cal_y, zap_burst_en, zap_last_hold, zap_trig_invert
.globalzp zap_trig, zap_trig_new, zap_trig_hold
.globalzp zap_k_band, zap_k_phase, zap_k_rem
.globalzp dmc_bank_cur
.global dmc_rate_cur

.global oam_buf, pal_buf, pal_buf_a, pal_buf_b
.globalzp oam_row_cnt
.global mmc5_init, sled_build, wait_nmi, load_frame_compressed, exram_copy_tail, nmi, irq
.global weapon_stamp_bg, weapon_unstamp_bg
.global oam_clear, oam_clear_fast, oam_push, oam_push_guarded, rng_next
.global zap_init, zap_scan_bands, zap_process, zap_restart_filter, read_trigger, cal_wram_init
.global apu_init, apu_tick
.global game_main
