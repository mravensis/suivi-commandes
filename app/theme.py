"""Thème visuel moderne : couleurs, polices et styles ttk.

Utilise le thème « Sun Valley » (style Windows 11) s'il est disponible,
sinon un thème clair personnalisé basé sur « clam ».
"""
import sys
import tkinter as tk
from tkinter import ttk

FONT = "Segoe UI" if sys.platform.startswith("win") else "Helvetica"

# Palette
PRIMARY = "#2563eb"
PRIMARY_DARK = "#1e3a8a"
HEADER_BG = "#1e3a8a"
HEADER_SUB = "#bfdbfe"
BG = "#f1f5f9"
CARD = "#ffffff"
BORDER = "#e2e8f0"
TEXT = "#0f172a"
MUTED = "#64748b"

# Couleurs des lignes du tableau
ROW_COLORS = {
    "late": ("#fee2e2", "#991b1b"),     # en retard
    "today": ("#ffedd5", "#9a3412"),    # arrive aujourd'hui
    "soon": ("#fef9c3", "#854d0e"),     # bientôt
    "arrived": ("#dcfce7", "#166534"),  # arrivé, à récupérer
    "done": ("#f1f5f9", "#94a3b8"),     # terminé
    "odd": ("#f8fafc", TEXT),           # ligne normale (zébrage)
    "even": ("#ffffff", TEXT),
}

# Tuiles d'indicateurs : (fond, couleur principale)
TILES = {
    "active": ("#eff6ff", "#2563eb"),
    "week": ("#fffbeb", "#d97706"),
    "late": ("#fef2f2", "#dc2626"),
    "arrived": ("#f0fdf4", "#16a34a"),
    "money": ("#f5f3ff", "#7c3aed"),
}

ALERT_COLORS = {
    "late": ("#fef2f2", "#dc2626"),
    "today": ("#fff7ed", "#ea580c"),
    "soon": ("#fefce8", "#ca8a04"),
}


def apply(root):
    style = ttk.Style(root)
    try:
        import sv_ttk
        sv_ttk.set_theme("light")
        modern = True
    except Exception:  # thème absent : repli
        style.theme_use("clam")
        modern = False

    root.configure(bg=BG)
    root.option_add("*Font", (FONT, 10))
    root.option_add("*TCombobox*Listbox.font", (FONT, 10))

    style.configure(".", font=(FONT, 10))
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("TCheckbutton", background=BG)
    style.configure("TNotebook", background=BG)
    style.configure("Card.TFrame", background=CARD)
    style.configure("Card.TLabel", background=CARD, foreground=TEXT)
    style.configure("Muted.TLabel", background=BG, foreground=MUTED)
    style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED)
    style.configure("Section.TLabel", background=CARD, foreground=PRIMARY_DARK, font=(FONT, 11, "bold"))
    style.configure("Footer.TLabel", background=BG, foreground=MUTED, font=(FONT, 9))
    style.configure("Treeview", rowheight=32, font=(FONT, 10), background=CARD,
                    fieldbackground=CARD, foreground=TEXT, borderwidth=0)
    style.configure("Treeview.Heading", font=(FONT, 10, "bold"), foreground=PRIMARY_DARK)
    style.map("Treeview", background=[("selected", PRIMARY)], foreground=[("selected", "white")])
    style.configure("Accent.TButton", font=(FONT, 10, "bold"))
    style.configure("TButton", padding=(10, 5))
    style.configure("Accent.TButton", padding=(12, 5))
    if not modern:
        style.configure("TButton", background=CARD, bordercolor=BORDER, relief="flat")
        style.map("TButton", background=[("active", "#e2e8f0")])
        style.configure("Accent.TButton", background=PRIMARY, foreground="white")
        style.map("Accent.TButton", background=[("active", PRIMARY_DARK)])
        style.configure("Treeview.Heading", background="#e2e8f0", relief="flat")
    return modern


def card(parent, **pack):
    """Cadre blanc avec bordure fine (effet « carte »)."""
    outer = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=BORDER,
                     highlightcolor=BORDER, bd=0)
    if pack:
        outer.pack(**pack)
    return outer


class Tile(tk.Frame):
    """Tuile d'indicateur colorée et cliquable."""

    def __init__(self, parent, key, title, command=None):
        bg, accent = TILES[key]
        super().__init__(parent, bg=bg, highlightthickness=1, highlightbackground=BORDER,
                         cursor="hand2" if command else "")
        tk.Frame(self, bg=accent, width=5).pack(side="left", fill="y")
        body = tk.Frame(self, bg=bg, padx=14, pady=8)
        body.pack(side="left", fill="both", expand=True)
        self.value = tk.Label(body, text="0", bg=bg, fg=accent, font=(FONT, 18, "bold"), anchor="w",
                              justify="left")
        self.value.pack(fill="x")
        self.label = tk.Label(body, text=title, bg=bg, fg=MUTED, font=(FONT, 9), anchor="w")
        self.label.pack(fill="x")
        self.accent, self.bg = accent, bg
        if command:
            for w in (self, body, self.value, self.label):
                w.bind("<Button-1>", lambda e: command())

    def set(self, value, active=False):
        self.value.config(text=str(value))
        self.config(highlightbackground=self.accent if active else BORDER,
                    highlightthickness=2 if active else 1)


def flat_button(parent, text, command, bg=PRIMARY, fg="white", hover=PRIMARY_DARK, **kw):
    """Bouton plat coloré (pour les zones en tk pur)."""
    b = tk.Label(parent, text=text, bg=bg, fg=fg, padx=12, pady=4, cursor="hand2",
                 font=(FONT, 9, "bold"), **kw)
    b.bind("<Button-1>", lambda e: command())
    b.bind("<Enter>", lambda e: b.config(bg=hover))
    b.bind("<Leave>", lambda e: b.config(bg=bg))
    return b
