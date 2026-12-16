#!/usr/bin/env python3
"""Responsive Tkinter GUI front-end for building Halo: Battle Creek — NES Light Gun
from legal retail backups (Xbox CE ISO / maps + optional PC CE maps).
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from nes_installer import (  # noqa: E402
    EXPECTED_ROM_BYTES,
    auto_detect_defaults,
    build_nes_rom,
    inspect_legal_backups,
)


class NesInstallerApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("Halo: Battle Creek — NES Light Gun Installer")
        root.minsize(780, 580)
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, weight=1)

        defs = auto_detect_defaults()
        panel = ttk.Frame(root, padding=18)
        panel.grid(sticky="nsew")
        panel.columnconfigure(1, weight=1)
        panel.rowconfigure(13, weight=1)

        ttk.Label(
            panel,
            text="Halo: Battle Creek — NES Light Gun Installer",
            font=("TkDefaultFont", 16, "bold"),
        ).grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(
            panel,
            text="Select your legal Xbox Halo CE ISO/maps folder (and optional PC maps folder) to build battle_creek_nes.nes.",
        ).grid(row=1, column=0, columnspan=4, sticky="w", pady=(4, 14))

        self.fields: dict[str, tk.StringVar] = {}
        self.widgets: list[ttk.Widget] = []
        iso_filters = (("Xbox ISO / XISO", "*.iso *.xiso"), ("All files", "*.*"))
        exe_filters = (("Blender executable", "*.exe"), ("All files", "*.*"))

        specs = (
            ("xbox", "Xbox Halo CE ISO or maps folder", defs["xbox"]),
            ("pc", "PC Halo CE maps folder (optional)", defs["pc"]),
            ("output", "Output ROM folder", defs["output"]),
            ("blender", "Blender 5.x executable", defs["blender"]),
            ("deploy_sd", "EverDrive SD folder (optional)", defs["deploy_sd"]),
        )
        for row, (key, label, init_val) in enumerate(specs, start=2):
            ttk.Label(panel, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=4)
            var = tk.StringVar(value=init_val)
            self.fields[key] = var
            entry = ttk.Entry(panel, textvariable=var, width=58)
            entry.grid(row=row, column=1, sticky="ew", pady=4)

            def browse_dir(v=var):
                sel = filedialog.askdirectory(parent=root)
                if sel:
                    v.set(sel)

            if key == "xbox":
                def browse_iso(v=var):
                    sel = filedialog.askopenfilename(parent=root, filetypes=iso_filters)
                    if sel:
                        v.set(sel)

                b_iso = ttk.Button(panel, text="Browse ISO", command=browse_iso)
                b_iso.grid(row=row, column=2, padx=(8, 0), pady=4)
                b_dir = ttk.Button(panel, text="Browse Folder", command=browse_dir)
                b_dir.grid(row=row, column=3, padx=(6, 0), pady=4)
                self.widgets.extend((entry, b_iso, b_dir))
            elif key == "blender":
                def browse_exe(v=var):
                    sel = filedialog.askopenfilename(parent=root, filetypes=exe_filters)
                    if sel:
                        v.set(sel)

                b = ttk.Button(panel, text="Browse EXE", command=browse_exe)
                b.grid(row=row, column=2, columnspan=2, sticky="ew", padx=(8, 0), pady=4)
                self.widgets.extend((entry, b))
            else:
                b = ttk.Button(panel, text="Browse Folder", command=browse_dir)
                b.grid(row=row, column=2, columnspan=2, sticky="ew", padx=(8, 0), pady=4)
                self.widgets.extend((entry, b))

        self.reuse_renders = tk.BooleanVar(value=True)
        chk_reuse = ttk.Checkbutton(
            panel,
            text="Reuse verified cached 3D Blender & raytracer renders (uncheck for full clean render)",
            variable=self.reuse_renders,
        )
        chk_reuse.grid(row=7, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self.widgets.append(chk_reuse)

        self.deploy_sd_chk = tk.BooleanVar(value=bool(defs["deploy_sd"]))
        chk_sd = ttk.Checkbutton(
            panel,
            text="Deploy & SHA-256 verify ROM to EverDrive SD path (e.g. D:\\Homebrew\\battle_creek_nes.nes)",
            variable=self.deploy_sd_chk,
        )
        chk_sd.grid(row=8, column=0, columnspan=4, sticky="w", pady=(4, 0))
        self.widgets.append(chk_sd)

        self.status = tk.StringVar(
            value=f"Ready. Produces {EXPECTED_ROM_BYTES:,}-byte MMC5 NES 2.0 ROM from your legal backups."
        )
        self.progress_text = tk.StringVar(value="No task running")
        self.progress_bar = ttk.Progressbar(panel, maximum=100)
        self.progress_bar.grid(row=9, column=0, columnspan=4, sticky="ew", pady=(12, 4))
        ttk.Label(panel, textvariable=self.progress_text).grid(row=10, column=0, columnspan=4, sticky="w")
        ttk.Label(panel, textvariable=self.status, wraplength=720).grid(
            row=11, column=0, columnspan=4, sticky="w", pady=(4, 8)
        )

        actions = ttk.Frame(panel)
        actions.grid(row=12, column=0, columnspan=4, sticky="w", pady=(0, 8))
        self.inspect_btn = ttk.Button(actions, text="Inspect & Hash Backups", command=lambda: self.start("inspect"))
        self.inspect_btn.grid(row=0, column=0, padx=(0, 8))
        self.build_btn = ttk.Button(actions, text="Build NES ROM", command=lambda: self.start("build"))
        self.build_btn.grid(row=0, column=1, padx=(0, 8))
        self.cancel_btn = ttk.Button(actions, text="Cancel", command=self.cancel, state="disabled")
        self.cancel_btn.grid(row=0, column=2, padx=(0, 8))
        self.open_btn = ttk.Button(actions, text="Open Output Folder", command=self.open_output, state="disabled")
        self.open_btn.grid(row=0, column=3, padx=(0, 8))
        ttk.Button(
            actions,
            text="About",
            command=lambda: messagebox.showinfo(
                "About Halo: Battle Creek NES",
                "MMC5 + Zapper NES Port built locally from owned Halo CE backups.\n"
                "Includes 40-bank ExGrafix worlds, polished 7-weapon hybrid sprites,\n"
                "unified 3D Halo Ring menu, Zapper calibration & Slayer/CTF/Oddball.",
                parent=root,
            ),
        ).grid(row=0, column=4)
        self.action_buttons = [self.inspect_btn, self.build_btn]

        self.log_box = scrolledtext.ScrolledText(panel, height=12, state="disabled", wrap="word")
        self.log_box.grid(row=13, column=0, columnspan=4, sticky="nsew")

        self.messages: Queue = Queue()
        self.cancel_event: Event | None = None
        self.worker: Thread | None = None
        self.closing = False
        self.result_folder: Path | None = None

        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(50, self.poll)

    def _append_log(self, text: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _set_busy(self, busy: bool) -> None:
        for w in self.widgets + self.action_buttons:
            w.configure(state="disabled" if busy else "normal")
        self.cancel_btn.configure(state="normal" if (busy and not self.closing) else "disabled")
        self.open_btn.configure(state="disabled" if (busy or self.result_folder is None) else "normal")

    def start(self, op: str) -> None:
        if self.worker is not None or self.closing:
            return
        xb = self.fields["xbox"].get().strip()
        if not xb:
            self.status.set("Please select your Xbox Halo CE ISO or extracted maps folder first.")
            return
        pc = self.fields["pc"].get().strip() or None
        out = self.fields["output"].get().strip() or str(Path.cwd() / "build")
        bl = self.fields["blender"].get().strip() or None
        sd = self.fields["deploy_sd"].get().strip() if self.deploy_sd_chk.get() else None
        reuse = self.reuse_renders.get()

        self.cancel_event = Event()
        self.result_folder = None
        self._set_busy(True)
        self.progress_bar["value"] = 0
        self.progress_text.set("Starting task...")
        self.status.set("Inspecting legal Halo CE backups..." if op == "inspect" else "Building battle_creek_nes.nes...")
        self._append_log(f"=== {op.upper()} START ===")

        def on_prog(msg: str, cur: int, total: int):
            self.messages.put(("progress", (msg, cur, total)))

        def on_log(msg: str):
            self.messages.put(("log", msg))

        def work():
            try:
                if op == "inspect":
                    res = inspect_legal_backups(xb, pc, bl)
                    self.messages.put(("done", (op, True, res.summary, None)))
                else:
                    rec = build_nes_rom(
                        xb,
                        out,
                        pc_input=pc,
                        blender_exe=bl,
                        reuse_cached_renders=reuse,
                        deploy_sd_path=sd,
                        progress_cb=on_prog,
                        log_cb=on_log,
                        cancel_event=self.cancel_event,
                    )
                    msg = f"Built {rec['rom_path']} ({rec['rom_bytes']:,} bytes, SHA-256={rec['rom_sha256'][:16]}...)"
                    if rec.get("deployed_sd_path"):
                        msg += f"\nEverDrive SD: {rec['deployed_sd_path']}"
                    self.messages.put(("done", (op, True, msg, str(Path(rec["rom_path"]).parent))))
            except Exception as exc:
                self.messages.put(("done", (op, False, f"{type(exc).__name__}: {exc}", None)))

        self.worker = Thread(target=work, name="nes-installer", daemon=True)
        self.worker.start()

    def cancel(self) -> None:
        if self.cancel_event is not None:
            self.cancel_event.set()
            self.cancel_btn.configure(state="disabled")
            self.status.set("Cancellation requested...")

    def open_output(self) -> None:
        if self.result_folder is None:
            return
        if sys.platform == "win32":
            os.startfile(self.result_folder)
        else:
            subprocess.Popen(("open" if sys.platform == "darwin" else "xdg-open", str(self.result_folder)))

    def poll(self) -> None:
        for _ in range(100):
            try:
                kind, payload = self.messages.get_nowait()
            except Empty:
                break
            if kind == "progress":
                msg, cur, total = payload
                self.progress_bar["value"] = min(100, max(0, 100.0 * cur / max(total, 1)))
                self.progress_text.set(msg)
            elif kind == "log":
                self._append_log(str(payload))
            elif kind == "done":
                _op, ok, msg, folder = payload
                if ok:
                    self.progress_bar["value"] = 100
                    self.progress_text.set("Completed")
                    if folder:
                        self.result_folder = Path(folder)
                else:
                    self.progress_text.set("Stopped / Error")
                self.status.set(msg)
                self._append_log(msg)
                self.worker = None
                self.cancel_event = None
                self._set_busy(False)
        if self.closing and (self.worker is None or not self.worker.is_alive()):
            self.root.destroy()
        else:
            self.root.after(50, self.poll)

    def close(self) -> None:
        self.closing = True
        if self.worker is not None and self.worker.is_alive():
            self.cancel()
        else:
            self.root.destroy()


def main() -> int:
    ap = argparse.ArgumentParser(description="Halo: Battle Creek NES Light Gun Installer GUI")
    ap.add_argument("--smoke-test", action="store_true", help="Instantiate GUI widgets and exit cleanly")
    args = ap.parse_args()

    root = tk.Tk()
    app = NesInstallerApp(root)
    if args.smoke_test:
        root.update_idletasks()
        assert app.fields["xbox"].get() != "", "Auto-detected Xbox path missing in smoke test"
        assert app.build_btn is not None and app.inspect_btn is not None
        print("GUI_SMOKE_TEST_OK", "xbox=" + app.fields["xbox"].get(), "sd=" + app.fields["deploy_sd"].get())
        root.destroy()
        return 0
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
