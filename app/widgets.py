"""Petits composants réutilisables : champ date avec calendrier, ouverture de fichiers/liens."""
import calendar
import os
import subprocess
import sys
import tkinter as tk
import webbrowser
from datetime import date
from tkinter import ttk

from .database import parse_date

MONTHS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet",
          "Août", "Septembre", "Octobre", "Novembre", "Décembre"]
DAYS = ["Lu", "Ma", "Me", "Je", "Ve", "Sa", "Di"]


def open_path(path):
    """Ouvre un fichier ou dossier avec le programme par défaut du système."""
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def open_url(url):
    if url:
        if "://" not in url and not url.startswith("mailto:"):
            url = "https://" + url
        webbrowser.open(url)


class CalendarPopup(tk.Toplevel):
    def __init__(self, parent, initial, on_pick):
        super().__init__(parent)
        self.title("Choisir une date")
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self.on_pick = on_pick
        d = initial or date.today()
        self.year, self.month = d.year, d.month
        self.selected = initial

        head = ttk.Frame(self, padding=6)
        head.pack(fill="x")
        ttk.Button(head, text="◀", width=3, command=lambda: self.shift(-1)).pack(side="left")
        self.label = ttk.Label(head, anchor="center", font=("Segoe UI", 10, "bold"))
        self.label.pack(side="left", expand=True, fill="x")
        ttk.Button(head, text="▶", width=3, command=lambda: self.shift(1)).pack(side="right")
        self.grid_frame = ttk.Frame(self, padding=(6, 0, 6, 6))
        self.grid_frame.pack()
        foot = ttk.Frame(self, padding=(6, 0, 6, 6))
        foot.pack(fill="x")
        ttk.Button(foot, text="Aujourd'hui", command=lambda: self.pick(date.today())).pack(side="left")
        ttk.Button(foot, text="Effacer", command=lambda: self.pick(None)).pack(side="right")
        self.draw()
        self.grab_set()
        self.geometry(f"+{parent.winfo_rootx()}+{parent.winfo_rooty() + parent.winfo_height()}")

    def shift(self, delta):
        m = self.month + delta
        self.year += (m - 1) // 12
        self.month = (m - 1) % 12 + 1
        self.draw()

    def draw(self):
        for w in self.grid_frame.winfo_children():
            w.destroy()
        self.label.config(text=f"{MONTHS[self.month - 1]} {self.year}")
        for c, name in enumerate(DAYS):
            ttk.Label(self.grid_frame, text=name, width=4, anchor="center").grid(row=0, column=c)
        today = date.today()
        for r, week in enumerate(calendar.monthcalendar(self.year, self.month), start=1):
            for c, day in enumerate(week):
                if not day:
                    continue
                d = date(self.year, self.month, day)
                b = tk.Button(self.grid_frame, text=str(day), width=3, relief="flat",
                              command=lambda d=d: self.pick(d))
                if d == self.selected:
                    b.config(bg="#2563eb", fg="white")
                elif d == today:
                    b.config(bg="#dbeafe")
                b.grid(row=r, column=c, padx=1, pady=1)

    def pick(self, d):
        self.on_pick(d)
        self.destroy()


class DateEntry(ttk.Frame):
    """Champ de date JJ/MM/AAAA avec bouton calendrier."""

    def __init__(self, parent, width=12, on_change=None):
        super().__init__(parent)
        self.var = tk.StringVar()
        self.on_change = on_change
        self.entry = ttk.Entry(self, textvariable=self.var, width=width)
        self.entry.pack(side="left", fill="x", expand=True)
        ttk.Button(self, text="📅", width=3, command=self.popup).pack(side="left", padx=(2, 0))
        self.entry.bind("<FocusOut>", lambda e: self._normalize())

    def popup(self):
        CalendarPopup(self, self.get_date(), self.set_date)

    def _normalize(self):
        d = self.get_date()
        if d:
            self.var.set(d.strftime("%d/%m/%Y"))

    def get_date(self):
        return parse_date(self.var.get())

    def set_date(self, d):
        self.var.set(d.strftime("%d/%m/%Y") if d else "")
        if self.on_change:
            self.on_change()

    def get_iso(self):
        d = self.get_date()
        return d.isoformat() if d else ""

    def set_iso(self, iso):
        d = parse_date(iso)
        self.var.set(d.strftime("%d/%m/%Y") if d else "")

    def is_valid(self):
        return not self.var.get().strip() or self.get_date() is not None

