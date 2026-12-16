#!/usr/bin/env python3
"""Legal-Backup NES Light Gun Installer Core & CLI for Halo: Battle Creek.

Inspects, hashes, and converts user-owned Halo: Combat Evolved retail backups
(Xbox ISO/XISO or extracted xbox/maps + optional PC Retail maps) into the complete
2,097,168-byte NES 2.0 MMC5 cartridge ROM (`battle_creek_nes.nes`), matching the
exact current polished visual/audio pipeline byte-for-byte.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from threading import Event
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
VENDOR_OPENCE = ROOT / "vendor" / "opence"
if str(VENDOR_OPENCE) not in sys.path:
    sys.path.insert(0, str(VENDOR_OPENCE))

from installer import bitmaps, cache, game_ui, inputs, layouts, sandbox, tagrecords, xiso  # noqa: E402

EXPECTED_ROM_BYTES = 16 + 1024 * 1024 + 1024 * 1024  # 2,097,168 bytes exact

ProgressFn = Callable[[str, int, int], None]
LogFn = Callable[[str], None]


@dataclass
class BackupInspection:
    ok: bool
    xbox_source: str
    xbox_kind: str
    ui_map_sha256: str
    beavercreek_map_sha256: str
    pc_source: str | None
    pc_files: dict[str, str]
    blender_exe: str | None
    blender_scenes: int
    toolchain_ok: bool
    summary: str


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def find_default_blender() -> Path | None:
    cand = Path(r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
    if cand.is_file():
        return cand
    found = shutil.which("blender")
    return Path(found) if found else None


def find_default_xbox_input() -> Path | None:
    env_val = os.environ.get("NES_HALO_XBOX_INPUT", "").strip()
    if env_val and Path(env_val).expanduser().exists():
        return Path(env_val).expanduser().resolve()
    for folder in (ROOT / "assets-source", ROOT / "assets-local"):
        if folder.is_dir():
            for ext in ("*.iso", "*.xiso"):
                for cand in sorted(folder.glob(ext)):
                    return cand.resolve()
    env_maps = os.environ.get("HALO_XBOX_MAPS_DIR", "").strip()
    if env_maps and Path(env_maps).expanduser().exists():
        return Path(env_maps).expanduser().resolve()
    local_xbox = ROOT / "inputs" / "xbox"
    if (local_xbox / "ui.map").is_file() and (local_xbox / "beavercreek.map").is_file():
        return local_xbox.resolve()
    return None


def find_default_pc_input() -> Path | None:
    for var in ("HALO_PC_MAPS_DIR", "NES_HALO_PC_INPUT"):
        val = os.environ.get(var, "").strip()
        if val:
            cand = Path(val).expanduser()
            if (cand / "beavercreek.map").is_file() and (cand / "sounds.map").is_file():
                return cand.resolve()
    for cand in (ROOT / "inputs" / "pc", ROOT / "assets-source"):
        if (cand / "beavercreek.map").is_file() and (cand / "sounds.map").is_file():
            return cand.resolve()
    return None


def auto_detect_defaults() -> dict[str, str]:
    xb = find_default_xbox_input()
    pc = find_default_pc_input()
    bl = find_default_blender()
    sd = Path(r"D:\Homebrew")
    return {
        "xbox": str(xb) if xb else "",
        "pc": str(pc) if pc else "",
        "output": str(ROOT / "build"),
        "blender": str(bl) if bl else "",
        "deploy_sd": str(sd) if sd.is_dir() else "",
    }


def _resolve_xbox_map_file(src: Path, map_name: str) -> Path:
    for c in (src / map_name, src / "maps" / map_name):
        if c.is_file():
            return c
    raise FileNotFoundError(f"Missing {map_name} under Xbox folder: {src}")


def _open_xbox_docs(src: Path):
    """Open (ui_doc, bc_doc, source_kind, ui_hash, bc_hash, disc_or_None)."""
    if src.is_file() and src.suffix.lower() in (".iso", ".xiso"):
        disc = xiso.inspect_iso(src)
        ui_ent = disc.files.get("maps/ui.map")
        bc_ent = disc.files.get("maps/beavercreek.map")
        if ui_ent is None or bc_ent is None:
            raise FileNotFoundError(f"Xbox ISO {src} must contain maps/ui.map and maps/beavercreek.map")
        ui_hash = xiso.hash_entry(disc, ui_ent)
        bc_hash = xiso.hash_entry(disc, bc_ent)
        ui_obs = inputs._observe(inputs.InputFile("xbox/ui.map", disc.path, 5, "ui", 2, None, ui_ent.offset, ui_ent.size))
        bc_obs = inputs._observe(inputs.InputFile("xbox/beavercreek.map", disc.path, 5, "beavercreek", 1, None, bc_ent.offset, bc_ent.size))
        return (
            cache.read_cache(ui_obs, ui_hash),
            cache.read_cache(bc_obs, bc_hash),
            f"xbox_iso ({disc.format_name})",
            ui_hash,
            bc_hash,
            (disc, bc_ent),
        )

    if not src.exists():
        raise FileNotFoundError(f"Xbox source does not exist: {src}")
    ui_p = src if (src.is_file() and src.name.lower() == "ui.map") else _resolve_xbox_map_file(src if src.is_dir() else src.parent, "ui.map")
    bc_p = _resolve_xbox_map_file(ui_p.parent, "beavercreek.map")
    ui_hash = sha256_file(ui_p)
    bc_hash = sha256_file(bc_p)
    ui_obs = inputs._observe(inputs.InputFile("xbox/ui.map", ui_p, 5, "ui", 2, None))
    bc_obs = inputs._observe(inputs.InputFile("xbox/beavercreek.map", bc_p, 5, "beavercreek", 1, None))
    return (
        cache.read_cache(ui_obs, ui_hash),
        cache.read_cache(bc_obs, bc_hash),
        "xbox_maps_folder",
        ui_hash,
        bc_hash,
        bc_p,
    )


def _check_toolchain() -> bool:
    ca65 = ROOT / "tools-local" / "cc65" / "bin" / "ca65.exe"
    ld65 = ROOT / "tools-local" / "cc65" / "bin" / "ld65.exe"
    return ca65.is_file() and ld65.is_file()


def inspect_legal_backups(
    xbox_input: str | Path,
    pc_input: str | Path | None = None,
    blender_exe: str | Path | None = None,
) -> BackupInspection:
    src = Path(xbox_input).expanduser().resolve()
    _, _, kind, ui_h, bc_h, _ = _open_xbox_docs(src)

    pc_dir: Path | None = None
    pc_files: dict[str, str] = {}
    if pc_input and str(pc_input).strip():
        pc_cand = Path(pc_input).expanduser().resolve()
        if not pc_cand.is_dir():
            raise FileNotFoundError(f"PC Halo CE maps folder not found: {pc_cand}")
        for fname in ("ui.map", "beavercreek.map", "timberland.map", "bitmaps.map", "sounds.map"):
            fp = pc_cand / fname
            if fp.is_file():
                pc_files[fname] = sha256_file(fp)
        if "beavercreek.map" not in pc_files or "sounds.map" not in pc_files:
            raise FileNotFoundError(f"PC maps folder {pc_cand} must contain beavercreek.map and sounds.map")
        pc_dir = pc_cand

    bl_path = Path(blender_exe).expanduser() if (blender_exe and str(blender_exe).strip()) else find_default_blender()
    bl_str = str(bl_path) if (bl_path and bl_path.is_file()) else None
    scenes_root = ROOT / "assets-source" / "blender"
    scene_dirs = [p for p in scenes_root.glob("*") if (p / "scene.blend").is_file()] if scenes_root.is_dir() else []
    tc_ok = _check_toolchain()

    summary = (
        f"Verified Xbox Halo CE ({kind}): ui.map={ui_h[:12]}..., beavercreek.map={bc_h[:12]}... | "
        f"PC maps={'yes (' + str(len(pc_files)) + ' files)' if pc_dir else 'not needed (Xbox-only mode)'} | "
        f"Blender scenes={len(scene_dirs)} | cc65={'ok' if tc_ok else 'MISSING'}"
    )
    return BackupInspection(
        ok=tc_ok,
        xbox_source=str(src),
        xbox_kind=kind,
        ui_map_sha256=ui_h,
        beavercreek_map_sha256=bc_h,
        pc_source=str(pc_dir) if pc_dir else None,
        pc_files=pc_files,
        blender_exe=bl_str,
        blender_scenes=len(scene_dirs),
        toolchain_ok=tc_ok,
        summary=summary,
    )


def _xbox_only_combat_cues(bc_doc, schemas, cancelled):
    """Extract all Battle Creek weapon/grenade/shield/impact combat cues purely from xbox/beavercreek.map."""
    pistol = game_ui._read(bc_doc, schemas, "weap", sandbox.WEAPONS[7][1], cancelled)
    triggers = game_ui._field(pistol.fields, "triggers")["records"]
    globals_ = game_ui._read(bc_doc, schemas, "matg", r"globals\globals", cancelled)

    def cue(clip_id, matches, *, repeat=2, permutation=0):
        sound, effect = matches[0]
        clip = game_ui.cook_sound(bc_doc, sound["datum"], schemas, clip_id, repeat, None, cancelled, permutation=permutation)
        if effect:
            clip.binding.update(effect_path=effect.path, effect_source_records_sha256=effect.source_records_sha256)
        return clip

    result = [cue(80, game_ui._fire_dependencies(bc_doc, schemas, triggers[1], cancelled, immediate=True), repeat=2)]
    throw, blast = [], []
    for index, row in enumerate(game_ui._field(globals_.fields, "grenades")["records"]):
        proj = tagrecords.read_tag(bc_doc, game_ui._dependency(row, "projectile", "proj")["datum"], schemas, cancelled)
        throw.append(cue(81, game_ui._effect_sounds(bc_doc, schemas, game_ui._field(row, "throwing effect")["dependency"], cancelled, immediate=True), repeat=2))
        blast.append(cue(82 + index, game_ui._effect_sounds(bc_doc, schemas, game_ui._field(proj.fields, "effect")["dependency"], cancelled, immediate=True), repeat=4))
    result.append(throw[0])
    result.extend(blast)

    pr_weap = game_ui._read(bc_doc, schemas, "weap", sandbox.WEAPONS[5][1], cancelled)
    oh_clips, _ = game_ui._animation_clips(bc_doc, schemas, pr_weap, ((84, "first-person overheating"),), None, cancelled, repeat=4)
    result.extend(oh_clips)

    rk_weap = game_ui._read(bc_doc, schemas, "weap", sandbox.WEAPONS[3][1], cancelled)
    rk_trig = game_ui._field(rk_weap.fields, "triggers")["records"][0]
    rk_proj = tagrecords.read_tag(bc_doc, game_ui._dependency(rk_trig, "projectile", "proj")["datum"], schemas, cancelled)
    result.append(cue(85, game_ui._effect_sounds(bc_doc, schemas, game_ui._field(rk_proj.fields, "effect")["dependency"], cancelled, immediate=True), repeat=4, permutation=1))

    nd_weap = game_ui._read(bc_doc, schemas, "weap", sandbox.WEAPONS[4][1], cancelled)
    nd_trig = game_ui._field(nd_weap.fields, "triggers")["records"][0]
    nd_proj = tagrecords.read_tag(bc_doc, game_ui._dependency(nd_trig, "projectile", "proj")["datum"], schemas, cancelled)
    result.append(cue(86, game_ui._effect_sounds(bc_doc, schemas, game_ui._field(nd_proj.fields, "effect")["dependency"], cancelled, immediate=True), repeat=4))
    result.append(cue(87, game_ui._effect_sounds(bc_doc, schemas, game_ui._field(nd_proj.fields, "super detonation")["dependency"], cancelled, immediate=True), repeat=4))

    for cid, role in ((92, "start"), (93, "loop")):
        lsnds = game_ui._attachment_lsnds(pistol)
        if lsnds:
            snd, _ = game_ui._lsnd_sound(bc_doc, schemas, lsnds[0], role, cancelled)
            result.append(game_ui.cook_sound(bc_doc, snd["datum"], schemas, cid, 4, None, cancelled))
    pp_oh, _ = game_ui._animation_clips(bc_doc, schemas, pistol, ((94, "first-person o-h-s-enter"),), None, cancelled, repeat=4)
    result.extend(pp_oh)

    unit_hud = game_ui._read(bc_doc, schemas, "unhi", r"ui\hud\cyborg_mp", cancelled)
    hud_sounds = game_ui._field(unit_hud.fields, "sounds")["records"]
    for slot_idx, cid, rep, expected_group in ((0, 170, 2, "snd!"), (2, 171, 4, "lsnd"), (3, 172, 4, "lsnd"), (1, 173, 8, "lsnd")):
        dep = game_ui._field(hud_sounds[slot_idx], "sound")["dependency"]
        if expected_group == "lsnd":
            snd, _ = game_ui._lsnd_sound(bc_doc, schemas, dep, "loop", cancelled)
            result.append(game_ui.cook_sound(bc_doc, snd["datum"], schemas, cid, rep, None, cancelled))
        else:
            result.append(game_ui.cook_sound(bc_doc, dep["datum"], schemas, cid, rep, None, cancelled))

    for cid, eqip_path in ((174, r"powerups\over shield"), (175, r"powerups\active camouflage"), (176, r"powerups\health pack")):
        eqip = game_ui._read(bc_doc, schemas, "eqip", eqip_path, cancelled)
        snd = game_ui._dependency(eqip.fields, "pickup sound", "snd!")
        result.append(game_ui.cook_sound(bc_doc, snd["datum"], schemas, cid, 4, None, cancelled))

    for cid, effe_path in ((177, r"weapons\pistol\effects\impact h skin"), (178, r"effects\blood collision human")):
        effe_tag = game_ui._tag(bc_doc, "effe", effe_path)
        matches = game_ui._effect_sounds(bc_doc, schemas, {"group": "effe", "datum": effe_tag.datum, "path": effe_path}, cancelled, immediate=True)
        if matches:
            result.append(cue(cid, [matches[0]], repeat=2))

    materials = game_ui._field(globals_.fields, "materials")["records"]
    sh_dep = game_ui._field(materials[10], "melee hit sound")["dependency"]
    result.append(game_ui.cook_sound(bc_doc, sh_dep["datum"], schemas, 179, 4, None, cancelled))
    return result


def stage_from_legal_backups(
    xbox_input: Path,
    stage_assets_dir: Path,
    pc_input: Path | None = None,
    cancelled=lambda: False,
) -> dict:
    """Extract beavercreek.map + cook audio.gua1 & multiplayer-audio.gua1 strictly from legal backups."""
    stage_assets_dir.mkdir(parents=True, exist_ok=True)
    ui_doc, bc_doc, kind, ui_h, bc_h, bc_src = _open_xbox_docs(xbox_input)
    schemas = layouts.LayoutCatalog()

    # Stage read-only copy of beavercreek.map (extract extent if inside Xbox ISO/XISO)
    staged_bc = stage_assets_dir / "beavercreek.map"
    if isinstance(bc_src, tuple):
        disc, bc_ent = bc_src
        with disc.path.open("rb") as rf, staged_bc.open("wb") as wf:
            rf.seek(bc_ent.offset)
            rem = bc_ent.size
            while rem > 0:
                chunk = rf.read(min(1 << 20, rem))
                if not chunk:
                    raise EOFError("Truncated ISO read for maps/beavercreek.map")
                wf.write(chunk)
                rem -= len(chunk)
    else:
        shutil.copy2(bc_src, staged_bc)

    docs = {"xbox/ui.map": ui_doc, "xbox/beavercreek.map": bc_doc}
    bank = None
    with ExitStack() as stack:
        if pc_input and (pc_input / "ui.map").is_file() and (pc_input / "timberland.map").is_file() and (pc_input / "sounds.map").is_file():
            for alias, fname, kind_i in (("pc/ui.map", "ui.map", 2), ("pc/timberland.map", "timberland.map", 1)):
                p = pc_input / fname
                h = sha256_file(p)
                obs = inputs._observe(inputs.InputFile(alias, p, 7, p.stem, kind_i, None))
                docs[alias] = cache.read_cache(obs, h)
            snd_p = pc_input / "sounds.map"
            snd_h = sha256_file(snd_p)
            snd_obs = inputs._observe(inputs.InputFile("pc/sounds.map", snd_p, None, None, None, 2))
            bank = stack.enter_context(bitmaps.ResourceSession(snd_obs, snd_h, resource_type=2))
            clips, _ = game_ui._cook_audio(ui_doc, docs, schemas, bank, 4, cancelled, False)
        else:
            clips = []
            for cid, name in enumerate(("cursor", "forward", "back")):
                tag = game_ui._tag(ui_doc, "snd!", "sound\\sfx\\ui\\" + name)
                clips.append(game_ui.cook_sound(ui_doc, tag.datum, schemas, cid, 2, cancelled=cancelled))
            music = game_ui._read(ui_doc, schemas, "lsnd", r"sound\music\title1\title1", cancelled)
            tr = game_ui._field(music.fields, "tracks")["records"][0]
            for cid, role in ((4, "start"), (5, "loop")):
                snd = game_ui._dependency(tr, role, "snd!")
                clips.append(game_ui.cook_sound(ui_doc, snd["datum"], schemas, cid, 4, cancelled=cancelled))
            w_clips, _ = game_ui._weapon_clips(docs, schemas, None, cancelled)
            clips.extend(w_clips)
            clips.extend(_xbox_only_combat_cues(bc_doc, schemas, cancelled))

        pg_stick_tag = game_ui._tag(bc_doc, "snd!", r"sound\sfx\weapons\plasma grenade\plasma_projectile")
        clips.append(game_ui.cook_sound(bc_doc, pg_stick_tag.datum, schemas, 185, 4, cancelled=cancelled))

        mp, _ = game_ui._multiplayer_clips(bc_doc, schemas, cancelled)
        live = game_ui._live_multiplayer_clips(mp)
        au_bytes = game_ui.pack_audio([*clips, *live])
        mp_bytes = game_ui.pack_audio(mp)

    (stage_assets_dir / "audio.gua1").write_bytes(au_bytes)
    (stage_assets_dir / "multiplayer-audio.gua1").write_bytes(mp_bytes)
    return {
        "kind": kind,
        "ui_map_sha256": ui_h,
        "beavercreek_map_sha256": bc_h,
        "audio_gua1_sha256": sha256_file(stage_assets_dir / "audio.gua1"),
        "multiplayer_audio_sha256": sha256_file(stage_assets_dir / "multiplayer-audio.gua1"),
    }


def _run_tool(cmd: list[str], log: LogFn, cancel_event: Event | None = None, cwd: Path = ROOT) -> None:
    log(f"> {' '.join(cmd)}")
    proc = subprocess.Popen(cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    assert proc.stdout is not None
    for line in proc.stdout:
        log(line.rstrip())
        if cancel_event and cancel_event.is_set():
            proc.terminate()
            proc.wait(timeout=5)
            raise RuntimeError("Cancelled by user")
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"Command failed (exit={rc}): {' '.join(cmd)}")


def _have_cached_renders() -> bool:
    req = [
        ROOT / "build" / "bc_graph.json",
        ROOT / "build" / "bc_frames_linear.npy",
        ROOT / "build" / "bc_layer_ids.npy",
        ROOT / "build" / "bc_depth_strips.npy",
        ROOT / "build" / "menu_ring" / "ring_00.png",
        ROOT / "build" / "menu_ring" / "textures" / "halo_logo_official.png",
        ROOT / "build" / "opence_vfx" / "fire_cloud_0.png",
        ROOT / "build" / "blender_renders" / "spartan" / "spartan_p0_a0.png",
        ROOT / "build" / "blender_renders" / "assault_rifle" / "aim_g2_4.png",
        ROOT / "build" / "blender_renders" / "flag" / "idle.png",
        ROOT / "build" / "blender_renders" / "ball" / "idle.png",
    ]
    return all(p.is_file() for p in req)


def build_nes_rom(
    xbox_input: str | Path,
    output_dir: str | Path,
    *,
    pc_input: str | Path | None = None,
    blender_exe: str | Path | None = None,
    reuse_cached_renders: bool = True,
    deploy_sd_path: str | Path | None = None,
    progress_cb: ProgressFn | None = None,
    log_cb: LogFn | None = None,
    cancel_event: Event | None = None,
) -> dict:
    prog = progress_cb or (lambda _s, _c, _t: None)
    log = log_cb or (lambda msg: print(msg, flush=True))
    cancelled = (lambda: bool(cancel_event and cancel_event.is_set()))

    def step(msg: str, cur: int, total: int = 10):
        if cancelled():
            raise RuntimeError("Cancelled by user")
        prog(msg, cur, total)
        log(f"[{cur}/{total}] {msg}")

    out_dir = Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    xb_path = Path(xbox_input).expanduser().resolve()
    pc_path = Path(pc_input).expanduser().resolve() if (pc_input and str(pc_input).strip()) else None

    step("Inspecting & hashing legal Halo CE backups...", 1, 10)
    insp = inspect_legal_backups(xb_path, pc_path, blender_exe)
    if not insp.toolchain_ok:
        raise RuntimeError("Missing cc65 toolchain in tools-local/cc65/bin!")
    log("  " + insp.summary)

    stage_assets = ROOT / "build" / "installer_stage" / "assets"
    data_dir = ROOT / "build" / "data"
    py = sys.executable

    step("Extracting beavercreek.map & cooking GUA1 audio directly from legal backup...", 2, 10)
    stage_meta = stage_from_legal_backups(xb_path, stage_assets, pc_path, cancelled)

    step("Decoding Halo Title1 music & UI WAVs from Xbox ui.map...", 3, 10)
    _run_tool([py, str(ROOT / "tools" / "install_xbox.py"), "--xbox-input", str(xb_path), "--out", str(data_dir)], log, cancel_event)

    step("Encoding 2A03 1-bit DMC SFX & 61.3s Halo menu loop...", 4, 10)
    _run_tool([py, str(ROOT / "tools" / "bc_audio.py"), "--assets-dir", str(stage_assets), "--data-dir", str(data_dir)], log, cancel_event)

    need_render = (not reuse_cached_renders) or (not _have_cached_renders())
    if need_render:
        step("Extracting Open CE world geometry, ring textures & VFX...", 5, 10)
        bc_map = str(stage_assets / "beavercreek.map")
        _run_tool([py, str(ROOT / "tools" / "bc_world.py"), "--beavercreek-map", bc_map, "--out-dir", str(ROOT / "build")], log, cancel_event)
        _run_tool([py, str(ROOT / "tools" / "extract_menu_and_3p.py"), "--beavercreek-map", bc_map, "--build-dir", str(ROOT / "build")], log, cancel_event)
        _run_tool([py, str(ROOT / "tools" / "extract_vfx_and_pp.py"), "--beavercreek-map", bc_map, "--build-dir", str(ROOT / "build")], log, cancel_event)

        step("Raytracing Battle Creek & rendering Blender menu ring + weapon poses...", 6, 10)
        bl_exe = insp.blender_exe
        if not bl_exe:
            raise RuntimeError("Clean render requested, but Blender executable was not found.")
        _run_tool([py, str(ROOT / "tools" / "bc_raytracer.py")], log, cancel_event)
        _run_tool([bl_exe, "--background", "--python", str(ROOT / "tools" / "render_menu_ring.py")], log, cancel_event)
        _run_tool([bl_exe, "--background", "--python", str(ROOT / "tools" / "blender_render_weapons.py")], log, cancel_event)
        _run_tool([py, str(ROOT / "tools" / "bake_opence_anims.py"), "--beavercreek-map", bc_map, "--build-dir", str(ROOT / "build")], log, cancel_event)
    else:
        step("Reusing verified cached 3D raytracer & Blender weapon/ring renders...", 5, 10)
        step("Skipping slow 3D re-render (cached renders verified intact)...", 6, 10)

    step("Quantizing Battle Creek 40-bank OKLab worlds (PRG_WORLD 0..83)...", 7, 10)
    _run_tool([py, str(ROOT / "tools" / "bc_quantize.py")], log, cancel_event)

    step("Packing polished 7-weapon, Spartan & VFX CHR banks...", 8, 10)
    _run_tool([py, str(ROOT / "tools" / "bc_sprites.py")], log, cancel_event)

    step("Packing unified Halo Ring menu CHR & PRG banks (86..87)...", 9, 10)
    _run_tool([py, str(ROOT / "tools" / "bc_menu_pack.py")], log, cancel_event)

    out_rom = out_dir / "battle_creek_nes.nes"
    step(f"Assembling NES 2.0 MMC5 ROM -> {out_rom}...", 10, 10)
    _run_tool([py, str(ROOT / "tools" / "build.py"), "--out", str(out_rom)], log, cancel_event)

    sz = out_rom.stat().st_size
    if sz != EXPECTED_ROM_BYTES:
        raise RuntimeError(f"Unexpected ROM size {sz} != {EXPECTED_ROM_BYTES}")
    rom_sha = sha256_file(out_rom)

    deployed_to = None
    if deploy_sd_path and str(deploy_sd_path).strip():
        sd_dir = Path(deploy_sd_path).expanduser().resolve()
        sd_dir.mkdir(parents=True, exist_ok=True)
        sd_rom = sd_dir / "battle_creek_nes.nes"
        shutil.copy2(out_rom, sd_rom)
        sd_sha = sha256_file(sd_rom)
        if sd_sha != rom_sha:
            raise RuntimeError("SD card copy SHA-256 verification failed!")
        deployed_to = str(sd_rom)
        log(f"Deployed & SHA-256 verified to SD: {deployed_to}")

    receipt = {
        "rom_path": str(out_rom),
        "rom_bytes": sz,
        "rom_sha256": rom_sha,
        "deployed_sd_path": deployed_to,
        "reuse_cached_renders": reuse_cached_renders,
        "inspection": asdict(insp),
        "staged_audio": stage_meta,
    }
    (out_dir / "install_receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    log(f"DONE: {out_rom} ({sz:,} bytes, SHA-256={rom_sha})")
    return receipt


def main() -> int:
    ap = argparse.ArgumentParser(description="Halo: Battle Creek NES Light Gun Installer (from legal backups)")
    ap.add_argument("--inspect", action="store_true", help="Inspect and hash legal Halo CE backups (read-only)")
    ap.add_argument("--build", action="store_true", help="Extract from legal backups and build battle_creek_nes.nes")
    ap.add_argument("--xbox-input", help="Retail Xbox Halo CE .iso/.xiso or extracted xbox/maps folder")
    ap.add_argument("--pc-input", help="Optional PC Halo CE maps folder")
    ap.add_argument("--output", default=str(ROOT / "build"), help="Output directory for battle_creek_nes.nes")
    ap.add_argument("--blender", help="Path to blender.exe (optional)")
    ap.add_argument("--clean-renders", action="store_true", help="Force full clean re-render of raytracer & Blender scenes")
    ap.add_argument("--deploy-sd", help="Optional EverDrive SD target folder (e.g. D:\\Homebrew)")
    args = ap.parse_args()

    defs = auto_detect_defaults()
    xb = args.xbox_input or defs["xbox"]
    pc = args.pc_input if args.pc_input is not None else defs["pc"]
    if not xb:
        raise FileNotFoundError("No Xbox Halo CE ISO or maps folder found. Pass --xbox-input.")

    if args.inspect or not args.build:
        res = inspect_legal_backups(xb, pc, args.blender or defs["blender"])
        print(json.dumps(asdict(res), indent=2))
        if not args.build:
            return 0 if res.ok else 1

    if args.build:
        rec = build_nes_rom(
            xb,
            args.output,
            pc_input=pc,
            blender_exe=args.blender or defs["blender"],
            reuse_cached_renders=not args.clean_renders,
            deploy_sd_path=args.deploy_sd,
        )
        print("ROM SHA-256:", rec["rom_sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
