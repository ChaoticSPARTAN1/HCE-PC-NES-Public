; HaloCE-NES engine-wide equates and shared zero page.
.ifndef ENGINE_INC
ENGINE_INC = 1

STAGE0    = $6000      ; staging buffer 0 (1 KB, column-major, 32 bytes/column)
STAGE1    = $6400
MAPGRID   = $6800      ; 64x64 cells
FLOW0     = $7800      ; bot flow fields, 32x32 x 2 bits
FLOW1     = $7900
SAVE_AREA = $7F00

MAP_W_SHIFT = 6
RAYS      = 56
VIEW_COL0 = 2          ; first screen tile column of the 3D view
CHR_COMBO = 0          ; 1 KB page of the combo tiles
CHR_HUD   = 4
CHR_SPR   = 64

; Shared zero page scratch (defined in core/zp.s)
.globalzp ptr0, ptr1, ptr2, tmp0, tmp1, tmp2, tmp3, tmp4, tmp5, tmp6, tmp7
.globalzp m_a, m_b, m_lo, m_hi

.endif
