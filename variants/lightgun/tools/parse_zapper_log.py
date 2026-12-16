#!/usr/bin/env python3
"""Parse Battle Creek NES Battery-Backed WRAM Calibration & Zapper Telemetry Log.

Reads the 512-byte BCAL calibration & telemetry region ($7200-$73FF, file offset
0x1200..0x13FF inside an 8 KB EverDrive N8 Pro `.srm` or Mesen `.sav` file,
or 0x0000..0x01FF if given a raw 512-byte slice), validates the XOR checksum,
prints a detailed report + shot log table, and saves `build/zapper_calibration_log.txt`.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_TXT = ROOT / "build" / "zapper_calibration_log.txt"

WPN_NAMES = [
    "AR",
    "PISTOL",
    "PLASMA_R",
    "PLASMA_P",
    "NEEDLER",
    "SNIPER",
    "ROCKET",
    "UNKNOWN",
]
KIND_NAMES = [
    "CAL_PT",
    "CAL_RANGE",
    "MATCH",
    "PP_OVER",
    "BURST",
    "KIND5",
    "KIND6",
    "KIND7",
]
PTS = [(128, 112), (72, 80), (184, 80), (128, 164)]
OPT_MODES = ("AUTO", "ON", "OFF")
AID_MODES = ("FAST", "BEACON", "AUTO-BN", "CLASSIC")
OPT_RES = ("NONE", "OPT_MISS", "OPT_HIT", "GLARE_ABORT")
CRT_THRESH_NAMES = ("$07 (20 IRE)", "$17 (45 IRE)", "$10 (65 IRE)", "$20+ (Dim CRT)")


def s8(b: int) -> int:
    return b - 256 if b >= 128 else b


def resolve_input(argv: list[str]) -> Path:
    if len(argv) >= 2:
        return Path(argv[1])
    candidates = [
        Path(r"D:\EDN8\gamedata\battle_creek_nes.nes\bram.srm"),
        Path(r"D:\EDN8\SAVE\battle_creek_nes.srm"),
        Path(r"D:\EDN8\SAVE\battle_creek_nes.sav"),
        ROOT / "build" / "preview" / "test_wram.bin",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def main() -> int:
    in_path = resolve_input(sys.argv)
    if not in_path.exists():
        print(f"ERROR: Save/WRAM file not found: {in_path}")
        print("Pass a path: python tools/parse_zapper_log.py <path_to.srm_or.sav>")
        return 1

    raw = in_path.read_bytes()
    if len(raw) == 512:
        blk = raw
    elif len(raw) >= 0x1400:
        blk = raw[0x1200:0x1400]
    else:
        print(f"ERROR: Unexpected file size {len(raw)} bytes (expected 8192 or 512 bytes): {in_path}")
        return 1

    hdr = blk[:32]
    ring = blk[32:32 + 480]

    magic = hdr[0:4]
    ver = hdr[4]
    chk_calc = 0xA5
    for b in hdr[:31]:
        chk_calc ^= b
    chk_stored = hdr[31]

    if magic != b"BCAL" or ver not in (1, 2):
        print(f"ERROR: Invalid BCAL header in {in_path} (magic={magic!r}, ver={ver})")
        return 1
    if chk_calc != chk_stored:
        print(f"ERROR: Checksum mismatch in {in_path}: calc=0x{chk_calc:02X} != stored=0x{chk_stored:02X}")
        return 1

    cal_x = s8(hdr[5])
    cal_y = s8(hdr[6])
    burst_en = hdr[7] & 1
    cal_runs = hdr[8]
    cal_shots = hdr[9]
    cal_hits = hdr[10]
    bc_shots = hdr[11]
    bc_hits = hdr[12]
    trig_min_f = hdr[13]
    trig_max_f = hdr[14]
    last_hold_f = hdr[15]
    log_head = hdr[16]
    log_count = min(60, hdr[17])
    log_seq = hdr[18]
    flags = hdr[19]
    zap_present = bool(flags & 1)
    zap_invert = bool(flags & 2)
    ever_cal = bool(flags & 4)
    hw_mode = bool(flags & 8)
    crt_detected = bool(flags & 16)
    opt_mode = hdr[20]
    cal_avg_span = hdr[21]
    cal_dx_span = s8(hdr[22])
    aim_aid = hdr[23] if ver >= 2 else 0
    opt_res = hdr[24] if ver >= 2 else 0
    crt_thresh = hdr[25] if ver >= 2 else 0

    lines: list[str] = []
    lines.append(f"Battle Creek NES Zapper Calibration & Telemetry Log")
    lines.append(f"Source File      : {in_path} ({len(raw)} bytes, BCAL v{ver}, chk=0x{chk_stored:02X} OK)")
    lines.append(f"Saved Offset     : cal_x={cal_x:+d} px, cal_y={cal_y:+d} px")
    lines.append(f"Trigger Options  : auto_burst={'ON' if burst_en else 'OFF'}, zap_present={zap_present}, trig_invert={zap_invert}, calibrated={ever_cal}")
    opt_name = OPT_MODES[opt_mode] if opt_mode < len(OPT_MODES) else f"MODE{opt_mode}"
    aid_name = AID_MODES[aim_aid] if aim_aid < len(AID_MODES) else f"AID{aim_aid}"
    res_name = OPT_RES[opt_res] if opt_res < len(OPT_RES) else f"RES{opt_res}"
    cth_name = CRT_THRESH_NAMES[crt_thresh] if crt_thresh < len(CRT_THRESH_NAMES) else f"TH{crt_thresh}"
    lines.append(
        f"Auto-Detect CRT  : optical_mode={opt_name}, aim_aid={aid_name}, last_opt={res_name}, crt_min_luma={cth_name}, "
        f"hw_mode={'CRT_OPTICAL' if hw_mode else 'HYBRID'}, crt_cone_detected={crt_detected}, "
        f"avg_cone={cal_avg_span} bands (~{cal_avg_span * 11} lines), dx_linearity={cal_dx_span:+d} px (ref +112 px)"
    )
    lines.append(f"Calibration Runs : {cal_runs}")
    if trig_min_f != 0xFF and trig_max_f > 0:
        lines.append(
            f"Trigger Hold (60Hz): min={trig_min_f}f ({trig_min_f*16.67:.1f}ms), "
            f"max={trig_max_f}f ({trig_max_f*16.67:.1f}ms), "
            f"last={last_hold_f}f ({last_hold_f*16.67:.1f}ms)"
        )
    else:
        lines.append("Trigger Hold (60Hz): no completed pulses recorded yet")

    cal_acc = f"{(100.0 * cal_hits / cal_shots):.1f}%" if cal_shots else "N/A"
    bc_acc = f"{(100.0 * bc_hits / bc_shots):.1f}%" if bc_shots else "N/A"
    lines.append(f"Calibration Shots: {cal_hits}/{cal_shots} ({cal_acc})")
    lines.append(f"Battle Creek Match: {bc_hits}/{bc_shots} ({bc_acc})")
    lines.append(f"Telemetry Ring   : count={log_count}/60, head={log_head}, seq={log_seq}")
    lines.append("")

    start_idx = (log_head - log_count) % 60 if log_count else 0
    cal_dx_list: list[int] = []
    cal_dy_list: list[int] = []

    if log_count:
        lines.append("IDX  KIND       WPN       REF(X,Y)    UNCAL(X,Y)  AIM(X,Y)    ERR(dx,dy)  VALID  HIT   LOD/PT  HOLD")
        lines.append("-" * 102)
        for i in range(log_count):
            slot = (start_idx + i) % 60
            rec = ring[slot * 8:(slot + 1) * 8]
            b0, rx, ry, ux, uy, ax, ay, b7 = rec
            kind = (b0 >> 5) & 7
            wpn = (b0 >> 2) & 7
            valid = bool(b0 & 2)
            hit = bool(b0 & 1)
            lod_pt = (b7 >> 4) & 0x0F
            hold_f = b7 & 0x0F

            ref_str = "---" if rx == 0xFF else f"({rx:3d},{ry:3d})"
            unc_str = "---" if ux == 0xFF else f"({ux:3d},{uy:3d})"
            aim_str = f"({ax:3d},{ay:3d})"
            if rx != 0xFF and ux != 0xFF:
                dx = rx - ux
                dy = ry - uy
                err_str = f"({dx:+4d},{dy:+4d})"
                if kind == 0 and valid:
                    cal_dx_list.append(dx)
                    cal_dy_list.append(dy)
            else:
                err_str = "---"

            lines.append(
                f"{i:3d}  {KIND_NAMES[kind]:9s}  {WPN_NAMES[wpn]:8s}  "
                f"{ref_str:10s}  {unc_str:10s}  {aim_str:10s}  {err_str:10s}  "
                f"{'YES' if valid else 'NO ':5s}  {'HIT ' if hit else 'MISS'}  "
                f"{lod_pt:4d}    {hold_f:2d}f"
            )
    else:
        lines.append("(No shot records in ring buffer yet)")

    lines.append("")
    if cal_dx_list:
        mean_dx = sum(cal_dx_list) / len(cal_dx_list)
        mean_dy = sum(cal_dy_list) / len(cal_dy_list)
        lines.append(
            f"Mean Valid CAL_PT Offset Over {len(cal_dx_list)} Samples: "
            f"dx={mean_dx:+.2f} px (rec zap_cal_x={round(mean_dx):+d}), "
            f"dy={mean_dy:+.2f} px (rec zap_cal_y={round(mean_dy):+d})"
        )
    else:
        lines.append(f"Active Hardware Bias Recommendation: cal_x={cal_x:+d}, cal_y={cal_y:+d}")

    report = "\n".join(lines) + "\n"
    OUT_TXT.parent.mkdir(parents=True, exist_ok=True)
    OUT_TXT.write_text(report, encoding="utf-8")
    print(report, end="")
    print(f"Saved report -> {OUT_TXT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
