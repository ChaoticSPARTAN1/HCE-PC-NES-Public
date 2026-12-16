#!/usr/bin/env python3
"""Step 1B (V4.1): Owned-input Xbox Halo CE Installer (ISO / XISO / ui.map).

Reads directly from the user's retail Xbox Halo: Combat Evolved ISO (.iso/.xiso,
including Redump XGD1 partition 0x18300000 and standalone XDVDFS XISO) or extracted
Xbox maps/ui.map (cache v5, build 01.10.12.2276). Zero invented music or SFX!

Extracts the full permutation chains for:
  - sound\\music\\title1\\title1 -> start (sound\\music\\title1\\in)
  - sound\\music\\title1\\title1 -> loop  (sound\\music\\title1\\loop)
  - sound\\sfx\\ui\\cursor, forward, back

Outputs uncompressed mono PCM16 WAVs + build/data/xbox_audio_receipt.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OPENCE_ROOT = ROOT / "vendor" / "opence"
if str(OPENCE_ROOT) not in sys.path:
    sys.path.insert(0, str(OPENCE_ROOT))

from installer import (  # noqa: E402
    audio_codec,
    audio_source,
    bitmaps,
    cache,
    inputs,
    layouts,
    tagrecords,
    xiso,
)

bitmaps.pillow_image = lambda: Image


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _discover_xbox_source(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit).expanduser()
        if not p.exists():
            raise FileNotFoundError(f"Specified --xbox-input does not exist: {p}")
        return p.resolve()

    env_val = os.environ.get("NES_HALO_XBOX_INPUT", "").strip()
    if env_val:
        p = Path(env_val).expanduser()
        if p.exists():
            return p.resolve()

    cfg_path = ROOT / "assets-local" / "installer.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            for key in ("xbox_input", "xbox_source"):
                val = cfg.get(key)
                if val and Path(val).expanduser().exists():
                    return Path(val).expanduser().resolve()
        except Exception:
            pass

    for folder in (ROOT / "assets-source", ROOT / "assets-local"):
        if folder.is_dir():
            for ext in ("*.iso", "*.xiso"):
                for cand in sorted(folder.glob(ext)):
                    return cand.resolve()

    direct_ui = ROOT / "assets-source" / "ui.map"
    if direct_ui.is_file():
        return direct_ui.resolve()

    env_maps = os.environ.get("HALO_XBOX_MAPS_DIR", "").strip()
    if env_maps:
        p = Path(env_maps).expanduser()
        if p.exists():
            return p.resolve()

    local_xbox = ROOT / "inputs" / "xbox"
    if (local_xbox / "ui.map").is_file() or (local_xbox / "maps" / "ui.map").is_file():
        return local_xbox.resolve()

    raise FileNotFoundError(
        "No retail Xbox Halo CE .iso or ui.map found. Pass --xbox-input <Halo.iso | xbox/maps | ui.map> "
        "or set HALO_XBOX_MAPS_DIR / NES_HALO_XBOX_INPUT."
    )


def _open_ui_map(src: Path):
    """Return (CacheDocument, source_kind, ui_map_sha256, source_desc)."""
    if src.is_file() and src.suffix.lower() in (".iso", ".xiso"):
        disc = xiso.inspect_iso(src)
        entry = disc.files.get("maps/ui.map")
        if entry is None:
            raise FileNotFoundError(f"Xbox ISO {src} is missing maps/ui.map")
        ui_hash = xiso.hash_entry(disc, entry)
        item = inputs.InputFile(
            alias="xbox/ui.map",
            path=disc.path,
            version=5,
            cache_id="ui",
            kind=2,
            resource_type=None,
            container_offset=entry.offset,
            container_bytes=entry.size,
        )
        obs = inputs._observe(item)
        doc = cache.read_cache(obs, ui_hash)
        return doc, f"xbox_iso ({disc.format_name})", ui_hash, f"{disc.path} -> {entry.path}"

    if src.is_file():
        ui_path = src
    else:
        ui_path = src / "ui.map" if (src / "ui.map").is_file() else src / "maps" / "ui.map"
    if not ui_path.is_file():
        raise FileNotFoundError(f"Could not find ui.map under {src}")

    ui_hash = _sha256_file(ui_path)
    item = inputs.InputFile(
        alias="xbox/ui.map",
        path=ui_path,
        version=5,
        cache_id="ui",
        kind=2,
        resource_type=None,
    )
    obs = inputs._observe(item)
    doc = cache.read_cache(obs, ui_hash)
    return doc, "xbox_maps_folder", ui_hash, str(ui_path)


def _decode_sound_chain(doc, datum: int, schemas, chain_all: bool = True):
    snd = audio_source.decode_sound(doc, datum, schemas)
    rows = [p for p in snd.permutations if p.pitch_range == 0]
    by_idx = {p.permutation: p for p in rows}
    roots = audio_source.root_permutations(snd, pitch_range=0)
    if not roots:
        raise RuntimeError(f"No pitch_range=0 root permutation found in {snd.path}")

    order = []
    cur = roots[0]
    seen = set()
    while cur != -1:
        assert cur not in seen, f"Cycle in sound permutation chain: {snd.path}"
        seen.add(cur)
        p = by_idx[cur]
        order.append(p)
        if not chain_all:
            break
        cur = p.next_permutation

    parts = []
    enc_formats = set()
    for p in order:
        enc_formats.add(p.encoding)
        pcm_raw = audio_codec.decode_pcm16(p.samples, p.encoding, snd.channels)
        arr = np.frombuffer(pcm_raw, dtype="<i2")
        if snd.channels == 2:
            stereo = arr.reshape(-1, 2).astype(np.int32)
            mono = ((stereo[:, 0] + stereo[:, 1]) // 2).astype("<i2")
        else:
            mono = arr.astype("<i2")
        parts.append(mono)

    full_mono = np.concatenate(parts) if len(parts) > 1 else parts[0]
    meta = {
        "path": snd.path,
        "datum": snd.datum,
        "sample_rate": snd.sample_rate,
        "channels": snd.channels,
        "permutations_chained": len(order),
        "formats": sorted(enc_formats),
        "samples": int(len(full_mono)),
        "duration_s": round(len(full_mono) / float(snd.sample_rate), 3),
    }
    return full_mono, snd.sample_rate, meta


def _write_wav(path: Path, mono_i16: np.ndarray, sample_rate: int) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(mono_i16.tobytes())
    return _sha256_file(path)


def _field(fields, name: str):
    for f in fields:
        if f["name"] == name:
            return f
    raise KeyError(f"Field '{name}' not found")


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract Xbox Halo CE title1 theme + UI audio directly from ISO/ui.map")
    ap.add_argument("--xbox-input", help="Retail Xbox Halo CE .iso/.xiso or extracted xbox maps folder / ui.map")
    ap.add_argument("--out", default=str(ROOT / "build" / "data"), help="Output directory (default: build/data)")
    args = ap.parse_args()

    out_dir = Path(args.out).resolve()
    src = _discover_xbox_source(args.xbox_input)
    print(f"Inspecting Xbox Halo source: {src}")
    doc, source_kind, ui_hash, source_desc = _open_ui_map(src)
    schemas = layouts.LayoutCatalog()

    # Locate lsnd sound\music\title1\title1
    lsnd_tag = next((t for t in doc.tags if t.group == "lsnd" and t.path == r"sound\music\title1\title1"), None)
    if lsnd_tag is None:
        raise RuntimeError(r"Required tag sound\music\title1\title1 missing from xbox/ui.map")
    lsnd_rec = tagrecords.read_tag(doc, lsnd_tag.datum, schemas)
    tracks = _field(lsnd_rec.fields, "tracks")["records"]
    assert len(tracks) >= 1, "title1 lsnd has no tracks"

    start_dep = _field(tracks[0], "start")["dependency"]
    loop_dep = _field(tracks[0], "loop")["dependency"]
    assert start_dep["group"] == "snd!" and loop_dep["group"] == "snd!"

    in_pcm, in_hz, in_meta = _decode_sound_chain(doc, start_dep["datum"], schemas, chain_all=True)
    lp_pcm, lp_hz, lp_meta = _decode_sound_chain(doc, loop_dep["datum"], schemas, chain_all=True)

    in_wav = out_dir / "xbox_title1_in.wav"
    lp_wav = out_dir / "xbox_title1_loop.wav"
    in_meta["wav_path"] = str(in_wav)
    in_meta["wav_sha256"] = _write_wav(in_wav, in_pcm, in_hz)
    lp_meta["wav_path"] = str(lp_wav)
    lp_meta["wav_sha256"] = _write_wav(lp_wav, lp_pcm, lp_hz)

    ui_sfx = {}
    for cname in ("cursor", "forward", "back"):
        t = next((x for x in doc.tags if x.group == "snd!" and x.path == f"sound\\sfx\\ui\\{cname}"), None)
        if t is None:
            raise RuntimeError(f"Missing UI tag sound\\sfx\\ui\\{cname}")
        pcm, hz, meta = _decode_sound_chain(doc, t.datum, schemas, chain_all=False)
        wp = out_dir / f"xbox_ui_{cname}.wav"
        meta["wav_path"] = str(wp)
        meta["wav_sha256"] = _write_wav(wp, pcm, hz)
        ui_sfx[cname] = meta

    p8_path = OPENCE_ROOT / "assets-local" / "codecs" / "p8" / "p8-normal.argb"
    p8_pal = bitmaps.P8Palette(p8_path.read_bytes(), hashlib.sha256(p8_path.read_bytes()).hexdigest())
    tex_out = out_dir.parent / "menu_ring" / "textures"
    tex_out.mkdir(parents=True, exist_ok=True)
    ui_bitms = [
        (r"ui\shell\main_menu\halo_logo",         "halo_logo_official.png"),
        (r"scenery\halo\bitmaps\halo outer ring", "halo_outer_ring.png"),
        (r"scenery\halo\bitmaps\halo inner ring", "halo_inner_ring.png"),
        (r"sky\sky_x10\bitmaps\galaxy",           "galaxy.png"),
        (r"sky\space\bitmaps\stars",              "stars_ui.png"),
        (r"sky\planets\threshold space",          "threshold_ui.png"),
    ]
    ui_tex_hashes = {}
    for bpath, out_name in ui_bitms:
        bt = next((x for x in doc.tags if x.group == "bitm" and x.path == bpath), None)
        if bt is None:
            raise RuntimeError(f"Missing UI bitmap {bpath} in xbox/ui.map")
        recs = bitmaps.records(doc, bt.datum, schemas)
        dec = bitmaps.decode_plane(doc, recs[0], external=None, palette=p8_pal)
        im = Image.frombytes("RGBA", (dec["width"], dec["height"]), dec["rgba"])
        out_p = tex_out / out_name
        im.save(out_p)
        ui_tex_hashes[out_name] = {
            "path": bpath,
            "size": [dec["width"], dec["height"]],
            "sha256": _sha256_file(out_p),
        }

    receipt = {
        "source_kind": source_kind,
        "source_location": source_desc,
        "ui_map_sha256": ui_hash,
        "lsnd_tag": lsnd_tag.path,
        "lsnd_datum": lsnd_tag.datum,
        "title1_in": in_meta,
        "title1_loop": lp_meta,
        "ui_sfx": ui_sfx,
        "ui_menu_textures": ui_tex_hashes,
    }
    receipt_path = out_dir / "xbox_audio_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    print(
        f"Extracted Xbox Halo audio from {source_kind} (ui.map SHA256={ui_hash[:16]}...):\n"
        f"  title1_in  : {in_meta['permutations_chained']} perms @ {in_hz}Hz -> {in_meta['duration_s']}s ({in_wav.name})\n"
        f"  title1_loop: {lp_meta['permutations_chained']} perms @ {lp_hz}Hz -> {lp_meta['duration_s']}s ({lp_wav.name})\n"
        f"  Receipt    : {receipt_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
