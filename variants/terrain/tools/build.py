"""Build build/haloce.nes: generate tables/CHR, assemble every .s under src/, link."""
import sys
sys.dont_write_bytecode = True
import hashlib
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'tools'))
BIN = ROOT / "tools-local" / "cc65-src" / "bin"
SCENE_TEST = '--scene-test' in sys.argv
LOD_TEST = '--lod-test' in sys.argv
LOD_GAME = '--base-lod' in sys.argv
LOD_RUNTIME = LOD_TEST or LOD_GAME
POLYGON_TEST = '--polygon-test' in sys.argv or SCENE_TEST
BASE_TEST = '--base-test' in sys.argv or POLYGON_TEST or LOD_TEST
MAP_VISUALS = "--map-visuals" in sys.argv or BASE_TEST or LOD_GAME
TERRAIN_GAME = '--terrain-game' in sys.argv
from terrain_game import MAP_IDS
from assets.map_config import MAPS
TERRAIN_MAP = sys.argv[sys.argv.index('--terrain-map')+1] if '--terrain-map' in sys.argv else 'bloodgulch'
if TERRAIN_MAP not in MAP_IDS:raise SystemExit('terrain map must be bloodgulch, sidewinder or timberland')
TERRAIN_MAP_ID = MAP_IDS[TERRAIN_MAP]
OVERVIEW = '--overview' in sys.argv or TERRAIN_GAME
BUILD = ROOT / "build" / ('base-lod-game' if LOD_GAME else 'bases-lod-test' if LOD_TEST else 'bases-scene-test' if SCENE_TEST else 'bases-polygon-test' if POLYGON_TEST else 'bases-test' if BASE_TEST else 'bases') if MAP_VISUALS else ROOT / "build"
if OVERVIEW: BUILD = ROOT / 'build/overview'
if TERRAIN_GAME: BUILD = ROOT / 'build/terrain-game'
if TERRAIN_GAME and TERRAIN_MAP!='bloodgulch': BUILD=ROOT/('build/terrain-game-'+TERRAIN_MAP)
OBJ = BUILD / "obj"
STEM = 'haloce_base_lod' if LOD_GAME else 'haloce_bases' if MAP_VISUALS else 'haloce'
if OVERVIEW: STEM = 'haloce_overview'
if TERRAIN_GAME: STEM = 'haloce_terrain'
if TERRAIN_GAME and TERRAIN_MAP!='bloodgulch': STEM+='_'+TERRAIN_MAP
REFERENCE_MENU = '--reference-menu-audio' in sys.argv
REFERENCE_PATH = None
if REFERENCE_MENU:
    index = sys.argv.index('--reference-menu-audio')
    if index+1 >= len(sys.argv) or sys.argv[index+1].startswith('--'):
        raise SystemExit('--reference-menu-audio requires the explicitly selected earlier ROM')
    if '--source-menu-audio' in sys.argv:
        raise SystemExit('Select original-cache or explicitly selected earlier-ROM menu audio, not both')
    REFERENCE_PATH = pathlib.Path(sys.argv[index+1]).resolve()
SOURCE_MENU = '--source-menu-audio' in sys.argv or REFERENCE_MENU
if SOURCE_MENU:
    if not TERRAIN_GAME or any(flag in sys.argv for flag in ('--stub-audio','--no-ui','--quick','--assets')):
        raise SystemExit('source-menu requires the full native terrain game and real audio/UI')
    BUILD = BUILD.with_name(BUILD.name + ('-reference-menu' if REFERENCE_MENU else '-source-menu'))
    OBJ = BUILD/'obj'
if '--build-tag' in sys.argv:
    import re
    index = sys.argv.index('--build-tag')
    if index+1 >= len(sys.argv) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', sys.argv[index+1]):
        raise SystemExit('--build-tag requires a short lowercase identifier')
    BUILD = BUILD.with_name(BUILD.name + '-' + sys.argv[index+1])
    OBJ = BUILD/'obj'
OUT = BUILD / (STEM + ('_quick' if '--quick' in sys.argv else '') + '.nes')


def python_tool(path, *args):
    code='import sys; sys.dont_write_bytecode=True; import pathlib,runpy,site; sys.path.append(site.getusersitepackages()); sys.path.insert(0,str(pathlib.Path(sys.argv[1]).parent)); sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name="__main__")'
    return [sys.executable,'-I','-c',code,str(path),*map(str,args)]


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode:
        sys.stdout.write(r.stdout + r.stderr)
        raise SystemExit(f"failed: {' '.join(map(str, cmd))}")
    if r.stderr.strip():
        sys.stdout.write(r.stderr)


def sources():
    srcs = sorted((ROOT / "src").rglob("*.s"))
    audio_real = (ROOT / "src" / "audio" / "driver.s").exists() and "--stub-audio" not in sys.argv
    out = []
    for s in srcs:
        rel = s.relative_to(ROOT / "src").as_posix()
        if rel == "engine/base_runtime.s" and not MAP_VISUALS:
            continue
        if rel == "audio_stub.s" and audio_real:
            continue
        if rel.startswith("audio/") and not audio_real:
            continue
        if rel.startswith("audio/test") or rel.startswith("tests/"):
            continue
        if rel == "gen/audio/audio_data.s" and audio_real:
            out.append(s)
            continue
        if rel.startswith("gen/") and rel not in ("gen/tables.s", "gen/gtables.s", "gen/mapscale.s") and "--assets" not in sys.argv:
            continue
        if rel.startswith("ui/") and "--no-ui" in sys.argv:
            continue
        if "/" in rel and rel.split("/")[0] not in ("core", "engine", "game", "gen", "audio", "ui"):
            continue
        out.append(s)
    spr = ROOT / "src" / "gen" / "sprites.s"
    if spr.exists():
        # world sprites stay in BANK02 with oam.s; first-person frames are too big
        # for it: single-view ones go to BANK15, split-view ones to BANK32 (fpdraw.inc)
        import re
        head, chunks, cur = [], [], None
        for line in spr.read_text().split(chr(10)):
            m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*):", line)
            if m:
                cur = [m.group(1), [line]]
                chunks.append(cur)
            elif cur:
                cur[1].append(line)
            else:
                head.append(line)
        fp = re.compile(r"^(wpn_|wpns_|mel_|mels_|gren_|grens_|obj_|objs_|weapon_frame|weapon_cells|weapon_r3|"
                        r"weapon_alt|weapon_flick|melee_|grenade_frame|grenade_cells|grenade_r3|grenade_flick|"
                        r"objective_frame|objective_cells|objective_r3|objective_flick)")
        split = re.compile(r"^(wpns_|mels_|grens_|objs_)|_split$")
        # tables the code reads that an older sprites.s may lack: safe stand-ins
        # (normal reticle; no body + gun composites, so bodies and drops draw apart)
        names = {n for n, _ in chunks}
        if "reticle_red_table" not in names and "reticle_table" in names:
            rt = next(l for n, l in chunks if n == "reticle_table")
            chunks.append(["reticle_red_table", [".export reticle_red_table",
                           "reticle_red_table:"] + [l for l in rt[1:] if l.strip().startswith(".word")]])
            print("sprites.s: no reticle_red_table yet - normal reticle stands in")
        if "body_gun_table" not in names:
            chunks.append(["body_gun_table", [".export body_gun_table", "body_gun_table:",
                           "    .word 0, 0, 0, 0, 0, 0, 0, 0, 0, 0"]])
            print("sprites.s: no body_gun_table yet - bodies and their guns draw apart")
        parts = {"BANK02": [], "BANK15": [], "BANK32": []}
        for name, lines in chunks:
            seg = "BANK02" if not fp.match(name) else ("BANK32" if split.search(name) else "BANK15")
            parts[seg] += lines
        for seg, lines in parts.items():
            text = chr(10).join(head).replace('.segment "RODATA"', f'.segment "{seg}"') + chr(10) + chr(10).join(lines) + chr(10)
            f = BUILD / f"sprites_{seg.lower()}.s"
            f.write_text(text)
            out.append(f)
    if (ROOT / "src" / "gen" / "maps.s").exists():
        subprocess.run(python_tool(ROOT / "tools" / "bank_maps.py",
                        '--output-dir', BUILD, *(['--map-visuals'] if MAP_VISUALS or TERRAIN_GAME else [])), check=True)
        out.append(BUILD / "maps_banked.s")
        if (ROOT / "src" / "gen" / "nav.s").exists() and "--no-nav" not in sys.argv:
            out.append(BUILD / "nav_banked.s")
    return out


def main():
    effect_report=ROOT/'build/audio_layout.json'
    if effect_report.is_file() and not SOURCE_MENU and '--stub-audio' not in sys.argv:
        if json.loads(effect_report.read_text()).get('source_only'):
            raise SystemExit('Fresh source effects require the full --source-menu-audio build; legacy note-song data is not generated')
    BUILD.mkdir(parents=True, exist_ok=True)
    if SOURCE_MENU:
        sys.path.insert(0, str(ROOT/'tools/assets'))
        import source_menu_build
        if REFERENCE_MENU:
            import reference_menu_build
            source_audio = reference_menu_build.prepare(BUILD, REFERENCE_PATH)
        else:
            source_audio = source_menu_build.prepare(BUILD)
    subprocess.run(python_tool(ROOT / 'tools/assets/build_weapon_modes.py', '--output', BUILD / 'weapon_modes.inc'), check=True)
    subprocess.run(python_tool(ROOT / "tools" / "gen_tables.py"), check=True)
    subprocess.run(python_tool(ROOT / "tools" / "assets" / "build_radial.py", *(['--overview'] if OVERVIEW else [])), check=True)
    subprocess.run(python_tool(ROOT / "tools" / "build_chr.py", '--output', BUILD / 'chr.bin',
                    *(['--map-visuals'] if MAP_VISUALS else []), *(['--overview'] if OVERVIEW else [])), check=True)
    OBJ.mkdir(parents=True, exist_ok=True)
    objs = []
    srcs = sources()
    if SOURCE_MENU:
        srcs = [s for s in srcs if s != ROOT/'src/gen/audio/audio_data.s']
        srcs.append(source_audio)
    config = ROOT / 'cfg/haloce.cfg'
    if TERRAIN_GAME:
        from terrain_game import prepare
        srcs.append(prepare(BUILD,TERRAIN_MAP))
        config=BUILD/'terrain_game.cfg'
    if MAP_VISUALS:
        from base_overlay import prepare, verify
        subprocess.run([sys.executable, '-I', str(ROOT / ('tools/assets/pack_base_lod.py' if LOD_RUNTIME else 'tools/assets/pack_base_geometry.py')),
                        '--output', str(BUILD)], check=True)
        config, overlay = prepare(BUILD)
        srcs.append(overlay)
    def assemble(s, o):
        run([BIN / "ca65.exe", "-g", "-I", ROOT / "src", "-I", ROOT / "src" / "core",
             '-I', BUILD,
             "-I", ROOT / "src" / "audio", "-I", ROOT / "src" / "gen" / "audio", "-I", ROOT / "src" / "gen",
             "-D", "SPRITE_CHR_BASE=64",
             *(['-D','SOURCE_MENU_AUDIO'] if SOURCE_MENU else []),
             *(['-D','MENU_DMC_TRANSPORT'] if SOURCE_MENU and not REFERENCE_MENU else []),
             *(['-D','REFERENCE_MENU_AUDIO'] if REFERENCE_MENU else []),
             *(["-D", "MAP_VISUALS"] if MAP_VISUALS else []),
             *(['-D','LIVE_OVERVIEW'] if OVERVIEW else []),
             *(['-D','TERRAIN_GAME'] if TERRAIN_GAME else []),
             *(['-D',f'TERRAIN_MAP_ID={TERRAIN_MAP_ID}'] if TERRAIN_GAME else []),
             *(['-D', 'BASE_RUNTIME_TEST'] if BASE_TEST else []),
             *(['-D', 'BASE_POLYGON_TEST'] if POLYGON_TEST else []),
             *(['-D', 'BASE_LOD_TEST'] if LOD_TEST else []),
             *(['-D', 'BASE_LOD_RUNTIME'] if LOD_RUNTIME else []),
             *(['-D', 'BASE_LOD_GAME'] if LOD_GAME else []),
             *(["-D", "QUICKSTART"] if "--quick" in sys.argv else []),
             *(["-D", "HAVE_NAV"] if (ROOT / "src" / "gen" / "nav.s").exists() and "--no-nav" not in sys.argv else []),
             "--bin-include-dir", ROOT / "src" / "gen" / "audio",
             "--bin-include-dir", BUILD, "-o", o, s])
    for s in srcs:
        rel = s.relative_to(ROOT / "src") if ROOT / "src" in s.parents else s.relative_to(ROOT)
        o = OBJ / (hashlib.sha256(rel.as_posix().encode()).hexdigest()[:12] + "-" + s.name + ".o")
        assemble(s, o)
        objs.append(o)
    def link():
        nonlocal config
        if SOURCE_MENU:
            config=source_menu_build.link_config(config,BUILD,native=True)
        run([BIN / "ld65.exe", "-C", config, "-o", OUT,
             "-m", BUILD / "haloce.map", "--dbgfile", BUILD / "haloce.dbg", *objs])
    link()
    if TERRAIN_GAME:
        from terrain_game import install
        terrain_receipt=install(BUILD,OUT)
        (BUILD/'terrain-kernel.json').write_text(json.dumps(terrain_receipt,indent=2)+'\n')
    if MAP_VISUALS:
        runtime = (BUILD / 'base_runtime.bin').read_bytes()
        config, overlay = prepare(BUILD, runtime=runtime)
        assemble(overlay, objs[-1])
        link()
        verify(BUILD, OUT, runtime)
    if SOURCE_MENU:
        if REFERENCE_MENU:
            reference_menu_build.install(BUILD, OUT, config)
        else:
            source_menu_build.install(BUILD, OUT, config)
    OUT.with_suffix('.build.json').write_text(json.dumps({
        'source_menu_audio': SOURCE_MENU and not REFERENCE_MENU,
        'reference_menu_audio': REFERENCE_MENU,
        'source_menu_playback_accepted': False,
        'quick': '--quick' in sys.argv,
        'map_visuals': MAP_VISUALS,
        'base_lod': LOD_RUNTIME,
        'overview': OVERVIEW,
        'terrain_game': TERRAIN_GAME,
        'terrain_map': TERRAIN_MAP if TERRAIN_GAME else None,
        'lobby_maps': [dict(id=m['id'],cache=m['cache'],
                           renderer='native-terrain' if TERRAIN_GAME and m['cache']==TERRAIN_MAP else 'classic',
                           source_base_solids=bool(TERRAIN_GAME and m['cache']==TERRAIN_MAP=='bloodgulch')) for m in MAPS],
        'rom_sha256': hashlib.sha256(OUT.read_bytes()).hexdigest(),
        'debug_sha256': hashlib.sha256((BUILD / 'haloce.dbg').read_bytes()).hexdigest(),
    }, indent=2) + '\n')
    print("built", OUT, OUT.stat().st_size)


if __name__ == "__main__":
    main()
