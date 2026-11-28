; HaloCE-NES menu code banks: common header.
.include "defs.inc"
.include "engine.inc"
.include "ids.inc"
.include "ui.inc"
.include "../gen/ui/ui_gen.inc"
.include "const.inc"

.import wait_nmi, ppu_off, ppu_on_menu, set_chr_bg, set_chr_sprites
.import music_play, sfx_play, dmc_play
.import pal_buffer, disp_chr
.importzp pal_dirty
.import caption_tab, caption_bank, vdesc_tab, mdesc_tab
.import txt_mpdesc0, txt_mpdesc1, txt_mpdesc2, txt_mpdesc3
.import txt_profdesc0, txt_profdesc1, txt_profdesc2, txt_profdesc3
.import txt_editdesc0, txt_editdesc1, txt_editdesc2, txt_editdesc3, txt_editdesc4, txt_editdesc5
.import txt_typedesc0, txt_typedesc1, txt_typedesc2, txt_typedesc3, txt_typedesc4
.import nt_title, nt_menu, prev_tab, icon_tab
