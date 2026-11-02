"""Original, asset-free desktop styling for the owned-media setup wizard."""
import tkinter as tk
from tkinter import ttk

BG = "#08111f"
PANEL = "#111f32"
FIELD = "#0b1627"
TEXT = "#f1f7ff"
MUTED = "#b4c8df"
ACCENT = "#67dcff"
BLUE = "#155d9e"
BORDER = "#294665"
ERROR = "#ffb8a8"
SUCCESS = "#87e0be"


def apply(root):
    root.configure(background=BG)
    style = ttk.Style(root)
    style.theme_use("clam")
    root.option_add("*Font", "{Segoe UI} 11")
    style.configure(".", background=BG, foreground=TEXT, font=("Segoe UI", 11))
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=PANEL)
    style.configure("CardMuted.TLabel", background=PANEL, foreground=MUTED)
    style.configure("CardHeading.TLabel", background=PANEL, foreground=ACCENT,
                    font=("Segoe UI", 12, "bold"))
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Card.TLabel", background=PANEL)
    style.configure("Title.TLabel", font=("Segoe UI", 25, "bold"), foreground=TEXT)
    style.configure("Heading.TLabel", font=("Segoe UI", 16, "bold"), foreground=ACCENT)
    style.configure("Step.TLabel", font=("Segoe UI", 11, "bold"), foreground=ACCENT)
    style.configure("Error.TLabel", foreground=ERROR)
    style.configure("Success.TLabel", foreground=SUCCESS)
    style.configure("TButton", background=PANEL, foreground=TEXT,
                    padding=(15, 10), bordercolor=BORDER, focusthickness=2,
                    focuscolor=ACCENT)
    style.map("TButton", background=[("active", "#244565")],
              foreground=[("disabled", "#8a9eb6")])
    style.configure("Primary.TButton", background=BLUE, foreground=TEXT,
                    font=("Segoe UI", 11, "bold"), padding=(22, 11))
    style.map("Primary.TButton", background=[("active", "#2378ba"), ("disabled", "#20344b")])
    style.configure("TEntry", fieldbackground=FIELD, foreground=TEXT,
                    insertcolor=ACCENT, bordercolor=BORDER, padding=9)
    style.configure("Compact.TEntry",padding=5)
    style.configure("Compact.TButton",padding=(12,5))
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 8))
    style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED,
                    padding=(20, 10), bordercolor=BORDER)
    style.map("TNotebook.Tab", background=[("selected", BLUE), ("active", "#244565")],
              foreground=[("selected", TEXT), ("active", TEXT)])
    style.map("TEntry", fieldbackground=[("readonly", FIELD)])
    style.configure("TCombobox", fieldbackground=FIELD, foreground=TEXT,
                    background=PANEL, arrowcolor=ACCENT, padding=8)
    style.map("TCombobox", fieldbackground=[("readonly", FIELD)],
              selectbackground=[("readonly", BLUE)], selectforeground=[("readonly", TEXT)])
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    style.configure("TRadiobutton", background=BG, foreground=TEXT, padding=6)
    style.map("TRadiobutton", background=[("active", PANEL)], indicatorcolor=[("selected", ACCENT)])
    style.configure("TCheckbutton", background=BG, foreground=TEXT, padding=6)
    style.map("TCheckbutton", background=[("active", PANEL)])
    style.configure("Horizontal.TProgressbar", troughcolor=FIELD, background=ACCENT,
                    bordercolor=BORDER, lightcolor=ACCENT, darkcolor=ACCENT, thickness=6)
    style.configure("Vertical.TScrollbar", background=PANEL, troughcolor=BG,
                    arrowcolor=MUTED, bordercolor=BG)
    style.configure("TLabelframe", background=BG, bordercolor=BORDER, padding=14)
    style.configure("TLabelframe.Label", background=BG, foreground=ACCENT,
                    font=("Segoe UI", 11, "bold"))
    return style


class Banner(tk.Canvas):
    """Procedural geometric header; no game artwork, logo or font files."""
    def __init__(self, parent):
        super().__init__(parent, background=BG, height=112, highlightthickness=0)
        self.bind("<Configure>", self._draw)

    def _draw(self, event):
        self.delete("all")
        w = event.width
        self.create_rectangle(0, 0, w, 112, fill=PANEL, outline="")
        self.create_rectangle(0, 109, w, 112, fill=ACCENT, outline="")
        # An original segmented orbital motif, away from the text.
        for inset, color in ((0, BORDER), (13, BLUE), (23, ACCENT)):
            self.create_arc(w-215+inset, -115+inset, w+70-inset, 170-inset,
                            start=40, extent=235, style="arc", width=3, outline=color)
        self.create_text(26, 37, anchor="w", text="H CE NES", fill=TEXT,
                         font=("Segoe UI", 24, "bold"))
        self.create_text(28, 76, anchor="w", text="GAME SETUP", fill=ACCENT,
                         font=("Segoe UI", 11, "bold"))


class ScrollBody(ttk.Frame):
    """Keep setup fields reachable on smaller screens and larger text scales."""
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, background=BG, highlightthickness=0,
                                yscrollincrement=24)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.content = ttk.Frame(self.canvas, padding=(22, 14, 22, 16))
        self.window = self.canvas.create_window(0, 0, anchor="nw", window=self.content)
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(self.window, width=event.width))
        self.content.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.bind_all("<MouseWheel>", self._wheel, add="+")

    def _wheel(self, event):
        widget = event.widget
        if str(widget).startswith(str(self)) and widget.winfo_class() not in ("TCombobox", "Text"):
            self.canvas.yview_scroll(-int(event.delta / 120), "units")
