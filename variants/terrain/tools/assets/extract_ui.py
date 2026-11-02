"""Extract the Xbox Halo CE menu/HUD source art + strings from the user's own ui.map.

Read-only. Run with `python -I tools/assets/extract_ui.py`. Writes (private, never publish):
  private/ui-src/bitmaps/<label>-<index>.png   every image of the listed bitmap tags
  private/ui-src/font-<name>.json              ui fonts (glyph alpha, advances)
  private/ui-src/strings.json                  every unicode_string_list in ui.map
  private/ui-src/manifest.json                 input sha256 + list of outputs

Provenance:
- Cache/bitmap readers: tools/assets/halo_load.py (adapted from
  HaloSNES-SuperFX/tools/halo_assets.py; CC0 halo_ref/ readers).
- `font()` follows HaloSNES-SuperFX/tools/extract_presentation.py (same user,
  same project family): font tag 'pixels' data + 'characters' block, glyph
  record = code, advance, width, height, x, y (int16) + pixels offset.
- Tag names were found by listing ui.map (bitm/ustr/font groups).
"""
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import halo_load  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'private' / 'ui-src'

BITMAPS = [
    ('logo', r'ui\shell\main_menu\halo_logo'),
    ('menu-campaign', r'ui\shell\main_menu\menu_load_campaign'),
    ('menu-multiplayer', r'ui\shell\main_menu\menu_multiplayer'),
    ('menu-settings', r'ui\shell\main_menu\menu_settings'),
    ('menu-demos', r'ui\shell\main_menu\menu_game_demos'),
    ('mp-options', r'ui\shell\main_menu\multiplayer_type_select\mp_options'),
    ('hdr-multiplayer', r'ui\shell\main_menu\multiplayer_type_select\header_multiplayer'),
    ('hdr-select-map', r'ui\shell\main_menu\multiplayer_type_select\mp_map_select\header_select_map'),
    ('hdr-select-gametype', r'ui\shell\main_menu\gametype_select\header_select_gametype'),
    ('hdr-select-profile', r'ui\shell\main_menu\player_profiles_select\header_select_profile'),
    ('hdr-edit-gametype', r'ui\shell\main_menu\settings_select\multiplayer_setup\playlist_edit\header_edit_multiplayer_gametype'),
    ('hdr-rules', r'ui\shell\main_menu\settings_select\multiplayer_setup\playlist_edit\game_type_select\header_rules'),
    ('hdr-player-options', r'ui\shell\main_menu\settings_select\multiplayer_setup\player_options_edit\header_player_options'),
    ('hdr-item-options', r'ui\shell\main_menu\settings_select\multiplayer_setup\item_options_edit\header_item_options'),
    ('hdr-indicator-options', r'ui\shell\main_menu\settings_select\multiplayer_setup\indicator_options_edit\header_indicator_options'),
    ('hdr-set-options', r'ui\shell\main_menu\settings_select\multiplayer_setup\playlist_edit\header_set_options'),
    ('hdr-advanced-controls', r'ui\shell\main_menu\settings_select\player_setup\player_profile_edit\advanced_controls\header_advanced_controls'),
    ('hdr-controller', r'ui\shell\main_menu\settings_select\player_setup\player_profile_edit\controller_edit\header_profile_controller_setting'),
    ('hdr-edit-profile', r'ui\shell\main_menu\settings_select\player_setup\player_profile_edit\header_edit_profile_settings'),
    ('hdr-profile-to-edit', r'ui\shell\main_menu\settings_select\player_setup\header_select_profile_to_edit'),
    ('gametype-options', r'ui\shell\main_menu\settings_select\multiplayer_setup\playlist_edit\gametype_options'),
    ('rules-options', r'ui\shell\main_menu\settings_select\multiplayer_setup\playlist_edit\game_type_select\rules_options'),
    ('profile-options', r'ui\shell\main_menu\settings_select\player_setup\player_profile_edit\profile_options'),
    ('game-type-grafix', r'ui\shell\bitmaps\game_type_grafix'),
    ('mp-map-grafix', r'ui\shell\bitmaps\mp_map_grafix'),
    ('list-field', r'ui\shell\bitmaps\list_field'),
    ('list-item-bkd', r'ui\shell\bitmaps\list_item_bkd'),
    ('list-item-bkd-top', r'ui\shell\bitmaps\list_item_bkd_top'),
    ('option-bkds', r'ui\shell\bitmaps\option_bkds'),
    ('gradient', r'ui\shell\bitmaps\gradient'),
    ('a-butn', r'ui\shell\bitmaps\a_butn'),
    ('b-butn', r'ui\shell\bitmaps\b_butn'),
    ('y-butn', r'ui\shell\bitmaps\y_butn'),
    ('x-butn', r'ui\shell\bitmaps\x_butn'),
    ('arrow-sm-left', r'ui\shell\bitmaps\arrow_sm_left'),
    ('arrow-sm-right', r'ui\shell\bitmaps\arrow_sm_right'),
    ('split-screen-bkd', r'ui\shell\bitmaps\split_screen_bkd'),
    ('pregame-field', r'ui\shell\main_menu\multiplayer_type_select\split_screen\pregame\pregame_field'),
    ('pregame-list-field', r'ui\shell\main_menu\multiplayer_type_select\split_screen\pregame\pregame_list_field'),
    ('profile-border', r'ui\shell\main_menu\multiplayer_type_select\split_screen\4way_profile_select\4way_profile_border'),
    ('postgame-carnage', r'ui\shell\bitmaps\postgame_carnage_report'),
    ('alert-bkd', r'ui\shell\bitmaps\alert_bkd'),
    ('colors-sm', r'ui\shell\bitmaps\colors_sm'),
    ('controller-graphix', r'ui\shell\bitmaps\controller_graphix'),
    ('ring-outer', r'scenery\halo\bitmaps\halo outer ring'),
    ('ring-inner', r'scenery\halo\bitmaps\halo inner ring'),
    ('sky-space', r'sky\sky_x10\bitmaps\space'),
    ('sky-galaxy', r'sky\sky_x10\bitmaps\galaxy'),
    ('planet-threshold', r'sky\planets\threshold space'),
    ('planet-basis', r'sky\planets\basis space'),
    ('hud-multiplayer', r'ui\hud\bitmaps\hud_multiplayer'),
    ('hud-numbers', r'ui\hud\bitmaps\combined\hud_counter_numbers'),
    ('hud-ammo-icons', r'ui\hud\bitmaps\combined\hud_ammo_type_icons'),
    ('hud-ammo-outlines', r'ui\hud\bitmaps\combined\hud_ammo_outlines'),
    ('hud-weapon-bkd', r'ui\hud\bitmaps\combined\hud_weapon_backgrounds'),
    ('hud-msg-icons', r'ui\hud\bitmaps\combined\hud_msg_icons'),
    ('hud-sweeper', r'ui\hud\bitmaps\hud_sweeper'),
    ('hud-blip', r'ui\hud\bitmaps\hud_sensor_blip'),
    ('hud-health-base', r'ui\hud\bitmaps\hud_health_base'),
]
# HUD art lives in each multiplayer cache; bloodgulch.map has every weapon's HUD.
HUD_BITMAPS = [
    ('mp-ammo-alphas', r'ui\hud\bitmaps\combined\hud_ammo_alphas'),
    ('mp-ammo-meters', r'ui\hud\bitmaps\combined\hud_ammo_meters'),
    ('mp-ammo-icons', r'ui\hud\bitmaps\combined\hud_ammo_type_icons'),
    ('mp-ammo-outlines', r'ui\hud\bitmaps\combined\hud_ammo_outlines'),
    ('mp-unit-meters', r'ui\hud\bitmaps\combined\hud_unit_meters'),
    ('mp-unit-bkd', r'ui\hud\bitmaps\combined\hud_unit_backgrounds'),
    ('mp-weapon-bkd', r'ui\hud\bitmaps\combined\hud_weapon_backgrounds'),
    ('mp-msg-icons', r'ui\hud\bitmaps\combined\hud_msg_icons'),
    ('mp-msg-icons-sm', r'ui\hud\bitmaps\hud_msg_icons_sm'),
    ('mp-numbers', r'ui\hud\bitmaps\combined\hud_counter_numbers'),
    ('mp-multiplayer', r'ui\hud\bitmaps\hud_multiplayer'),
    ('mp-sweeper', r'ui\hud\bitmaps\hud_sweeper'),
    ('mp-blip', r'ui\hud\bitmaps\hud_sensor_blip'),
    ('mp-health-base', r'ui\hud\bitmaps\hud_health_base'),
]
FONTS = [('large', r'ui\large_ui'), ('small', r'ui\small_ui'), ('numbers', r'ui\interstate')]


def font(c, tag):
    f = c.fields('Font')
    cf = c.fields('FontCharacter')
    size, _, _, at, _ = struct.unpack('<iIIII', c.read(tag.address + f['pixels'], 20))
    assert 0 < size < 4 << 20
    pixels = c.read(at, size)
    glyphs = {}
    for address in c.block(tag.address + f['characters'], 'FontCharacter', 8192):
        raw = c.read(address, c.defs.size('FontCharacter'))
        code, advance, w, h, x, y = struct.unpack_from('<6h', raw)
        off = struct.unpack_from('<I', raw, cf['pixels offset'])[0]
        if 32 <= code < 127:
            if h == 0:
                w = 0
            assert 0 <= w <= 256 and 0 <= h <= 256 and off + w * h <= size
            glyphs[str(code)] = dict(advance=advance, width=w, height=h, x=x, y=y,
                                     alpha=pixels[off:off + w * h].hex())
    ascent, descent = struct.unpack('<hh', c.read(tag.address + f['ascending height'], 4))
    return dict(ascent=ascent, descent=descent, glyphs=glyphs)


def strings(c):
    out = {}
    for t in c.tags('ustr'):
        rows = c.block(t.address + c.fields('UnicodeStringList')['strings'], 'UnicodeStringListString', 512)
        vals = []
        for r in rows:
            size, _, _, ptr, _ = struct.unpack('<iIIII', c.read(r, 20))
            assert 0 <= size < 1 << 16
            vals.append(c.read(ptr, size).decode('utf-16-le', 'replace').rstrip('\0'))
        out[t.name] = vals
    return out


PC_GRAFIX = ROOT.parent / 'Halo64-PC-Expansion/assets/tags-pc-ui/ui/shell/bitmaps/mp_map_grafix.bitmap'


def read_hek_tag(path, kind, defs):
    """Walk a big-endian HEK tag file (PC tag) and return (data, blocks).

    Copied (reformatted) from HaloSNES-SuperFX/tools/ui_map_art.py `read_tag`
    (same user's project): tag header 64 bytes, then the root struct, then
    reflexive/data/dependency payloads in field order."""
    data = path.read_bytes()
    cursor = 64 + defs.size(kind)
    blocks = {}

    def visit(address, name, prefix, depth=0):
        nonlocal cursor
        assert depth <= 12 and 64 <= address < address + defs.size(name) <= len(data)
        for offset, field in defs.fields(name):
            location = address + offset
            key = prefix + '.' + field.name
            if field.kind == 'struct':
                visit(location, field.struct, key, depth + 1)
            elif field.kind in ('TagDataOffset', 'TagReflexive'):
                count = struct.unpack_from('>i', data, location)[0]
                assert count >= 0
                start = cursor
                if field.kind == 'TagDataOffset':
                    cursor += count
                else:
                    assert count <= 1024
                    cursor += count * defs.size(field.struct)
                assert cursor <= len(data)
                blocks[key] = (start, count)
                if field.kind == 'TagReflexive':
                    for i in range(count):
                        visit(start + i * defs.size(field.struct), field.struct, key + f'[{i}]', depth + 1)
            elif field.kind == 'TagDependency':
                count = struct.unpack_from('>i', data, location + 8)[0]
                assert 0 <= count <= 1024
                cursor += count + 1 if count else 0
    visit(64, kind, kind)
    assert cursor == len(data)
    return data, blocks


def pc_map_grafix(defs):
    """All frames of the PC build's mp_map_grafix (includes the PC-only maps)."""
    from types import SimpleNamespace
    from halo_ref import bitmaps
    data, blocks = read_hek_tag(PC_GRAFIX, 'Bitmap', defs)
    at, count = blocks['Bitmap.bitmap data']
    pixels, length = blocks['Bitmap.processed pixel data']
    size = defs.size('BitmapData')
    out = []
    for index in range(count):
        raw = bytearray(data[at + index * size:at + (index + 1) * size])
        for offset, field in defs.fields('BitmapData'):  # big-endian -> little-endian
            if field.swap > 1:
                n = field.size * field.count
                chunk = raw[offset:offset + n]
                raw[offset:offset + n] = b''.join(chunk[i:i + field.swap][::-1] for i in range(0, n, field.swap))
        bm = bitmaps.BitmapImage(bytes(raw))
        out.append(bitmaps.decode(SimpleNamespace(data=data[pixels:pixels + length]), bm, 256).convert('RGBA'))
    return out


def main():
    (OUT / 'bitmaps').mkdir(parents=True, exist_ok=True)
    c = halo_load.Cache('ui')
    files = []
    if PC_GRAFIX.exists():
        for i, im in enumerate(pc_map_grafix(c.defs)):
            p = OUT / 'bitmaps' / f'pc-mp-map-grafix-{i}.png'
            im.save(p)
            files.append(p.name)
        print('pc-mp-map-grafix', len(files))
    for label, name in BITMAPS:
        tag = c.tag('bitm', name)
        if tag is None:
            print('missing', name)
            continue
        n = c.bitmap_count(tag)
        for i in range(n):
            p = OUT / 'bitmaps' / f'{label}-{i}.png'
            try:
                c.image(tag, i).save(p)
            except Exception as e:  # unsupported format: note and continue
                print('  skip', label, i, e)
                continue
            files.append(p.name)
        print(label, n)
    h = halo_load.Cache('bloodgulch')
    for label, name in HUD_BITMAPS:
        tag = h.tag('bitm', name)
        for i in range(h.bitmap_count(tag)):
            p = OUT / 'bitmaps' / f'{label}-{i}.png'
            h.image(tag, i).save(p)
            files.append(p.name)
        print(label)
    for label, name in FONTS:
        (OUT / f'font-{label}.json').write_text(json.dumps(font(c, c.tag('font', name)), separators=(',', ':')))
    (OUT / 'strings.json').write_text(json.dumps(strings(c), indent=1, ensure_ascii=False), encoding='utf-8')
    (OUT / 'manifest.json').write_text(json.dumps(dict(input=str(c.path), sha256=halo_load.sha(c.path),
                                                       bitmaps=files), indent=1))


if __name__ == '__main__':
    main()
