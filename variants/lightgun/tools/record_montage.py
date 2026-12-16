#!/usr/bin/env python3
"""Record & editorially cut a tight multi-mode, all-weapons, no-scope & scoped Sniper
headshots action montage directly from live Mesen emulation + cycle-accurate 2A03 audio.

Outputs:
  - build/battle_creek_action_montage.mp4 (896x672 4:3 CRT H.264/AAC mobile MP4)
  - artifacts mobile/battle_creek_action_montage.mp4
  - build/preview/montage_audit_sheet.png + mobile/montage_01..12.jpg
"""
from __future__ import annotations

import array
import json
import os
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from aspect_config import scale_to_crt_43  # noqa: E402
from record_demo import FPS, SAMPLE_RATE, synthesize_nes_audio  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MESEN = ROOT / "tools-local" / "mesen"
ROM = ROOT / "build" / "battle_creek_nes.nes"
LABELS = ROOT / "build" / "battle_creek_labels.txt"
WORK = ROOT / "build" / "montage_work"
MOB_DIR = ROOT / "build" / "preview" / "mobile"
ART_MOB = MOB_DIR
OUT_MP4 = ROOT / "build" / "battle_creek_action_montage.mp4"
AUDIT_PNG = ROOT / "build" / "preview" / "montage_audit_sheet.png"

CLIPS = (
    ("clip_01_slayer", "SLAYER — FULL ARSENAL"),
    ("clip_02_sniper_rocket", "SNIPER HEADSHOTS & ROCKET ARCH"),
    ("clip_03_ctf", "CAPTURE THE FLAG"),
    ("clip_04_oddball", "ODDBALL SKULL"),
)


def load_syms() -> dict[str, int]:
    labels = LABELS.read_text(encoding="utf-8")
    want = [
        "game_state", "game_mode", "cur_node", "cur_dir",
        "bot_node", "bot_vis", "bot_sx", "bot_sy", "bot_lod", "bot_ai_state",
        "bots_node", "bots_ai_state", "bots_vis", "bots_sx", "bots_sy", "bots_lod", "active_bot_idx", "bot_vis_spr_cnt",
        "score_p", "score_e", "aim_x", "aim_y", "zap_valid", "zap_opt_mode", "target_locked",
        "hit_flash_bot", "wpn_id", "wpn_mag", "wpn_fire_timer", "wpn_reload_timer",
        "wpn_melee_timer", "sniper_zoom", "bot_shield", "bot_sh_delay",
        "flash_timer", "blast_timer", "blast_pal", "tracer_timer", "proj_active",
        "proj_type", "pp_charge", "pp_overheat", "gren_active", "gren_type", "gren_stuck",
        "dmg_dir_timer", "dmg_dir_side", "drop_timer", "drop_node",
        "ctf_flag_carrier", "ctf_bot_carrier", "ctf_red_node", "ctf_banner_timer", "ctf_banner_type",
        "ball_carrier", "ball_node", "music_playing", "oam_buf",
    ]
    syms = {}
    for name in want:
        m = re.search(r"al ([0-9A-F]+) \." + name + r"\b", labels)
        assert m, f"Missing symbol: {name}"
        syms[name] = int(m.group(1), 16)
    return syms


def run_clip(clip_id: str, syms: dict[str, int]) -> dict:
    cdir = WORK / clip_id
    shutil.rmtree(cdir, ignore_errors=True)
    cdir.mkdir(parents=True, exist_ok=True)
    env = dict(
        os.environ,
        M_OUT=cdir.as_posix(),
        M_CLIP=clip_id,
        M_SYMS=";".join(f"{k}={v}" for k, v in syms.items()),
    )
    print(f"Recording Mesen clip {clip_id}...")
    res = subprocess.run(
        [
            str(MESEN / "Mesen.exe"),
            "--testRunner",
            (ROOT / "tools" / "record_montage_clip.lua").as_posix(),
            ROM.as_posix(),
            "--timeout=240",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=280,
    )
    print(f"  {clip_id} exit={res.returncode}")
    if res.stdout:
        print(" ", res.stdout.strip())
    if res.stderr:
        print(" ", res.stderr.strip())
    assert res.returncode == 0, f"Mesen montage clip {clip_id} failed!"
    ev = json.loads((cdir / "events.json").read_text(encoding="utf-8"))
    assert ev["max_spr_scanline"] <= 8, f"{clip_id} max_spr_scanline={ev['max_spr_scanline']} > 8!"
    return ev


def make_slate_rgb(title: str, sub: str) -> np.ndarray:
    """Crisp 256x224 NES Halo slate matching the classic Xbox cobalt palette."""
    img = Image.new("RGB", (256, 224), (0, 12, 56))
    d = ImageDraw.Draw(img)
    d.rectangle([16, 76, 239, 148], fill=(0, 32, 110), outline=(255, 255, 255))
    d.rectangle([18, 78, 237, 98], fill=(24, 80, 210))
    fnt = ImageFont.load_default()
    d.text((28, 84), title, fill=(255, 255, 255), font=fnt)
    d.text((28, 114), sub, fill=(140, 224, 255), font=fnt)
    return np.array(img, dtype=np.uint8)


def main():
    assert ROM.exists() and LABELS.exists(), "Build ROM first via tools/build.py"
    WORK.mkdir(parents=True, exist_ok=True)
    MOB_DIR.mkdir(parents=True, exist_ok=True)
    ART_MOB.mkdir(parents=True, exist_ok=True)

    (MESEN / "settings.json").write_text(
        json.dumps(
            {
                "Debug": {"ScriptWindow": {"AllowIoOsAccess": True}},
                "Nes": {
                    "Port1": {"Type": "NesController"},
                    "Port2": {"Type": "NesZapper"},
                    "RamPowerOnState": "Random",
                },
            }
        ),
        encoding="utf-8",
    )

    syms = load_syms()
    rom_bytes = ROM.read_bytes()
    clip_data = {}
    for cid, _ in CLIPS:
        clip_data[cid] = run_clip(cid, syms)

    # Assemble tight editorial cut into final_dir
    final_dir = WORK / "final_cut"
    shutil.rmtree(final_dir, ignore_errors=True)
    final_dir.mkdir(parents=True, exist_ok=True)

    out_idx = 0
    pcm_chunks: list[np.ndarray] = []

    def append_silence(n_frames: int, frame_img_256: np.ndarray):
        nonlocal out_idx
        want = int(round(n_frames * SAMPLE_RATE / FPS))
        pcm_chunks.append(np.zeros(want, dtype=np.float32))
        im = Image.fromarray(frame_img_256)
        for _ in range(n_frames):
            out_idx += 1
            im.save(final_dir / f"f{out_idx:05d}.png")

    def append_clip_range(cid: str, s_f: int, e_f: int, full_wav: np.ndarray, total_f: int):
        nonlocal out_idx
        s_f = max(1, int(s_f))
        e_f = min(total_f, int(e_f))
        if e_f <= s_f:
            return
        # Ensure even frame-pair boundary start for clean 60Hz dual palette phase
        if (s_f % 2) == 0 and s_f + 1 < e_f:
            s_f += 1
        cdir = WORK / cid
        for fi in range(s_f, e_f + 1):
            out_idx += 1
            shutil.copy2(cdir / f"f{fi:05d}.png", final_dir / f"f{out_idx:05d}.png")

        # Slice matching audio with 40ms edge fade-in/out for click-free editorial cuts
        sa0 = int(round((s_f - 1) * SAMPLE_RATE / FPS))
        sa1 = min(len(full_wav), int(round(e_f * SAMPLE_RATE / FPS)))
        seg_a = full_wav[sa0:sa1].copy()
        xf = min(len(seg_a) // 4, int(0.04 * SAMPLE_RATE))
        if xf > 8:
            seg_a[:xf] *= np.linspace(0.0, 1.0, xf, dtype=np.float32)
            seg_a[-xf:] *= np.linspace(1.0, 0.0, xf, dtype=np.float32)
        pcm_chunks.append(seg_a)

    # Synthesize per-clip audio and splice segments
    sub_notes = {
        "clip_01_slayer": "ALL 7 WEAPONS + STICKY PLASMA + DROPS + DIR EDGES",
        "clip_02_sniper_rocket": "AIR LIFT -> NO-SCOPE & 2X/10X SCOPED + 40X48 ROCKET",
        "clip_03_ctf": "INFILTRATE EAST BASE -> CAPTURE FLAG",
        "clip_04_oddball": "CONTROL SKULL + CLOSE-QUARTERS BASH",
    }

    audit_tiles: list[tuple[str, np.ndarray]] = []

    for cid, title in CLIPS:
        ev = clip_data[cid]
        cdir = WORK / cid
        tot_f = ev["total_frames"]
        writes = [tuple(map(int, line.split())) for line in (cdir / "apu.txt").read_text().splitlines() if line.strip()]
        raw_samples = synthesize_nes_audio(writes, tot_f, rom_bytes)
        wav_f = np.frombuffer(raw_samples, dtype=np.int16).astype(np.float32) / 32768.0

        # Cut directly between live gameplay clips without artificial title slates
        for sg in ev["segments"]:
            s_f, e_f = sg["s"], sg["e"]
            name = sg["name"]
            if cid == "clip_01_slayer" and name == "slayer_intro_pickups_frag":
                # Verify boot Halo Menu Theme choir + menu audio is unmistakably loud & present!
                menu_a0 = max(0, int(round((s_f - 1) * SAMPLE_RATE / FPS)))
                menu_a1 = min(len(wav_f), menu_a0 + int(2.2 * SAMPLE_RATE))
                menu_rms = float(np.sqrt(np.mean(wav_f[menu_a0:menu_a1] ** 2))) if menu_a1 > menu_a0 else 0.0
                print(f"  Menu Halo Theme audio RMS (first 2.2s): {menu_rms:.4f}")
                assert menu_rms > 0.03, f"Halo Menu Theme audio missing/too quiet! rms={menu_rms:.4f}"
            append_clip_range(cid, s_f, e_f, wav_f, tot_f)

        # Extract CRT-blended stills for adversarial visual review
        for lbl, kf in sorted(ev["stills"].items(), key=lambda kv: kv[1]):
            k0 = max(1, min(tot_f - 1, int(kf)))
            a0 = np.array(Image.open(cdir / f"f{k0:05d}.png").convert("RGB"), dtype=np.float32)[:224, :256]
            p1 = cdir / f"f{k0 + 1:05d}.png"
            if p1.exists():
                a1 = np.array(Image.open(p1).convert("RGB"), dtype=np.float32)[:224, :256]
                blend = np.round(0.5 * (a0 + a1)).astype(np.uint8)
            else:
                blend = a0.astype(np.uint8)
            audit_tiles.append((f"{cid}:{lbl}", blend))

    # Concatenate final WAV
    pcm_f = np.concatenate(pcm_chunks) if pcm_chunks else np.zeros(44100, dtype=np.float32)
    pcm_i16 = np.clip(np.round(pcm_f * 32767.0), -32768, 32767).astype(np.int16)
    wav_path = final_dir / "montage_sound.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm_i16.tobytes())

    dur_s = out_idx / FPS
    print(f"Montage total: {out_idx} frames ({dur_s:.1f}s @ {FPS:.2f} FPS), audio={len(pcm_i16)} samples")
    subprocess.check_call([
        "ffmpeg", "-y", "-loglevel", "error",
        "-framerate", f"{FPS}",
        "-start_number", "1",
        "-i", str(final_dir / "f%05d.png"),
        "-i", str(wav_path),
        "-vf", "crop=256:224:0:0,scale=896:672:flags=neighbor",
        "-c:v", "libx264", "-profile:v", "main", "-level", "4.0",
        "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-shortest", str(OUT_MP4),
    ])
    shutil.copy2(OUT_MP4, ART_MOB / OUT_MP4.name)
    print(f"Saved MP4: {OUT_MP4} ({OUT_MP4.stat().st_size / (1024*1024):.2f} MB)")

    # Save contact sheet & individual 896x672 mobile JPEGs for adversarial art review
    cols = 4
    rows = max(1, (len(audit_tiles) + cols - 1) // cols)
    sheet = Image.new("RGB", (cols * 256, rows * 224), (0, 0, 0))
    for i, (lbl, arr) in enumerate(audit_tiles):
        r, c = divmod(i, cols)
        tile_im = Image.fromarray(arr)
        d = ImageDraw.Draw(tile_im)
        d.rectangle([0, 210, 255, 223], fill=(0, 0, 0))
        d.text((4, 212), lbl[:40], fill=(255, 255, 160))
        sheet.paste(tile_im, (c * 256, r * 224))
    AUDIT_PNG.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(AUDIT_PNG)

    # Save key 896x672 CRT JPEGs covering every requested feature for mobile & audit
    wanted_labels = (
        "menu_main", "menu_map", "world_pickups", "directional_dmg_edge",
        "sticky_plasma_stick", "sticky_plasma_blast", "dropped_loot",
        "grenade_throw", "action_grenade", "pistol_kill", "melee_bash", "plasma_rifle",
        "plasma_pistol_charge", "plasma_pistol_overcharge",
        "needler_fire", "needler_supercombine",
        "sniper_ledge_down", "sniper_noscope", "sniper_2x", "sniper_10x",
        "rocket_arch_down", "rocket_arch",
        "ctf_flag_stand", "ctf_flag_dropped", "ctf_flag_returned", "ctf_flag_carry", "ctf_flag_melee_kill", "ctf_flag_capture",
        "oddball_stand", "oddball_hold", "oddball_melee_kill",
    )
    saved_j = 0
    for lbl in wanted_labels:
        match = next(((l, a) for (l, a) in audit_tiles if l.endswith(":" + lbl)), None)
        if match is not None:
            saved_j += 1
            im43 = scale_to_crt_43(Image.fromarray(match[1]), Image.Resampling.NEAREST)
            fname = f"montage_{saved_j:02d}_{lbl}.jpg"
            im43.save(MOB_DIR / fname, format="JPEG", quality=92, progressive=False, optimize=True)
            im43.save(ART_MOB / fname, format="JPEG", quality=92, progressive=False, optimize=True)
    print(f"Saved {AUDIT_PNG} ({len(audit_tiles)} tiles) and {saved_j} 896x672 JPEGs!")


if __name__ == "__main__":
    main()
