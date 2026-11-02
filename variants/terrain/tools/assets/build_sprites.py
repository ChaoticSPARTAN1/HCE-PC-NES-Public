"""Build NES (MMC3, 8x16 sprite mode) sprite CHR + metasprites from the user's own
Halo CE map files.

    python -I tools/assets/build_sprites.py [--no-cache]

Inputs (read-only): Xbox v5 caches in Halo64-PC-Expansion/source/build/xbox/disc/maps
(beavercreek.map for the Xbox weapons/cyborg; dangercanyon.map -- a PC multiplayer map
converted to the Xbox cache layout -- for the Flamethrower, Fuel Rod Gun and the PC HUD
reticles). Outputs:
    assets/gen/chr_sprites.bin       1 KB CHR pages (see src/gen/sprites.inc for page map)
    src/gen/sprites.s, sprites.inc   ca65 metasprites/tables/palettes
    build/previews/sprites/*.png     1x/4x previews + contact sheet
    build/work/sprites_manifest.json details used by docs/SPRITES.md and the checker
Renders are cached in build/work/cache (delete it or pass --no-cache to re-render);
the cache only stores deterministic render results, so output is identical either way.

CHR layout (engine owner's pattern-table plan, docs/SPRITES.md):
    R2 ($1000) one 1 KB page per first-person frame (weapon w, frame f -> page 3w+f, 32 cells)
    R3 ($1400) world pickups (item ids 0-16)      R4 ($1800) actors (Spartans)
    R5 ($1C00) FX: projectiles, muzzle flash, explosion, reticles
Palettes: SP0/SP1 are per weapon (`weapon_palettes`, loaded with the weapon), SP2/SP3 are
the red/blue team palettes (actors, pickups, projectiles, fx); reticles draw with the current
weapon's SP1 (index 3 = its lightest colour).
"""
import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import halo_load as H  # noqa: E402  (also adds user site-packages under python -I)
import numpy as np  # noqa: E402
from PIL import Image, ImageFilter, ImageDraw  # noqa: E402

import nes  # noqa: E402
import render3d as R  # noqa: E402

ROOT = H.ROOT
WORK = ROOT/'build/work'
CACHE = WORK/'cache'
PREV = ROOT/'build/previews/sprites'
USE_CACHE = '--no-cache' not in sys.argv

# --------------------------------------------------------------------------- Halo CE camera
# CE camera model: vertical field of view and viewport projection
#     vertical_field_of_view = 2*atan(0.75 * render_camera_get_adjusted_field_of_view_tangent(fov))
# render_cameras.c: render_camera_get_adjusted_field_of_view_tangent(fov) = tan(fov/2)*0.85, and
# render_camera_build_projection(): y scale = 1/tan(vfov/2), x scale = y scale / viewport aspect.
# The observer fov is 70 deg (player_control_get_field_of_view; the cyborg biped's 'camera field
# of view' tag field is 70 deg too). first_person_weapons.c draws the fp model and hands with the
# window's render camera (graph origin = camera position, graph forward = camera forward), only
# the z range / stencil differ, so this projection is exactly where CE puts the weapon on screen.
# Split screen (compute_subframe_counts: 2 players = 1 column x 2 rows): 640x240 windows with
# the same vertical fov, i.e. the horizontal half-tangent doubles and everything is drawn at
# half size about the window centre.
CE_FOV = math.radians(70)
CE_TAN_V = 0.75*0.85*math.tan(CE_FOV/2)      # half-tangent of the vertical fov (0.4464)
CE_TAN_H = CE_TAN_V*640/480                  # single 640x480 window: 0.5952 (61.6 deg horizontal)
CE_TAN_H_SPLIT = CE_TAN_V*640/240            # 640x240 split window: 1.1903
# One 'wide' render per pose at 2x the single window's resolution: the single window is the
# middle 1280x960, the split window is the whole 2560x960 image at half size (640x240 = x0.5).
RW, RH = 2560, 960
FOCAL = 1280/(2*CE_TAN_H)                    # render px
FOV = 2*math.atan(RW/2/FOCAL)                # horizontal fov of the wide render (= 2*atan(CE_TAN_H_SPLIT))
SINGLE_X0, SINGLE_X1 = 640, 1920             # the single window's columns in the wide render
FOV_CORR = math.tan(CE_FOV/2)/CE_TAN_H       # 1.176: the gun is this much bigger than at a plain 70 deg

# NES views. CE window px -> NES px: x * view_w/640, y * view_h/(480 or 240) (8:7 pixels make
# 224x192 display as 4:3 and 224x96 as 8:3 = 640x240). sx/sy are NES px per wide-render px.
# The single-player 3D view is 224x160 (screen y 32-191): the CE frame mapped as above with
# 16 view px cropped off the top and the bottom (HUD / motion tracker rows), so the weapon is
# cut 16 px earlier at the bottom. `y_bottom` = wide-render row just below the view (dy 0).
VIEWS = {
    'single': dict(name='single', w=224, h=160, x0=SINGLE_X0, x1=SINGLE_X1, sx=224/1280, sy=192/960, y_bottom=RH-16/(192/960),
                   crop_rows=16, per_line=8, cells=44, cells_transient=56, bank=32, pages=2, suffix=''),
    'split': dict(name='split', w=224, h=96, x0=0, x1=RW, sx=224/2560, sy=96/960, y_bottom=RH, crop_rows=0, per_line=8, cells=24,
                  cells_transient=28, bank=32, pages=1, suffix='_split'),
}
VIEW_ORDER = ('single', 'split')
FRAME_CELLS = 32             # one 1 KB page per frame
VIEW_W = 224                 # 3D view width in px (28 tile columns); dx 0 = view centre column
MAX_PER_LINE = 8             # sprites per scanline for the gun (the engine gives the gun the first OAM slots)
WORLD_LINE_RESERVE = 2       # world pickup / actor cells remain available beside the gun
SCALE_STEP = 0.01            # scale search resolution (fraction of true CE scale)
R3_TOP_MIN = -56             # R3 (cells 32-63) may start at most this far above the view bottom (single view)
RETICLE_LINES = 2            # the reticle's two sprites share the scanlines around the view centre
MIN_ISLAND = 6               # opaque islands smaller than this (px), detached from the gun, are removed
FRAGMENT = 0.25              # detached pieces smaller than this fraction of the main silhouette are dropped
FX_MERGE = 0.35              # an effect that fills this much of a gun cell's free area turns the cell to the effect palette
FLICKER_MAX = 0.25           # a flicker group may hold at most this fraction of a frame's entries
BODY_FLOOR = 42              # body pixels never go darker than this (black is the outline only)
MAX_HOLE = 4                 # transparent pinholes up to this size inside the gun are filled
SAT, WGAMMA = 1.7, 0.85      # default first-person contrast enhancement (per weapon overrides below)
HAND_TINT = (0.80, 0.95, 0.45)  # Master Chief glove/arm pixels (render object id 2) are pushed toward olive

# --------------------------------------------------------------------------- caches

_caches = {}


def cache(name):
    if name not in _caches:
        _caches[name] = H.Cache(name)
    return _caches[name]


def u8(a):
    """renders are stored (and always used) rounded to 8 bits, cached or not"""
    return np.clip(np.round(a), 0, 255).astype(np.uint8)


def cached(key, fn):
    """memoise a dict of numpy arrays / json-able values on disk"""
    CACHE.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha1(json.dumps(key, sort_keys=True).encode()).hexdigest()[:20]
    p = CACHE/(h+'.npz')
    if USE_CACHE and p.exists():
        z = np.load(p, allow_pickle=False)
        return {k: (z[k] if z[k].shape != () else z[k].item()) for k in z.files}
    val = fn()
    np.savez_compressed(p, **{k: np.asarray(v) for k, v in val.items()})
    return val


# --------------------------------------------------------------------------- palettes
# NES colour ramps (dark -> light, black first). Each weapon picks two: SP0 for the gun
# body, SP1 for the accent (hands / glow / flash). The last colour of SP1 is also the
# reticle colour (SP1 is stored ($0F, light, dark): tile colour 2 = light = the reticle colour).

RAMPS = {
    'gunmetal': (0x0F, 0x2D, 0x10), 'steel': (0x0F, 0x00, 0x10), 'grey_white': (0x0F, 0x00, 0x30),
    'light_steel': (0x0F, 0x10, 0x30), 'dark_steel': (0x0F, 0x2D, 0x00),
    'olive_gold': (0x0F, 0x18, 0x27), 'olive': (0x0F, 0x08, 0x18), 'olive_cyan': (0x0F, 0x18, 0x2C),
    'olive_white': (0x0F, 0x18, 0x30), 'olive_cream': (0x0F, 0x18, 0x38), 'orange_cream': (0x0F, 0x27, 0x38), 'olive_pink': (0x0F, 0x18, 0x25),
    'bone': (0x0F, 0x10, 0x38), 'navy_periwinkle': (0x0F, 0x02, 0x22), 'plum_violet': (0x0F, 0x04, 0x14), 'darkgrey_olive': (0x0F, 0x2D, 0x18), 'olive_lightgrey': (0x0F, 0x18, 0x10), 'olive_green': (0x0F, 0x18, 0x2A), 'green_cyan': (0x0F, 0x19, 0x2C),
    'green': (0x0F, 0x19, 0x2A), 'dark_green': (0x0F, 0x09, 0x19), 'lime': (0x0F, 0x1A, 0x2A),
    'purple': (0x0F, 0x13, 0x23), 'indigo': (0x0F, 0x03, 0x13), 'violet': (0x0F, 0x14, 0x24),
    'plum': (0x0F, 0x04, 0x14), 'blue': (0x0F, 0x12, 0x22), 'navy': (0x0F, 0x02, 0x12),
    'azure': (0x0F, 0x11, 0x21), 'cyan': (0x0F, 0x1C, 0x2C), 'teal': (0x0F, 0x0C, 0x1C),
    'pink': (0x0F, 0x15, 0x25), 'magenta': (0x0F, 0x05, 0x15), 'rose': (0x0F, 0x25, 0x35),
    'tan': (0x0F, 0x17, 0x27), 'brown': (0x0F, 0x07, 0x17), 'orange': (0x0F, 0x27, 0x37),
    'fire': (0x0F, 0x16, 0x28), 'slate': (0x0F, 0x01, 0x00), 'slate_light': (0x0F, 0x00, 0x21),
    'steel_blue': (0x0F, 0x2D, 0x21), 'indigo_grey': (0x0F, 0x03, 0x00), 'navy_sky': (0x0F, 0x01, 0x21), 'navy_blue': (0x0F, 0x02, 0x21),
}
# global fallback SP0/SP1 (sprite_palettes): used by the engine when no weapon palette is
# loaded; only the dark->light ordering of the weapon cells is meaningful under it
def sp1_order(ramp):
    """SP1 is stored ($0F, light, dark): tile colour 2 is the light colour, so the reticle tiles
    (lines in colour 2) read light under the weapon's SP1 and red ($16) under SP2 (red variant)"""
    r = list(ramp)
    return [r[0], r[2], r[1]]


FALLBACK_WEAPON_PALETTES = [list(RAMPS['gunmetal']), sp1_order(RAMPS['olive_gold'])]
# Reserve a stable Chief-green shadow entry in SP1 for fuel-rod FX.
# Team palettes, reticle highlights and fire/plasma palettes remain distinct.
FUEL_GREEN = 0x19
FALLBACK_WEAPON_PALETTES[1][2] = FUEL_GREEN
TEAM_PALETTES = [[0x0F, 0x16, 0x27], [0x0F, 0x11, 0x27]]   # SP2 red team, SP3 blue team (visor gold)


# --------------------------------------------------------------------------- weapons

FLASH_AR = (r'effects\particles\flash\bitmaps\flash h ar fp', 6)
FLASH_PISTOL = (r'effects\particles\flash\bitmaps\flash h pistol', 0)
FLASH_GENERIC = (r'effects\particles\flash\bitmaps\flash h generic muzzle', 0)
FLAME = (r'weapons\flamethrower\bitmaps\cloud fire', 0)
MC_GREEN = (0.42, 0.55, 0.28)   # colour-change tint for the cyborg fp arms (Master Chief olive)

# Per weapon framing / look. `crop` = (left, top, right, bottom) in Halo 640x480 screen px
# (None = automatic: the union silhouette of idle + fire; the bottom is always the view
# bottom). `anchor`: 'right' = the frame's right edge is the view's right edge (weapons
# Halo cuts at the screen edge), 'prop' = the frame keeps its proportional screen x.
# `pal` = (SP0 ramp, SP1 ramp) names from RAMPS (None = best pair by weighted Lab error).
# Per weapon: fp animation frames, muzzle flash bitmap, palettes (`pal` = SP0 body ramp, SP1
# hands / glow / flash-core ramp; SP2 red|orange and SP3 blue|gold are the fixed team palettes,
# usable by effect cells and decals), `fx` = firing effects composited behind the gun,
# `fx_pals` = palettes effect cells may use (never the steel SP0), `glow_mats` = self-lit parts
# that light up in the fire frames (`glow_colour`), `crop` in CE 640x480 px.
WEAPONS = [
    dict(id=0, key='assault_rifle', label='Assault Rifle', tag='assault rifle', map='beavercreek',
         fire=('first-person firing', 1), alt=('first-person reload-full', 4), alt_kind='reload',
         flash=(FLASH_AR[0], 7), flash_px=320, flash_shape='five-point', tint=None, pal=('gunmetal', 'olive_cyan'), fx=('flash', 'brass'), fx_pals=(2,), gun_pals=(0,),
         glow_mats=('display', 'numbers', 'ar data', 'icons'), glow_colour=(0.35, 0.85, 1.0), glow_always=True, glow_pals=(1,)),
    dict(id=1, key='pistol', label='Pistol', tag='pistol', map='beavercreek',
         fire=('first-person fire-1', 1), alt=('first-person reload-empty', 6), alt_kind='reload',
         flash=FLASH_AR, flash_px=300, tint=None, pal=('gunmetal', 'olive_cream'), fx=('flash', 'brass'), fx_pals=(1, 2), gun_pals=(0,)),
    dict(id=2, key='sniper_rifle', label='Sniper Rifle', tag='sniper rifle', map='beavercreek',
         fire=('first-person fire-1', 2), alt=('first-person reload-empty', 86), alt_kind='reload',
         flash=FLASH_AR, flash_px=380, tint=None, pal=('gunmetal', 'olive_cream'), fx=('flash', 'brass', 'smoke'), fx_pals=(1, 2), gun_pals=(0,)),
    dict(id=3, key='rocket_launcher', label='Rocket Launcher', tag='rocket launcher', map='beavercreek',
         fire=('first-person fire-1', 1), alt=('first-person reload-empty', 105), alt_kind='reload',
         flash=FLASH_GENERIC, flash_px=500, tint=None, pal=('gunmetal', 'olive_cream'), fx=('flash', 'exhaust'), fx_pals=(1, 2), gun_pals=(0,)),
    dict(id=4, key='shotgun', label='Shotgun', tag='shotgun', map='beavercreek',
         fire=('first-person fire-1', 1), alt=('first-person fire-1', 12), alt_kind='pump',
         flash=FLASH_GENERIC, flash_px=420, tint=None, pal=('gunmetal', 'olive_cream'), fx=('flash', 'brass'), fx_pals=(1, 2), gun_pals=(0,)),
    dict(id=5, key='plasma_pistol', label='Plasma Pistol', tag='plasma pistol', map='beavercreek',
         fire=('first-person fire-1', 1), alt=('first-person overheating', 4), alt_kind='overheat',
         flash=FLASH_PISTOL, flash_px=300, tint=(0.45, 1.0, 0.35), pal=('navy_periwinkle', 'olive_green'), gamma=0.6, body_tint=(0.95, 0.9, 1.25),
         fx=('glow', 'steam'), fx_pals=(1,), fx_edge=(60, 200, 80), glow_mats=('luminous', 'amber', 'light', 'glow'), glow_colour=(0.6, 1.0, 0.5),
         gun_pals=(0,), hand_pals=(0, 1), glow_pals=(1,)),
    dict(id=6, key='plasma_rifle', label='Plasma Rifle', tag='plasma rifle', map='beavercreek',
         fire=('first-person fire-1', 1), alt=None, alt_kind='recoil',
         flash=FLASH_PISTOL, flash_px=220, tint=(0.35, 0.65, 1.0), pal=('navy_periwinkle', 'olive_cyan'), gamma=0.7, body_tint=(0.9, 0.9, 1.3),
         fx=('glow', 'steam'), fx_pals=(1, 3), fx_edge=(40, 90, 255), glow_mats=('luminous', 'amber'), glow_colour=(0.5, 0.9, 1.0),
         gun_pals=(0,), hand_pals=(0, 1), glow_pals=(1, 3)),
    dict(id=7, key='needler', label='Needler', tag='needler', map='beavercreek',
         fire=('first-person fire-1', 1), alt=('first-person reload-full', 6), alt_kind='reload',
         flash=FLASH_PISTOL, flash_px=280, tint=(1.0, 0.45, 0.95), pal=('plum_violet', 'olive_pink'), gamma=0.7, body_tint=(1.0, 0.8, 1.3),
         fx=('glow',), fx_pals=(1,), fx_edge=(220, 60, 200), glow_mats=('luminous', 'core'), glow_colour=(1.0, 0.6, 0.95), glow_always=True,
         gun_pals=(0,), hand_pals=(0, 1), glow_pals=(1,),
         overrides={'needler luminous': dict(color=(1.0, 0.35, 0.8), lit=True), 'needler core': dict(color=(1.0, 0.5, 0.9))}),
    dict(id=8, key='flamethrower', label='Flamethrower', tag='flamethrower', map='dangercanyon',
         fire=('first-person idle', 0), alt=('first-person reload-empty', 14), alt_kind='reload',
         flash=FLAME, flash_px=420, tint=None, pal=('gunmetal', 'olive_lightgrey'), fx=('jet',), fx_pals=(2, 3), fx_edge=(220, 60, 20),
         hand_tint=(0.42, 0.42, 0.4), hand_split=0.75, sink=12, overflow=8, moss_on='hands', decal=dict(tex=(350, 150, 425, 255), size={'single': (16, 12), 'split': (10, 8)}),
         gun_pals=(0,), hand_pals=(0,), region_mats=('ft ammo',), region_hue='green', region_pals=(1,), body_tint=None,
         accent_mats=('ft screen', 'ft numbers', 'ft heat_display'), accent_pals=(2,), sat=1.9),
    dict(id=9, key='fuel_rod_gun', label='Fuel Rod Gun', tag='plasma_cannon', map='dangercanyon',
         fire=('first-person fire-1', 1), alt=('first-person overheated', 10), alt_kind='overheat',
         flash=FLASH_PISTOL, flash_px=420, tint=(0.5, 1.0, 0.3), pal=('plum_violet', 'olive_green'), body_tint=(1.05, 0.8, 1.35),
         fx=('glow', 'steam'), fx_pals=(1,), fx_edge=(60, 200, 80), glow_mats=('electronics', 'ammo_display', 'heat_display'), glow_colour=(0.5, 1.0, 0.4),
         gun_pals=(0,), hand_pals=(0, 1), glow_pals=(1,)),
]


def flash_image(ctx, spec, px, tint, shape=None):
    name, seq = spec
    t = ctx.tag('bitm', name)
    first, count, sprites = ctx.sequences(t)[seq]
    bi, l, r, top, bot = sprites[0] if sprites else (first, 0, 1, 0, 1)
    im = ctx.image(t, bi, target=4096)
    w, h = im.size
    im = im.crop((int(l*w), int(top*h), int(math.ceil(r*w)), int(math.ceil(bot*h))))
    a = np.asarray(im, dtype=np.float64)
    rgb = a[..., :3]
    if tint is not None:
        lum = rgb.max(axis=-1, keepdims=True)
        rgb = np.clip(lum*np.array(tint)*1.25+np.clip(lum-170, 0, 255)*0.8, 0, 255)
    out = Image.fromarray(np.dstack((rgb, rgb.max(axis=-1))).astype(np.uint8), 'RGBA')
    if shape == 'five-point':
        # User-requested NES silhouette treatment, cropped from the original
        # AR particle texture. Never fill pixels outside its source alpha.
        mask = Image.new('L', out.size)
        cx, cy = out.width/2, out.height/2
        radius = min(out.size)*0.48
        points = []
        for i in range(10):
            angle = -math.pi/2+i*math.pi/5
            length = radius if i%2==0 else radius*0.42
            points.append((cx+math.cos(angle)*length, cy+math.sin(angle)*length))
        ImageDraw.Draw(mask).polygon(points, fill=255)
        alpha = np.minimum(np.asarray(out.getchannel('A')), np.asarray(mask))
        out.putalpha(Image.fromarray(alpha))
    scale = px/max(out.size)
    return out.resize((max(1, round(out.width*scale)), max(1, round(out.height*scale))), Image.Resampling.LANCZOS)


def composite_add(base, sprite, cx, cy):
    """additive composite of an RGBA (brightness=alpha) sprite centred at (cx, cy)"""
    s = np.asarray(sprite, dtype=np.float64)
    h, w = s.shape[:2]
    x0, y0 = int(round(cx-w/2)), int(round(cy-h/2))
    H_, W_ = base.shape[:2]
    sx0, sy0 = max(0, -x0), max(0, -y0)
    x1, y1 = min(W_, x0+w), min(H_, y0+h)
    if x1 <= max(0, x0) or y1 <= max(0, y0):
        return
    reg = base[max(0, y0):y1, max(0, x0):x1]
    sp = s[sy0:sy0+reg.shape[0], sx0:sx0+reg.shape[1]]
    a = sp[..., 3:4]/255
    ba = reg[..., 3:4]/255
    # over transparent background the flash colour shows directly, over the gun it adds
    rgb = np.where(ba > 0, np.minimum(255, reg[..., :3]+sp[..., :3]), sp[..., :3]*np.minimum(1, a*1.6))
    reg[..., :3] = np.where(a > .02, rgb, reg[..., :3])
    reg[..., 3:4] = np.maximum(reg[..., 3:4], np.clip(a*1.6, 0, 1)*255)


POSE_MARKERS = ('primary trigger', 'spawn fire', 'primary ejection', 'vent', 'heat flare', 'heat flare1',
                'steam vent01', 'steam vent02', 'smoke', 'pilot')
GRENADES = [  # (key, label, world model, material overrides)
    ('frag', 'Frag Grenade', r'weapons\frag grenade\frag grenade', None),
    ('plasma', 'Plasma Grenade', r'weapons\plasma grenade\plasma grenade',
     {'pg body': dict(color=(0.35, 0.55, 1.0), lit=True), 'pg light': dict(color=(0.8, 0.95, 1.0), lit=True), 'pg decal': dict(color=(0.5, 0.7, 1.0), lit=True)}),
]
GRENADE_GRAPH_WEAPON = 1        # the throw clip (hands) comes from the pistol's fp graph (free left arm)
GRENADE_PALETTE = ('olive', 'azure')   # grenade_palettes: SP0 olive hands / frag, SP1 azure plasma grenade + glow
# (frame, grenade in hand, lift in wide px) of the pistol's 38-frame 'first-person throw-grenade'
# clip: wind-up = frame 0 (grenade held at the chest; the clip keeps it below the single view's
# bottom crop, so it is lifted 110 CE px), throw = frame 10 (forearm from the lower left reaching
# up toward the centre, grenade in the fist), follow-through = frame 26 (open hand at the lower
# right, grenade gone, lifted 50 CE px). The lift is a 2D re-pose of the render.
THROW_FRAMES = ((0, True, 220), (10, True, 0), (26, False, 100))


def glow_object_ids(w, parts):
    """material regions of the gun: object id 3 = self-lit / crystal parts (`glow_mats`, lit in
    the fire frames), 4 = accent materials (`accent_mats`: displays, gauges), 5 = region materials
    (`region_mats`: e.g. the flamethrower's mossy tank); the rest stays 1"""
    for p in parts:
        name = p['material']['name']
        if any(k in name for k in (w.get('glow_mats') or ())):
            p['object_id'] = 3
        elif any(k in name for k in (w.get('accent_mats') or ())):
            p['object_id'] = 4
        elif any(k in name for k in (w.get('region_mats') or ())):
            p['object_id'] = 5
    return parts


def render_pose(w, clip, frame, hide_gun=False, grenade=None, decal_tex=None, fov_scale=1.0):
    """wide render of one fp pose: rgba, ids (1 gun, 2 hands, 3 glow parts), glow, markers"""
    def go():
        ctx = cache(w['map'])
        wt = ctx.tag('weap', fr"weapons\{w['tag']}\{w['tag']}")
        wf = ctx.fields('Weapon')
        graph = ctx.dependency(wt.address+wf['first person animations'], 'antr')
        fpm = ctx.dependency(wt.address+wf['first person model'])
        gun = R.Model(ctx, fpm.name, overrides=w.get('overrides'))
        if decal_tex is not None:
            # decal pass: the gun's 512 px texture replaced by a mask of the decal's UV box
            mask = np.zeros((512, 512, 4))
            mask[..., 3] = 255
            mask[..., :3] = 40
            mask[decal_tex[1]:decal_tex[3], decal_tex[0]:decal_tex[2], :3] = 255
            for m in gun.materials:
                if m['image'] is not None and m['image'].shape[0] == 512:
                    m['image'], m['multi'] = mask, None
        hands = R.Model(ctx, r'characters\cyborg\fp\fp', colour_change=MC_GREEN)
        nodes, world, nframes = R.pose(ctx, graph, clip, frame)
        wg = R.bind_world(nodes, world, gun)
        wh = R.bind_world(nodes, world, hands)
        parts = [] if hide_gun else glow_object_ids(w, gun.posed(wg, 1))
        parts += hands.posed(wh, 2)
        if grenade is not None:
            gkey, glabel, gmodel, gov = [g for g in GRENADES if g[0] == grenade][0]
            gm = R.Model(cache('beavercreek'), gmodel, overrides=gov)
            gp, _ = gm.static(3)
            names = [n['name'] for n in hands.nodes]
            wrist = np.array(wh[names.index('frame l wriste')])
            mid = np.array(wh[names.index('frame l middle mid')])
            m = wrist.copy()
            m[:3, 3] = (wrist[:3, 3]*0.45+mid[:3, 3]*0.55)
            parts += gm.transformed(gp, m)
        fov = 2*math.atan(math.tan(FOV/2)*fov_scale)     # fov_scale > 1: wider virtual camera (the gun pulled back along the view axis)
        res = R.render(parts, (RW, RH), fov=fov)
        # panel lines: depth discontinuities between neighbouring gun pixels (the model's own
        # edges, as the CE diffuse + lighting shows them)
        d = np.where(np.isfinite(res['depth']), np.log(np.maximum(res['depth'], 1e-4)), 0)
        solid = res['ids'] > 0
        de = np.zeros(solid.shape, bool)
        for ax, sh in ((1, 1), (0, 1)):
            a = np.roll(d, sh, axis=ax)
            s = np.roll(solid, sh, axis=ax)
            de |= solid & s & (np.abs(d-a) > 0.035)
        mk = {}
        for name in POSE_MARKERS:
            p = gun.marker(name, wg)
            if p is not None:
                mk[name] = R.project(p, (RW, RH), fov=fov)[:2]
        if grenade is not None:
            mk['grenade'] = R.project(m[:3, 3], (RW, RH), fov=fov)[:2]
        for name in ('flag top', 'flag bottom', 'left hand'):
            pt = gun.marker(name, wg)
            if pt is not None:
                mk[name] = R.project(pt, (RW, RH), fov=fov)[:2]
        return dict(rgba=u8(res['rgba']), ids=res['ids'].astype(np.uint8), glow=u8(res['glow']*255), dedge=de.astype(np.uint8),
                    marker_names=np.array(sorted(mk)), marker_xy=np.array([mk[n] for n in sorted(mk)] or np.zeros((0, 2))),
                    model=fpm.name, graph=graph.name, nframes=nframes)
    key = ['fp10', w['map'], w['tag'], clip, frame, RW, RH, round(FOV, 6), MC_GREEN, repr(w.get('overrides')), hide_gun, grenade, repr(w.get('glow_mats')), repr(w.get('accent_mats')), repr(w.get('region_mats')), decal_tex]+([round(fov_scale, 3)] if fov_scale != 1.0 else [])
    out = cached(key, go)
    out['markers'] = {str(n): tuple(float(v) for v in xy) for n, xy in zip(out['marker_names'], out['marker_xy'])}
    return out


# ---- first-person effects (composited on a separate layer, drawn behind the gun) ----

def puff_sprite(ctx, size, tint, sprite=None, seed=0):
    """a fire-cloud puff (greyscale source bitmap) as RGBA with brightness alpha, tinted"""
    t = ctx.tag('bitm', FLAME[0])
    first, count, sprites = ctx.sequences(t)[0]
    i = (seed*7+3) % max(1, len(sprites)) if sprite is None else sprite
    bi, l, r, top, bot = sprites[i] if sprites else (first, 0, 1, 0, 1)
    im = ctx.image(t, bi, target=1024)
    wdt, hgt = im.size
    im = im.crop((int(l*wdt), int(top*hgt), int(math.ceil(r*wdt)), int(math.ceil(bot*hgt))))
    a = np.asarray(im, dtype=np.float64)
    lum = a[..., :3].max(axis=-1, keepdims=True)
    rgb = np.clip(lum*np.array(tint), 0, 255)
    out = Image.fromarray(np.dstack((rgb, lum)).astype(np.uint8), 'RGBA')
    sc = size/max(out.size)
    return out.resize((max(1, round(out.width*sc)), max(1, round(out.height*sc))), Image.Resampling.LANCZOS)


def layer_over(layer, sprite, cx, cy, gain=1.0):
    """'over' composite of an RGBA sprite (alpha = coverage) centred at (cx, cy) on a straight
    alpha float layer; brighter pixels are more opaque (additive look over the scene)"""
    s = np.asarray(sprite, dtype=np.float64)
    h, w = s.shape[:2]
    x0, y0 = int(round(cx-w/2)), int(round(cy-h/2))
    H_, W_ = layer.shape[:2]
    sx0, sy0 = max(0, -x0), max(0, -y0)
    x1, y1 = min(W_, x0+w), min(H_, y0+h)
    if x1 <= max(0, x0) or y1 <= max(0, y0):
        return
    reg = layer[max(0, y0):y1, max(0, x0):x1]
    sp = s[sy0:sy0+reg.shape[0], sx0:sx0+reg.shape[1]]
    a = np.clip(sp[..., 3:4]/255*gain, 0, 1)
    reg[..., :3] = np.where(a > 0.02, np.maximum(reg[..., :3]*(1-a)+sp[..., :3]*a, np.where(reg[..., 3:4] > 0, reg[..., :3], 0)), reg[..., :3])
    reg[..., 3:4] = np.maximum(reg[..., 3:4], a*255)


def ellipse_sprite(wdt, hgt, colour, angle=0.0):
    im = Image.new('RGBA', (int(wdt*1.6)+4, int(wdt*1.6)+4))
    d = ImageDraw.Draw(im)
    c = im.width/2
    d.ellipse((c-wdt/2, c-hgt/2, c+wdt/2, c+hgt/2), fill=(*colour, 255), outline=(0, 0, 0, 255), width=2)
    return im.rotate(angle, Image.Resampling.BICUBIC)


def flame_jet(ctx, layer, mx, my, px, seed):
    """flamethrower fire frames, as CE draws them on the gun: the fireball at the nozzle plus a
    short flame tongue (orange with a pale core) just in front of it. The long stream is the
    in-world flame puff sprites, not part of the gun frame."""
    rng = np.random.RandomState(seed)
    n = 5
    my = my-px*0.25           # the ball sits on the nozzle tip rather than around it: most of it is on lines above the gun's rows
    for i in range(n):
        f = i/(n-1)
        t = f*0.22
        cx = mx+(RW/2-mx)*t+rng.uniform(-1, 1)*14*f
        cy = my+(RH/2-my)*t+rng.uniform(-1, 1)*12*f
        size = px*(1.0-0.45*f)
        tint = (1.0, 0.5+0.2*f, 0.08)
        layer_over(layer, puff_sprite(ctx, size, tint, seed=seed*11+i), cx, cy, 1.4)
    for i in range(3):
        f = i/2
        t = f*0.14
        cx = mx+(RW/2-mx)*t+rng.uniform(-1, 1)*6
        cy = my+(RH/2-my)*t+rng.uniform(-1, 1)*6
        layer_over(layer, puff_sprite(ctx, px*0.5*(1-0.3*f), (1.0, 0.95, 0.6), seed=seed*5+i), cx, cy, 1.6)


def compose_fx(w, pose, src_rgba, markers, seed):
    """the firing effects of one fire pose as a straight-alpha RGBA layer (wide px)"""
    ctx = cache(w['map'])
    layer = np.zeros(src_rgba.shape[:2]+(4,))
    mx, my = markers.get('primary trigger') or markers.get('spawn fire') or (RW/2+640*0.1, RH*0.62)
    px = w['flash_px']*FOV_CORR
    kinds = w.get('fx', ('flash',))
    rng = np.random.RandomState(seed+100)
    for kind in kinds:
        if kind == 'flash':
            fl = flash_image(ctx, w['flash'], px*(1.0 if seed == 0 else 0.85), w['tint'], w.get('flash_shape'))
            fl = fl.rotate(rng.uniform(-40, 40) if seed else 0, Image.Resampling.BICUBIC)
            forward = 0.85 if w.get('flash_shape') == 'five-point' else 0.10
            fx_x = mx+(RW/2-mx)*forward
            fx_y = my+(RH/2-my)*forward
            if w.get('flash_shape') == 'five-point':
                fx_x = mx-px*0.50
                fx_y = my-px*0.75
            layer_over(layer, fl, fx_x, fx_y, 1.5)
        elif kind == 'jet':
            flame_jet(ctx, layer, mx, my, px, seed)
        elif kind == 'brass':
            ex, ey = markers.get('primary ejection', (mx+(RW/2-mx)*0.5, my+60))
            dx, dy = (70, -90) if seed == 0 else (150, -170)
            layer_over(layer, ellipse_sprite(40, 20, (255, 205, 70), 30+50*seed), ex+dx, ey+dy)
        elif kind == 'smoke':
            sx, sy = markers.get('smoke', (mx, my))
            for i in range(3):
                layer_over(layer, puff_sprite(ctx, 90+40*i, (0.85, 0.85, 0.85), seed=seed*3+i), sx+rng.uniform(-20, 20)+10*i, sy-60-70*i-40*seed, 0.45)
        elif kind == 'exhaust':
            # rocket launcher: back-blast / exhaust smoke behind the tube (lower right)
            for i in range(4):
                layer_over(layer, puff_sprite(ctx, 170+50*i, (0.8, 0.78, 0.75), seed=seed*4+i), RW/2+560-40*i+rng.uniform(-30, 30), RH-120-90*i-60*seed, 0.6)
        elif kind == 'steam':
            for name in ('vent', 'steam vent01', 'steam vent02', 'heat flare'):
                if name in markers:
                    vx, vy = markers[name]
                    for i in range(2):
                        layer_over(layer, puff_sprite(ctx, 60+25*i, (0.9, 0.95, 1.0), seed=seed*2+i), vx+rng.uniform(-15, 15), vy-45-55*i-30*seed, 0.5)
        elif kind == 'glow':      # Covenant muzzle glow (tinted flash), smaller than a human flash
            fl = flash_image(ctx, w['flash'], px*(0.9 if seed == 0 else 0.7), w['tint'])
            layer_over(layer, fl, mx+(RW/2-mx)*0.08, my+(RH/2-my)*0.08, 1.5)
    return layer


def flag_cloth(layer, markers, seed=0):
    """CTF flag cloth: a waving banner on the pole above the carrying hand, extending away from
    the player; red with a gold band (SP2; the engine swaps to SP3 for the blue team). In CE's
    first-person carry the cloth hangs far above the screen, so it is hung from the visible part
    of the pole (CE shows a bare pole) to keep the team colour on screen."""
    if 'flag top' not in markers or 'left hand' not in markers:
        return
    top = np.array(markers['flag top'])
    hand = np.array(markers['left hand'])
    hand = np.array([top[0], hand[1]])      # the point of the (vertical) pole level with the hand
    axis = top-hand
    L = float(np.hypot(*axis))
    if L < 1:
        return
    u = axis/L                              # along the pole, from the hand toward the top
    n = np.array([-u[1], u[0]])             # perpendicular to the pole
    if n[0] > 0:
        n = -n                              # the cloth flies to the left (away from the body)
    a1 = hand+u*140                          # lower edge of the cloth, above the fist
    a0 = hand+u*470                          # upper edge
    L = 470
    w_ = 330                                 # ~30 px wide in the single view
    rng = np.random.RandomState(seed)
    pts = [tuple(a0), tuple(a0+n*w_*0.55), tuple(a0+n*w_+u*L*0.10), tuple(a0+n*w_*0.85+u*L*0.30),
           tuple(a1+n*w_*0.95), tuple(a1+n*w_*0.5+u*L*0.03), tuple(a1)]
    im = Image.new('RGBA', layer.shape[1::-1])
    d = ImageDraw.Draw(im)
    d.polygon(pts, fill=(205, 30, 30, 255), outline=(0, 0, 0, 255))
    # gold band across the middle of the cloth
    b0, b1 = a0+u*(a1-a0)[1]/max(1e-6, (a1-a0)[1])*L*0.0+ (a1-a0)*0.30, a0+(a1-a0)*0.45
    d.polygon([tuple(b0), tuple(b0+n*w_*0.92+u*L*0.05), tuple(b1+n*w_*0.92+u*L*0.05), tuple(b1)], fill=(235, 170, 40, 255))
    d.line([tuple(a0), tuple(a1)], fill=(0, 0, 0, 255), width=3)
    s = np.asarray(im, dtype=np.float64)
    m = s[..., 3] > 0
    layer[m, :3] = s[m, :3]
    layer[m, 3] = 255


def light_glow(rgba, ids, glow, colour, strength=1.0):
    """fire frames: self-lit / crystal parts (object id 3 or glow map) pushed toward `colour`"""
    out = rgba.astype(np.float64).copy()
    m = ((ids == 3) | (glow > 60)) & (rgba[..., 3] > 0)
    lum = out[..., :3].max(axis=-1, keepdims=True)
    out[m, :3] = np.clip(np.maximum(lum[m], 150)*np.array(colour)*strength, 0, 255)
    return u8(out)


_sources = {}


REFRAME_MARGIN = 6           # NES px between a re-framed gun and the view's right edge
REFRAME_ARM = 0.04           # arm pixels farther than this fraction of the gun box outside it are not drawn (they would cross the whole view)
REFRAME_VISIBLE = 0.70       # a transient pose whose gun shows less than this of its projected area is re-framed
REFRAME_STEPS = (1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0, 3.5, 4.0)
GUN_IDS = (1, 3, 4, 5)       # gun model + its glow / accent / region materials (not the arms)


def gun_area(p, window=True):
    """gun pixels of a wide render, inside the single window (x 640..1920, below the cropped top
    rows) when `window`"""
    g = np.isin(p['ids'], GUN_IDS)
    if window:
        m = np.zeros_like(g)
        m[int(16/(192/960)):, SINGLE_X0:SINGLE_X1] = True
        g &= m
    return int(g.sum())


def reframe_pose(w, clip, frame, **kw):
    """(pose, fov_scale): CE's camera sits so close in the melee / reload clips that most of the
    weapon is outside the window. When less than REFRAME_VISIBLE of the gun's projected area is
    visible, the pose is re-rendered with a wider virtual camera (same pose, same motion
    direction, the gun pulled back along the view axis) at the smallest widening that shows at
    least 97 % of the gun inside the single window."""
    p1 = render_pose(w, clip, frame, **kw)
    if not w.get('reframe', True):
        return p1, 1.0
    full = None
    for s in (3.0, 4.0, 6.0):
        ps = render_pose(w, clip, frame, fov_scale=s, **kw)
        g = np.isin(ps['ids'], GUN_IDS)
        if not g.any():
            return p1, 1.0
        ys, xs = np.nonzero(g)
        if xs.min() > 0 and xs.max() < RW-1 and ys.min() > 0 and ys.max() < RH-1:
            full = s*s*int(g.sum())
            break
    if not full:
        return p1, 1.0
    if gun_area(p1)/full >= REFRAME_VISIBLE:
        return p1, 1.0
    for s in REFRAME_STEPS:
        ps = render_pose(w, clip, frame, fov_scale=s, **kw)
        if gun_area(ps)*s*s/full >= 0.97:
            return ps, s
    return ps, REFRAME_STEPS[-1]


def weapon_sources(w):
    """wide renders (uint8 RGBA, object ids) of idle / fire / fire2 / alt / melee poses and the
    effect layers of the fire poses"""
    if w['id'] in _sources:
        return _sources[w['id']]
    poses = {'idle': render_pose(w, 'first-person idle', 0)}
    fovs = {}                      # pose -> virtual camera widening (1 = CE's camera)
    w['fov_scale'] = fovs
    fire_clip, fire_frame = w['fire']
    if w.get('objective'):                  # flag / skull: idle + fire (= melee swing) only
        best = None
        for mf in (fire_frame, 8, 16, 6, 20, 4, 24, 10):
            pz = render_pose(w, fire_clip, mf)
            n = int((pz['ids'] == 1).sum())
            if best is None or n > best[0]:
                best = (n, mf, pz)
        _, mf, poses['fire'] = best
        w['melee_frame_used'] = mf
        poses['fire'], fovs['fire'] = reframe_pose(w, fire_clip, mf)
        return _finish_sources(w, poses, {'idle': ('first-person idle', 0), 'fire': (fire_clip, mf)})
    poses['fire'] = render_pose(w, fire_clip, fire_frame)
    clips = {'idle': ('first-person idle', 0), 'fire': (fire_clip, fire_frame)}
    n = int(poses['fire']['nframes'])
    # the gun body sets the scale: a fire pose (recoil / pump) whose silhouette is more than
    # 20 % larger than the idle's is replaced by the idle pose; the effects still differ
    n_idle = int((poses['idle']['ids'] > 0).sum())
    if int((poses['fire']['ids'] > 0).sum()) > 1.2*n_idle:
        poses['fire'] = poses['idle']
        clips['fire'] = clips['idle']
        w['fire_pose_used'] = 'idle'
    else:
        w['fire_pose_used'] = f'{fire_clip} {fire_frame}'
    f2 = fire_frame+1 if fire_frame+1 < n and fire_clip != 'first-person idle' and w['fire_pose_used'] != 'idle' else fire_frame
    poses['fire2'] = render_pose(w, fire_clip, f2) if f2 != fire_frame else poses['fire']
    if int((poses['fire2']['ids'] > 0).sum()) > 1.15*int((poses['fire']['ids'] > 0).sum()):
        poses['fire2'] = poses['fire']
    w['fire2_pose_used'] = 'same as fire' if poses['fire2'] is poses['fire'] else f'{fire_clip} {f2}'
    if w['alt']:
        # reload / overheat frame: around the configured frame, the candidate with the smallest
        # silhouette that still shows at least 70 % of the gun seen in the configured frame
        aclip, af = w['alt']
        base = render_pose(w, aclip, af)
        g0 = int((base['ids'] == 1).sum())
        acands = [(int((base['ids'] > 0).sum()), af, base)]
        for d in (-6, -3, 3, 6):
            fz = af+d
            if 0 <= fz < int(base['nframes']):
                pz = render_pose(w, aclip, fz)
                if int((pz['ids'] == 1).sum()) >= 0.7*g0:
                    acands.append((int((pz['ids'] > 0).sum()), fz, pz))
        _, af2, poses['alt'] = min(acands, key=lambda c: (c[0], abs(c[1]-af)))
        w['alt_frame_used'] = af2
        poses['alt'], fovs['alt'] = reframe_pose(w, aclip, af2)
    else:
        poses['alt'] = poses['idle']
    # melee swing frame: among the candidates that still show at least 60 % of the most gun seen,
    # the one with the smallest silhouette (the swing before the arm crosses the whole view)
    cands = []
    for mf in (w.get('melee_frame', 12), 8, 16, 20, 6, 4, 24, 10):
        pz = render_pose(w, 'first-person melee', mf)
        g = pz['ids'] == 1
        xs = np.nonzero(g)[1]
        cx = float(xs.mean()) if len(xs) else 0.0
        inside = (xs >= SINGLE_X0+120).mean() if len(xs) else 0.0     # gun not hanging off the left edge
        cands.append((int(g.sum()), int((pz['ids'] > 0).sum()), mf, pz, inside, cx))
    gmax = max(c[0] for c in cands)
    ok = [c for c in cands if c[0] >= 0.6*gmax and c[4] >= 0.8] or [c for c in cands if c[0] >= 0.6*gmax]
    _, _, mf, poses['melee'], _, _ = min(ok, key=lambda c: (c[1], c[2]))
    w['melee_frame_used'] = mf
    poses['melee'], fovs['melee'] = reframe_pose(w, 'first-person melee', mf)
    clips.update({'fire2': clips['fire'] if poses['fire2'] is poses['fire'] else (fire_clip, f2), 'alt': (w['alt'][0], w['alt_frame_used']) if w['alt'] else ('first-person idle', 0), 'melee': ('first-person melee', mf)})
    return _finish_sources(w, poses, clips, fovs)


def _finish_sources(w, poses, clips, fovs=None):
    out = dict(model=str(poses['idle']['model']), graph=str(poses['idle']['graph']), gun={}, ids={}, fx={}, markers={}, decal={}, dedge={}, fov_scale=dict(fovs or {}))
    for k, p in poses.items():
        if w.get('decal'):
            d = render_pose(w, *clips[k], decal_tex=tuple(w['decal']['tex']), fov_scale=(fovs or {}).get(k, 1.0))
            out['decal'][k] = (d['rgba'][..., :3].min(-1) > 200) & (d['rgba'][..., 3] > 0)
        rgba = p['rgba']
        if k in ('fire', 'fire2') and w.get('glow_colour'):
            rgba = light_glow(rgba, p['ids'], p['glow'], w['glow_colour'])
        out['gun'][k] = rgba
        out['ids'][k] = p['ids']
        out['markers'][k] = p['markers']
        out['dedge'][k] = p['dedge']
        fx = None
        if k in ('fire', 'fire2') and w.get('fx'):
            fx = compose_fx(w, k, rgba, p['markers'], 0 if k == 'fire' else 1)
        if w.get('cloth'):
            fx = np.zeros(rgba.shape[:2]+(4,)) if fx is None else fx
            flag_cloth(fx, p['markers'])
        if fx is not None:
            fx[rgba[..., 3] > 0, 3] = 0            # effects draw behind the gun and the hands
            out['fx'][k] = u8(fx)
    out['muzzle'] = poses['fire']['markers'].get('primary trigger', poses['fire']['markers'].get('spawn fire', (RW/2, RH/2)))
    _sources[w['id']] = out
    return out


# first-person objective items: the CTF flag carried over the shoulder (cloth = team colour)
# and the Oddball skull; frames idle + fire (melee swing)
OBJECTIVES = [
    dict(id='flag', key='flag', label='Flag (carry)', tag='flag', map='beavercreek', objective=True, cloth=True,
         fire=('first-person melee', 14), alt=None, alt_kind='recoil', flash=None, flash_px=0, tint=None,
         pal=('steel', 'olive_cream'), fx_pals=(2,), fx_edge=(205, 30, 30), gun_pals=(0,), hand_pals=(0, 1), anchor='right',
         crop=(330, None, None, None)),
    dict(id='skull', key='skull', label='Oddball (carry)', tag='ball', map='beavercreek', objective=True,
         fire=('first-person melee', 12), alt=None, alt_kind='recoil', flash=None, flash_px=0, tint=None,
         pal=('bone', 'olive_cream'), fx_pals=(1,), gun_pals=(0,), hand_pals=(0, 1), anchor='prop', dark_ink=50,
         sat=1.1, gamma=0.9),
]


def lift_up(a, lift):
    """move an image up by `lift` rows (2D re-pose; the rows that leave the top are dropped)"""
    if not lift:
        return a
    out = np.zeros_like(a)
    out[:-lift] = a[lift:]
    return out


_gsources = {}


def grenade_sources(gkey):
    """first-person throw frames: hands (from the AR's throw clip) holding the grenade"""
    if gkey in _gsources:
        return _gsources[gkey]
    w = WEAPONS[GRENADE_GRAPH_WEAPON]
    out = dict(gun={}, ids={}, fx={}, markers={}, dedge={})
    for i, (fr, held, lift) in enumerate(THROW_FRAMES):
        p, fs = reframe_pose(w, 'first-person throw-grenade', fr, hide_gun=True, grenade=gkey if held else None)
        k = f'throw{i}'
        out.setdefault('fov_scale', {})[k] = fs
        p = dict(p, rgba=lift_up(p['rgba'], lift), ids=lift_up(p['ids'], lift),
                 markers={n: (x, y-lift) for n, (x, y) in p['markers'].items()})
        out['gun'][k] = p['rgba']
        out['ids'][k] = p['ids']
        out['markers'][k] = p['markers']
        out['dedge'][k] = lift_up(p['dedge'], lift)
        if gkey == 'plasma' and held:   # the armed plasma grenade glows blue with a white core
            layer = np.zeros(p['rgba'].shape[:2]+(4,))
            gy_, gx_ = np.nonzero(p['ids'] == 3)      # glow centred on the grenade's visible pixels
            gx, gy = (float(gx_.mean()), float(gy_.mean())) if len(gx_) else p['markers'].get('grenade', (RW/2, RH*0.7))
            layer_over(layer, flash_image(cache('beavercreek'), FLASH_PISTOL, 170, (0.45, 0.7, 1.0)), gx, gy, 1.2)
            layer[p['ids'] == 2, 3] = 0
            out['fx'][k] = u8(layer)
    _gsources[gkey] = out
    return out


def bbox(alpha, thr=128):
    ys, xs = np.nonzero(alpha >= thr)
    if len(xs) == 0:
        return None
    return xs.min(), ys.min(), xs.max()+1, ys.max()+1


def premultiplied(rgba):
    """uint8 RGBA (straight alpha) -> PIL image with premultiplied colour (area resampling)"""
    pm = np.asarray(rgba, dtype=np.float64)
    pm = pm.copy()
    pm[..., :3] *= pm[..., 3:4]/255
    return Image.fromarray(np.clip(np.round(pm), 0, 255).astype(np.uint8), 'RGBA')


def downsample(img, x0, y0, sw, sh, ow, oh):
    """area-resample the (sw x sh) window at (x0, y0) of a premultiplied PIL image to ow x oh
    (outside the image is transparent); returns straight-alpha float RGBA"""
    crop = img.crop((int(round(x0)), int(round(y0)), int(round(x0+sw)), int(round(y0+sh))))
    small = np.asarray(crop.resize((ow, oh), Image.Resampling.BOX), dtype=np.float64)
    a = small[..., 3:4]
    rgb = np.where(a > 0, small[..., :3]*255/np.maximum(a, 1), 0)
    return np.dstack((rgb, a))


def mask_image(mask):
    """boolean/float HxW mask -> premultiplied PIL image (grey in RGB, opaque) for downsample()"""
    m = (np.asarray(mask, dtype=np.float64) > 0)*255.
    return Image.fromarray(np.dstack([m]*3+[np.full(m.shape, 255.)]).astype(np.uint8), 'RGBA')


def enhance(rgb, lo, hi, sat=1.35, gamma=0.7):
    lum = rgb.mean(axis=-1, keepdims=True)
    rgb = lum+(rgb-lum)*sat
    rgb = (np.clip((rgb-lo)/(hi-lo), 0, 1)**gamma)*255
    return np.clip(rgb, 0, 255)


def outline(alpha):
    """1-px outer outline (4-neighbour) inside the image (nothing is drawn beyond an edge
    where the silhouette is cut by the frame / the screen)"""
    m = alpha
    n = np.zeros_like(m)
    n[1:, :] |= m[:-1, :]
    n[:-1, :] |= m[1:, :]
    n[:, 1:] |= m[:, :-1]
    n[:, :-1] |= m[:, 1:]
    return n & ~m


def layout_cells(alpha, height, per_line=False):
    """Choose 8x16 cells covering the opaque pixels of an image whose rows 0..height-1 may
    hold cells (rows >= the image's own height are padding). Per column a vertical phase is
    chosen to minimise cells; with per_line, among the phases with the fewest cells the one
    that keeps the running per-scanline sprite count lowest is taken (greedy, left to right;
    diagonal guns then stay under the 7-per-line limit at a larger size). Returns a list of
    (col, top_row) (top_row may be negative)."""
    h, w = alpha.shape
    cells = []
    lines = np.zeros(height+32, dtype=np.int32)   # sprites per scanline (row + 16)
    for col in range(0, w, 8):
        rows = np.nonzero(alpha[:, col:col+8].any(axis=1))[0]
        if len(rows) == 0:
            continue
        cands = []
        for p in range(16):
            if rows.max() >= height-p:
                continue
            tops = set()
            for r in rows:
                k = (height-p-1-r)//16
                tops.add(height-p-16*(k+1))
            cands.append((len(tops), p, sorted(tops)))
        n = min(c[0] for c in cands)
        cands = [c for c in cands if c[0] == n]
        if per_line and len(cands) > 1:
            def cost(c):
                l = lines.copy()
                for t in c[2]:
                    l[t+16:t+32] += 1
                return (int(l.max()), int((l*l).sum()), c[1])
            cands.sort(key=cost)
        _, _, tops = cands[0]
        for t in tops:
            lines[t+16:t+32] += 1
        cells += [(col, t) for t in tops]
    return cells


def cell_pixels(img, alpha, col, top):
    """the 16x8 window at (col, top) of an image (any offset; outside = transparent)"""
    h, w = alpha.shape
    rgb = np.zeros((16, 8, 3))
    a = np.zeros((16, 8), dtype=bool)
    x0, x1 = max(0, col), min(w, col+8)
    y0, y1 = max(0, top), min(h, top+16)
    if x1 > x0 and y1 > y0:
        rgb[y0-top:y1-top, x0-col:x1-col] = img[y0:y1, x0:x1]
        a[y0-top:y1-top, x0-col:x1-col] = alpha[y0:y1, x0:x1]
    return rgb, a


_prepared = {}


def pose_bottom(ids, fov_scale):
    """window bottom (wide px) of a re-framed pose: just under the gun model, so the arm model
    (which the wider camera shows down to the elbow) leaves the view at its bottom edge like in
    the idle pose; None = CE's own window bottom"""
    if fov_scale <= 1.0:
        return None
    g = np.isin(ids, GUN_IDS)
    if not g.any():
        return None
    ys = np.nonzero(g)[0]
    return float(min(RH, ys.max()+0.12*(ys.max()-ys.min())+1))


def prepare_entity(key, src, decal=None):
    """per pose: premultiplied body render, ink-edge mask (object-id boundaries + model depth
    edges = panel lines), hand / body / glow masks, effect layer, decal mask, silhouette box"""
    if key in _prepared:
        return _prepared[key]
    poses = {}
    for k, rgba in src['gun'].items():
        ids = src['ids'][k].astype(np.int32)
        e = np.zeros(ids.shape, bool)
        e[:, 1:] |= (ids[:, 1:] != ids[:, :-1]) & (ids[:, 1:] > 0) & (ids[:, :-1] > 0)
        e[1:, :] |= (ids[1:, :] != ids[:-1, :]) & (ids[1:, :] > 0) & (ids[:-1, :] > 0)
        for _ in range(2):
            e[1:, :] |= e[:-1, :]
            e[:, 1:] |= e[:, :-1]
        de = src['dedge'][k] > 0
        for _ in range(2):
            de[1:, :] |= de[:-1, :]
            de[:, 1:] |= de[:, :-1]
        fx = src['fx'].get(k)
        poses[k] = dict(img=premultiplied(rgba), edges=mask_image(e), panel=mask_image(de), hands=mask_image(ids == 2),
                        muzzle=src['markers'][k].get('primary trigger', src['markers'][k].get('spawn fire')) if k in src.get('markers', {}) else None,
                        body=mask_image((ids == 1) | (ids >= 3)), glow=mask_image(ids == 3), accent=mask_image(ids == 4), region=mask_image(ids == 5),
                        bbox=bbox(rgba[..., 3]), y1=pose_bottom(ids, (src.get('fov_scale') or {}).get(k, 1.0)),
                        gbox=bbox(np.isin(ids, GUN_IDS).astype(np.float64)*255) if (src.get('fov_scale') or {}).get(k, 1.0) > 1.0 else None,
                        fx=premultiplied(fx) if fx is not None else None,
                        fx_bbox=bbox(fx[..., 3], 90) if fx is not None else None,
                        decal=mask_image(src['decal'][k]) if decal is not None and k in src.get('decal', {}) else None)
    _prepared[key] = dict(poses=poses)
    return _prepared[key]


def crop_box(w, view):
    """per-weapon crop (CE 640x480 single-window px: left, top, right) -> wide-render px"""
    c = w.get('crop') or (None, None, None, None)
    x0 = view['x0'] if c[0] is None else max(view['x0'], SINGLE_X0+2*c[0])
    y0 = 0 if c[1] is None else 2*c[1]
    x1 = view['x1'] if c[2] is None else min(view['x1'], SINGLE_X0+2*c[2])
    return x0, y0, x1


def dragon_face(bw, bh):
    """Pixel face bw x bh, mouth opening to the left. Returns the gun-layer paint (black outline,
    jaw line, white teeth and eye; plate kept elsewhere) and the overlay drawn in front in SP2:
    the red gape, only the front 8 px of the mouth so it costs one sprite per line."""
    face_rgb = np.zeros((bh, bw, 3))
    face_a = np.zeros((bh, bw), bool)
    over_rgb = np.zeros((bh, bw, 3))
    over_a = np.zeros((bh, bw), bool)
    mt = max(2, int(round(bh*0.42)))        # mouth top row
    mb = bh-2                               # mouth bottom row (exclusive)
    gape = min(8, bw-2)                     # red interior width (front of the mouth)

    def paint(y, x, col):
        face_rgb[y, x] = col
        face_a[y, x] = True
    for y in range(bh):
        for x in range(bw):
            if y < mt-1 and x < (mt-1-y):   # cut top-left corner: the snout
                continue
            edge = x == 0 or x == bw-1 or y == 0 or y == bh-1 or y == mt-1 or y == mb
            if y < mt-1 and x == (mt-1-y):
                edge = True
            if edge:
                paint(y, x, (0, 0, 0))
    for y in range(mt, mb):                 # red gape at the front
        for x in range(1, 1+gape):
            over_a[y, x] = True
            over_rgb[y, x] = (215, 30, 30)
    jaw = (mt+mb)//2
    for x in range(1+gape, bw-1):           # closed jaw toward the back: black line
        paint(jaw, x, (0, 0, 0))
    tooth_h = max(1, (mb-mt)//3)
    for x in range(1, bw-1):                # zig-zag teeth: upper hang from the top, lower rise from the bottom
        k = (x-1) % 3
        up = tooth_h if k == 0 else (tooth_h-1 if k == 1 and tooth_h > 1 else 0)
        dn = tooth_h if k == 1 else (tooth_h-1 if k == 2 and tooth_h > 1 else 0)
        if x > gape:                        # behind the gape the teeth sit on the jaw line
            up, dn = min(up, max(0, jaw-mt)), min(dn, max(0, mb-1-jaw))
            rows = list(range(jaw-up, jaw))+list(range(jaw+1, jaw+1+dn))
        else:
            rows = list(range(mt, mt+up))+list(range(mb-dn, mb))
        for y in rows:
            if mt <= y < mb:
                over_a[y, x] = False
                paint(y, x, (250, 250, 250))
    ex, ey = bw-max(3, bw//4), max(1, (mt-1)//2)     # eye: white dot toward the back of the head
    for dy_ in range(0, 2 if bh >= 10 else 1):
        for dx_ in range(0, 2 if bw >= 12 else 1):
            if 0 < ex+dx_ < bw-1 and 0 < ey+dy_ < mt-1:
                paint(ey+dy_, ex+dx_, (250, 250, 250))
    return face_rgb, face_a, over_rgb, over_a


# ---- silhouette cleanup -------------------------------------------------------------

def components(mask):
    """4-connected component labels of a boolean image: union-find over horizontal runs
    (vectorised per row), restricted to the mask's bounding box"""
    h, w_ = mask.shape
    lab = np.zeros((h, w_), np.int32)
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return lab, []
    y0, y1, x0, x1 = ys.min(), ys.max()+1, xs.min(), xs.max()+1
    sub = mask[y0:y1, x0:x1]
    parent = []

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    runs = []          # per row: list of (xa, xb, id)
    for y in range(sub.shape[0]):
        row = sub[y]
        d = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
        starts = np.nonzero(d == 1)[0]
        ends = np.nonzero(d == -1)[0]
        cur = []
        for xa, xb in zip(starts, ends):
            rid = len(parent)
            parent.append(rid)
            if y > 0:
                for pa, pb, pid in runs[-1]:
                    if pa < xb and xa < pb:
                        ra, rb = find(rid), find(pid)
                        if ra != rb:
                            parent[ra] = rb
            cur.append((int(xa), int(xb), rid))
        runs.append(cur)
    roots = {}
    sizes = []
    for y, cur in enumerate(runs):
        for xa, xb, rid in cur:
            r = find(rid)
            if r not in roots:
                roots[r] = len(sizes)+1
                sizes.append(0)
            lab[y0+y, x0+xa:x0+xb] = roots[r]
            sizes[roots[r]-1] += xb-xa
    return lab, sizes


def clean_mask(a):
    """remove opaque islands smaller than MIN_ISLAND px that are detached from the gun, fill
    transparent pinholes up to MAX_HOLE px (holes touching the image border are the outside)"""
    lab, sizes = components(a)
    if not sizes:
        return a
    keep = np.zeros(len(sizes)+1, bool)
    big = max(sizes)
    for i, s in enumerate(sizes, 1):
        keep[i] = s >= MIN_ISLAND and s >= FRAGMENT*big
    keep[int(np.argmax(sizes))+1] = True
    out = keep[lab]
    hl, hs = components(~out)
    border = set(np.unique(np.concatenate([hl[0], hl[-1], hl[:, 0], hl[:, -1]])))
    for i, s in enumerate(hs, 1):
        if s <= MAX_HOLE and i not in border:
            out[hl == i] = True
    return out


# ---- one frame = the whole view at the entity's scale ---------------------------------

def view_window(w, view, k, box, anchor, y1=None):
    """source window (wide px) that the view canvas (view w + 8 columns x view h) shows at
    scale k, anchored like CE: the view bottom is the window bottom (less the cropped rows);
    'right' = the view's right edge is the window's right edge; 'prop' = the shared silhouette
    centre keeps its proportional screen x"""
    cx0, cy0, cx1 = crop_box(w, view)
    sx, sy = view['sx']*k, view['sy']*k
    ow, oh = view['w']+7, view['h']        # 7 extra columns: a cell may start at the last view column
    if anchor == 'fit':                        # re-framed pose: the gun's right edge sits REFRAME_MARGIN px from the view's right edge
        X1 = box[2]+(7+REFRAME_MARGIN)/sx
    elif anchor == 'right':
        X1 = cx1+(7-w.get('overflow', 0))/sx   # canvas column view_w maps to the window's right edge (`overflow`: NES px of the gun's right end allowed past the view edge)
    else:
        mid = (cx0+cx1)/2
        Xc = (box[0]+box[2])/2
        vx_c = view['w']/2+(Xc-mid)*view['sx']        # NES x of the silhouette centre (k independent)
        X1 = Xc+(ow-vx_c)/sx
    X0 = X1-ow/sx
    Y1 = view['y_bottom']-(w.get('sink', 0) if view['name'] == 'single' else 0)/sy     # `sink` (single view): NES px the frame sits lower than CE (the forearm rows leave the view, so a wide gun can be larger)
    if y1 is not None:                        # re-framed pose: its own bottom (no sink)
        Y1 = y1
    Y0 = Y1-oh/sy
    return X0, Y0, ow/sx, oh/sy, ow, oh


def frame_at_scale(w, P, view, k, pose, box, anchor):
    """One NES frame on the full view canvas (no frame box: only the view edges clip; the
    canvas has 7 extra columns on the right for cells that start at the last view column). Returns the
    body layer (raw RGBA), the glow / decal / effect layers, masks, dx/dy and the window."""
    Q = P['poses'][pose]
    cx0, cy0, cx1 = crop_box(w, view)
    if Q.get('y1') is not None and Q.get('gbox'):
        box, anchor = Q['gbox'], 'fit'
    X0, Y0, sw, sh, ow, oh = view_window(w, view, k, box, anchor, Q.get('y1'))
    ds = lambda img: downsample(img, X0, Y0, sw, sh, ow, oh)
    im = ds(Q['img'])
    # crop (CE px) and the view's own left edge
    vx_crop = int(round((cx0-X0)/(sw/ow)))
    if vx_crop > 0:
        im[:, :vx_crop, 3] = 0
    if cy0 > 0:
        vy_crop = int(round((cy0-Y0)/(sh/oh)))
        if vy_crop > 0:
            im[:vy_crop, :, 3] = 0
    if Q.get('y1') is not None:
        # re-framed pose: the arms reach across the whole view (the bash swings in from the
        # side); only the hands around the gun are kept, the arm beyond the gun's box (+15 %)
        # is not drawn
        gmask = ds(Q['body'])[..., 0] > 100
        if gmask.any():
            gy, gx = np.nonzero(gmask)
            mx_, my_ = REFRAME_ARM*(gx.max()-gx.min()), REFRAME_ARM*(gy.max()-gy.min())
            keep = np.zeros(gmask.shape, bool)
            keep[max(0, int(gy.min()-my_)):int(gy.max()+my_)+1, max(0, int(gx.min()-mx_)):int(gx.max()+mx_)+1] = True
            arm = (ds(Q['hands'])[..., 0] > 128) & ~gmask
            im[arm & ~keep, 3] = 0
    ed = ds(Q['edges'])
    pl = ds(Q['panel'])
    ink = (ed[..., 0] > 110) | (pl[..., 0] > 140)
    if w.get('dark_ink'):   # skull: the eye sockets, nasal cavity and mouth are the dark texels (not the glove)
        ink |= (im[..., :3].max(axis=-1) < w['dark_ink']) & (im[..., 3] > 110) & (ds(Q['body'])[..., 0] > 100)
    if w.get('line_ink', True):
        # internal detail lines: texels clearly darker than their 5x5 neighbourhood on the gun body
        # (grooves, vents, panel seams baked into the CE texture) are drawn in ink, like the model's
        # own panel edges; the hands and glowing parts keep their shading
        al = (im[..., 3] > 110).astype(np.float64)
        lm = im[..., :3].mean(axis=-1)*al
        def box(x):
            pd = np.pad(x, 2)
            return sum(pd[2+dy:2+dy+x.shape[0], 2+dx:2+dx+x.shape[1]] for dy in range(-2, 3) for dx in range(-2, 3))/25.0
        nb = box(lm)/np.maximum(box(al), 1e-3)
        dark_line = (lm < nb*w.get('line_ink_ratio', 0.62)) & (nb > 55) & (al > 0) & (ds(Q['body'])[..., 0] > 100) & (ds(Q['hands'])[..., 0] < 90)
        ink |= dark_line
    im[..., :3] *= np.where(ed[..., 0:1] > 110, 0.25, 1.0)            # ink where hands meet the gun
    im[..., :3] *= np.where(pl[..., 0:1] > 140, 0.55, 1.0)            # panel lines of the model
    hm = ds(Q['hands'])[..., 0:1]/255
    untinted = im[..., :3].copy()        # colours before the hand / body tints (material detection)
    lum = im[..., :3].mean(axis=-1, keepdims=True)
    im[..., :3] = im[..., :3]*(1-hm)+hm*np.clip(lum*1.5, 0, 255)*np.array(w.get('hand_tint', HAND_TINT))
    if w.get('body_tint'):
        gm = ds(Q['body'])[..., 0:1]/255
        im[..., :3] = im[..., :3]*(1-gm)+gm*np.clip(im[..., :3]*np.array(w['body_tint']), 0, 255)
    hands = hm[..., 0] > 0.35
    accent = ds(Q['accent'])[..., 0] > 128
    region = ds(Q['region'])[..., 0] > 128
    if w.get('region_hue') == 'green':    # mossy texels of the gun (lit green above red and blue) -> the olive ramp
        rr, gg, bb = untinted[..., 0], untinted[..., 1], untinted[..., 2]
        opaque = (im[..., 3] > 110) & (untinted.mean(axis=-1) > 50)
        if w.get('moss_on') == 'hands':      # flamethrower: the mossy tank dome belongs to the arm model (object id 2)
            opaque &= hm[..., 0] > 0.35
        seed = (gg > np.maximum(rr, bb)+w.get('moss_green', 5)) & (gg > 50) & opaque
        soft = (gg >= np.maximum(rr, bb)) & opaque
        moss = seed
        for _ in range(2):          # the moss patches are small: grow them over the greenish texels around them
            m2 = moss.copy()
            m2[1:, :] |= moss[:-1, :]
            m2[:-1, :] |= moss[1:, :]
            m2[:, 1:] |= moss[:, :-1]
            m2[:, :-1] |= moss[:, 1:]
            moss = m2 & soft
        region |= moss
    glow = None
    if w.get('glow_mats') and (w.get('glow_always') or pose in ('fire', 'fire2')):
        g = ds(Q['glow'])[..., 0] > 128
        if g.any():
            col = np.array(w['glow_colour'])*255
            lum2 = im[..., :3].max(axis=-1, keepdims=True)
            grgb = np.clip(np.maximum(lum2, 170)*col/255*1.15, 0, 255)
            glow = dict(rgb=np.where(g[..., None], grgb, 0), alpha=g)
            im[..., :3] = np.where(g[..., None], grgb, im[..., :3])      # glow pixels keep the glow colour in body cells too
    detail = np.zeros((oh, ow), bool)
    decal = None
    if Q.get('decal') is not None:
        bw, bh = w['decal']['size'][view['name']]
        body = (ds(Q['body'])[..., 0] > 100) & (im[..., 3] > 110)
        dm = (ds(Q['decal'])[..., 0] > 100) & (im[..., 3] > 110)
        if dm.sum() >= 3:
            ys, xs = np.nonzero(dm)
            cxm, cym = (xs.min()+xs.max())//2-bw//4, (ys.min()+ys.max())//2-bh//4
        elif body.any():
            ys, xs = np.nonzero(body)
            cxm, cym = int(xs.min()+(xs.max()-xs.min())*0.22), int((ys.min()+ys.max())*0.5)
        else:
            cxm = cym = None
        if cxm is not None:
            x0 = max(0, min(view['w']-bw, cxm-bw//2))
            y0 = max(0, min(oh-bh, cym-bh//2))
            face_rgb, face_a, over_rgb, over_a = dragon_face(bw, bh)
            reg = im[y0:y0+bh, x0:x0+bw]
            reg[..., :3] = np.where(face_a[..., None], face_rgb, reg[..., :3])
            reg[..., 3] = 255
            detail[y0:y0+bh, x0:x0+bw] = True
            decal = dict(rgb=np.zeros((oh, ow, 3)), alpha=np.zeros((oh, ow), bool))
            decal['rgb'][y0:y0+bh, x0:x0+bw] = over_rgb
            decal['alpha'][y0:y0+bh, x0:x0+bw] = over_a
            # the face plate is dark steel: no moss cell may reach into it (a cell that is half plate,
            # half dome would paint the plate olive)
            region[max(0, y0-16):y0+bh+16, max(0, x0-8):x0+bw+8] = False
    fx = ds(Q['fx']) if Q.get('fx') is not None else None
    mz = Q.get('muzzle')
    muzzle_xy = ((mz[0]-X0)*ow/sw, (mz[1]-Y0)*oh/sh) if mz is not None else None
    if w.get('cloth') and fx is not None:    # the flag cloth is a solid front layer in SP2, not an effect
        ca = fx[..., 3] > 90
        decal = dict(rgb=np.where(ca[..., None], fx[..., :3], 0), alpha=ca)
        fx = None
    return dict(raw=im, fx=fx, glow=glow, detail=detail, decal=decal, hands=hands, accent=accent, region=region, ink=ink, muzzle_xy=muzzle_xy,
                dx=-view['w']//2, dy=-oh, window=[X0, Y0, sw, sh])


def finish_frames(w, raws):
    """common contrast stretch over the body layers of all poses, silhouette cleanup, one 1 px
    outline (not along the view bottom), effect layers with their fringe colour"""
    out = {}
    for k, f in raws.items():
        im = f['raw']
        a = clean_mask(im[..., 3] > 110)
        pix = im[a, :3]
        lum = pix.mean(axis=-1) if len(pix) else np.array([0., 255.])
        lo = np.percentile(lum, 2)*0.5
        hi = max(np.percentile(lum, 99), lo+40)
        rgb = enhance(im[..., :3], lo, hi, sat=w.get('sat', SAT), gamma=w.get('gamma', WGAMMA))
        ramps = [list(RAMPS[n]) for n in w['pal']]
        # tonal spread: the gun's median luminance sits midway between the body ramp's dark and
        # light colours, so lit and shaded parts fall on different ramp entries
        bodym = a & ~f['hands'] & ~f['ink']
        if bodym.sum() > 20:
            l0, l1 = nes.NES[ramps[0][1]].mean(), nes.NES[ramps[0][2]].mean()
            med = float(np.median(rgb[bodym].mean(axis=-1)))
            if med > 1:
                rgb[bodym] = np.clip(rgb[bodym]*((l0+0.42*(l1-l0))/med), 0, 255)
        # tonal split: the body's luminance is posterised around its median onto the ramp's dark and
        # light colours (chroma kept), so the lit / shaded structure of the CE render survives a two
        # tone ramp instead of collapsing onto whichever entry is nearest in hue
        splits = (w.get('tone_split', 0.5), w.get('hand_split', 0.5))
        for mask, ramp in ((bodym & ~f['accent'] & ~f['region'] & ~(f['glow']['alpha'] if f.get('glow') is not None else np.zeros_like(a)), ramps[0]),
                           ((a & f['hands'] & ~f['ink']), ramps[1] if w.get('hand_pals', (0, 1)) != (0,) else ramps[0])):
            split = splits[int((mask & f['hands']).any())]
            if mask.sum() < 20:
                continue
            l0, l1 = nes.NES[ramp[1]].mean(), nes.NES[ramp[2]].mean()
            lum = rgb[mask].mean(axis=-1)
            med = float(np.percentile(lum, 100*split))
            q1, q3 = np.percentile(lum, (25, 75))
            s = max((q3-q1)*0.25, 3.0)
            tt = 1.0/(1.0+np.exp(-np.clip((lum-med)/s, -30, 30)))
            target = l0*0.95+tt*(l1*1.05-l0*0.95)
            scaled = rgb[mask]*(target/np.maximum(lum, 1.0))[:, None]
            # mostly the ramp colours themselves (the CE hue is often less saturated than the NES
            # entry and would otherwise fall back onto the dark colour), a little of the CE hue
            ramp_rgb = nes.NES[ramp[1]][None, :]*(1-tt[:, None])+nes.NES[ramp[2]][None, :]*tt[:, None]
            rgb[mask] = np.clip(0.7*ramp_rgb+0.3*scaled, 0, 255)
        # shaded body stays at least as bright as its ramp's dark colour, never black (black is
        # the outline and the ink lines only)
        dark_body = ramps[0][1]
        dark_hand = ramps[1][1] if w.get('hand_pals', (0, 1)) != (0,) else dark_body
        for mask, dark in (((a & ~f['ink'] & ~f['hands']), dark_body), ((a & ~f['ink'] & f['hands']), dark_hand)):
            if not mask.any():
                continue
            # a pixel that would quantise to black (nearer to black than to the ramp's dark colour)
            # becomes the dark colour instead: black is for outlines and ink only
            lab = nes.srgb_to_lab(rgb[mask])
            to_black = nes.lab_dist(lab, nes.NES_LAB[0x0F])
            to_dark = nes.lab_dist(lab, nes.NES_LAB[dark])
            sel = np.zeros(mask.shape, bool)
            sel[mask] = to_black <= to_dark
            rgb[sel] = nes.NES[dark]*0.9
        rgb[f['detail']] = np.clip(im[..., :3][f['detail']]*1.1, 0, 255)
        ol = outline(a)
        ol[-1, :] = False
        rgb[ol] = 0
        layers = {}
        if f.get('decal') is not None:
            da = f['decal']['alpha'] & (a if not w.get('cloth') else np.ones_like(a))
            if w.get('cloth'):
                da = clean_mask(da)
                dol = outline(da) & ~a
                drgb = f['decal']['rgb'].copy()
                drgb[dol] = 0
                layers['decal'] = dict(rgb=drgb, alpha=da | dol, outline=dol)
            else:
                layers['decal'] = dict(rgb=f['decal']['rgb'], alpha=da, outline=np.zeros_like(a))
        if f.get('glow') is not None:
            ga = f['glow']['alpha'] & a
            layers['glow'] = dict(rgb=f['glow']['rgb'], alpha=ga, outline=np.zeros_like(a))
        if f['fx'] is not None and (f['fx'][..., 3] > 60).any():
            fa = clean_mask((f['fx'][..., 3] > 60) & ~(a | ol))
            fcol = f['fx'][..., :3]
            edge = np.array(w.get('fx_edge', (255, 110, 20)), dtype=np.float64)
            wgt = np.clip((190-f['fx'][..., 3:4])/190, 0, 1)*0.85
            frgb = enhance(fcol*(1-wgt)+edge*wgt, 0, 255, sat=1.6, gamma=0.9)
            fol = outline(fa) & ~(a | ol)
            frgb[fol] = 0
            if (fa | fol).any():
                layers['fx'] = dict(rgb=frgb, alpha=(fa | fol), outline=fol)
        out[k] = dict(preserve_fx=w.get('flash_shape') == 'five-point', rgb=rgb, alpha=a | ol, outline=ol, ink=(f['ink'] & a) | ol, detail=f['detail'], hands=f['hands'] & (a | ol), muzzle_xy=f.get('muzzle_xy'),
                      accent=f['accent'] & a, region=f['region'] & a,
                      glowmask=(f['glow']['alpha'] & a) if f.get('glow') is not None else np.zeros_like(a),
                      layers=layers, dx=f['dx'], dy=f['dy'], window=f['window'])
    return out


def recoil_frame(frame):
    """plasma rifle alt: the idle image kicked down 3 px (its overheat poses fill the screen)"""
    f = dict(frame, layers={})
    for k in ('rgb', 'alpha', 'outline', 'detail', 'hands', 'glowmask', 'ink', 'accent', 'region'):
        v = frame[k].copy()
        v[3:] = frame[k][:-3]
        v[:3] = 0
        f[k] = v
    for name, L in frame['layers'].items():
        if name == 'fx':
            continue
        L2 = {kk: vv.copy() for kk, vv in L.items()}
        for kk in L2:
            L2[kk][3:] = L[kk][:-3]
            L2[kk][:3] = 0
        f['layers'][name] = L2
    return f


def entity_boxes(P, poses_shared, fx_poses=()):
    """silhouette boxes (wide px): the shared poses (idle / fire / fire2) use their union (+ the
    flash core); other poses have their own box"""
    bbs = [P['poses'][p]['bbox'] for p in poses_shared if P['poses'][p]['bbox'] is not None]
    bbs += [P['poses'][p]['fx_bbox'] for p in fx_poses if P['poses'][p].get('fx_bbox')]
    u = (min(b[0] for b in bbs), min(b[1] for b in bbs), max(b[2] for b in bbs), RH)
    out = {p: u for p in poses_shared}
    for p, Q in P['poses'].items():
        if p not in out:
            b = Q['bbox'] or u
            out[p] = (b[0], b[1], b[2], RH)
    return out


def entity_anchor(w, view, box):
    cx0, cy0, cx1 = crop_box(w, view)
    return w.get('anchor') or ('right' if min(box[2], cx1) >= cx1-1 else 'prop')


# ---- cells, per-line budget, flicker groups -------------------------------------------

def scanline_max(ent, view_h=192):
    return max((sum(1 for dy, _, _, _ in ent if dy <= y < dy+16) for y in range(-view_h, 0)), default=0)


def line_limits(view):
    """Reserve world cells on each line; also account for the centre reticle."""
    lim = np.full(view['h'], MAX_PER_LINE, np.int32)
    c = view['h']//2
    lim[max(0, c-8):c+8] -= RETICLE_LINES
    lim = np.minimum(lim, MAX_PER_LINE-WORLD_LINE_RESERVE)
    return lim


def line_counts(ent, view):
    cnt = np.zeros(view['h'], np.int32)
    for dy, *_ in ent:
        cnt[max(0, view['h']+dy):view['h']+dy+16] += 1
    return cnt


def fits(cnt, dy, view, lim):
    y0, y1 = max(0, view['h']+dy), view['h']+dy+16
    return bool((cnt[y0:y1]+1 <= lim[y0:y1]).all())


def cover_cells(alpha, xlim, order='top'):
    """8x16 cells placed freely (any x, any y) to cover the opaque pixels: greedy from the top
    (or bottom) edge of the uncovered area, each cell shifted to take the most pixels. Cells stay
    inside xlim = (xmin, xmax) (frame coords) and never below the frame bottom."""
    h, w_ = alpha.shape
    rem = alpha.copy()
    xmin, xmax = xlim
    cells = []
    while rem.any():
        ys, xs = np.nonzero(rem)
        if order == 'top':
            y = ys.min()
            x = xs[ys == y].min()
            top = y
        else:
            y = ys.max()
            x = xs[ys == y].min()
            top = y-15
        top = max(min(top, h-16), 0)
        best = None
        for cx in range(x-7, x+1):
            if cx < xmin or cx > xmax:
                continue
            sub = rem[top:top+16, max(0, cx):cx+8]
            cnt = int(sub.sum())
            if best is None or cnt > best[0]:
                best = (cnt, cx)
        cx = best[1] if best else max(xmin, min(xmax, x))
        cells.append((cx, top))
        rem[top:top+16, max(0, cx):cx+8] = False
        rem[top:top+16, :max(0, xmin)] = False      # pixels no cell may reach are given up
        rem[top:top+16, xmax+8:] = False
    return cells


GLOW_CELL = 0.85   # a body cell with at least this fraction of glow pixels is drawn as a glow cell


def cells_from(img, positions, x0, y0, kind):
    out = []
    for cx, top in positions:
        rgb, al = cell_pixels(img['rgb'], img['alpha'], cx, top)
        _, ol = cell_pixels(np.zeros(img['rgb'].shape), img['outline'], cx, top)
        hd = np.zeros((16, 8), bool)
        if 'hands' in img:
            _, hd = cell_pixels(np.zeros(img['rgb'].shape), img['hands'], cx, top)
        gl = np.zeros((16, 8), bool)
        if 'glowmask' in img:
            _, gl = cell_pixels(np.zeros(img['rgb'].shape), img['glowmask'], cx, top)
        ik = ol.copy()
        if 'ink' in img:
            _, ik = cell_pixels(np.zeros(img['rgb'].shape), img['ink'], cx, top)
        ac = np.zeros((16, 8), bool)
        rg = np.zeros((16, 8), bool)
        if 'accent' in img:
            _, ac = cell_pixels(np.zeros(img['rgb'].shape), img['accent'], cx, top)
            _, rg = cell_pixels(np.zeros(img['rgb'].shape), img['region'], cx, top)
        if al.any():
            k = kind
            if kind == 'body' and gl.sum() >= GLOW_CELL*al.sum():
                k = 'glow'
            out.append(dict(rgb=rgb, alpha=al, outline=ol & al, ink=(ik | ol) & al, hands=hd & al, glow=gl & al, accent=ac & al, region=rg & al,
                            dx=x0+cx, dy=y0+top, kind=k))
    return out


def layer_cells(img, view, dx, dy, kind, lines=None):
    """best cell cover of one layer: free placement from the top, from the bottom, or the
    column grid with phases; judged by (max sprites per line incl. `lines`, cell count).
    Cells may start up to 7 px before the view's right edge (dx <= view_w/2 - 1)."""
    h, w_ = img['alpha'].shape
    if not img['alpha'].any():
        return []
    xlim = (0, view['w']-1)
    cands = [cover_cells(img['alpha'], xlim, 'top'), cover_cells(img['alpha'], xlim, 'bottom')]
    for p in range(8):
        padded = np.zeros((h, w_+p), bool)
        padded[:, p:] = img['alpha']
        cands.append([(cx-p, max(0, top)) for cx, top in layout_cells(padded, h, True) if 0 <= cx-p <= view['w']-1])
    best = None
    for pos in cands:
        cells = cells_from(img, pos, dx, dy, kind)
        ent = [(c['dy'], 0, 0, c['dx']) for c in cells]+list(lines or [])
        key = (int(line_counts(ent, view).max()), len(cells))
        if best is None or key < best[0]:
            best = (key, cells)
    return best[1]


def check_entries(ent, view, limit_cells):
    """hardware / contract limits of one first-person frame: (ok, reason)"""
    if (line_counts(ent, view) > MAX_PER_LINE).any():
        return False, 'per_line'
    if len(ent) > limit_cells:
        return False, 'sprites'
    for dy, _, _, dx in ent:
        if dx < -view['w']//2 or dx > view['w']//2-1 or dy+16 > 0 or dy < -view['h']:
            return False, 'bounds'
    return True, ''


def cell_palettes(c, rules):
    """allowed palettes for a cell by its layer: decal -> SP2; glow / fx -> the entity's glow /
    effect palettes; body -> body palettes, or the hand palettes when the cell is mostly hand"""
    if c['kind'] == 'decal':
        return (2,)
    if c['kind'] in ('glow', 'glowfx'):
        return rules['glow']
    if c['kind'] in ('fx', 'fxmix'):
        return rules['fx']
    if c.get('region') is not None and c['region'].sum() >= 0.35*c['alpha'].sum():   # moss cells (the flamethrower tank is part of the arm model): olive shadows + the same light grey
        return rules['region']
    if c['hands'].sum() >= 0.25*c['alpha'].sum():
        return rules['hands']
    if c.get('accent') is not None and c['accent'].sum() >= 0.4*c['alpha'].sum():
        return rules['accent']
    return rules['body']


def place_frame(frame, view, pals, rules, dither, allow_flicker, max_cells, bias=None, fx_flicker=False):
    """Cells of every layer (front to back: decal, glow, body, fx), quantised per layer and
    deduplicated into one bank. Solid entries first (per line <= the limit, less the reticle's
    lines), then flicker groups A and B (each with the solids <= the limit) for transient
    poses; effect cells beyond the budget are dropped, body cells never (-> (None, reason)
    unless flicker is allowed). Returns dict(bank, ent, flick, dropped) or (None, reason)."""
    lim = line_limits(view)
    cells = []
    layers = frame['layers']
    if 'decal' in layers:
        cells += layer_cells(layers['decal'], view, frame['dx'], frame['dy'], 'decal')
    body_cells = layer_cells(frame, view, frame['dx'], frame['dy'], 'body')
    cells += body_cells
    if 'glow' in layers:
        # glow pixels not already drawn by (mostly-glow) body cells get overlay cells, best-effort
        done = np.zeros(frame['alpha'].shape, bool)
        for c in body_cells:
            if c['kind'] == 'glow':
                x0, y0 = c['dx']-frame['dx'], c['dy']-frame['dy']
                done[max(0, y0):y0+16, max(0, x0):x0+8] = True
        rest = dict(layers['glow'], alpha=layers['glow']['alpha'] & ~done)
        if rest['alpha'].any():
            cells += sorted(layer_cells(rest, view, frame['dx'], frame['dy'], 'glowfx'), key=lambda c: -int(c['alpha'].sum()))
    if 'fx' in layers:
        mz = frame.get('muzzle_xy')
        if mz is not None:
            # nearest the muzzle first: the fireball / flash core survives trimming, the halo goes
            key = lambda c: ((c['dx']-frame['dx']+4-mz[0])**2+(c['dy']-frame['dy']+8-mz[1])**2, -int(c['alpha'].sum()))
        else:
            key = lambda c: -int(c['alpha'].sum())
        fxl = dict(layers['fx'], alpha=layers['fx']['alpha'].copy())
        # 1. effect pixels inside a gun cell's rectangle are drawn by that cell: the cell takes
        #    the effect palette when the effect fills at least FX_MERGE of it (the nozzle lit by
        #    the fire), otherwise those few pixels hide behind the gun's edge
        for c in body_cells:
            if frame.get('preserve_fx'):
                break  # keep every point; transparent gun-cell pixels reveal the FX behind
            x0, y0 = c['dx']-frame['dx'], c['dy']-frame['dy']
            ys, xs = slice(max(0, y0), y0+16), slice(max(0, x0), x0+8)
            sub = fxl['alpha'][ys, xs] & ~frame['alpha'][ys, xs]
            if not sub.any():
                continue
            fxl['alpha'][ys, xs] &= ~sub
            if c['kind'] == 'body' and sub.sum() >= FX_MERGE*(sub.sum()+c['alpha'].sum()):
                cy0, cx0 = max(0, -y0), max(0, -x0)
                blk = np.zeros((16, 8), bool)
                blk[cy0:cy0+sub.shape[0], cx0:cx0+sub.shape[1]] = sub
                rgb = c['rgb'].copy()
                rgb[blk] = fxl['rgb'][ys, xs][sub]
                # the gun pixels of the cell are lit by the fire: pushed toward the flame colour so
                # they quantise to the effect palette's red / orange, never to black
                lit = c['alpha'] & ~blk & ~c['ink']
                rgb[lit] = np.clip(0.45*rgb[lit]+0.55*np.array((255.0, 120.0, 30.0)), 0, 255)
                c.update(rgb=rgb, alpha=c['alpha'] | blk, kind='fxmix')
        # 2. the remaining effect is shaped to the free sprites of its lines: cells that would be
        #    dropped are not holed out but the effect is thinned from its far edge on those lines
        #    until every cell fits (a slightly narrower ball instead of a ball with gaps)
        body_cnt = line_counts([(c['dy'], 0, 0, c['dx']) for c in cells if c['kind'] not in ('fx', 'glowfx')], view)
        fx_cells = []
        for _ in range(40):
            fx_cells = sorted(layer_cells(fxl, view, frame['dx'], frame['dy'], 'fx'), key=key)
            cnt = body_cnt.copy()
            cA_, cB_ = body_cnt.copy(), body_cnt.copy()
            bad = []
            for c in fx_cells:
                if fits(cnt, c['dy'], view, lim):
                    cnt[max(0, view['h']+c['dy']):view['h']+c['dy']+16] += 1
                    cA_[max(0, view['h']+c['dy']):view['h']+c['dy']+16] += 1
                    cB_[max(0, view['h']+c['dy']):view['h']+c['dy']+16] += 1
                elif fx_flicker and fits(cA_, c['dy'], view, lim):
                    cA_[max(0, view['h']+c['dy']):view['h']+c['dy']+16] += 1
                elif fx_flicker and fits(cB_, c['dy'], view, lim):
                    cB_[max(0, view['h']+c['dy']):view['h']+c['dy']+16] += 1
                else:
                    bad.append(c)
            if not bad or mz is None:
                break
            if frame.get('preserve_fx'):
                return None, 'fx_shape'  # scale the whole frame instead of shaving its points
            for c in bad:
                y0 = c['dy']-frame['dy']
                for yy in range(max(0, y0), min(fxl['alpha'].shape[0], y0+16)):
                    xs = np.nonzero(fxl['alpha'][yy])[0]
                    if len(xs) == 0:
                        continue
                    # thin from the edge farther from the muzzle, 2 px per pass
                    if abs(xs.min()-mz[0]) > abs(xs.max()-mz[0]):
                        fxl['alpha'][yy, xs[:2]] = False
                    else:
                        fxl['alpha'][yy, xs[-2:]] = False
            fxl['alpha'] = clean_mask(fxl['alpha']) if fxl['alpha'].any() else fxl['alpha']
        cells += fx_cells
    # pass 1: solid. On lines that need more than the limit, solids are capped at
    # 2*limit - need so that groups A and B (each shown with the solids) can split the rest.
    need = line_counts([(c['dy'], 0, 0, c['dx']) for c in cells if c['kind'] not in ('fx', 'glowfx')], view)
    cap = np.minimum(lim, 2*lim-need) if allow_flicker else lim
    solid, rest = [], []
    cnt = np.zeros(view['h'], np.int32)
    for c in cells:
        if fits(cnt, c['dy'], view, cap if c['kind'] not in ('fx', 'glowfx') else lim):
            solid.append(c)
            cnt[max(0, view['h']+c['dy']):view['h']+c['dy']+16] += 1
        else:
            rest.append(c)
    # pass 2: flicker groups (transient poses) / drop effects (shared poses)
    A, B, dropped = [], [], {'fx': 0, 'glow': 0, 'glowfx': 0, 'decal': 0, 'body': 0}
    cA, cB = cnt.copy(), cnt.copy()
    for c in rest:
        if allow_flicker and c['kind'] not in ('fx', 'glowfx'):
            if fits(cA, c['dy'], view, lim):
                A.append(c)
                cA[max(0, view['h']+c['dy']):view['h']+c['dy']+16] += 1
                continue
            if fits(cB, c['dy'], view, lim):
                B.append(c)
                cB[max(0, view['h']+c['dy']):view['h']+c['dy']+16] += 1
                continue
        elif (allow_flicker or fx_flicker) and c['kind'] in ('fx', 'glowfx'):
            if fits(cA, c['dy'], view, lim):
                A.append(c)
                cA[max(0, view['h']+c['dy']):view['h']+c['dy']+16] += 1
                continue
            if fits(cB, c['dy'], view, lim):
                B.append(c)
                cB[max(0, view['h']+c['dy']):view['h']+c['dy']+16] += 1
                continue
        if c['kind'] in ('body',) and not allow_flicker:
            return None, 'per_line'
        dropped[c['kind']] += 1
    # budget: total entries <= max_cells (drop effects, then glow, then decal, then the thinnest body cells)
    groups = [('solid', solid), ('A', A), ('B', B)]

    def total():
        return sum(len(g) for _, g in groups)
    for kind in ('fx', 'glowfx', 'decal', 'body'):
        while total() > max_cells:
            # glow-kind cells are body cells (mostly glow pixels): they share the body's budget rule
            cand = [(gi, i) for gi, (_, g) in enumerate(groups) for i, c in enumerate(g) if c['kind'] == kind or (kind == 'body' and c['kind'] == 'glow')]
            if not cand:
                break
            if kind == 'body':
                # the far end of the gun goes first (farthest from the bottom-right corner, where the
                # hands are), so a frame that is over budget is cut at its tip, not holed
                def far(tc):
                    cc = groups[tc[0]][1][tc[1]]
                    return (-((view['w']//2-cc['dx'])**2+(0-cc['dy'])**2), -tc[0], -tc[1])
                gi, i = min(cand, key=far)
            else:
                gi, i = min(cand, key=lambda tc: (int(groups[tc[0]][1][tc[1]]['alpha'].sum()), -tc[0], -tc[1]))
            dropped[groups[gi][1].pop(i)['kind']] += 1
    if total() > max_cells:
        return None, 'sprites'
    if not allow_flicker and (dropped['body'] or dropped['glow'] or dropped['decal'] or frame.get('preserve_fx') and dropped['fx']):
        return None, 'sprites'          # a shared pose must be complete: the scale search goes on
    bank = nes.CellBank(10**6)
    ent = []
    for _, g in groups:
        for c in g:
            idx, p, _ = quantise(c, pals, cell_palettes(c, rules), dither if c['kind'] == 'body' else 0.0, bias, rules)
            if c['kind'] in ('body', 'glow', 'fxmix') and 'ink' in c:
                # black is for outlines / ink only: other pixels that landed on black move to the
                # nearest non-black colour of the cell's palette
                stray = (idx == 1) & c['alpha'] & ~c['ink']
                if stray.any():
                    lab = nes.srgb_to_lab(c['rgb'][stray])
                    d = np.stack([nes.lab_dist(lab, nes.NES_LAB[u]) for u in pals[p][1:]], -1)
                    idx[stray] = (d.argmin(-1)+2).astype(np.uint8)
            if not idx.any():
                continue
            n, flip = bank.add(idx)
            ent.append((c['dy'], nes.oam_tile(2, n), p | flip, c['dx']))
    nA, nB = len([1 for c in A if c['alpha'].any()]), len([1 for c in B if c['alpha'].any()])
    nA = sum(1 for c in A if quantise(c, pals, cell_palettes(c, rules), 0.0, bias, rules)[0].any())
    nB = sum(1 for c in B if quantise(c, pals, cell_palettes(c, rules), 0.0, bias, rules)[0].any())
    if len(bank.cells) > view['bank'] or len(ent) > max_cells:
        return None, 'cells'
    if view['pages'] > 1 and len(bank.cells) > 32:
        top = {}
        for dy, tile, attr, dx in ent:
            c = (tile & 0xFE)//2
            top[c] = min(top.get(c, 127), dy)
        order = sorted(range(len(bank.cells)), key=lambda c: (top[c], c))
        newidx = {c: i for i, c in enumerate(order)}
        bank.cells = [bank.cells[c] for c in order]
        bank.lookup = {nes.cell_key(c): i for i, c in enumerate(bank.cells)}
        ent = [(dy, nes.oam_tile(2, newidx[(tile & 0xFE)//2]), attr, dx) for dy, tile, attr, dx in ent]
        if min(dy for dy, tile, attr, dx in ent if (tile & 0xFE)//2 >= 32) < R3_TOP_MIN:
            return None, 'r3_top'
    elif len(bank.cells) > 32:
        return None, 'cells'
    bank.capacity = view['bank']
    return dict(bank=bank, ent=ent, flick=(nA, nB), dropped=dropped), ''


def r3_top_of(ent):
    """smallest dy of the entries using cells 32-63 (R3), or 0x7F when none"""
    tops = [dy for dy, tile, attr, dx in ent if (tile & 0xFE)//2 >= 32]
    return min(tops) if tops else 0x7F


class Entity:
    """something drawn in first person: a weapon (poses idle/fire/fire2/alt/melee), a grenade
    throw (throw0..2) or an objective item (idle/fire). ONE scale per view: the largest at
    which the `shared` poses fit solid (no flicker); every other pose uses that scale with
    flicker groups where it needs more than the line budget."""

    def __init__(self, key, cfg, src, shared, fx_poses, pal_names, rules):
        self.key, self.cfg, self.src, self.shared, self.fx_poses = key, cfg, src, shared, fx_poses
        self.pals = [list(RAMPS[pal_names[0]]), sp1_order(RAMPS[pal_names[1]])]+[list(p) for p in TEAM_PALETTES]
        self.pals[1][2] = FUEL_GREEN  # fixed green across weapon/throw/objective views
        self.rules = rules
        self.max_cells = cfg.get('max_cells')
        self.P = prepare_entity(key, src, cfg.get('decal'))

    def frames_at(self, view, k, poses=None):
        boxes = entity_boxes(self.P, self.shared, self.fx_poses)
        anchor = entity_anchor(self.cfg, view, boxes[self.shared[0]])
        raws = {}
        for pose in (poses or self.P['poses']):
            if pose == 'alt' and self.cfg.get('alt_kind') == 'recoil':
                continue
            raws[pose] = frame_at_scale(self.cfg, self.P, view, k, pose, boxes[pose], anchor)
        frames = finish_frames(self.cfg, raws)
        if 'alt' in (poses or self.P['poses']) and self.cfg.get('alt_kind') == 'recoil':
            frames['alt'] = recoil_frame(frames['idle'])
        return frames

    def place(self, view, frames, poses, allow_flicker, transient=None):
        placed = {}
        transient = allow_flicker if transient is None else transient
        for pose in poses:
            for dither in sorted({self.cfg.get('dither', 0.10), 0.0}, reverse=True):
                budget = view['cells_transient'] if transient else view['cells']
                # Firing uses stable cells. Trim excess muzzle halo rather than
                # alternating its cells against the gun on successive frames.
                fxf = False
                res, why = place_frame(frames[pose], view, self.pals, self.rules, dither, allow_flicker,
                                       min(budget, self.max_cells or budget), self.cfg.get('bias'), fx_flicker=fxf)
                if res is not None:
                    placed[pose] = res
                    break
            else:
                return None, f'{pose}:{why}'
        return placed, ''

    def build_view(self, view):
        tried = []
        coarse = 4*SCALE_STEP
        k = 1.0
        hit = None
        while k >= 0.1:
            frames = self.frames_at(view, k, self.shared)
            placed, why = self.place(view, frames, self.shared, False)
            if placed is not None:
                hit = (k, frames, placed)
                break
            tried.append((round(k, 3), why))
            k = round(k-coarse, 4)
        assert hit is not None, f'{self.key} {view["suffix"]}: no scale fits'
        for up in (3, 2, 1):
            kk = round(hit[0]+up*SCALE_STEP, 4)
            if kk > 1.0:
                continue
            frames = self.frames_at(view, kk, self.shared)
            placed, why = self.place(view, frames, self.shared, False)
            if placed is not None:
                hit = (kk, frames, placed)
                break
            tried.append((round(kk, 3), why))
        k = hit[0]
        frames = self.frames_at(view, k)
        placed, why = self.place(view, frames, self.shared, False)
        assert placed is not None, (self.key, why)
        others = [p for p in frames if p not in self.shared]
        ks = {p: k for p in self.shared}
        for pose in others:
            kp = k
            while True:
                fr = self.frames_at(view, kp, (pose, 'idle') if pose == 'alt' and self.cfg.get('alt_kind') == 'recoil' else (pose,))
                res, why = self.place(view, fr, (pose,), False, True)
                if res is not None:
                    r = res[pose]
                    cut = r['dropped']['body']+r['dropped']['glow']+r['dropped']['decal']
                    if cut == 0 and max(r['flick']) == 0:
                        placed[pose] = r
                        frames[pose] = fr[pose]
                        ks[pose] = kp
                        break
                kp = round(kp-2*SCALE_STEP, 4)
                assert kp >= 0.2, f'{self.key} {view["suffix"]}: {pose} does not fit at any scale'
        return dict(k=k, ks=ks, frames=frames, placed=placed,
                    anchor=entity_anchor(self.cfg, view, entity_boxes(self.P, self.shared, self.fx_poses)[self.shared[0]]),
                    tried=tried, tried_other={})


def palette_rules(cfg):
    """per entity: body cells -> `gun_pals` (default SP0 only for Covenant weapons, SP0/SP1 for
    human ones), hand cells -> `hand_pals`, glow overlay -> `glow_pals`, effects -> `fx_pals`"""
    return dict(body=tuple(cfg.get('gun_pals', (0, 1))), hands=tuple(cfg.get('hand_pals', (0, 1))),
                glow=tuple(cfg.get('glow_pals', (1,))), fx=tuple(cfg.get('fx_pals', (1, 2))),
                accent=tuple(cfg.get('accent_pals', cfg.get('gun_pals', (0, 1)))), region=tuple(cfg.get('region_pals', cfg.get('gun_pals', (0, 1)))))


def weapon_entity(w):
    src = weapon_sources(w)
    shared = ('idle',) if w.get('objective') else ('idle', 'fire', 'fire2')
    fxp = ('idle', 'fire') if w.get('objective') else ('fire', 'fire2')
    return Entity(f'w{w["id"]}', w, src, shared, fxp, w['pal'], palette_rules(w))


def grenade_entity(gkey):
    src = grenade_sources(gkey)
    # frag: hands and grenade in SP0 olive only (never the azure SP1); plasma: the grenade and its
    # glow use SP1 azure. Throw frames stay within 32 cells (no R3 needed).
    cfg = dict(key=gkey, pal=GRENADE_PALETTE, anchor='prop', hand_tint=HAND_TINT, body_tint=None,
               gun_pals=(0,) if gkey == 'frag' else (0, 1), hand_pals=(0,), fx_pals=(1,), fx_edge=(40, 90, 255))
    return Entity(f'g_{gkey}', cfg, src, ('throw0', 'throw1', 'throw2'), ('throw0', 'throw1'), cfg['pal'], palette_rules(cfg))


# --------------------------------------------------------------------------- generic sprite cells

def cut_cells(img, x0, y0, pad_below=15, per_line=False):
    """img: dict(rgb, alpha, outline). (x0, y0) = anchor-relative position of the image's
    top-left pixel. pad_below = transparent rows a cell may extend below the image (0 =
    bottom-locked). Returns a list of cell dicts (rgb, alpha, outline, dx, dy)."""
    a = img['alpha']
    h, w = a.shape
    pad_below = max(0, min(15, pad_below))
    pad = np.zeros((h+pad_below, w), dtype=bool)
    pad[:h] = a
    out = []
    for col, top in layout_cells(pad, h+pad_below, per_line):
        rgb, al = cell_pixels(img['rgb'], a, col, top)
        _, ol = cell_pixels(np.zeros((h, w, 3)), img['outline'], col, top)
        if not al.any():
            continue
        out.append(dict(rgb=rgb, alpha=al, outline=ol & al, dx=x0+col, dy=y0+top))
    return out


def cell_lab(c, weight=1.0):
    lab = nes.srgb_to_lab(c['rgb'][c['alpha']])
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    # salient (saturated) pixels -- glows, flashes, needles -- count extra
    return lab, weight*(1+2*(chroma > 25))


def quantise(c, palettes, allowed, dither, bias=None, rules=None):
    best = None
    for p in allowed:
        pal = palettes[p]
        lock = np.zeros((16, 8), dtype=np.uint8)
        Ls = [nes.NES_LAB[u][0] for u in pal]
        dark = int(np.argmin(Ls))
        if nes.NES_LAB[pal[dark]][0] < 30:
            lock[c['outline']] = dark+1
            # no colour bleed: in a glow cell the few body pixels between the glowing parts are
            # ink (never the glow colour); in a hand-only palette the gun pixels of a hand cell
            # take the palette's dark colour, never the hand's light colour
            if c.get('kind') == 'glow' and 'glow' in c:
                lock[c['alpha'] & ~c['glow'] & ~c['ink']] = dark+1
            elif c.get('kind') == 'body' and rules is not None and p not in rules['body'] and 'hands' in c and c['hands'].sum() >= 0.25*c['alpha'].sum():
                order = sorted(range(len(pal)), key=lambda i: Ls[i])
                lock[c['alpha'] & ~c['hands'] & ~c['ink'] & ~c['glow']] = order[1]+1
        idx, err = nes.quantise_cell(c['rgb'], c['alpha'], pal, dither=dither, lock=lock,
                                     origin=(c['dx'] & 1, c['dy'] & 1))
        err *= (bias or {}).get(p, 1.0)
        if best is None or err < best[2]:
            best = (idx, p, err)
    return best


def place(bank, reg, cells, palettes, allowed, dither, bias=None):
    """quantise + dedupe cells into `bank`; returns metasprite entries [(dy, tile, attr, dx)]"""
    ent = []
    for c in cells:
        idx, p, _ = quantise(c, palettes, allowed, dither, bias)
        if not idx.any():
            continue
        n, flip = bank.add(idx)
        ent.append((c['dy'], nes.oam_tile(reg, n), p | flip, c['dx']))
    return ent


def place_indexed(bank, reg, img_idx, x0, y0, attr_pal, pad_below=15):
    """store an already-indexed (0..3) image: cells cut like cut_cells, no quantising"""
    h, w = img_idx.shape
    pad = np.zeros((h+pad_below, w), bool)
    pad[:h] = img_idx > 0
    ent = []
    for col, top in layout_cells(pad, h+pad_below):
        cell = np.zeros((16, 8), np.uint8)
        for y in range(16):
            yy = top+y
            if 0 <= yy < h:
                cell[y, :min(8, w-col)] = img_idx[yy, col:col+8]
        if not cell.any():
            continue
        n, flip = bank.add(cell)
        ent.append((y0+top, nes.oam_tile(reg, n), attr_pal | flip, x0+col))
    return ent


def draw_meta(ent, banks_by_tile, palettes, size, anchor, scale=1, bg=None):
    """render metasprite entries to an RGBA image; banks_by_tile(tile) -> 16x8 index cell"""
    W, H_ = size
    im = np.zeros((H_, W, 4), dtype=np.uint8)
    if bg is not None:
        im[...] = (*bg, 255)
    for dy, tile, attr, dx in reversed(ent):   # OAM order: earlier entries on top
        cell = banks_by_tile(tile)
        if attr & 0x40:
            cell = cell[:, ::-1]
        if attr & 0x80:
            cell = cell[::-1, :]
        pal = palettes[attr & 3]
        for y in range(16):
            for x in range(8):
                v = cell[y, x]
                if v == 0:
                    continue
                px, py = anchor[0]+dx+x, anchor[1]+dy+y
                if 0 <= px < W and 0 <= py < H_:
                    im[py, px, :3] = nes.NES[pal[v-1]]
                    im[py, px, 3] = 255
    img = Image.fromarray(im, 'RGBA')
    if scale != 1:
        img = img.resize((W*scale, H_*scale), Image.Resampling.NEAREST)
    return img


# --------------------------------------------------------------------------- object renders

FRONT = np.array([[-1., 0, 0], [0, -1, 0], [0, 0, 1]])   # camera looking -X (sees a +X-facing biped's front)
SIDE = np.array([[0., 1, 0], [-1, 0, 0], [0, 0, 1]])     # camera looking +Y, model +X points right


def look_basis(forward):
    f = np.asarray(forward, dtype=float)
    f /= np.linalg.norm(f)
    up = np.array([0, 0, 1.])
    r = np.cross(f, up)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return np.array([f, -r, -u])


def render_parts(parts, basis, size=512, fov=6.0):
    pts = np.concatenate([p['xyz'] for p in parts if not p['material']['skip']])
    ctr = (pts.min(0)+pts.max(0))/2
    rad = np.linalg.norm(pts.max(0)-pts.min(0))/2
    dist = rad/math.tan(math.radians(fov)/2)*1.1
    cam = ctr-basis[0]*dist
    res = R.render(parts, (size, size), camera=cam, basis=basis, fov=math.radians(fov))
    return res['rgba'], res['ids']


def fit_image(rgba, box_w, box_h, alpha_thr=100, sat=1.4, gamma=0.8, lohi=None, outline_px=True, scale=None):
    """crop to content, area-resample to fit (box_w-2) x (box_h-2) (room for the outline),
    enhance and add a 1 px black outline. Returns img dict + scale used."""
    x0, y0, x1, y1 = bbox(rgba[..., 3], 60)
    if scale is None:
        inner_w, inner_h = box_w-2*outline_px, box_h-2*outline_px
        scale = min(inner_w/(x1-x0), inner_h/(y1-y0))
    ow, oh = max(1, int(round((x1-x0)*scale))), max(1, int(round((y1-y0)*scale)))
    pm = np.clip(rgba, 0, 255).astype(np.uint8).astype(np.float64)
    pm[..., :3] *= pm[..., 3:4]/255
    crop = Image.fromarray(np.clip(pm, 0, 255).astype(np.uint8), 'RGBA').crop((x0, y0, x1, y1))
    small = np.asarray(crop.resize((ow, oh), Image.Resampling.BOX), dtype=np.float64)
    a = small[..., 3]
    rgb = np.where(a[..., None] > 0, small[..., :3]*255/np.maximum(a[..., None], 1), 0)
    al = a > alpha_thr
    lum = rgb[al].mean(axis=-1) if al.any() else np.array([0., 255.])
    lo, hi = lohi if lohi else (np.percentile(lum, 2)*0.6, max(np.percentile(lum, 98), 60))
    rgb = enhance(rgb, lo, hi, sat=sat, gamma=gamma)
    pad = 1 if outline_px else 0
    H_, W_ = oh+2*pad, ow+2*pad
    big_rgb = np.zeros((H_, W_, 3))
    big_a = np.zeros((H_, W_), dtype=bool)
    big_rgb[pad:pad+oh, pad:pad+ow] = rgb
    big_a[pad:pad+oh, pad:pad+ow] = al
    ol = outline(big_a) if outline_px else np.zeros_like(big_a)
    big_rgb[ol] = 0
    return dict(rgb=big_rgb, alpha=big_a | ol, outline=ol), scale


def even_width(img):
    """pad to an even width so the image can be centred on the anchor and mirrored"""
    h, w = img['alpha'].shape
    if w % 2 == 0:
        return img
    return dict(rgb=np.concatenate([img['rgb'], np.zeros((h, 1, 3))], 1),
                alpha=np.concatenate([img['alpha'], np.zeros((h, 1), bool)], 1),
                outline=np.concatenate([img['outline'], np.zeros((h, 1), bool)], 1))


def mirror_entries(ent):
    return [(dy, t, a ^ 0x40, -dx-8) for dy, t, a, dx in ent]


# --------------------------------------------------------------------------- actors

ACTOR_SIZES = [40, 28, 18, 10]
ACTOR_DEAD_SIZES = (40, 28)


def actor_renders():
    def go():
        ctx = cache('beavercreek')
        bip = ctx.tag('bipd', r'characters\cyborg_mp\cyborg_mp')
        of = ctx.fields('Object')
        mtag = ctx.dependency(bip.address+of['model'])
        gtag = ctx.dependency(bip.address+of['animation graph'], 'antr')
        body = R.Model(ctx, mtag.name, colour_change=(0.95, 0.2, 0.15),
                       overrides={'light shield': dict(skip=True), r'cyborg\shaders\visor': dict(color=(1.0, 0.72, 0.2), lit=True)})
        gun = R.Model(ctx, r'weapons\assault rifle\assault rifle')
        out = {}
        for key, clip, fr, view in (('walk0', 'stand rifle move-front', 0, 'front'),
                                    ('walk1', 'stand rifle move-front', 10, 'front'),
                                    ('dead', 'stand landing-dead', 41, 'low')):
            nodes, world, n = R.pose(ctx, gtag, clip, fr)
            wb = R.bind_world(nodes, world, body)
            parts = body.posed(wb, 1)
            gp, _ = gun.static(2)
            parts += gun.transformed(gp, body.marker_matrix('right hand', wb))
            basis = FRONT if view == 'front' else look_basis((-math.cos(.25), 0.35, -math.sin(.25)))
            rgba, ids = render_parts(parts, basis, 640, 6.0)
            out[key] = u8(rgba)
        out['model'] = mtag.name
        out['graph'] = gtag.name
        return out
    return cached(['actor4'], go)


def pad_to(img, w, h):
    """pad an image to w x h, centred horizontally, bottom aligned"""
    ih, iw = img['alpha'].shape
    x0 = (w-iw)//2
    out = dict(rgb=np.zeros((h, w, 3)), alpha=np.zeros((h, w), bool), outline=np.zeros((h, w), bool))
    for k in out:
        out[k][h-ih:, x0:x0+iw] = img[k]
    return out


def splice_legs(top, legs, rows=16):
    """walk frame 2 = walk frame 1 with the bottom `rows` rows (legs) from the other source
    frame: the upper-body cells are shared, only the leg row costs new tiles"""
    h = max(top['alpha'].shape[0], legs['alpha'].shape[0])
    w = max(top['alpha'].shape[1], legs['alpha'].shape[1])
    w += w % 2
    a, b = pad_to(top, w, h), pad_to(legs, w, h)
    out = {k: v.copy() for k, v in a.items()}
    for k in out:
        out[k][h-rows:] = b[k][h-rows:]
    return out, a


def build_actors(palettes):
    src = actor_renders()
    hb = bbox(src['walk0'][..., 3], 60)
    stand_h = hb[3]-hb[1]
    imgs = {}
    for size in ACTOR_SIZES:
        scale = (size-2)/stand_h
        for key in ('walk0', 'walk1', 'dead'):
            if key == 'dead' and size not in ACTOR_DEAD_SIZES:
                continue
            img, _ = fit_image(src[key].astype(np.float64), 999, 999, scale=scale*(0.9 if key == 'dead' else 1),
                               sat=1.3, gamma=0.7)
            imgs[(size, key)] = even_width(img)

    def cells_of(img):
        h, w = img['alpha'].shape
        return cut_cells(img, -w//2, -h, pad_below=0)

    def attempt(modes):
        bank = nes.CellBank(10**6)
        table = {}
        for size, mode in zip(ACTOR_SIZES, modes):
            w1, w0 = splice_legs(imgs[(size, 'walk0')], imgs[(size, 'walk1')], 16 if size > 20 else 8)
            ent = {'walk0': place(bank, 4, cells_of(w0), palettes, (2,), 0.12)}
            ent['walk1'] = place(bank, 4, cells_of(w1), palettes, (2,), 0.12) if mode == 'splice' else mirror_entries(ent['walk0'])
            if (size, 'dead') in imgs:
                ent['dead'] = place(bank, 4, cells_of(imgs[(size, 'dead')]), palettes, (2,), 0.12)
            table[size] = ent
        return bank, table
    # prefer real (spliced) second walk frames on the biggest sizes that still fit in 1 KB
    import itertools
    best = None
    for modes in itertools.product(('splice', 'mirror'), repeat=len(ACTOR_SIZES)):
        bank, table = attempt(modes)
        score = sum(s*s for s, m in zip(ACTOR_SIZES, modes) if m == 'splice')
        if len(bank.cells) <= 32 and (best is None or score > best[0]):
            best = (score, modes, bank, table)
    _, modes, bank, table = best
    bank.capacity = 32
    info = [dict(size=size, walk1=('stand rifle move-front frame 10 legs spliced under frame 0 upper body' if m == 'splice'
                                   else 'h-mirror of walk0 (CHR budget)'),
                 sprites={k: len(v) for k, v in table[size].items()}) for size, m in zip(ACTOR_SIZES, modes)]
    return bank, table, info, dict(model=str(src['model']), graph=str(src['graph'])), imgs


# "body carries its gun": the lying 28 px body plus the dropped weapon's ground art lying behind
# it, drawn into the empty upper rows of the body's own sprite cells (same sprite count, same
# anchor, same palette attribute) so a corpse next to its weapon costs no extra sprites per line.
BODY_GUN_EMITTED = True


def build_body_guns(atable, ptable):
    """"body carries its gun" composites, 0 new tiles: body_gun_N = the 28 px dead body's
    entries (R4) plus weapon N's ground pickup entries (R3) on their own sprite row directly above
    the body (dy 16 higher: no scanline shared, so the per-line count is the body's); the gun
    reads as lying just behind the body. Both use palette attribute 2 (the engine ORs the team)."""
    body = list(atable[28]['dead'])
    table = {}
    for wid in range(10):
        gun = [(dy-16, tile, (attr & 0xC0) | 2, dx) for dy, tile, attr, dx in ptable[wid]]
        table[wid] = body+gun
    return dict(page='ACTOR_PAGE + PICKUP_PAGE', table=table, new_tiles=0, sprites={w: len(e) for w, e in table.items()})


def body_gun_review(bgun, palettes, abank, pbank, path):
    """review sheet: each body + weapon composite at 4x on the floor colour, red and blue team"""
    lut = lambda t: (abank if (t & 0xFE) >= 128 else pbank).cells[((t & 0xFE) % 64)//2]
    Z = 4
    tiles = []
    for wid in range(10):
        for team in ('red', 'blue'):
            pals = preview_palettes(palettes, [], team)
            im = draw_meta(bgun['table'][wid], lut, pals, (56, 48), (28, 46), 1, bg=tuple(int(v) for v in nes.NES[PREVIEW_BG['actor']]))
            tiles.append((f'body_gun_{wid} {WEAPONS[wid]["label"]} ({team}, {len(bgun["table"][wid])} spr)', im.convert('RGB')))
    w = max(im.width for _, im in tiles)*Z+8
    h = max(im.height for _, im in tiles)*Z+22
    cols = 4
    rows = (len(tiles)+cols-1)//cols
    sheet = Image.new('RGB', (cols*w+8, rows*h+30), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    d.text((8, 4), 'body + dropped weapon composites: 28 px lying body (R4) + the pickup one sprite row above (R3), palette attr 2 | team; 4x', fill=(255, 255, 255))
    for i, (name, im) in enumerate(tiles):
        x, y = 8+(i % cols)*w, 30+(i//cols)*h
        d.text((x, y), name, fill=(220, 220, 220))
        sheet.paste(im.resize((im.width*Z, im.height*Z), Image.Resampling.NEAREST), (x, y+14))
    sheet.save(path)


def reticle_review(fx, fbank, atable, abank, palettes, weapon_palettes, path):
    """review: per weapon the SP1 reticle on teal, then the red reticle over the red and the blue
    40 px Spartan (walk0), 4x"""
    flut = lambda t: fbank.cells[((t & 0xFE)-192)//2]
    alut = lambda t: abank.cells[((t & 0xFE)-128)//2]
    Z = 4
    W, H_ = 48, 56
    tiles = []
    for wid in range(10):
        pals = preview_palettes(palettes, weapon_palettes, f'w{wid}')
        a = draw_meta(fx['reticles'][wid], flut, pals, (W, H_), (W//2, H_//2), 1, bg=tuple(int(v) for v in nes.NES[0x0C]))
        row = [np.asarray(a.convert('RGB'))]
        for team in ('red', 'blue'):
            pals = preview_palettes(palettes, weapon_palettes, team)
            im = draw_meta(atable[40]['walk0'], alut, pals, (W, H_), (W//2, H_-4), 1, bg=tuple(int(v) for v in nes.NES[0x0A]))
            im = np.asarray(im.convert('RGB')).copy()
            r = draw_meta(fx['reticles_red'][wid], flut, pals, (W, H_), (W//2, H_//2-6), 1, bg=None)
            r = np.asarray(r.convert('RGBA'))
            im[r[..., 3] > 0] = r[..., :3][r[..., 3] > 0]
            row.append(im)
        tiles.append((WEAPONS[wid]['label'], row))
    sheet = Image.new('RGB', (8+3*(W*Z+8), 24+10*(H_*Z+18)), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    d.text((8, 4), 'reticles: SP1 (weapon light colour) on teal | red variant (SP2 $16) over the red Spartan | over the blue Spartan', fill=(255, 255, 255))
    for i, (name, row) in enumerate(tiles):
        y = 24+i*(H_*Z+18)
        d.text((8, y), name, fill=(220, 220, 220))
        for j, im in enumerate(row):
            sheet.paste(Image.fromarray(im).resize((W*Z, H_*Z), Image.Resampling.NEAREST), (8+j*(W*Z+8), y+14))
    sheet.save(path)

# --------------------------------------------------------------------------- pickups / projectiles / fx

# (id, label, map, model tag, preferred box w x h, fallback box w x h when the page is full)
PICKUPS = [
    (0, 'Assault Rifle', 'beavercreek', r'weapons\assault rifle\assault rifle', (16, 12), (16, 10)),
    (1, 'Pistol', 'beavercreek', r'weapons\pistol\pistol', (16, 12), (8, 10)),
    (2, 'Sniper Rifle', 'beavercreek', r'weapons\sniper rifle\sniper rifle', (16, 10), (16, 8)),
    (3, 'Rocket Launcher', 'beavercreek', r'weapons\rocket launcher\rocket launcher', (16, 12), (16, 9)),
    (4, 'Shotgun', 'beavercreek', r'weapons\shotgun\shotgun', (16, 8), (16, 7)),
    (5, 'Plasma Pistol', 'beavercreek', r'weapons\plasma pistol\plasma pistol', (16, 14), (16, 12)),
    (6, 'Plasma Rifle', 'beavercreek', r'weapons\plasma rifle\plasma rifle', (16, 14), (16, 12)),
    (7, 'Needler', 'beavercreek', r'weapons\needler\needler', (16, 16), (16, 12)),
    (8, 'Flamethrower', 'dangercanyon', r'weapons\flamethrower\flamethrower', (16, 10), (16, 10)),
    (9, 'Fuel Rod Gun', 'dangercanyon', r'weapons\plasma_cannon\plasma_cannon', (16, 10), (16, 10)),
    (10, 'Frag Grenade', 'beavercreek', r'weapons\frag grenade\frag grenade', (8, 10), (8, 8)),
    (11, 'Plasma Grenade', 'beavercreek', r'weapons\plasma grenade\plasma grenade', (8, 10), (8, 8)),
    (12, 'Overshield', 'beavercreek', r'powerups\over shield\over shield', (14, 14), (12, 12)),
    (13, 'Active Camo', 'beavercreek', r'powerups\active camoflage\active camoflage', (14, 14), (12, 12)),
    (14, 'Health Pack', 'beavercreek', r'powerups\healthpack\healthpack', (16, 10), (14, 9)),
    (15, 'Oddball', 'beavercreek', r'weapons\ball\ball', (16, 12), (16, 12)),
    (16, 'Flag', 'beavercreek', r'weapons\flag\flag', (16, 16), (8, 16)),
]
PICKUP_OVERRIDES = {
    # powerup spheres: the orbiting edge shards are dropped and the transparent sphere shader is
    # replaced by a flat lit colour (overshield gold-white, camo blue: the team-palette colours)
    12: {'powerup edge': dict(skip=True), 'powerup glass': dict(skip=True), r'shaders\over shield': dict(color=(1.0, 0.8, 0.35), lit=True)},
    13: {'powerup edge': dict(skip=True), 'powerup glass': dict(skip=True), r'shaders\active camoflage': dict(color=(0.3, 0.5, 1.0), lit=True)},
    7: {'needler luminous': dict(color=(1.0, 0.35, 0.8), lit=True), 'needler core': dict(color=(1.0, 0.5, 0.9))},

}
# symmetric items are mirrored exactly (padded to 16 px) so the right cell dedupes by h-flip
PICKUP_SYMMETRIC = (12, 13, 14, 15)
# pickups draw in the team palettes (black / red or blue / gold): gun metal is tinted toward
# the blue ramp ("cold steel") so bodies quantise to SP3 blue instead of black
PICKUP_METAL_TINT = {0: (0.6, 0.75, 1.5), 1: (0.6, 0.75, 1.5), 2: (0.6, 0.75, 1.5), 3: (0.6, 0.75, 1.5),
                     4: (0.6, 0.75, 1.5), 8: (0.6, 0.75, 1.5), 5: (0.7, 0.7, 1.4), 6: (0.6, 0.7, 1.5),
                     7: (0.8, 0.6, 1.3), 9: (0.6, 0.75, 1.4), 10: (1.0, 0.85, 0.5), 11: (0.6, 0.7, 1.5),
                     14: (1.0, 0.9, 0.55), 15: (1.1, 0.95, 0.55)}   # health pack: gold case, red cross; skull: gold bone
# demotion order when the 32-cell pickup page overflows (preferred box -> fallback box)
PICKUP_DEMOTE_ORDER = (8, 9, 4, 2, 3, 0, 5, 6, 7, 1)


# Hand-drawn pickups (pixel art in the team palette; ported from the API worker's pickup-art
# patch): at 16-24 px the model renders of these came out as blobs. Keys: item id -> {box
# width: rows}; k = black ink (outline, sockets), b = team colour (gun metal: SP3 blue / SP2
# red), g = gold. Muzzles point right like the rendered long guns. The skull is the left half
# only (mirrored: one cell by h-flip dedupe).
PICKUP_ART = {
    4: {24: ['kkkk.....kkkkkkkkkkkkkkk',     # Shotgun: stock, wrist + grip, receiver, barrel
             'kbbbkkkkkbbbbbbbbbbbbbbk',     # over the magazine tube, gold pump
             'kbbbbbbbbbbbbkkkkkkkkkkk',
             'kbbbkkbbbbbbkkgggggkbbk.',
             'kkkk..kkbkkkkkkkkkkkkkk.',
             '.......kbk..............',
             '........k...............'],
        16: ['kkk...kkkkkkkkkk',
             'kbbkkkkbbbbbbbbk',
             'kbbbbbbbbkkkkkkk',
             'kbbkbbbbkgggkbk.',
             'kkk.kkbkkkkkkkk.',
             '.....kbk........',
             '......k.........']},
    8: {16: ['...kkkkkk.......',             # Flamethrower: carry handle, long body, nozzle
             '...kk..kk.......',             # with its pilot light, gold fuel tank under the
             'kkkkkkkkkkkkkkk.',             # rear, grip
             'kbbbbbbbbbbbbbbk',
             'kbbbbbbbbbbbbkgk',
             'kkggggggkkkbkkk.',
             '.kggggggk.kbk...',
             '..kkkkkk..kkk...']},
    9: {16: ['....kkkkkkkkkk..',             # Fuel Rod Gun: fat Covenant cannon, glowing gold
             '..kkbbbbbbbbbbk.',             # rod window, pronged muzzle (open mouth), grip
             '.kbbbggggggbbbbk',
             'kbbbbbbbbbbbkkkk',
             'kbbbbbbbbbbbk...',
             'kbbbbbbbbbbbkkkk',
             '.kbbbbbbbbbbbbbk',
             '..kkkkbbkkkkkkk.',
             '.....kbk........',
             '......k.........']},
    15: {16: ['....kkkk',                    # Oddball skull (gold bone): cranium, eye sockets,
              '..kkgggg',                    # nose, cheekbones, teeth
              '.kgggggg',
              'kggggggg',
              'kggkkkgg',
              'kgkkkkkg',
              'kgkkkkgg',
              '.kgggggk',
              '..kgggkk',
              '..kkgkgk',
              '..kgkgkg',
              '...kkkkk']},
}
PICKUP_ART_COLOUR = {'k': 0x0F, 'b': 0x11, 'g': 0x27}


def pickup_art(pid, bw, bh):
    """img dict for a hand-drawn pickup: the widest variant that fits the bw x bh box"""
    art = PICKUP_ART[pid]
    rows = art[max(w for w in art if w <= bw and len(art[w]) <= bh)]
    if pid in PICKUP_SYMMETRIC:
        rows = [r + r[::-1] for r in rows]
    h, w = len(rows), len(rows[0])
    rgb = np.zeros((h, w, 3))
    alpha = np.zeros((h, w), bool)
    for y, r in enumerate(rows):
        assert len(r) == w, f'pickup art {pid}: row {y} is {len(r)} px, not {w}'
        for x, ch in enumerate(r):
            if ch != '.':
                alpha[y, x] = True
                rgb[y, x] = nes.NES[PICKUP_ART_COLOUR[ch]]
    ink = np.array([[ch == 'k' for ch in r] for r in rows])
    return dict(rgb=rgb, alpha=alpha, outline=ink)

PROJECTILES = [  # (key, label)
    ('rocket', 'Rocket'), ('plasma_bolt', 'Plasma bolt'), ('needle', 'Needle'), ('frag', 'Frag grenade'),
    ('plasma_grenade', 'Plasma grenade'), ('fuel_rod', 'Fuel rod blob'), ('flame', 'Flame puff'),
    ('flame_1', 'Flame puff (medium)'), ('flame_2', 'Flame puff (large)'), ('plasma_grenade_b', 'Plasma grenade (flicker)'),
    ('stuck_glow', 'Stuck plasma grenade glow'),
]

RETICLE_TAG = r'ui\hud\bitmaps\combined\hud_reticles'
# weapon id -> hud_reticles sequence, read from each weapon's weapon_hud_interface crosshair in
# dangercanyon (PC); sniper uses hud_reticles_scope sequence 0 (its unzoomed reticle)
FX_CELLS = 30                # FX page cells 30 and 31 are the motion-tracker blip dots written by tools/build_chr.py
RETICLE_SEQ = {0: 0, 1: 8, 2: None, 3: 9, 4: 10, 5: 3, 6: 4, 7: 6, 8: 10, 9: 15}


def object_render(mapname, model, basis, overrides=None, fov=6.0, size=512):
    def go():
        ctx = cache(mapname)
        m = R.Model(ctx, model, overrides=overrides)
        parts, _ = m.static(1)
        rgba, _ = render_parts(parts, basis, size, fov)
        return dict(rgba=u8(rgba))
    return cached(['obj3', mapname, model, basis.tolist(), repr(overrides), fov, size], go)['rgba'].astype(np.float64)


def bitmap_sprite(mapname, tag, seq, sprite=0):
    ctx = cache(mapname)
    t = ctx.tag('bitm', tag)
    first, count, sprites = ctx.sequences(t)[seq]
    if sprites:
        bi, l, r, top, bot = sprites[min(sprite, len(sprites)-1)]
    else:
        bi, l, r, top, bot = first+sprite, 0, 1, 0, 1
    im = ctx.image(t, bi, target=4096)
    w, h = im.size
    return im.crop((int(l*w), int(top*h), int(math.ceil(r*w)), int(math.ceil(bot*h))))


def additive_to_rgba(im, tint=None, gain=1.0):
    """additive particle bitmap (black = transparent) -> RGBA with brightness as alpha"""
    a = np.asarray(im.convert('RGBA'), dtype=np.float64)
    rgb = a[..., :3]
    if tint is not None:
        rgb = rgb.max(axis=-1, keepdims=True)*np.array(tint)
    lum = rgb.max(axis=-1)
    k = gain*255/max(lum.max(), 1)
    return np.dstack((np.clip(rgb*k, 0, 255), np.clip(lum*k, 0, 255)))


FIRE_TINT = (1.0, 0.62, 0.18)   # the fire-cloud particle bitmaps are greyscale; Halo tints them at run time


def glow_blob(w, h, core, edge):
    yy, xx = np.mgrid[0:h*8, 0:w*8]
    d = np.hypot((xx-(w*8-1)/2)/(w*4), (yy-(h*8-1)/2)/(h*4))
    a = np.clip(1.15-d, 0, 1)
    t = np.clip(1-d*1.6, 0, 1)[..., None]
    rgb = np.array(edge)*(1-t)+np.array(core)*t
    return np.dstack((rgb*255, a*255))


def symmetrise(img):
    """left half mirrored onto the right half (exact), so the right cells dedupe by h-flip"""
    out = {k: v.copy() for k, v in img.items()}
    w = img['alpha'].shape[1]
    for k in ('rgb', 'alpha', 'outline'):
        out[k][:, w-w//2:] = out[k][:, :w//2][:, ::-1]
    return out


# 3/4 views from above: long guns lie muzzle-right, pistols/grenades turned a little more
PICKUP_VIEW_LONG = look_basis((0.18, 1, -0.55))
PICKUP_VIEW = look_basis((0.5, 1, -0.6))
SKULL_VIEW = look_basis((-1.0, 0.35, -0.25))   # the skull seen from the front, slightly above (eye sockets visible)
# the PC flamethrower world model's default node pose holds it tilted; level it in 2D (degrees)
PICKUP_ROTATE = {8: -64}   # 3/4 view from above, muzzle to the right


def flag_icon(rgba, bw, bh):
    """CTF flag on its stand (CE look at 16 px): the pole from the model, a waving banner (the
    cloth is simulated separately in Halo) in the team colour with a gold band, and the base
    plate (SP2 red; the engine sets attr 3 for the blue team)"""
    pole, _ = fit_image(rgba, 4, bh-2, sat=1.0, gamma=0.8)
    h, w = pole['alpha'].shape
    H_, W_ = bh, bw
    a = np.zeros((H_, W_), bool)
    rgb = np.zeros((H_, W_, 3))
    px = 3
    a[:h, px:px+w] = pole['alpha'] & ~pole['outline']
    rgb[:h, px:px+w] = pole['rgb']
    # banner: hangs from the top of the pole, wavy trailing edge
    bw_ = W_-(px+w)-1
    for y in range(1, int(H_*0.55)):
        f = (y-1)/max(1, int(H_*0.55)-2)
        length = bw_-(1 if (y % 3 == 0) else 0)-(2 if f > 0.8 else 0)
        for x in range(px+w, px+w+length):
            a[y, x] = True
            rgb[y, x] = nes.NES[0x16]
    for y in range(int(H_*0.22), int(H_*0.22)+2):          # gold band
        rgb[y, px+w:px+w+bw_-1][a[y, px+w:px+w+bw_-1]] = nes.NES[0x27]
    # base plate
    a[H_-2:H_, 1:W_-1] = True
    rgb[H_-2:H_, 1:W_-1] = nes.NES[0x16]*0.55
    ol = outline(a)
    rgb[ol] = 0
    return dict(rgb=rgb, alpha=a | ol, outline=ol)


def pickup_image(pid, label, mapname, model, box):
    bw, bh = box
    if pid in PICKUP_ART and any(w <= bw and len(r) <= bh for w, r in PICKUP_ART[pid].items()):
        return pickup_art(pid, bw, bh)
    ov = PICKUP_OVERRIDES.get(pid)
    basis = FRONT if pid in (12, 13, 16) else SKULL_VIEW if pid == 15 else PICKUP_VIEW if pid in (1, 5, 7, 10, 11, 14) else PICKUP_VIEW_LONG
    rgba = object_render(mapname, model, basis, ov)
    if pid in PICKUP_ROTATE:
        im = Image.fromarray(np.clip(rgba, 0, 255).astype(np.uint8), 'RGBA')
        rgba = np.asarray(im.rotate(PICKUP_ROTATE[pid], Image.Resampling.BICUBIC, expand=True), dtype=np.float64)
    if pid in PICKUP_METAL_TINT:
        rgba = rgba.copy()
        rgba[..., :3] = np.clip(rgba[..., :3]*np.array(PICKUP_METAL_TINT[pid]), 0, 255)
    if pid == 16:
        img = flag_icon(rgba, bw, bh)
    else:
        img, _ = fit_image(rgba, bw, bh, sat=1.6, gamma=0.55)
    img = even_width(img)
    if pid in PICKUP_SYMMETRIC:
        img = pad_to(img, 16, img['alpha'].shape[0])
        img = symmetrise(img)
    return img


def build_pickups(palettes):
    """R3 page: 17 world pickups in SP2/SP3. Preferred boxes first; if the 32 cells overflow,
    items are demoted to their fallback box in PICKUP_DEMOTE_ORDER (deterministic)."""
    demoted = []
    while True:
        bank = nes.CellBank(10**6)
        table, info = {}, []
        for pid, label, mapname, model, pref, fallback in PICKUPS:
            box = fallback if pid in demoted else pref
            img = pickup_image(pid, label, mapname, model, box)
            h, w = img['alpha'].shape
            cells = cut_cells(img, -w//2, -h, pad_below=0)
            table[pid] = place(bank, 3, cells, palettes, (2, 3), 0.0)   # no dither: keeps mirrored halves identical
            info.append(dict(id=pid, label=label, source=f'{mapname}: mode {model}' + (' (flat colour: transparent powerup shader not baked)' if pid in (12, 13) else ''),
                             size=[w, h], sprites=len(table[pid]), box=list(box)))
        if len(bank.cells) <= 32:
            break
        nxt = [p for p in PICKUP_DEMOTE_ORDER if p not in demoted]
        assert nxt, 'pickup page overflows even with every item at its fallback box'
        demoted.append(nxt[0])
    bank.capacity = 32
    return bank, table, info, demoted


def reticle_image(seq):
    """16x16 index image: 2 = reticle line (SP1 colour 2 = the light colour; SP2 colour 2 = red), 1 = black outline"""
    if seq is None:
        src = bitmap_sprite('dangercanyon', r'ui\hud\bitmaps\sniper\hud_reticles_scope', 0)
        name = r'dangercanyon: ui\hud\bitmaps\sniper\hud_reticles_scope seq 0'
    else:
        src = bitmap_sprite('dangercanyon', RETICLE_TAG, seq)
        name = f'dangercanyon: {RETICLE_TAG} seq {seq}'
    a = np.asarray(src.convert('RGBA'), dtype=np.float64)
    alpha = np.minimum(a[..., 3], a[..., :3].max(-1)) if a[..., 3].min() < 250 else a[..., :3].max(-1)
    x0, y0, x1, y1 = bbox(alpha, 40)
    alpha = alpha[y0:y1, x0:x1]
    hh, ww = alpha.shape
    side = 13 if seq not in (8, None) else 9
    sc = min(side/ww, side/hh, 1.0)
    ow, oh = max(1, round(ww*sc)), max(1, round(hh*sc))
    small = np.zeros((oh, ow))
    for y in range(oh):          # max-pool downscale keeps thin reticle lines
        for x in range(ow):
            small[y, x] = alpha[int(y/sc):max(int(y/sc)+1, int((y+1)/sc)), int(x/sc):max(int(x/sc)+1, int((x+1)/sc))].max()
    m = small > 90
    img_a = np.zeros((16, 16), bool)
    oy, ox = (16-oh)//2, (16-ow)//2
    img_a[oy:oy+oh, ox:ox+ow] = m
    img_a[:, 8:] = img_a[:, :8][:, ::-1]      # h-symmetric: right cell = left cell flipped
    ol = outline(img_a)
    # lines thicker than 1 px get a black core: the coloured pixels are the ring of the line and
    # every one of them touches black on both sides, so the red variant still reads over red
    # armour (SP2 colour 2 is also the red team's dark colour)
    inner = img_a.copy()
    inner[1:, :] &= img_a[:-1, :]
    inner[:-1, :] &= img_a[1:, :]
    inner[:, 1:] &= img_a[:, :-1]
    inner[:, :-1] &= img_a[:, 1:]
    idx = np.where(img_a & ~inner, 2, np.where(ol | inner, 1, 0)).astype(np.uint8)
    return idx, name


def flame_puff_image(kind):
    """Source flame tongues, not circular procedural billows; <=2 cells each."""
    ctx = cache('dangercanyon')
    path = r'effects\particles\flash\bitmaps\burning flame'
    tag = ctx.tag('bitm', path)
    first, count, sprites = ctx.sequences(tag)[0]
    frame = min(kind * 2, max(0, len(sprites)-1))
    im = bitmap_sprite('dangercanyon', path, 0, frame).transpose(Image.Transpose.ROTATE_90)
    width = 8 if kind < 2 else 16
    img, _ = fit_image(additive_to_rgba(im, tint=FIRE_TINT), width, 16,
                       sat=1.3, gamma=0.8, alpha_thr=25)
    return even_width(img), f'dangercanyon: bitm {path} seq 0 sprite {frame}'


def build_fx(palettes):
    """R5 page: reticles (per weapon, attr palette 1 = the weapon's SP1), projectiles, world
    flame puffs, world grenades (+ plasma flicker / stuck glow), muzzle flash, explosion."""
    bank = nes.CellBank(FX_CELLS)
    info = []
    reticles, reticles_red = {}, {}
    for wid, seq in RETICLE_SEQ.items():
        idx, name = reticle_image(seq)
        reticles[wid] = place_indexed(bank, 5, idx, -8, -8, 1)
        # red "target in range" variant: the same tiles (lines in colour 2) under SP2 (colour 2 = $16)
        reticles_red[wid] = place_indexed(bank, 5, idx, -8, -8, 2)
        info.append(dict(item=f'Reticle: {WEAPONS[wid]["label"]}', source=name, size=[16, 16], sprites=len(reticles[wid])))
    proj = {}

    def put(key, label, img, src, dither=0.12, pals=(2, 3)):
        img = even_width(img)
        h, w = img['alpha'].shape
        proj[key] = place(bank, 5, cut_cells(img, -w//2, -(h//2)), palettes, pals, dither)
        info.append(dict(item=label, source=src, size=[w, h], sprites=len(proj[key])))
    for key, label in PROJECTILES:
        if key == 'rocket':
            m = r'weapons\rocket launcher\projectile\projectile'
            put(key, label, fit_image(object_render('beavercreek', m, SIDE), 14, 7, sat=1.2, gamma=0.7)[0], 'beavercreek: mode '+m)
        elif key == 'needle':
            m = r'weapons\needler\projectile\projectile'
            put(key, label, fit_image(object_render('beavercreek', m, SIDE, {'': dict(color=(1.0, 0.45, 0.9), lit=True)}), 8, 5)[0], 'beavercreek: mode '+m+' (flat pink: crystal shader not baked)')
        elif key == 'frag':
            m = r'weapons\frag grenade\frag grenade'
            put(key, label, fit_image(object_render('beavercreek', m, SIDE), 6, 7, sat=1.2, gamma=0.7)[0], 'beavercreek: mode '+m)
        elif key == 'plasma_grenade':
            m = r'weapons\plasma grenade\plasma grenade'
            put(key, label, fit_image(object_render('beavercreek', m, SIDE), 7, 7, sat=1.5, gamma=0.7)[0], 'beavercreek: mode '+m, pals=(3,))
        elif key == 'fuel_rod':
            path = r'effects\particles\energy\bitmaps\cloud c fire'
            im = bitmap_sprite('dangercanyon', path, 0, 0)
            img, _ = fit_image(additive_to_rgba(im), 8, 8, alpha_thr=55)
            idx = np.where(img['alpha'], 3, 0).astype(np.uint8)
            h, w = idx.shape
            proj[key] = place_indexed(bank, 5, idx, -w//2, -h//2, 1)
            info.append(dict(item=label, source='dangercanyon: bitm '+path+' seq 0 sprite 0; reserved SP1 green', size=[w,h], sprites=len(proj[key])))
        elif key == 'plasma_bolt':
            put(key, label, fit_image(glow_blob(8, 5, (0.9, 0.95, 1.0), (0.1, 0.35, 0.9)), 8, 6, sat=1.0, gamma=1.0, lohi=(0, 255))[0],
                'procedural glow (in Halo plasma bolts are light/contrail effects)', pals=(3,))
        elif key == 'flame':
            img, src = flame_puff_image(0)
            put(key, label, img, src, pals=(2,))
        elif key == 'flame_1':
            img, src = flame_puff_image(1)
            put(key, label, img, src, 0.0, pals=(2,))
        elif key == 'flame_2':
            img, src = flame_puff_image(2)
            put(key, label, img, src, 0.0, pals=(2,))
        elif key == 'plasma_grenade_b':   # armed plasma grenade flicker: brighter blue glow with a white core
            put(key, label, fit_image(glow_blob(7, 7, (1.0, 1.0, 1.0), (0.2, 0.45, 1.0)), 8, 8, sat=1.0, gamma=1.0, lohi=(0, 255))[0],
                'procedural glow (armed plasma grenade, flicker frame)', 0.0, pals=(3,))
        elif key == 'stuck_glow':          # the same glow cell drawn on a stuck victim
            put(key, label, fit_image(glow_blob(7, 7, (1.0, 1.0, 1.0), (0.2, 0.45, 1.0)), 8, 8, sat=1.0, gamma=1.0, lohi=(0, 255))[0],
                'procedural glow (shares the flicker cell)', 0.0, pals=(3,))
    im = bitmap_sprite('beavercreek', r'effects\particles\flash\bitmaps\flash h ar fp', 6)
    img, _ = fit_image(additive_to_rgba(im, gain=1.4), 8, 8, alpha_thr=60, sat=1.2, gamma=0.8)
    img = even_width(img)
    h, w = img['alpha'].shape
    muzzle = place(bank, 5, cut_cells(img, -w//2, -(h//2)), palettes, (2,), 0.0)
    info.append(dict(item='Muzzle flash (world)', source=r'beavercreek: flash h ar fp seq 6', size=[w, h], sprites=len(muzzle)))
    # One mirrored cloud supplies three sizes within the same FX CHR page.
    im = bitmap_sprite('beavercreek', r'effects\particles\flash\bitmaps\fire cloud', 0, 40)
    img, _ = fit_image(additive_to_rgba(im, tint=FIRE_TINT, gain=1.3), 48, 32,
                       alpha_thr=50, sat=1.4, gamma=0.75)
    columns = np.linspace(0, img['alpha'].shape[1]-1, 48).astype(int)
    img = {key: value[:, columns].copy() for key,value in img.items()}
    img = pad_to(img, 48, 32)
    for key in ('rgb', 'alpha', 'outline', 'ink'):
        if key in img:
            a = img[key].copy()
            a[:, 24:] = a[:, :24][:, ::-1]
            a[16:] = a[:16][::-1]
            img[key] = a
    cloud = place(bank, 5, cut_cells(img, -24, -16), palettes, (2,), 0.0)
    expl = [[(dy+8, t, a, dx) for dy,t,a,dx in cloud if dy == -16 and -8 <= dx < 8],
            [e for e in cloud if -16 <= e[3] < 16], cloud]
    for n, (w,h) in enumerate(((16,16),(32,32),(48,32))):
        info.append(dict(item=f'Explosion frame {n}', source='beavercreek: fire cloud seq 0 sprite 40 (mirrored cloud)',
                         size=[w,h], sprites=len(expl[n])))
    # Reuse the same original fire-cloud alpha for a green fuel-rod impact.
    # The compact source-flame tiers leave room for these three shared cells.
    def green(entries):
        out = []
        for dy, tile, attr, dx in entries:
            cell = bank.cells[((tile & 0xFE)-192)//2]
            cell = np.where(cell >= 2, 3, cell).astype(np.uint8)
            index, flips = bank.add(cell)
            out.append((dy, nes.oam_tile(5,index), ((attr ^ flips) & 0xC0) | 1, dx))
        return out
    fuel_expl = [green(expl[0]), green(expl[1])]
    fuel_expl.append(fuel_expl[1])
    assert len(bank.cells) <= 32, len(bank.cells)
    assert len(bank.cells) <= FX_CELLS, f'FX page: {len(bank.cells)} cells, only {FX_CELLS} (cells 30/31 are the motion-tracker blips)'
    return bank, dict(reticles=reticles, reticles_red=reticles_red, projectiles=proj, muzzle=muzzle, explosion=expl, fuel_explosion=fuel_expl), info


# --------------------------------------------------------------------------- first person (final)

ALT_KIND_IDS = {'reload': 0, 'overheat': 1, 'pump': 2, 'recoil': 3}
WEAPON_COLS = ('idle', 'fire', 'alt', 'fire2')     # weapon_frame_table columns


def build_first_person():
    """weapons (idle / fire / fire2 / alt / melee), grenade throws, objective items (flag / skull
    carry); per view ONE scale: the largest at which the shared poses fit solid"""
    weapons, grenades, objectives = [], [], []

    def line(label, views):
        print(f'{label:16s} ' + '  '.join(f'{vn}: x{views[vn]["k"]:.2f} ' + ' '.join(
            f'{p}={len(r["bank"].cells)}c/{len(r["ent"])}s/{int(line_counts(r["ent"], VIEWS[vn]).max())}l' + (f'/f{r["flick"][0]}+{r["flick"][1]}' if any(r['flick']) else '') + (f'/drop{sum(r["dropped"].values())}' if any(r['dropped'].values()) else '')
            for p, r in views[vn]['placed'].items()) for vn in VIEW_ORDER), flush=True)
    for w in WEAPONS:
        ent = weapon_entity(w)
        views = {vn: ent.build_view(VIEWS[vn]) for vn in VIEW_ORDER}
        src = weapon_sources(w)
        info = dict(palette_names=list(w['pal']), palettes=ent.pals[:2], model=src['model'], graph=src['graph'],
                    muzzle_halo640=[(src['muzzle'][0]-SINGLE_X0)/2, src['muzzle'][1]/2])
        weapons.append(dict(w=w, ent=ent, info=info, views=views))
        line(w['label'], views)
    for gkey, glabel, gmodel, gov in GRENADES:
        ent = grenade_entity(gkey)
        views = {vn: ent.build_view(VIEWS[vn]) for vn in VIEW_ORDER}
        grenades.append(dict(key=gkey, label=glabel, ent=ent, views=views))
        line(glabel, views)
    for o in OBJECTIVES:
        ent = weapon_entity(o)
        views = {vn: ent.build_view(VIEWS[vn]) for vn in VIEW_ORDER}
        objectives.append(dict(key=o['key'], label=o['label'], w=o, ent=ent, views=views))
        line(o['label'], views)
    return weapons, grenades, objectives


# --------------------------------------------------------------------------- output writers

def asm_meta(label, ent):
    lines = [f'{label}:', f'    .byte {len(ent)}']
    for dy, t, a, dx in ent:
        lines.append(f'    .byte ${dy & 0xFF:02X}, ${t:02X}, ${a:02X}, ${dx & 0xFF:02X}   ; dy {dy:+d} dx {dx:+d}')
    return lines


def frame_extent(ent, cells):
    m = np.zeros((512, 512), bool)
    for dy, tile, attr, dx in ent:
        c = cells[(tile & 0xFE)//2]
        m[256+dy:272+dy, 256+dx:264+dx] |= c > 0
    ys, xs = np.nonzero(m)
    return (int(xs.max()-xs.min()+1), int(ys.max()-ys.min()+1)) if len(xs) else (0, 0)


def fp_label(vn, kind, key, pose):
    """metasprite label: wpn_/wpns_ (weapon frames), mel_/mels_ (melee), gren_/grens_ (throws),
    obj_/objs_ (flag / skull carry)"""
    s = '' if vn == 'single' else 's'
    if kind == 'weapon':
        return f'wpn{s}_{key}_{pose}'
    if kind == 'melee':
        return f'mel{s}_{key}'
    if kind == 'objective':
        return f'obj{s}_{key}_{pose}'
    return f'gren{s}_{key}_{pose}'


OBJECTIVE_COLS = ('idle', 'fire')


def fp_frame_list():
    """every first-person frame: (view, kind, key, pose, preview name, label); the page order"""
    out = []
    for vn in VIEW_ORDER:
        sfx = VIEWS[vn]['suffix']
        for w in WEAPONS:
            for pose in WEAPON_COLS:
                out.append((vn, 'weapon', w['key'], pose, f'weapon{w["id"]}_{w["key"]}_{pose}{sfx}', fp_label(vn, 'weapon', w['key'], pose)))
        for w in WEAPONS:
            out.append((vn, 'melee', w['key'], 'melee', f'weapon{w["id"]}_{w["key"]}_melee{sfx}', fp_label(vn, 'melee', w['key'], 'melee')))
        for gkey, *_ in GRENADES:
            for i in range(3):
                out.append((vn, 'grenade', gkey, f'throw{i}', f'grenade_{gkey}_throw{i}{sfx}', fp_label(vn, 'grenade', gkey, f'throw{i}')))
        for o in OBJECTIVES:
            for pose in OBJECTIVE_COLS:
                out.append((vn, 'objective', o['key'], pose, f'objective_{o["key"]}_{pose}{sfx}', fp_label(vn, 'objective', o['key'], pose)))
    return out


def write_outputs(weapons, grenades, objectives, abank, atable, pbank, ptable, fbank, fx, palettes, bgun=None):
    ASSETS = ROOT/'assets/gen'
    SRC = ROOT/'src/gen'
    ASSETS.mkdir(parents=True, exist_ok=True)
    SRC.mkdir(parents=True, exist_ok=True)
    nw = len(weapons)
    bywk = {wd['w']['key']: wd for wd in weapons}
    byg = {g['key']: g for g in grenades}
    byo = {o['key']: o for o in objectives}

    def placed(vn, kind, key, pose):
        if kind == 'grenade':
            return byg[key]['views'][vn]['placed'][pose]
        if kind == 'objective':
            return byo[key]['views'][vn]['placed'][pose]
        return bywk[key]['views'][vn]['placed']['melee' if kind == 'melee' else pose]
    chr_data = b''
    page_of = {}
    for vn, kind, key, pose, name, label in fp_frame_list():
        r = placed(vn, kind, key, pose)
        page_of[label] = len(chr_data)//1024
        chr_data += r['bank'].chr(VIEWS[vn]['pages'])
    first_other = len(chr_data)//1024
    chr_data += pbank.chr(1)+abank.chr(1)+fbank.chr(1)
    (ASSETS/'chr_sprites.bin').write_bytes(chr_data)
    npages = len(chr_data)//1024
    assert npages <= 192, npages
    ext = {}
    for vn in VIEW_ORDER:
        ex = [frame_extent(r['ent'], r['bank'].cells) for v2, kind, key, pose, name, label in fp_frame_list() if v2 == vn for r in [placed(vn, kind, key, pose)]]
        ext[vn] = [max(e[0] for e in ex), max(e[1] for e in ex)]
    V = VIEWS
    inc = ['; Generated by tools/assets/build_sprites.py -- do not edit. Private retail-derived data.',
           '; 1 KB CHR-ROM page numbers. assets/gen/chr_sprites.bin must be placed at page',
           '; SPRITE_CHR_BASE of CHR-ROM; define SPRITE_CHR_BASE before including to move it.',
           '.ifndef SPRITE_CHR_BASE', 'SPRITE_CHR_BASE = 192', '.endif',
           f'SPRITE_CHR_PAGES = {npages}',
           '; First-person frames: one CHR chunk per frame, page numbers (relative to SPRITE_CHR_BASE)',
           '; in weapon_frame_pages / melee_frame_pages / grenade_frame_pages / objective_frame_pages',
           '; (single view) and the *_split tables (split view). Single-view chunks are 2 KB: map R2 =',
           '; page, R3 = page + 1 (tiles (2c)|1, c < 64); split-view chunks are 1 KB in R2 (c < 32).',
           f'WEAPON_BASE_PAGE = SPRITE_CHR_BASE + {page_of[fp_label("single", "weapon", WEAPONS[0]["key"], "idle")]}',
           f'WEAPON_SPLIT_BASE_PAGE = SPRITE_CHR_BASE + {page_of[fp_label("split", "weapon", WEAPONS[0]["key"], "idle")]}',
           f'MELEE_BASE_PAGE = SPRITE_CHR_BASE + {page_of[fp_label("single", "melee", WEAPONS[0]["key"], "melee")]}',
           f'MELEE_SPLIT_BASE_PAGE = SPRITE_CHR_BASE + {page_of[fp_label("split", "melee", WEAPONS[0]["key"], "melee")]}',
           f'GRENADE_BASE_PAGE = SPRITE_CHR_BASE + {page_of[fp_label("single", "grenade", GRENADES[0][0], "throw0")]}',
           f'GRENADE_SPLIT_BASE_PAGE = SPRITE_CHR_BASE + {page_of[fp_label("split", "grenade", GRENADES[0][0], "throw0")]}',
           f'OBJECTIVE_BASE_PAGE = SPRITE_CHR_BASE + {page_of[fp_label("single", "objective", OBJECTIVES[0]["key"], "idle")]}',
           f'OBJECTIVE_SPLIT_BASE_PAGE = SPRITE_CHR_BASE + {page_of[fp_label("split", "objective", OBJECTIVES[0]["key"], "idle")]}',
           f'WEAPON_FP_COUNT = {nw}',
           f'WEAPON_FRAMES = {len(WEAPON_COLS)}                  ; columns of weapon_frame_table[_split]: idle, fire, alt, fire2',
           f'FP_SINGLE_PAGES = {V["single"]["pages"]}                 ; CHR pages per single-view frame (R2, R3)',
           f'FP_SPLIT_PAGES = {V["split"]["pages"]}',
           f'PICKUP_PAGE = SPRITE_CHR_BASE + {first_other}       ; R3 ($1400): world pickup icons, item ids 0-16 (SP2/SP3)',
           f'ACTOR_PAGE = SPRITE_CHR_BASE + {first_other+1}        ; R4 ($1800): Spartans (SP2 red / SP3 blue)',
           f'FX_PAGE = SPRITE_CHR_BASE + {first_other+2}           ; R5 ($1C00): reticles, projectiles, flame puffs, grenades, muzzle flash, explosion',
           f'FP_VIEW_W = {VIEW_W}                     ; view width the first-person dx values assume (dx 0 = centre column)',
           f'FP_VIEW_H = {V["single"]["h"]}                     ; single view height (screen y 32-191; dy 0 = first row below the view)',
           f'FP_SPLIT_VIEW_H = {V["split"]["h"]}                ; split view height',
           f'FP_FRAME_W = {ext["single"][0]}                    ; largest opaque extent of a single-view frame',
           f'FP_FRAME_H = {ext["single"][1]}',
           f'FP_SPLIT_FRAME_W = {ext["split"][0]}              ; largest opaque extent of a split-view frame',
           f'FP_SPLIT_FRAME_H = {ext["split"][1]}',
           f'FP_MAX_PER_LINE = {MAX_PER_LINE}                 ; sprites on one scanline (solid + one flicker group; the gun takes the first OAM slots)',
           f'FP_MAX_SPRITES = {V["single"]["cells"]}                 ; OAM entries per single-view idle / fire / fire2 frame',
           f'FP_SPLIT_MAX_SPRITES = {V["split"]["cells"]}           ; OAM entries per split-view idle / fire / fire2 frame',
           f'FP_MAX_SPRITES_TRANSIENT = {V["single"]["cells_transient"]}       ; OAM entries per single-view alt / melee / throw / objective-swing frame (cells <= {V["single"]["bank"]})',
           f'FP_SPLIT_MAX_SPRITES_TRANSIENT = {V["split"]["cells_transient"]} ; OAM entries per split-view transient frame (cells <= {V["split"]["bank"]})',
           f'FP_R3_TOP_MIN = {R3_TOP_MIN & 0xFF}                ; single view: cells 32-63 (R3) only from dy {R3_TOP_MIN} down; *_r3_top = $7F when a frame has no R3 cells',
           '; Flicker groups: each metasprite is [solid][group A][group B]; *_flick gives (count A, count B)',
           '; per frame ((0,0) = none). Hide group A on even NES frames and group B on odd ones: solid + A',
           '; and solid + B each stay within FP_MAX_PER_LINE on every scanline. Idle / fire / fire2 never flicker.',
           '', '; columns of weapon_frame_table[_split] (2 bytes each) / weapon_frame_pages[_split] (1 byte each)',
           'WFRAME_IDLE = 0', 'WFRAME_FIRE = 1', 'WFRAME_ALT = 2', 'WFRAME_FIRE2 = 3',
           '; weapon_alt_kind values', 'WALT_RELOAD = 0', 'WALT_OVERHEAT = 1', 'WALT_PUMP = 2', 'WALT_RECOIL = 3',
           '; grenade_frame_table[_split]: 2 types (GRENADE_FRAG, GRENADE_PLASMA) x 3 words (wind-up, throw, follow-through)',
           'GRENADE_FRAG = 0', 'GRENADE_PLASMA = 1', 'GRENADE_FRAMES = 3',
           '; objective_frame_table[_split]: 2 items (OBJ_FLAG, OBJ_SKULL) x 2 words (idle, fire = melee swing)',
           'OBJ_FLAG = 0', 'OBJ_SKULL = 1', 'OBJECTIVE_FRAMES = 2',
           '', '; actor_frame_table: ACTOR_SIZE_COUNT rows (heights in actor_heights) x 3 words',
           f'ACTOR_SIZE_COUNT = {len(ACTOR_SIZES)}', 'AFRAME_WALK0 = 0', 'AFRAME_WALK1 = 1', 'AFRAME_DEAD = 2',
           '', '; projectile_table ids']
    inc += [f'PROJ_{k.upper()} = {i}' for i, (k, _) in enumerate(PROJECTILES)]
    inc += [f'PROJ_COUNT = {len(PROJECTILES)}', f'EXPLOSION_FRAMES = {len(fx["explosion"])}', f'PICKUP_COUNT = {len(PICKUPS)}',
            'RETICLE_COUNT = 10', 'FLAME_PUFF_FRAMES = 3', '',
            '.global sprite_palettes, weapon_palettes, grenade_palettes, objective_palettes, weapon_frame_table, weapon_frame_pages, weapon_alt_kind, weapon_cells_used',
            '.global weapon_frame_table_split, weapon_frame_pages_split, weapon_cells_used_split',
            '.global weapon_r3_top, melee_r3_top, grenade_r3_top, objective_r3_top',
            '.global weapon_flick, weapon_flick_split, melee_flick, melee_flick_split, grenade_flick, grenade_flick_split, objective_flick, objective_flick_split',
            '.global melee_frame_table, melee_frame_pages, melee_cells_used, melee_frame_table_split, melee_frame_pages_split, melee_cells_used_split',
            '.global grenade_frame_table, grenade_frame_pages, grenade_cells_used, grenade_frame_table_split, grenade_frame_pages_split, grenade_cells_used_split',
            '.global objective_frame_table, objective_frame_pages, objective_cells_used, objective_frame_table_split, objective_frame_pages_split, objective_cells_used_split',
            '.global actor_frame_table, actor_heights, pickup_table, projectile_table, flame_puff_table, grenade_world_table',
            '.global fuel_explosion_table, explosion_table, muzzle_flash_world, reticle_table, reticle_red_table']
    if bgun and bgun.get('page'):
        inc.insert(-1, 'BODY_GUN_ROWS = 2                  ; body_gun_N: the 28 px dead body (ACTOR_PAGE, R4) + its weapon pickup one sprite row above (PICKUP_PAGE, R3): dy -32..-1')
        inc[-1] += ', body_gun_table'
    (SRC/'sprites.inc').write_text('\n'.join(inc)+'\n')
    L = ['; Generated by tools/assets/build_sprites.py -- do not edit. Private retail-derived data.',
         '; Metasprite format (docs/CONTRACTS.md): .byte count, then count x (dy, tile, attr, dx);',
         '; dy/dx are signed bytes. Tiles are 8x16 OAM tile bytes (odd = $1000 table).',
         '; First-person anchor: bottom-centre of the view (dy 0 = first row below the view).',
         '; Actor/pickup anchor: feet / bottom centre. Projectile/fx/reticle anchor: centre.',
         '; Entries are listed front-to-back: give earlier entries lower OAM slots (decal / glow overlays,',
         '; then gun body cells, then muzzle flash / effect cells); flicker groups A and B come last.',
         '; OAM Y is the sprite top minus 1 (the PPU draws sprites one line late): the engine adds that.',
         '.include "sprites.inc"', '', '.segment "RODATA"', '',
         '; 16 bytes -> $3F10: SP0 SP1 fallback weapon palettes (load weapon_palettes instead when a',
         '; weapon is held), SP2 red team / fire, SP3 blue team / plasma (actors, pickups, projectiles, fx)',
         'sprite_palettes:']
    for p in palettes:
        L.append('    .byte $0F, ' + ', '.join(f'${u:02X}' for u in p))
    L += ['', '; per weapon id 0-9: 8 bytes -> $3F10: SP0 (gun body), SP1 (hands / glow / flash core; its',
          '; stored ($0F, light, dark): its colour 2 is the light colour = the reticle colour). Effect cells may also use SP2 / SP3.', 'weapon_palettes:']
    for wd in weapons:
        w, info = wd['w'], wd['info']
        L.append('    .byte ' + ', '.join('$0F, ' + ', '.join(f'${u:02X}' for u in p) for p in info['palettes']) + f'   ; {w["id"]} {w["label"]}: {info["palette_names"][0]} / {info["palette_names"][1]}')
    L += ['', '; grenade throw frames: SP0 olive (hands), SP1 blue (plasma glow); load while throwing', 'grenade_palettes:']
    for g in grenades:
        L.append('    .byte ' + ', '.join('$0F, ' + ', '.join(f'${u:02X}' for u in p) for p in g['ent'].pals[:2]) + f'   ; {g["label"]}')
    L += ['', '; objective carry frames (flag, skull): SP0 pole / bone, SP1 hands; the flag cloth is SP2 (set attr 3 for blue)', 'objective_palettes:']
    for o in objectives:
        L.append('    .byte ' + ', '.join('$0F, ' + ', '.join(f'${u:02X}' for u in p) for p in o['ent'].pals[:2]) + f'   ; {o["label"]}')

    def flick_bytes(r):
        return f'{r["flick"][0]}, {r["flick"][1]}'
    for vn in VIEW_ORDER:
        sfx = VIEWS[vn]['suffix']
        single = vn == 'single'
        L += ['', f'; {vn} view ({VIEWS[vn]["w"]}x{VIEWS[vn]["h"]}), per weapon id 0-9: .word idle, fire, alt, fire2', f'weapon_frame_table{sfx}:']
        for wd in weapons:
            w = wd['w']
            L.append('    .word ' + ', '.join(fp_label(vn, 'weapon', w['key'], pose) for pose in WEAPON_COLS) + f'   ; {w["id"]} {w["label"]}')
        L += ['', f'; {vn} view, per weapon id 0-9: .byte idle, fire, alt, fire2 CHR page (relative to SPRITE_CHR_BASE)', f'weapon_frame_pages{sfx}:']
        for wd in weapons:
            w = wd['w']
            L.append('    .byte ' + ', '.join(str(page_of[fp_label(vn, 'weapon', w['key'], pose)]) for pose in WEAPON_COLS) + f'   ; {w["id"]} {w["label"]}')
        if single:
            L += ['', '; per weapon: what the alt frame shows (WALT_*)', 'weapon_alt_kind:',
                  '    .byte ' + ', '.join(str(ALT_KIND_IDS[wd['w']['alt_kind']]) for wd in weapons)]
        L += [f'; {vn} view, per weapon x frame (idle, fire, alt, fire2): 8x16 cells used in that frame\'s CHR chunk', f'weapon_cells_used{sfx}:']
        for wd in weapons:
            L.append('    .byte ' + ', '.join(str(len(wd['views'][vn]['placed'][pose]['bank'].cells)) for pose in WEAPON_COLS) + f'   ; {wd["w"]["id"]} {wd["w"]["label"]}')
        if single:
            L += ['; single view, per weapon x frame (idle, fire, alt, fire2): smallest dy of the sprites using R3 cells',
                  '; (32-63); $7F = the frame uses cells 0-31 only. R3 may be switched to page + 1 from this row down.', 'weapon_r3_top:']
            for wd in weapons:
                L.append('    .byte ' + ', '.join(f'${r3_top_of(wd["views"][vn]["placed"][pose]["ent"]) & 0xFF:02X}' for pose in WEAPON_COLS) + f'   ; {wd["w"]["id"]} {wd["w"]["label"]}')
        L += [f'; {vn} view, per weapon x frame (idle, fire, alt, fire2): flicker group sizes (count A, count B)', f'weapon_flick{sfx}:']
        for wd in weapons:
            L.append('    .byte ' + ', '.join(flick_bytes(wd['views'][vn]['placed'][pose]) for pose in WEAPON_COLS) + f'   ; {wd["w"]["id"]} {wd["w"]["label"]}')
        L += ['', f'; {vn} view, per weapon id 0-9: melee swing frame', f'melee_frame_table{sfx}:']
        for wd in weapons:
            L.append(f'    .word {fp_label(vn, "melee", wd["w"]["key"], "melee")}   ; {wd["w"]["id"]} {wd["w"]["label"]}')
        L += [f'melee_frame_pages{sfx}:', '    .byte ' + ', '.join(str(page_of[fp_label(vn, 'melee', wd['w']['key'], 'melee')]) for wd in weapons),
              f'melee_cells_used{sfx}:', '    .byte ' + ', '.join(str(len(wd['views'][vn]['placed']['melee']['bank'].cells)) for wd in weapons)]
        if single:
            L += ['melee_r3_top:', '    .byte ' + ', '.join(f'${r3_top_of(wd["views"][vn]["placed"]["melee"]["ent"]) & 0xFF:02X}' for wd in weapons)]
        L += [f'melee_flick{sfx}:', '    .byte ' + ', '.join(flick_bytes(wd['views'][vn]['placed']['melee']) for wd in weapons)]
        L += ['', f'; {vn} view, grenade throws: frag (3 words), plasma (3 words): wind-up, throw, follow-through', f'grenade_frame_table{sfx}:']
        for g in grenades:
            L.append('    .word ' + ', '.join(fp_label(vn, 'grenade', g['key'], f'throw{i}') for i in range(3)) + f'   ; {g["label"]}')
        L += [f'grenade_frame_pages{sfx}:']
        for g in grenades:
            L.append('    .byte ' + ', '.join(str(page_of[fp_label(vn, 'grenade', g['key'], f'throw{i}')]) for i in range(3)) + f'   ; {g["label"]}')
        L += [f'grenade_cells_used{sfx}:']
        for g in grenades:
            L.append('    .byte ' + ', '.join(str(len(g['views'][vn]['placed'][f'throw{i}']['bank'].cells)) for i in range(3)) + f'   ; {g["label"]}')
        if single:
            L += ['grenade_r3_top:']
            for g in grenades:
                L.append('    .byte ' + ', '.join(f'${r3_top_of(g["views"][vn]["placed"][f"throw{i}"]["ent"]) & 0xFF:02X}' for i in range(3)) + f'   ; {g["label"]}')
        L += [f'grenade_flick{sfx}:']
        for g in grenades:
            L.append('    .byte ' + ', '.join(flick_bytes(g['views'][vn]['placed'][f'throw{i}']) for i in range(3)) + f'   ; {g["label"]}')
        L += ['', f'; {vn} view, objective carry: flag (idle, fire = melee swing), skull (idle, fire)', f'objective_frame_table{sfx}:']
        for o in objectives:
            L.append('    .word ' + ', '.join(fp_label(vn, 'objective', o['key'], pose) for pose in OBJECTIVE_COLS) + f'   ; {o["label"]}')
        L += [f'objective_frame_pages{sfx}:']
        for o in objectives:
            L.append('    .byte ' + ', '.join(str(page_of[fp_label(vn, 'objective', o['key'], pose)]) for pose in OBJECTIVE_COLS) + f'   ; {o["label"]}')
        L += [f'objective_cells_used{sfx}:']
        for o in objectives:
            L.append('    .byte ' + ', '.join(str(len(o['views'][vn]['placed'][pose]['bank'].cells)) for pose in OBJECTIVE_COLS) + f'   ; {o["label"]}')
        if single:
            L += ['objective_r3_top:']
            for o in objectives:
                L.append('    .byte ' + ', '.join(f'${r3_top_of(o["views"][vn]["placed"][pose]["ent"]) & 0xFF:02X}' for pose in OBJECTIVE_COLS) + f'   ; {o["label"]}')
        L += [f'objective_flick{sfx}:']
        for o in objectives:
            L.append('    .byte ' + ', '.join(flick_bytes(o['views'][vn]['placed'][pose]) for pose in OBJECTIVE_COLS) + f'   ; {o["label"]}')
    for vn, kind, key, pose, name, label in fp_frame_list():
        L.append('')
        L += asm_meta(label, placed(vn, kind, key, pose)['ent'])
    L += ['', '; per size row: .word walk0, walk1, dead ($0000 = no dead frame at this size)', 'actor_frame_table:']
    for size in ACTOR_SIZES:
        e = atable[size]
        L.append(f'    .word actor_{size}_walk0, actor_{size}_walk1, ' + (f'actor_{size}_dead' if 'dead' in e else '$0000') + f'   ; {size} px')
    L += ['actor_heights:', '    .byte ' + ', '.join(str(s) for s in ACTOR_SIZES)]
    for size in ACTOR_SIZES:
        for k, e in atable[size].items():
            L += asm_meta(f'actor_{size}_{k}', e)
    if bgun and bgun.get('page'):
        L += ['', '; body + dropped weapon composites per weapon id 0-9: the 28 px lying body (actor_28_dead entries, R4) with its',
              '; ground pickup (pickup_N entries, R3) one sprite row above it (dy -32..-17: no scanline shared with the body rows);',
              '; anchor feet / bottom centre, every entry attr 2 | team palette; draw only while the whole extent is above the R3 switch line', 'body_gun_table:']
        for wid in range(10):
            L.append(f'    .word body_gun_{wid}   ; {WEAPONS[wid]["label"]}')
        for wid in range(10):
            L += asm_meta(f'body_gun_{wid}', bgun['table'][wid])
    L += ['', '; per item id 0-16 (CONTRACTS.md weapon ids); tiles in R3 (PICKUP_PAGE)', 'pickup_table:']
    for pid, label, *_ in PICKUPS:
        L.append(f'    .word pickup_{pid}   ; {pid} {label}')
    for pid, *_ in PICKUPS:
        L += asm_meta(f'pickup_{pid}', ptable[pid])
    L += ['', '; per PROJ_* id; tiles in R5 (FX_PAGE)', 'projectile_table:']
    for k, label in PROJECTILES:
        L.append(f'    .word proj_{k}   ; {label}')
    L += ['; world flame stream by puff age: small core, medium tongues, large billow', 'flame_puff_table:',
          '    .word proj_flame, proj_flame_1, proj_flame_2',
          '; world grenades: frag, plasma, plasma flicker frame, stuck-glow (on the victim)', 'grenade_world_table:',
          '    .word proj_frag, proj_plasma_grenade, proj_plasma_grenade_b, proj_stuck_glow']
    for k, _ in PROJECTILES:
        L += asm_meta(f'proj_{k}', fx['projectiles'][k])
    L += ['', 'explosion_table:', '    .word ' + ', '.join(f'explosion_{i}' for i in range(len(fx['explosion'])))]
    for i, e in enumerate(fx['explosion']):
        L += asm_meta(f'explosion_{i}', e)
    L += ['', 'fuel_explosion_table:', '    .word fuel_explosion_0, fuel_explosion_1, fuel_explosion_2']
    for i, entries in enumerate(fx['fuel_explosion']):
        L += asm_meta(f'fuel_explosion_{i}', entries)
    L += [''] + asm_meta('muzzle_flash_world', fx['muzzle'])
    L += ['', '; per weapon id 0-9 (Halo CE reticle shapes); attr palette 1 = the held weapon\'s SP1', 'reticle_table:']
    for wid in range(10):
        L.append(f'    .word reticle_{wid}   ; {WEAPONS[wid]["label"]}')
    for wid in range(10):
        L += asm_meta(f'reticle_{wid}', fx['reticles'][wid])
    L += ['', '; red "target in range" reticles: the same tiles with attr palette 2 (SP2 colour 2 = $16 red)', 'reticle_red_table:']
    for wid in range(10):
        L.append(f'    .word reticle_red_{wid}   ; {WEAPONS[wid]["label"]}')
    for wid in range(10):
        L += asm_meta(f'reticle_red_{wid}', fx['reticles_red'][wid])
    (SRC/'sprites.s').write_text('\n'.join(L)+'\n')
    return npages, page_of, first_other


# --------------------------------------------------------------------------- previews
# Canvas layouts are shared with check_sprites.py (PREVIEW_CANVAS), which re-decodes the
# CHR + assembly and must reproduce every *_1x.png exactly (flicker groups drawn: both phases).

PREVIEW_BG = {'fp': 0x0C, 'fps': 0x0C, 'actor': 0x0A, 'pickup': 0x0A, 'fx': 0x0A}   # teal (used by no weapon palette) behind the weapon, ground behind the rest
PREVIEW_CANVAS = {'fp': ((VIEW_W, VIEWS['single']['h']), (VIEW_W//2, VIEWS['single']['h'])),
                  'fps': ((VIEW_W, VIEWS['split']['h']), (VIEW_W//2, VIEWS['split']['h'])),
                  'actor': ((56, 48), (28, 46)), 'pickup': ((32, 32), (16, 24)), 'fx': ((32, 32), (16, 16))}
VIEW_KIND = {'single': 'fp', 'split': 'fps'}


def preview_canvas(ent, cells_of, palettes, kind):
    size, anchor = PREVIEW_CANVAS[kind]
    return draw_meta(ent, cells_of, palettes, size, anchor, 1, bg=tuple(int(v) for v in nes.NES[PREVIEW_BG[kind]]))


def preview_list():
    """(name, label in sprites.s, kind, palette set) for every preview; shared with the checker.
    palette set: 'wN' = weapon N's SP0/SP1 + team SP2/SP3; 'gN' = grenade_palettes row N; 'oN' =
    objective_palettes row N; 'red'/'blue'/'std' = team sets."""
    out = []
    gi = {g[0]: i for i, g in enumerate(GRENADES)}
    oi = {o['key']: i for i, o in enumerate(OBJECTIVES)}
    for vn, kind, key, pose, name, label in fp_frame_list():
        if kind == 'grenade':
            out.append((name, label, VIEW_KIND[vn], f'g{gi[key]}'))
        elif kind == 'objective':
            out.append((name, label, VIEW_KIND[vn], f'o{oi[key]}'))
        else:
            wid = [w['id'] for w in WEAPONS if w['key'] == key][0]
            out.append((name, label, VIEW_KIND[vn], f'w{wid}'))
    for team in ('red', 'blue'):
        for size in ACTOR_SIZES:
            for k in ('walk0', 'walk1', 'dead'):
                if k == 'dead' and size not in ACTOR_DEAD_SIZES:
                    continue
                out.append((f'actor_{team}_{size}_{k}', f'actor_{size}_{k}', 'actor', team))
    for pid, *_ in PICKUPS:
        out.append((f'pickup{pid:02d}', f'pickup_{pid}', 'pickup', 'std'))
    if BODY_GUN_EMITTED:
        for wid in range(10):
            out.append((f'body_gun{wid}', f'body_gun_{wid}', 'actor', 'red'))
    for k, _ in PROJECTILES:
        out.append((f'proj_{k}', f'proj_{k}', 'fx', 'std'))
    for i in range(3):
        out.append((f'explosion{i}', f'explosion_{i}', 'fx', 'std'))
    out.append(('muzzle_flash_world', 'muzzle_flash_world', 'fx', 'std'))
    for wid in range(10):
        out.append((f'reticle{wid}', f'reticle_{wid}', 'fx', f'w{wid}'))
    for wid in range(10):
        out.append((f'reticle_red{wid}', f'reticle_red_{wid}', 'fx', 'std'))
    return out


def preview_palettes(palettes, weapon_palettes, team, grenade_palettes=None, objective_palettes=None):
    """palettes: global 4 (fallback SP0/SP1 + SP2/SP3); weapon_palettes: list of 10 [sp0, sp1]"""
    if team.startswith('w'):
        wp = weapon_palettes[int(team[1:])]
        return [wp[0], wp[1], palettes[2], palettes[3]]
    if team.startswith('g'):
        gp = (grenade_palettes or [[list(RAMPS[GRENADE_PALETTE[0]])[1:], sp1_order(RAMPS[GRENADE_PALETTE[1]])[1:]]]*2)[int(team[1:])]
        return [gp[0], gp[1], palettes[2], palettes[3]]
    if team.startswith('o'):
        op = (objective_palettes or [[list(RAMPS[o['pal'][0]])[1:], sp1_order(RAMPS[o['pal'][1]])[1:]] for o in OBJECTIVES])[int(team[1:])]
        return [op[0], op[1], palettes[2], palettes[3]]
    if team == 'blue':   # blue-team preview: the actor cells (attr palette 2) are shown with SP3
        return [palettes[0], palettes[1], palettes[3], palettes[3]]
    return palettes


def sheet_strips(previews, weapons, grenades, objectives, path, S=3):
    """contact / sandbox sheet: every metasprite at S x over its preview view, with names"""
    W_ = 150+3*(VIEW_W*2+6)
    sheet = Image.new('RGB', (W_, 26000), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    y = 4

    def strip(label, keys, step, scale=S):
        nonlocal y
        d.text((4, y+4), label, fill=(255, 255, 255))
        x = 150
        rowh = 0
        for key in keys:
            im = previews[key]
            if x+im.width*scale > W_:
                x = 150
                y += rowh+4
                rowh = 0
            sheet.paste(im.resize((im.width*scale, im.height*scale), Image.Resampling.NEAREST), (x, y))
            d.text((x, y+im.height*scale-11), key, fill=(230, 230, 230))
            x += im.width*scale+step
            rowh = max(rowh, im.height*scale)
        y += rowh+10

    def flick_note(v):
        return ' '.join(f'{p}:f{r["flick"][0]}+{r["flick"][1]}' for p, r in v['placed'].items() if any(r['flick']))
    for wd in weapons:
        w, info = wd['w'], wd['info']
        for vn in VIEW_ORDER:
            v = wd['views'][vn]
            strip(f'{w["id"]} {w["label"]} ({vn})\nidle / fire / {w["alt_kind"]} / fire2 / melee\n{info["palette_names"][0]} / {info["palette_names"][1]}\nscale x{v["k"]:.2f} {flick_note(v)}',
                  [f'weapon{w["id"]}_{w["key"]}_{k}{VIEWS[vn]["suffix"]}' for k in ('idle', 'fire', 'alt', 'fire2', 'melee')], 6, 2)
    for g in grenades:
        for vn in VIEW_ORDER:
            v = g['views'][vn]
            strip(f'{g["label"]} throw ({vn})\nwind-up / throw / follow-through\nscale x{v["k"]:.2f} {flick_note(v)}',
                  [f'grenade_{g["key"]}_throw{i}{VIEWS[vn]["suffix"]}' for i in range(3)], 6, 2)
    for o in objectives:
        for vn in VIEW_ORDER:
            v = o['views'][vn]
            strip(f'{o["label"]} ({vn})\nidle / melee\nscale x{v["k"]:.2f} {flick_note(v)}',
                  [f'objective_{o["key"]}_{pose}{VIEWS[vn]["suffix"]}' for pose in OBJECTIVE_COLS], 6, 2)
    for team in ('red', 'blue'):
        strip(f'Spartan ({team})\n40/28/18/10 px', [k for k in previews if k.startswith(f'actor_{team}_')], 4)
    strip('Pickups 0-16', [f'pickup{i:02d}' for i in range(17)], 4)
    if BODY_GUN_EMITTED:
        strip('Body + dropped weapon 0-9' + chr(10) + '(28 px dead body, same 4 sprites)', ['actor_red_28_dead']+[f'body_gun{i}' for i in range(10)], 4)
    strip('Projectiles, flame puffs,\nworld grenades, explosion,\nmuzzle flash', [f'proj_{k}' for k, _ in PROJECTILES]+[f'explosion{i}' for i in range(3)]+['muzzle_flash_world'], 4)
    strip('Reticles 0-9\n(each in its\nweapon SP1)', [f'reticle{i}' for i in range(10)], 4)
    strip('Red reticles 0-9\n(target in range,\nSP2)', [f'reticle_red{i}' for i in range(10)], 4)
    sheet.crop((0, 0, W_, y)).save(path)


NEUTRAL = (0x00, 0x40, 0x4D)   # NES $0C teal (no weapon palette uses it): view background for the comparisons


def ce_window_image(P, pose, vn, size, with_fx=True):
    """the CE window (single: the middle 640x480 of the wide render; split: 640x240 = the whole
    wide render at half size) downscaled to `size` (display px) over the neutral background"""
    Q = P['poses'][pose]
    v = VIEWS[vn]
    bg = Image.new('RGBA', size, (*NEUTRAL, 255))
    for img in ([Q['fx']] if with_fx and Q.get('fx') is not None else [])+[Q['img']]:
        im = img.crop((v['x0'], 0, v['x1'], RH)).resize(size, Image.Resampling.LANCZOS)
        a = np.asarray(im, dtype=np.float64)
        rgb = np.where(a[..., 3:4] > 0, a[..., :3]*255/np.maximum(a[..., 3:4], 1), 0)
        bg.alpha_composite(Image.fromarray(np.clip(np.dstack((rgb, a[..., 3])), 0, 255).astype(np.uint8), 'RGBA'))
    return bg.convert('RGB')


def nes_in_frame(pv, vn, size):
    """a NES view preview placed in the full CE-frame mapping (cropped rows dark), widened to the
    display aspect (8:7 pixels)"""
    cr = VIEWS[vn]['crop_rows']
    if cr:
        full = Image.new('RGB', (pv.width, pv.height+2*cr), (40, 40, 40))
        full.paste(pv, (0, cr))
        pv = full
    return pv.resize(size, Image.Resampling.LANCZOS)


def ce_scale_compare(weapons, previews, Z=2):
    """build/previews/sprites/ce_scale_compare.png: per weapon and pose, the CE window render at
    display size next to the NES frame on a neutral view at the same display aspect, for the
    single (256x192) and split (256x96) views"""
    cols = [('CE single 640x480', 'single', 'ce'), ('NES single 224x160 view in the 224x192 frame (8:7 px)', 'single', 'nes'),
            ('CE split 640x240', 'split', 'ce'), ('NES split 224x96 (8:7 px)', 'split', 'nes')]
    disp = {'single': (256*Z, 192*Z), 'split': (256*Z, 96*Z)}
    LAB, GAP, TOP = 180, 8, 16
    W_ = LAB+sum(disp[vn][0]+GAP for _, vn, _ in cols)
    rows = [(wd, pose) for wd in weapons for pose in ('idle', 'fire', 'fire2', 'alt', 'melee')]
    H_ = TOP+sum(disp['single'][1]+28 for _ in rows)
    sheet = Image.new('RGB', (W_, H_), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    x = LAB
    for cap, vn, _ in cols:
        d.text((x, 2), cap, fill=(200, 200, 200))
        x += disp[vn][0]+GAP
    y = TOP
    for wd, pose in rows:
        w = wd['w']
        ks = {vn: wd['views'][vn]['k'] for vn in VIEW_ORDER}
        d.text((4, y+4), f'{w["id"]} {w["label"]}\n{pose}\nsingle x{ks["single"]:.2f}\nsplit x{ks["split"]:.2f}\n(of CE size)', fill=(255, 255, 255))
        x = LAB
        for cap, vn, what in cols:
            size = disp[vn]
            if what == 'ce':
                im = ce_window_image(wd['ent'].P, pose, vn, size)
            else:
                im = nes_in_frame(previews[f'weapon{w["id"]}_{w["key"]}_{pose}{VIEWS[vn]["suffix"]}'], vn, size)
            sheet.paste(im, (x, y))
            d.rectangle((x-1, y-1, x+size[0], y+size[1]), outline=(90, 90, 90))
            x += size[0]+GAP
        y += disp['single'][1]+28
    sheet.save(PREV/'ce_scale_compare.png')


def flamethrower_closeup(wd, previews, Z=4):
    """build/previews/sprites/flamethrower_closeup.png: the CE PC render of the lower right of
    the single window (gun with the dragon decal; fire frames with the jet) next to the NES
    frames at 4x, both views"""
    w = wd['w']
    P = wd['ent'].P
    rows = []
    for pose in ('idle', 'fire', 'fire2', 'alt', 'melee'):
        ce = ce_window_image(P, pose, 'single', (640, 480)).crop((240, 180, 640, 480)).resize((400*2, 300*2), Image.Resampling.LANCZOS)
        items = [('CE PC render (single window, lower right, 2x)', ce)]
        for vn in VIEW_ORDER:
            pv = previews[f'weapon{w["id"]}_{w["key"]}_{pose}{VIEWS[vn]["suffix"]}']
            a = np.asarray(pv)
            m = (a != a[0, 0]).any(-1)
            ys, xs = np.nonzero(m)
            crop = pv.crop((max(0, xs.min()-4), max(0, ys.min()-4), min(pv.width, xs.max()+5), min(pv.height, ys.max()+5)))
            items.append((f'NES {vn} {pose} x{wd["views"][vn]["ks"][pose]:.2f} ({Z}x)', crop.resize((crop.width*Z, crop.height*Z), Image.Resampling.NEAREST)))
            items.append((f'NES {vn} {pose} 8:7 display', crop.resize((crop.width*Z*8//7, crop.height*Z), Image.Resampling.LANCZOS)))
        rows.append((pose, items))
    cw = [max(im.width for _, items in rows for i2, (cap, im) in enumerate(items) if i2 == ci) for ci in range(5)]
    W_ = 20+sum(cw)+5*16
    H_ = sum(max(im.height for _, im in items)+30 for _, items in rows)+10
    sheet = Image.new('RGB', (W_, H_), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    y = 4
    for pose, items in rows:
        x = 10
        for i, (cap, im) in enumerate(items):
            d.text((x, y), cap, fill=(220, 220, 220))
            sheet.paste(im, (x, y+14))
            x += cw[i]+16
        y += max(im.height for _, im in items)+30
    sheet.save(PREV/'flamethrower_closeup.png')


def main():
    PREV.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    weapons, grenades, objectives = build_first_person()
    palettes = [FALLBACK_WEAPON_PALETTES[0], FALLBACK_WEAPON_PALETTES[1], TEAM_PALETTES[0], TEAM_PALETTES[1]]
    weapon_palettes = [wd['info']['palettes'] for wd in weapons]
    grenade_palettes = [g['ent'].pals[:2] for g in grenades]
    objective_palettes = [o['ent'].pals[:2] for o in objectives]
    abank, atable, ainfo, asrc, aimgs = build_actors(palettes)
    pbank, ptable, pinfo, demoted = build_pickups(palettes)
    bgun = build_body_guns(atable, ptable)
    fbank, fx, finfo = build_fx(palettes)
    npages, page_of, first_other = write_outputs(weapons, grenades, objectives, abank, atable, pbank, ptable, fbank, fx, palettes, bgun)

    for f in PREV.glob('*.png'):
        f.unlink()
    metas = {}
    bywk = {wd['w']['key']: wd for wd in weapons}
    byg = {g['key']: g for g in grenades}
    byo = {o['key']: o for o in objectives}
    for vn, kind, key, pose, name, label in fp_frame_list():
        src = byg[key] if kind == 'grenade' else (byo[key] if kind == 'objective' else bywk[key])
        r = src['views'][vn]['placed']['melee' if kind == 'melee' else pose]
        metas[label] = (r['ent'], lambda t, b=r['bank']: b.cells[(t & 0xFE)//2])
    for size in ACTOR_SIZES:
        for k, e in atable[size].items():
            metas[f'actor_{size}_{k}'] = (e, lambda t: abank.cells[((t & 0xFE)-128)//2])
    for pid, *_ in PICKUPS:
        metas[f'pickup_{pid}'] = (ptable[pid], lambda t: pbank.cells[((t & 0xFE)-64)//2])
    for wid in range(10):
        metas[f'body_gun_{wid}'] = (bgun['table'][wid], lambda t: (abank if (t & 0xFE) >= 128 else pbank).cells[((t & 0xFE) % 64)//2])
    flut = lambda t: fbank.cells[((t & 0xFE)-192)//2]
    for k, _ in PROJECTILES:
        metas[f'proj_{k}'] = (fx['projectiles'][k], flut)
    for i, e in enumerate(fx['explosion']):
        metas[f'explosion_{i}'] = (e, flut)
    metas['muzzle_flash_world'] = (fx['muzzle'], flut)
    for wid in range(10):
        metas[f'reticle_{wid}'] = (fx['reticles'][wid], flut)
        metas[f'reticle_red_{wid}'] = (fx['reticles_red'][wid], flut)
    previews, neutral = {}, {}
    for name, label, kind, team in preview_list():
        ent, lut = metas[label]
        pals = preview_palettes(palettes, weapon_palettes, team, grenade_palettes, objective_palettes)
        im = preview_canvas(ent, lut, pals, kind)
        im.save(PREV/f'{name}_1x.png')
        im.resize((im.width*4, im.height*4), Image.Resampling.NEAREST).save(PREV/f'{name}_4x.png')
        previews[name] = im
        if kind in ('fp', 'fps'):
            size, anchor = PREVIEW_CANVAS[kind]
            neutral[name] = draw_meta(ent, lut, pals, size, anchor, 1, bg=NEUTRAL).convert('RGB')
    body_gun_review(bgun, palettes, abank, pbank, PREV/'body_gun_review.png')
    reticle_review(fx, fbank, atable, abank, palettes, weapon_palettes, PREV/'reticle_review.png')
    sheet_strips(previews, weapons, grenades, objectives, PREV/'contact_sheet.png')
    sheet_strips(previews, weapons, grenades, objectives, PREV/'sandbox_sheet.png')
    ce_scale_compare(weapons, neutral)
    flamethrower_closeup(bywk['flamethrower'], previews)

    def view_info(e, vn, kind):
        v, V = e['views'][vn], VIEWS[vn]
        out = dict(scale_of_ce=v['k'], scale_per_pose=v['ks'], nes_px_per_ce_window_px=[round(V['w']/640*v['k'], 4), round(V['h']/(480 if vn == 'single' else 240)*v['k'], 4)],
                   anchor=v['anchor'], frames={})
        key = e.get('key') or e['w']['key']
        for pose, r in v['placed'].items():
            f = v['frames'][pose]
            pk = kind if kind != 'weapon' else ('melee' if pose == 'melee' else 'weapon')
            out['frames'][pose] = dict(opaque=list(frame_extent(r['ent'], r['bank'].cells)), window_wide_px=[round(float(x), 1) for x in f['window']],
                                       cells_8x16=len(r['bank'].cells), sprites=len(r['ent']), max_sprites_per_line=int(line_counts(r['ent'], V).max()),
                                       flicker=list(r['flick']), dropped=r['dropped'], page=page_of[fp_label(vn, pk, key, pose)])
        out['rejected_scales'] = [dict(scale=t[0], limit=t[1]) for t in v['tried'][-5:]]
        return out

    manifest = dict(
        palettes=[[f'${u:02X}' for u in p] for p in palettes],
        chr_pages=npages,
        camera=dict(source='CE camera and viewport projection model',
                    observer_fov_deg=70, vertical_half_tangent=round(CE_TAN_V, 5), single_horizontal_half_tangent=round(CE_TAN_H, 5),
                    single_horizontal_fov_deg=round(math.degrees(2*math.atan(CE_TAN_H)), 2), split_horizontal_half_tangent=round(CE_TAN_H_SPLIT, 5),
                    wide_render=[RW, RH], single_window_columns=[SINGLE_X0, SINGLE_X1]),
        layout=dict(fp_pages='see weapon_frame_pages / melee_frame_pages / grenade_frame_pages / objective_frame_pages (+_split)', pickup_page=first_other, actor_page=first_other+1, fx_page=first_other+2,
                    views={vn: dict(w=V['w'], h=V['h'], cells=V['cells'], per_line=V['per_line'], pages_per_frame=V['pages']) for vn, V in VIEWS.items()},
                    reticle_lines=RETICLE_LINES),
        weapons=[dict(id=wd['w']['id'], label=wd['w']['label'], map=wd['w']['map'], fp_model=wd['info']['model'], fp_animation_graph=wd['info']['graph'],
                      idle='first-person idle frame 0',
                      fire=f'{wd["w"]["fire"][0]} frame {wd["w"]["fire"][1]} + effects {list(wd["w"].get("fx", ()))}',
                      fire2='next fire animation frame (+2) with the alternate effect variant',
                      alt=(f'{wd["w"]["alt"][0]} frame {wd["w"]["alt_frame_used"]}' if wd['w']['alt'] else 'idle kicked down 3 px'),
                      fire_pose=wd['w'].get('fire_pose_used'), fire2_pose=wd['w'].get('fire2_pose_used'),
                      alt_kind=wd['w']['alt_kind'], fov_scale=wd['w'].get('fov_scale'), melee=f'first-person melee frame {wd["w"]["melee_frame_used"]}', crop_halo640=wd['w'].get('crop'),
                      palettes=dict(names=wd['info']['palette_names'], sp0=[f'${u:02X}' for u in wd['info']['palettes'][0]],
                                    sp1=[f'${u:02X}' for u in wd['info']['palettes'][1]], rules={k: list(v) for k, v in wd['ent'].rules.items()}),
                      muzzle_halo640=[round(float(v), 1) for v in wd['info']['muzzle_halo640']],
                      views={vn: view_info(wd, vn, 'weapon') for vn in VIEW_ORDER})
                 for wd in weapons],
        grenades=[dict(key=g['key'], label=g['label'], source=f'first-person throw-grenade frames {[f for f, _, _ in THROW_FRAMES]} (lifted {[l//2 for _, _, l in THROW_FRAMES]} CE px) of the {WEAPONS[GRENADE_GRAPH_WEAPON]["label"]} fp graph, hands + world grenade model at the left palm',
                       palettes=[[f'${u:02X}' for u in p] for p in g['ent'].pals[:2]], views={vn: view_info(g, vn, 'grenade') for vn in VIEW_ORDER}) for g in grenades],
        objectives=[dict(key=o['key'], label=o['label'], source=f'{o["w"]["tag"]} fp model, first-person idle 0 / melee {o["w"]["fire"][1]}' + (' + drawn cloth (SP2)' if o['w'].get('cloth') else ''),
                         palettes=[[f'${u:02X}' for u in p] for p in o['ent'].pals[:2]], views={vn: view_info(o, vn, 'objective') for vn in VIEW_ORDER}) for o in objectives],
        actors=dict(source=asrc, sizes=ainfo, cells=len(abank.cells)),
        body_gun=dict(page=bgun['page'], new_tiles=0, sprites=bgun['sprites'], note='body_gun_N = actor_28_dead entries (R4) + pickup_N entries one sprite row above (R3, dy -16); draw only when the whole extent is above the R3 switch line'),
        pickups=dict(items=pinfo, cells=len(pbank.cells), demoted_to_fallback_box=demoted),
        fx=dict(items=finfo, cells=len(fbank.cells)),
        inputs={n: dict(path=str(c.path), build=c.build, cache_version=c.version, sha256=H.sha(c.path)) for n, c in sorted(_caches.items())},
    )
    (WORK/'sprites_manifest.json').write_text(json.dumps(manifest, indent=1)+'\n')
    print(json.dumps(dict(weapons=[(w['label'], {vn: v['scale_of_ce'] for vn, v in w['views'].items()}) for w in manifest['weapons']],
                          actors=len(abank.cells), pickups=len(pbank.cells), demoted=demoted, fx=len(fbank.cells), pages=npages)))


if __name__ == '__main__':
    main()
