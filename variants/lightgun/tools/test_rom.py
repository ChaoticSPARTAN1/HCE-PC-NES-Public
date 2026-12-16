#!/usr/bin/env python3
"""Step 8a: Run automated Battle Creek NES ROM tests in staged Mesen."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MESEN = ROOT / "tools-local" / "mesen"
ROM = ROOT / "build" / "battle_creek_nes.nes"
LABELS = ROOT / "build" / "battle_creek_labels.txt"
OUT = ROOT / "build" / "preview"
OUT.mkdir(parents=True, exist_ok=True)


def main():
    assert ROM.exists() and LABELS.exists(), "Build ROM first via tools/build.py"
    labels = LABELS.read_text(encoding="utf-8")
    want = [
        "game_state", "zap_present", "zap_valid", "zap_x", "zap_y",
        "aim_x", "aim_y", "nt_show_bit", "cur_node", "cur_dir",
        "bot_node", "bot_vis", "bot_sx", "bot_sy", "bot_lod",
        "bot_ai_state", "bot_shield", "bot_hp", "score_p", "score_e",
        "hit_flash_bot", "wpn_id", "wpn_gx", "wpn_gy", "spr_bank1",
        "spr_bank2", "spr_bank2_hi", "wpn_melee_timer", "wpn_gren_timer",
        "wpn_jump_timer", "wpn_reload_timer", "flash_timer", "bot_rech_wipe",
        "zap_raw_x", "zap_raw_y", "zap_k_band", "zap_k_phase", "zap_k_rem", "zap_k_idx", "zap_lost", "frame_lo", "target_locked", "zap_dither", "stream_state",
        "zap_scan_bands", "zap_process", "zap_band_kernel", "player_hp", "pad1", "pad1_new", "loop_phase", "stream_state", "zap_cur_band", "zap_sync_line",
        "oam_buf", "fwd_lo", "fwd_hi", "lat_lo", "lat_hi",
        "sp_depth_half", "rel_dx_lo", "rel_dx_hi", "rel_dy_lo", "rel_dy_hi",
        "frame_depth_buf", "cur_frame_lo", "cur_frame_hi",
        "menu_screen", "menu_cursor", "bg_chr_quad", "spr_pal_a", "spr_pal_b",
        "bots_node", "bots_next_node", "bots_move_t", "tracer_kind", "vfx_bank_busy",
        "frame_depth_top", "frame_depth_bot", "bot_vis_spr_cnt", "sniper_zoom", "ppu_mask_val",
        "game_mode", "bot_angle", "ctf_flag_carrier", "ball_carrier", "hit_flash_pl",
        "combat_melee_player", "item_en_tbl", "bots_angle", "bots_vis", "bots_ai_state",
        "active_bot_idx", "bots_shield", "bots_hp", "pp_charge", "pp_overheat",
        "zap_cal_x", "zap_cal_y", "zap_burst_en", "cal_phase", "cal_pt_idx",
        "cal_tx", "cal_ty", "wpn_burst_rem", "wpn_mag",
        "zap_opt_mode", "zap_hw_mode", "zap_crt_detected", "opt_hit_bot", "opt_flash_state", "cal_hits_sess",
        "zap_aim_aid", "opt_last_res", "zap_window", "cal_crt_thresh", "game_paused", "end_timer", "go_res_str", "go_score_str",
    ]
    syms = {}
    for name in want:
        m = re.search(r"al ([0-9A-F]+) \." + name + r"\b", labels)
        assert m, f"Missing debug symbol: {name}"
        syms[name] = int(m.group(1), 16)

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

    env = dict(
        os.environ,
        H_OUT=OUT.as_posix(),
        H_SYMS=";".join(f"{k}={v}" for k, v in syms.items()),
    )
    res = subprocess.run(
        [
            str(MESEN / "Mesen.exe"),
            "--testRunner",
            (ROOT / "tools" / "test_rom.lua").as_posix(),
            ROM.as_posix(),
            "--timeout=60",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    print("Mesen exit:", res.returncode)
    if res.stdout:
        print(res.stdout.strip())
    if res.stderr:
        print(res.stderr.strip())
    sys.exit(res.returncode)


if __name__ == "__main__":
    main()
