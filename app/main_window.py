"""Fenêtre principale : tableau des commandes, filtres, alertes, export et sauvegarde."""
import csv
import json
import os
import sys
import tkinter as tk
import zipfile
from collections import defaultdict
from datetime import date, datetime
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, VERSION, claude_link, telegram, theme, updater
from .database import (FINAL_STATUSES, STATUSES, Database, copy_tree,
                       check_backup_source, data_dir, days_left, fmt_date, import_data,
                       is_portable, migrate_to_portable, portable_dir, user_dir)
from .order_dialog import OrderDialog
from .widgets import open_path, open_url

COLUMNS = [
    # clé, titre, largeur
    ("id", "N°", 45),
    ("product", "Produit", 200),
    ("client_name", "Client", 120),
    ("platform", "Site", 95),
    ("shipping_mode", "Transport", 110),
    ("tracking_number", "Tracking", 130),
    ("purchase_date", "Achat le", 85),
    ("price", "Prix", 95),
    ("expected_date", "Arrivée prévue", 110),
    ("days", "Jours restants", 105),
    ("status", "Statut", 120),
    ("pickup_location", "Récupérer à", 140),
]

COLORS = {
    "late": "#fecaca",    # rouge : en retard
    "today": "#fed7aa",   # orange : arrive aujourd'hui
    "soon": "#fef08a",    # jaune : dans la période d'alerte
    "arrived": "#bbf7d0", # vert : arrivé, à récupérer
    "done": "#e5e7eb",    # gris : terminé
}


def fmt_money(value, currency):
    if value is None:
        return ""
    txt = f"{value:,.2f}".replace(",", " ").replace(".", ",")
    if txt.endswith(",00"):
        txt = txt[:-3]
    return f"{txt} {currency or ''}".strip()


class MainWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        migrated = migrate_to_portable()
        self.db = Database()
        self.title(f"{APP_NAME} — v{VERSION}")
        self.geometry("1366x740")
        if self.winfo_screenwidth() >= 1500:
            self.state("zoomed") if sys.platform.startswith("win") else None
        self.minsize(1000, 550)
        self._set_icon()
        self._style()
        self._toolbar()
        self._filters()
        self._alert_banner()
        self._table()
        self._statusbar()
        self.refresh()
        self.protocol("WM_DELETE_WINDOW", self.request_quit)
        self.bind("<Control-q>", lambda e: self.request_quit())
        if migrated:
            self.after(300, lambda: messagebox.showinfo(
                "Mode portable", "Vos données ont été copiées dans le dossier « data » "
                f"à côté du programme :\n{data_dir()}", parent=self))
        self.after(600, self.check_alerts)
        self.after(4000, lambda: updater.startup_check(self))
        self._cleanup_old_exe()
        self.after(2000, self._refresh_claude_link)
        self._db_version = self._data_version()
        self.after(3000, self._watch_external_changes)
        self._schedule_check()

    # ------------------------------------------------------------------ interface
    def _set_icon(self):
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        try:
            self.iconphoto(True, tk.PhotoImage(file=os.path.join(base, "icone.png")))
        except tk.TclError:
            pass

    def _style(self):
        theme.apply(self)

    def _toolbar(self):
        # --- En-tête bleu ---
        head = tk.Frame(self, bg=theme.HEADER_BG, padx=18, pady=12)
        head.pack(fill="x")
        left = tk.Frame(head, bg=theme.HEADER_BG)
        left.pack(side="left")
        tk.Label(left, text="📦  Suivi de mes commandes", bg=theme.HEADER_BG, fg="white",
                 font=(theme.FONT, 17, "bold")).pack(anchor="w")
        tk.Label(left, text=f"Achats, transport et rappels — version {VERSION}",
                 bg=theme.HEADER_BG, fg=theme.HEADER_SUB, font=(theme.FONT, 9)).pack(anchor="w")
        right = tk.Frame(head, bg=theme.HEADER_BG)
        right.pack(side="right")
        theme.flat_button(right, "📱  Telegram", lambda: TelegramDialog(self), bg="#0088cc",
                          hover="#006699").pack(side="left", padx=3, ipady=3)
        theme.flat_button(right, "🤖  Claude", self.claude_menu, bg="#7c3aed", hover="#6d28d9").pack(
            side="left", padx=3, ipady=3)
        for text, cmd in (("📊  Exporter (Excel)", self.export_csv), ("💾  Sauvegarde", self.backup_menu),
                          ("🔄  Mises à jour", self.update_menu), ("⚙  Paramètres", self.open_settings)):
            theme.flat_button(right, text, cmd, bg="#2b4aa8", hover="#3b5fc9").pack(
                side="left", padx=3, ipady=3)

        # --- Indicateurs ---
        tiles = tk.Frame(self, bg=theme.BG, padx=14, pady=12)
        tiles.pack(fill="x")
        self.tile_filter = None
        self.tiles = {}
        for i, (key, title) in enumerate((("active", "Commandes en cours"),
                                          ("week", "Arrivent sous 7 jours"),
                                          ("late", "En retard"),
                                          ("arrived", "Arrivées à récupérer"),
                                          ("money", "Montant en cours (achat + transport)"))):
            cmd = None if key == "money" else (lambda k=key: self._toggle_tile(k))
            t = theme.Tile(tiles, key, title, cmd)
            t.grid(row=0, column=i, sticky="nsew", padx=4)
            tiles.columnconfigure(i, weight=2 if key == "money" else 1, uniform="t" if key != "money" else "")
            self.tiles[key] = t

        # --- Barre d'actions ---
        bar = ttk.Frame(self, padding=(18, 2, 18, 6))
        bar.pack(fill="x")
        ttk.Button(bar, text="➕  Nouvelle commande", style="Accent.TButton",
                   command=self.new_order).pack(side="left")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10, pady=4)
        for text, cmd in (("✏  Modifier", self.edit_order),
                          ("📥  Arrivé", lambda: self.set_status("Arrivé")),
                          ("✅  Récupéré", lambda: self.set_status("Récupéré")),
                          ("🤝  Livré au client", lambda: self.set_status("Livré au client")),
                          ("🔎  Suivre le colis", self.track)):
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=3)
        ttk.Button(bar, text="🗑  Supprimer", command=self.delete_order).pack(side="right")

    def _toggle_tile(self, key):
        self.tile_filter = None if self.tile_filter == key else key
        if self.tile_filter:
            self.status_filter.set("En cours")
        self.refresh()

    def _filters(self):
        c = theme.card(self, fill="x", padx=18, pady=(4, 6))
        f = tk.Frame(c, bg=theme.CARD, padx=12, pady=8)
        f.pack(fill="x")

        def lab(text):
            tk.Label(f, text=text, bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 9, "bold")).pack(
                side="left", padx=(0, 6))

        lab("🔍")
        self.search = tk.StringVar()
        ttk.Entry(f, textvariable=self.search, width=24).pack(side="left", padx=(0, 14))
        self.search.trace_add("write", lambda *a: self.refresh())

        lab("Statut")
        self.status_filter = tk.StringVar(value="En cours")
        cb = ttk.Combobox(f, textvariable=self.status_filter, state="readonly", width=15,
                          values=["En cours", "Toutes"] + list(STATUSES))
        cb.pack(side="left", padx=(0, 14))
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())

        lab("Client")
        self.client_filter = tk.StringVar(value="Tous")
        self.client_cb = ttk.Combobox(f, textvariable=self.client_filter, state="readonly", width=15)
        self.client_cb.pack(side="left", padx=(0, 14))
        self.client_cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())

        lab("Transport")
        self.mode_filter = tk.StringVar(value="Tous")
        self.mode_cb = ttk.Combobox(f, textvariable=self.mode_filter, state="readonly", width=14)
        self.mode_cb.pack(side="left")
        self.mode_cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())

        legend = tk.Frame(f, bg=theme.CARD)
        legend.pack(side="right")
        for key, label in (("late", "En retard"), ("today", "Aujourd'hui"),
                           ("soon", "Bientôt"), ("arrived", "À récupérer")):
            bg, fg = theme.ROW_COLORS[key]
            tk.Label(legend, text=f"● {label}", bg=bg, fg=fg, padx=6, pady=2,
                     font=(theme.FONT, 9, "bold")).pack(side="left", padx=2)

    def _alert_banner(self):
        self.banner = tk.Frame(self, bg="#fef2f2", highlightthickness=1, highlightbackground="#fecaca",
                               cursor="hand2")
        tk.Frame(self.banner, bg="#dc2626", width=5).pack(side="left", fill="y")
        self.banner_label = tk.Label(self.banner, text="", bg="#fef2f2", fg="#991b1b", anchor="w",
                                     padx=12, pady=8, font=(theme.FONT, 10, "bold"))
        self.banner_label.pack(side="left", fill="x", expand=True)
        for w in (self.banner, self.banner_label):
            w.bind("<Button-1>", lambda e: self.check_alerts(force=True))

    def _table(self):
        outer = theme.card(self, fill="both", expand=True, padx=18, pady=(2, 4))
        frame = tk.Frame(outer, bg=theme.CARD)
        frame.pack(fill="both", expand=True, padx=1, pady=1)
        self.table_frame = outer
        cols = [c[0] for c in COLUMNS]
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="extended")
        for key, title, width in COLUMNS:
            self.tree.heading(key, text=title, command=lambda k=key: self.sort_by(k))
            anchor = "e" if key in ("price",) else ("center" if key in ("id", "days") else "w")
            self.tree.column(key, width=width, anchor=anchor, stretch=key in ("product", "pickup_location"))
        for tag, (bg, fg) in theme.ROW_COLORS.items():
            self.tree.tag_configure(tag, background=bg, foreground=fg)
        ys = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.empty_label = tk.Label(frame, bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 11),
                                    text="Aucune commande ici.\nCliquez sur « ➕ Nouvelle commande » pour commencer.")
        self.tree.bind("<Double-1>", lambda e: self.edit_order())
        self.tree.bind("<Return>", lambda e: self.edit_order())
        self.tree.bind("<Delete>", lambda e: self.delete_order())
        self.bind("<Control-n>", lambda e: self.new_order())

        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Modifier", command=self.edit_order)
        self.menu.add_command(label="Suivre le colis", command=self.track)
        self.menu.add_command(label="Ouvrir le lien de la commande", command=self.open_link)
        self.menu.add_command(label="Dupliquer", command=self.duplicate)
        self.menu.add_separator()
        for s in STATUSES:
            self.menu.add_command(label=f"Statut → {s}", command=lambda s=s: self.set_status(s))
        self.menu.add_separator()
        self.menu.add_command(label="Supprimer", command=self.delete_order)
        self.tree.bind("<Button-3>", self._popup_menu)
        self.tree.bind("<Button-2>", self._popup_menu)
        self.sort_key, self.sort_rev = "days", False

    def _statusbar(self):
        self.stats = ttk.Label(self, style="Footer.TLabel", padding=(20, 4, 20, 8), anchor="w")
        self.stats.pack(fill="x", side="bottom")

    def _popup_menu(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            if row not in self.tree.selection():
                self.tree.selection_set(row)
            self.menu.tk_popup(event.x_root, event.y_root)

    # ------------------------------------------------------------------ données
    def _row_tag(self, o, n):
        if o["status"] in FINAL_STATUSES:
            return "done"
        if o["status"] == "Arrivé":
            return "arrived"
        if n is None:
            return ""
        if n < 0:
            return "late"
        if n == 0:
            return "today"
        if n <= (o["alert_days"] or 0):
            return "soon"
        return ""

    def _days_text(self, o, n):
        if o["status"] in FINAL_STATUSES:
            return "✔"
        if o["status"] == "Arrivé":
            return "Arrivé"
        if n is None:
            return "—"
        if n < 0:
            return f"Retard {-n} j"
        if n == 0:
            return "Aujourd'hui"
        return f"{n} j"

    def _matches(self, o):
        st = self.status_filter.get()
        if st == "En cours" and o["status"] in FINAL_STATUSES:
            return False
        if st not in ("En cours", "Toutes") and o["status"] != st:
            return False
        if self.client_filter.get() not in ("Tous", "") and o["client_name"] != self.client_filter.get():
            return False
        if self.mode_filter.get() not in ("Tous", "") and o["shipping_mode"] != self.mode_filter.get():
            return False
        q = self.search.get().strip().lower()
        if q:
            hay = " ".join(str(o[k] or "") for k in (
                "id", "product", "client_name", "platform", "tracking_number", "order_ref",
                "seller_name", "carrier", "pickup_location", "notes")).lower()
            return all(word in hay for word in q.split())
        return True

    def refresh(self):
        orders = self.db.list_orders()
        clients = sorted({o["client_name"] for o in orders if o["client_name"]}, key=str.lower)
        self.client_cb["values"] = ["Tous"] + clients
        modes = sorted({o["shipping_mode"] for o in orders if o["shipping_mode"]}, key=str.lower)
        self.mode_cb["values"] = ["Tous"] + modes

        rows = [(o, days_left(o)) for o in orders if self._matches(o)]
        if self.tile_filter:
            rows = [(o, n) for o, n in rows if self._tile_match(o, n)]
        rows.sort(key=self._sort_value, reverse=self.sort_rev)
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for i, (o, n) in enumerate(rows):
            values = []
            for key, _, _ in COLUMNS:
                if key == "days":
                    values.append(self._days_text(o, n))
                elif key in ("purchase_date", "expected_date"):
                    values.append(fmt_date(o[key]))
                elif key == "price":
                    values.append(fmt_money(o["price"], o["currency"]))
                elif key == "id":
                    values.append(o["id"])
                else:
                    values.append(o[key] or "")
            self.tree.insert("", "end", iid=str(o["id"]), values=values, tags=(self._row_tag(o, n) or ("odd" if i % 2 else "even"),))
        if rows:
            self.empty_label.place_forget()
        else:
            self.empty_label.place(relx=0.5, rely=0.4, anchor="center")
        keep = [s for s in selected if self.tree.exists(s)]
        if keep:
            self.tree.selection_set(keep)
        self._update_stats(orders)
        self._update_banner()

    def _tile_match(self, o, n):
        k = self.tile_filter
        if o["status"] in FINAL_STATUSES:
            return False
        if k == "arrived":
            return o["status"] == "Arrivé"
        if o["status"] == "Arrivé":
            return False
        if k == "late":
            return n is not None and n < 0
        if k == "week":
            return n is not None and 0 <= n <= 7
        return True

    def _sort_value(self, item):
        o, n = item
        k = self.sort_key
        if k == "days":
            if o["status"] in FINAL_STATUSES:
                return (2, 0)
            return (0, n) if n is not None else (1, 0)
        if k == "id":
            return o["id"]
        if k == "price":
            return o["price"] or 0
        return str(o[k] or "").lower()

    def sort_by(self, key):
        if self.sort_key == key:
            self.sort_rev = not self.sort_rev
        else:
            self.sort_key, self.sort_rev = key, False
        self.refresh()

    def _update_stats(self, orders):
        active = [o for o in orders if o["status"] not in FINAL_STATUSES]
        late = week = to_pick = 0
        totals = defaultdict(float)
        for o in active:
            n = days_left(o)
            if o["status"] == "Arrivé":
                to_pick += 1
            elif n is not None and n < 0:
                late += 1
            elif n is not None and 0 <= n <= 7:
                week += 1
            if o["price"]:
                totals[o["currency"] or ""] += o["price"] + (o["shipping_cost"] or 0)
        money = "\n".join(fmt_money(v, c) for c, v in totals.items()) or "0"
        for key, val in (("active", len(active)), ("week", week), ("late", late),
                         ("arrived", to_pick), ("money", money)):
            self.tiles[key].set(val, active=self.tile_filter == key)
        mlines = len(totals) or 1
        self.tiles["money"].value.config(font=(theme.FONT, 18 if mlines == 1 else 12 if mlines == 2 else 10,
                                               "bold"))
        mode = "portable" if is_portable() else "normal"
        shown = len(self.tree.get_children())
        self.stats.config(text=f"{shown} commande(s) affichée(s) sur {len(orders)}   •   "
                               f"Données : {data_dir()} (mode {mode})   •   "
                               "Astuce : cliquez sur une tuile pour filtrer, clic droit sur une ligne "
                               "pour plus d'options")

    def _update_banner(self):
        alerts = self.db.compute_alerts()
        if alerts:
            self.banner_label.config(text=f"🔔 {len(alerts)} rappel(s) aujourd'hui : "
                               + " | ".join(a[2] for a in alerts[:2])
                               + (" …" if len(alerts) > 2 else "") + "   (cliquer pour voir)")
            self.banner.pack(fill="x", padx=18, pady=(0, 6), before=self.table_frame)
        else:
            self.banner.pack_forget()

    # ------------------------------------------------------------------ alertes
    def _schedule_check(self):
        try:
            minutes = max(5, int(self.db.get_setting("check_interval_min")))
        except ValueError:
            minutes = 60
        self.after(minutes * 60 * 1000, lambda: (self.refresh(), self.check_alerts(), self._schedule_check()))

    def check_alerts(self, force=False):
        if not force:
            telegram.send_pending_async(self)
        alerts = self.db.compute_alerts() if force else self.db.unacknowledged_alerts()
        if not alerts:
            if force:
                messagebox.showinfo("Rappels", "Aucun rappel pour aujourd'hui.", parent=self)
            return
        AlertWindow(self, alerts)

    # ------------------------------------------------------------------ actions
    def _selected_ids(self):
        return [int(i) for i in self.tree.selection()]

    def _one_selected(self):
        ids = self._selected_ids()
        if not ids:
            messagebox.showinfo(APP_NAME, "Sélectionnez d'abord une commande dans la liste.", parent=self)
            return None
        return ids[0]

    def new_order(self):
        OrderDialog(self, self.db, on_saved=self.refresh)

    def edit_order(self):
        oid = self._one_selected()
        if oid:
            self.open_order(oid)

    def open_order(self, oid):
        for d in self.open_dialogs():  # déjà ouverte : on la remet devant
            if d.order_id == oid:
                d.lift()
                d.focus_force()
                return
        OrderDialog(self, self.db, oid, on_saved=self.refresh)

    def duplicate(self):
        oid = self._one_selected()
        if not oid:
            return
        o = dict(self.db.get_order(oid))
        o.update(status=STATUSES[0], tracking_number="", received_date="", expected_date="",
                 ship_date="", purchase_date=date.today().isoformat())
        new_id = self.db.save_order(o)
        self.refresh()
        OrderDialog(self, self.db, new_id, on_saved=self.refresh)

    def set_status(self, status):
        ids = self._selected_ids()
        if not ids:
            self._one_selected()
            return
        received = date.today().isoformat() if status in ("Récupéré", "Livré au client") else None
        for oid in ids:
            self.db.update_status(oid, status, received)
        self.refresh()

    def delete_order(self):
        ids = self._selected_ids()
        if not ids:
            return
        if messagebox.askyesno("Supprimer",
                               f"Supprimer définitivement {len(ids)} commande(s) et leurs documents ?",
                               icon="warning", parent=self):
            for oid in ids:
                self.db.delete_order(oid)
            self.refresh()

    def track(self):
        oid = self._one_selected()
        if oid:
            num = self.db.get_order(oid)["tracking_number"]
            if num:
                open_url(f"https://t.17track.net/fr#nums={num}")
            else:
                messagebox.showinfo("Suivi", "Pas de numéro de suivi pour cette commande.", parent=self)

    def open_link(self):
        oid = self._one_selected()
        if oid:
            link = self.db.get_order(oid)["order_link"]
            if link:
                open_url(link)
            else:
                messagebox.showinfo("Lien", "Pas de lien pour cette commande.", parent=self)

    # ------------------------------------------------------------------ export / sauvegarde
    def export_csv(self):
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".csv", filetypes=[("Fichier Excel (CSV)", "*.csv")],
            initialfile=f"commandes_{date.today():%Y-%m-%d}.csv")
        if not path:
            return
        headers = {
            "id": "N°", "product": "Produit", "quantity": "Quantité", "platform": "Site",
            "order_ref": "N° commande", "order_link": "Lien", "seller_name": "Vendeur",
            "seller_contact_method": "Contact via", "seller_contact": "Contact vendeur",
            "purchase_date": "Date achat", "price": "Prix", "currency": "Devise",
            "shipping_cost": "Frais transport", "client_name": "Client", "client_phone": "Tél. client",
            "shipping_mode": "Transport", "carrier": "Transporteur/GP", "carrier_contact": "Contact GP",
            "tracking_number": "Tracking", "ship_date": "Date expédition",
            "expected_date": "Arrivée prévue", "pickup_location": "Lieu récupération",
            "status": "Statut", "received_date": "Récupéré le", "notes": "Notes",
        }
        ids = {int(i) for i in self.tree.get_children()}
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(headers.values())
            for o in self.db.list_orders():
                if o["id"] not in ids:
                    continue
                row = []
                for k in headers:
                    v = o[k]
                    if k.endswith("_date"):
                        v = fmt_date(v)
                    elif isinstance(v, float):
                        v = f"{v:g}".replace(".", ",")
                    row.append("" if v is None else v)
                w.writerow(row)
        if messagebox.askyesno("Export", f"{len(ids)} commande(s) exportée(s).\nOuvrir le fichier ?",
                               parent=self):
            open_path(path)

    def backup_menu(self):
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Créer une sauvegarde (.zip)…", command=self.backup)
        m.add_command(label="Restaurer une sauvegarde (.zip ou .db)…", command=self.restore)
        m.add_command(label="Importer un dossier de données…", command=self.restore_folder)
        m.add_separator()
        m.add_command(label="Passer en mode portable (données à côté du programme)",
                      command=self.make_portable)
        m.add_separator()
        m.add_command(label="Ouvrir le dossier des données", command=lambda: open_path(data_dir()))
        m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def backup(self):
        path = filedialog.asksaveasfilename(
            parent=self, defaultextension=".zip", filetypes=[("Sauvegarde", "*.zip")],
            initialfile=f"sauvegarde_commandes_{datetime.now():%Y-%m-%d_%Hh%M}.zip")
        if not path:
            return
        self.db.conn.commit()
        root = data_dir()
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for folder, _, files in os.walk(root):
                if "sauvegardes_auto" in os.path.relpath(folder, root).split(os.sep):
                    continue
                for name in files:
                    full = os.path.join(folder, name)
                    if os.path.abspath(full) != os.path.abspath(path):
                        z.write(full, os.path.relpath(full, root))
        messagebox.showinfo("Sauvegarde", f"Sauvegarde créée :\n{path}\n\n"
                            "Conseil : copiez-la sur une clé USB ou Google Drive.", parent=self)

    def restore(self, source=None):
        if source is None:
            source = filedialog.askopenfilename(
                parent=self, title="Choisir la sauvegarde",
                filetypes=[("Sauvegarde (.zip ou .db)", "*.zip *.db"), ("Tous les fichiers", "*.*")])
        if not source:
            return
        kind, error = check_backup_source(source)
        if error:
            messagebox.showerror("Restaurer", error, parent=self)
            return
        if os.path.isdir(source) and os.path.realpath(source) == os.path.realpath(data_dir()):
            messagebox.showinfo("Restaurer", "Ce dossier est déjà celui utilisé par le logiciel.",
                                parent=self)
            return
        extra = ""
        if kind == "db":
            extra = ("\n\nAttention : un fichier .db contient les commandes mais pas les factures "
                     "et photos. Pour tout récupérer, utilisez un .zip ou le dossier de données.")
        if not messagebox.askyesno(
                "Restaurer", "Les données actuelles seront REMPLACÉES par la sauvegarde.\n"
                             "(Une copie de sécurité des données actuelles est faite avant.)"
                             + extra + "\n\nContinuer ?", icon="warning", parent=self):
            return
        self.db.conn.commit()
        try:
            updater.auto_backup()
        except OSError:
            pass
        self.db.close()
        try:
            import_data(source, kind)
        except (OSError, zipfile.BadZipFile) as e:
            messagebox.showerror("Restaurer", f"Échec de la restauration :\n{e}", parent=self)
        self.db = Database()
        self.refresh()
        n = len(self.db.list_orders())
        messagebox.showinfo("Restaurer", f"Sauvegarde restaurée : {n} commande(s).", parent=self)

    def restore_folder(self):
        folder = filedialog.askdirectory(
            parent=self, title="Choisir le dossier de données (celui qui contient commandes.db)",
            initialdir=user_dir() if os.path.isdir(user_dir()) else None)
        if folder:
            self.restore(folder)

    def make_portable(self):
        if is_portable():
            messagebox.showinfo("Mode portable",
                                f"Le logiciel est déjà en mode portable.\nDonnées : {data_dir()}",
                                parent=self)
            return
        if not getattr(sys, "frozen", False):
            messagebox.showinfo("Mode portable", "Disponible avec la version .exe.", parent=self)
            return
        if not messagebox.askyesno(
                "Mode portable",
                "Vos données seront copiées dans un dossier « data » à côté du programme :\n"
                f"{portable_dir()}\n\nVous pourrez alors copier ce dossier complet "
                "(programme + data) sur une clé USB ou un autre ordinateur.\n\nContinuer ?",
                parent=self):
            return
        self.db.conn.commit()
        self.db.close()
        try:
            os.makedirs(portable_dir())
            copy_tree(user_dir(), portable_dir())
        except OSError as e:
            messagebox.showerror("Mode portable", f"Impossible de créer le dossier :\n{e}", parent=self)
        self.db = Database()
        self.refresh()
        messagebox.showinfo("Mode portable",
                            f"C'est fait. Les données sont maintenant dans :\n{data_dir()}", parent=self)

    # ------------------------------------------------------------------ Claude Desktop
    def _data_version(self):
        try:
            return self.db.conn.execute("PRAGMA data_version").fetchone()[0]
        except Exception:
            return None

    def _watch_external_changes(self):
        """Rafraîchit la liste quand Claude (le connecteur) enregistre une commande."""
        v = self._data_version()
        if v is not None and v != self._db_version:
            self._db_version = v
            self.refresh()
        self.after(3000, self._watch_external_changes)

    def _refresh_claude_link(self):
        if claude_link.refresh_if_installed():
            self.stats.config(text="Connecteur Claude mis à jour : redémarrez Claude Desktop pour l'utiliser.")

    def claude_menu(self):
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Connecter à Claude Desktop (installer l'extension)", command=self.connect_claude)
        m.add_command(label="Comment l'utiliser ?", command=lambda: ClaudeHelp(self))
        m.add_separator()
        m.add_command(label="Ouvrir le dossier de l'extension",
                      command=lambda: open_path(os.path.join(data_dir(), "connecteur")))
        m.add_command(label="Méthode alternative (fichier de configuration)", command=self.connect_claude_config)
        if claude_link.is_installed():
            m.add_command(label="Retirer la méthode alternative", command=self.disconnect_claude)
        m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def connect_claude(self):
        try:
            path = claude_link.build_extension()
            claude_link.uninstall()  # évite un doublon avec l'ancienne méthode
        except (claude_link.LinkError, OSError) as e:
            messagebox.showerror("Claude Desktop", f"Impossible de créer l'extension :\n{e}", parent=self)
            return
        ClaudeHelp(self, extension=path)
        try:
            open_path(path)  # Claude Desktop propose alors de l'installer
        except OSError:
            pass

    def connect_claude_config(self):
        try:
            claude_link.install()
        except (claude_link.LinkError, OSError) as e:
            messagebox.showerror("Claude Desktop", f"Connexion impossible :\n{e}", parent=self)
            return
        messagebox.showinfo("Claude Desktop", "Connecteur ajouté à la configuration de Claude Desktop.\n"
                            "Quittez complètement Claude Desktop (icône près de l'horloge → Quitter) "
                            "puis rouvrez-le.", parent=self)

    def disconnect_claude(self):
        if messagebox.askyesno("Claude Desktop", "Retirer le connecteur Suivi Commandes de Claude Desktop ?",
                               parent=self):
            try:
                claude_link.uninstall()
            except (claude_link.LinkError, OSError) as e:
                messagebox.showerror("Claude Desktop", str(e), parent=self)
                return
            messagebox.showinfo("Claude Desktop", "Connecteur retiré. Redémarrez Claude Desktop.", parent=self)

    def update_menu(self):
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Rechercher une mise à jour en ligne",
                      command=lambda: updater.check_online(self))
        m.add_command(label="Installer une mise à jour depuis un fichier (.exe)…",
                      command=lambda: updater.update_from_file(self, self._quit))
        m.add_separator()
        m.add_command(label=f"À propos (version {VERSION})", command=self.about)
        m.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def about(self):
        mode = "portable" if is_portable() else "normal (AppData)"
        messagebox.showinfo("À propos", f"{APP_NAME}\nVersion {VERSION}\n\n"
                            f"Mode : {mode}\nDonnées : {data_dir()}", parent=self)

    @staticmethod
    def _cleanup_old_exe():
        old = sys.executable + ".old"
        if getattr(sys, "frozen", False) and os.path.exists(old):
            try:
                os.remove(old)
            except OSError:
                pass

    def open_settings(self):
        SettingsDialog(self, self.db, on_saved=self.refresh)

    def open_dialogs(self):
        return [w for w in self.winfo_children() if isinstance(w, OrderDialog) and w.winfo_exists()]

    def request_quit(self):
        """Clic sur la croix : demander s'il faut enregistrer (comme Word)."""
        dialogs = self.open_dialogs()
        unsaved = [d for d in dialogs if d.is_dirty()]
        choice = ExitDialog(self, [d.display_name() for d in unsaved]).result
        if choice == "cancel":
            return
        if choice == "save":
            for d in unsaved:
                if not d.save(quiet=True):
                    d.lift()
                    d.focus_force()
                    return  # erreur de saisie : on laisse corriger
            try:
                updater.auto_backup("fermeture", keep=10)
            except OSError as e:
                if not messagebox.askyesno("Sauvegarde", f"La copie de sauvegarde a échoué :\n{e}\n\n"
                                           "Quitter quand même ?", parent=self):
                    return
        self._quit()

    def _quit(self):
        try:
            self.db.close()
        finally:
            self.destroy()


class AlertWindow(tk.Toplevel):
    ICONS = {"late": "⚠", "today": "📦", "soon": "⏳"}

    def __init__(self, parent, alerts):
        super().__init__(parent)
        self.parent = parent
        self.alerts = alerts
        self.title("Rappels de commandes")
        self.configure(bg=theme.CARD)
        self.transient(parent)
        self.attributes("-topmost", True)
        self.bell()
        head = tk.Frame(self, bg=theme.HEADER_BG, padx=18, pady=12)
        head.pack(fill="x")
        tk.Label(head, text=f"🔔  Vous avez {len(alerts)} rappel(s) aujourd'hui", bg=theme.HEADER_BG,
                 fg="white", font=(theme.FONT, 13, "bold")).pack(anchor="w")
        frame = tk.Frame(self, bg=theme.CARD, padx=18, pady=14)
        frame.pack(fill="both", expand=True)
        for key, o, msg, level in alerts:
            bg, accent = theme.ALERT_COLORS[level]
            row = tk.Frame(frame, bg=bg, highlightthickness=1, highlightbackground=theme.BORDER)
            row.pack(fill="x", pady=4)
            tk.Frame(row, bg=accent, width=5).pack(side="left", fill="y")
            tk.Label(row, text=f"{self.ICONS[level]}  {msg}", bg=bg, fg=theme.TEXT, anchor="w",
                     justify="left", wraplength=540, padx=10, pady=8,
                     font=(theme.FONT, 10)).pack(side="left", fill="x", expand=True)
            theme.flat_button(row, "Ouvrir", lambda i=o["id"]: parent.open_order(i),
                              bg=accent, hover=theme.PRIMARY_DARK).pack(side="right", padx=10)
        btns = tk.Frame(frame, bg=theme.CARD)
        btns.pack(fill="x", pady=(14, 0))
        ttk.Button(btns, text="OK, vu pour aujourd'hui", style="Accent.TButton",
                   command=self.ack).pack(side="right")
        ttk.Button(btns, text="Me le rappeler plus tard", command=self.destroy).pack(side="right", padx=6)
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + 120
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def ack(self):
        self.parent.db.acknowledge([a[0] for a in self.alerts])
        self.destroy()


class ClaudeHelp(tk.Toplevel):
    """Mode d'emploi du connecteur Claude Desktop."""

    def __init__(self, parent, extension=None):
        super().__init__(parent)
        self.title("Claude Desktop")
        self.configure(bg=theme.CARD)
        self.transient(parent)
        self.resizable(False, False)
        head = tk.Frame(self, bg="#7c3aed", padx=20, pady=12)
        head.pack(fill="x")
        title = "🧩  Installer l'extension dans Claude" if extension else "🤖  Remplir les commandes avec Claude"
        tk.Label(head, text=title, bg="#7c3aed", fg="white", font=(theme.FONT, 14, "bold")).pack(anchor="w")
        body = tk.Frame(self, bg=theme.CARD, padx=22, pady=16)
        body.pack(fill="both", expand=True)
        steps = []
        if extension:
            steps += [
                ("1", "Claude Desktop va s'ouvrir et proposer d'installer l'extension « Suivi Commandes » : "
                      "cliquez sur « Installer » (et confirmez si Windows ou Claude le demande)."),
                ("2", "Si rien ne s'ouvre : dans Claude Desktop, allez dans Paramètres → Extensions "
                      "(ou Paramètres → Application de bureau → Extensions « Gérer ») et faites glisser "
                      "le fichier SuiviCommandes.mcpb dans la fenêtre. Le bouton ci-dessous ouvre son dossier."),
                ("3", "Vérifiez que l'extension est bien ACTIVÉE. Ensuite, dans une conversation : "
                      "bouton « + » → Connecteurs → « Suivi Commandes » doit apparaître."),
            ]
        steps += [
            ("🎤", "Parlez ou écrivez à Claude (micro de Claude, ou touches Windows + H). Ex. :\n"
                   "« Nouvelle commande Alibaba : 2 machines à coudre, 450 000 FCFA, pour Awa Diop, "
                   "par bateau, tracking MSKU7788123, à récupérer au port de Dakar. »"),
            ("📎", "Glissez vos captures, factures ou photos dans la conversation : Claude les lit. "
                   "Pour les ranger dans la fiche, dites « joins la facture »."),
            ("👀", "Claude vous montre le tableau des cases remplies. Corrigez en lui parlant."),
            ("✅", "Répondez « oui, enregistre » : la commande apparaît toute seule dans le logiciel. "
                   "Sans votre oui, rien n'est enregistré."),
        ]
        for icon, text in steps:
            row = tk.Frame(body, bg=theme.CARD)
            row.pack(fill="x", pady=5)
            tk.Label(row, text=icon, bg="#ede9fe", fg="#6d28d9", width=3, font=(theme.FONT, 11, "bold")).pack(
                side="left", anchor="n", padx=(0, 12), ipady=2)
            tk.Label(row, text=text, bg=theme.CARD, fg=theme.TEXT, justify="left", wraplength=520,
                     font=(theme.FONT, 10), anchor="w").pack(side="left", fill="x")
        btns = tk.Frame(body, bg=theme.CARD)
        btns.pack(fill="x", pady=(14, 0))
        ttk.Button(btns, text="Compris", style="Accent.TButton", command=self.destroy).pack(side="right")
        if extension:
            ttk.Button(btns, text="📂  Ouvrir le dossier du fichier",
                       command=lambda: open_path(os.path.dirname(extension))).pack(side="right", padx=6)
            ttk.Button(btns, text="Relancer l'installation",
                       command=lambda: open_path(extension)).pack(side="right")
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + 80
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")


class TelegramDialog(tk.Toplevel):
    """Configuration des rappels sur le téléphone (robot Telegram)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.app = parent
        self.db = parent.db
        self.title("Rappels sur Telegram")
        self.configure(bg=theme.CARD)
        self.transient(parent)
        self.resizable(False, False)
        head = tk.Frame(self, bg="#0088cc", padx=20, pady=12)
        head.pack(fill="x")
        tk.Label(head, text="📱  Recevoir les rappels sur Telegram", bg="#0088cc", fg="white",
                 font=(theme.FONT, 14, "bold")).pack(anchor="w")
        tk.Label(head, text="Gratuit. Aucun numéro de téléphone n'est utilisé.", bg="#0088cc", fg="#d6f0ff",
                 font=(theme.FONT, 9)).pack(anchor="w")
        body = tk.Frame(self, bg=theme.CARD, padx=22, pady=14)
        body.pack(fill="both", expand=True)

        def step(num, text):
            row = tk.Frame(body, bg=theme.CARD)
            row.pack(fill="x", pady=(10, 3))
            tk.Label(row, text=num, bg="#e0f2fe", fg="#0369a1", width=3,
                     font=(theme.FONT, 11, "bold")).pack(side="left", anchor="n", padx=(0, 10), ipady=2)
            tk.Label(row, text=text, bg=theme.CARD, fg=theme.TEXT, justify="left", wraplength=500,
                     font=(theme.FONT, 10), anchor="w").pack(side="left", fill="x")
            return row

        step("1", "Sur votre téléphone, ouvrez Telegram et cherchez « BotFather » (avec le badge bleu ✔). "
                  "Envoyez-lui /newbot, puis choisissez un nom (ex. Mes commandes) et un identifiant qui "
                  "finit par « bot » (ex. mescommandes2026_bot). BotFather vous donne un JETON.")
        step("2", "Recopiez ce jeton ici (ou envoyez-le-vous sur Telegram Desktop / WhatsApp Web pour le copier-coller) :")
        line = tk.Frame(body, bg=theme.CARD)
        line.pack(fill="x", padx=(44, 0))
        self.token = tk.StringVar(value=self.db.get_setting("telegram_token"))
        ttk.Entry(line, textvariable=self.token, width=52).pack(side="left", fill="x", expand=True)
        ttk.Button(line, text="Vérifier", command=self.check_token).pack(side="left", padx=(6, 0))
        self.bot_label = tk.Label(body, text="", bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 9), anchor="w")
        self.bot_label.pack(fill="x", padx=(44, 0))

        step("3", "Dans Telegram, ouvrez VOTRE robot (cherchez son identifiant) et appuyez sur « DÉMARRER » "
                  "(ou envoyez-lui /start). Puis cliquez sur « Associer mon téléphone ».")
        line2 = tk.Frame(body, bg=theme.CARD)
        line2.pack(fill="x", padx=(44, 0))
        ttk.Button(line2, text="🔗  Associer mon téléphone", command=self.link).pack(side="left")
        self.chat_label = tk.Label(line2, text="", bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 9, "bold"))
        self.chat_label.pack(side="left", padx=10)

        step("4", "Testez, puis activez :")
        line3 = tk.Frame(body, bg=theme.CARD)
        line3.pack(fill="x", padx=(44, 0))
        ttk.Button(line3, text="✉  Envoyer un message de test", command=self.test).pack(side="left")
        ttk.Button(line3, text="Envoyer les rappels du jour", command=self.send_today).pack(side="left", padx=6)
        self.enabled = tk.BooleanVar(value=self.db.get_setting("telegram_enabled") == "1")
        ttk.Checkbutton(body, text="Envoyer automatiquement mes rappels sur Telegram",
                        variable=self.enabled).pack(anchor="w", padx=(44, 0), pady=(10, 0))
        tk.Label(body, text="Les rappels partent quand le logiciel est ouvert (au démarrage puis à chaque "
                            "vérification). Chaque rappel est envoyé une fois par jour.",
                 bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 9), justify="left", wraplength=540).pack(
            anchor="w", padx=(44, 0), pady=(4, 0))

        btns = tk.Frame(body, bg=theme.CARD)
        btns.pack(fill="x", pady=(16, 0))
        ttk.Button(btns, text="Annuler", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="Enregistrer", style="Accent.TButton", command=self.save).pack(side="right", padx=6)
        self._show_chat()
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        self.geometry(f"+{max(x, 0)}+{max(parent.winfo_rooty() + 40, 0)}")
        self.grab_set()

    def _show_chat(self):
        if self.db.get_setting("telegram_chat_id"):
            self.chat_label.config(text="✔ Téléphone associé", fg="#16a34a")
        else:
            self.chat_label.config(text="Pas encore associé", fg=theme.MUTED)

    def _run(self, func, on_ok, busy):
        """Exécute un appel Telegram sans bloquer la fenêtre."""
        self.config(cursor="watch")
        self.bot_label.config(text=busy, fg=theme.MUTED)

        def worker():
            try:
                res = func()
                self.after(0, lambda: (self.config(cursor=""), on_ok(res)))
            except telegram.TelegramError as e:
                self.after(0, lambda: (self.config(cursor=""), self.bot_label.config(text="", fg=theme.MUTED),
                                       messagebox.showerror("Telegram", str(e), parent=self)))

        import threading
        threading.Thread(target=worker, daemon=True).start()

    def check_token(self):
        token = self.token.get().strip()
        self._run(lambda: telegram.bot_name(token),
                  lambda name: self.bot_label.config(text=f"✔ Jeton valide : votre robot est @{name}", fg="#16a34a"),
                  "Vérification…")

    def link(self):
        token = self.token.get().strip()

        def ok(res):
            self.bot_label.config(text="")
            if not res:
                messagebox.showwarning("Telegram", "Aucun message reçu par votre robot.\n\nOuvrez votre robot "
                                       "dans Telegram, appuyez sur DÉMARRER (ou envoyez /start), attendez "
                                       "quelques secondes puis recliquez sur « Associer ».", parent=self)
                return
            chat_id, name = res
            self.db.set_setting("telegram_token", token)
            self.db.set_setting("telegram_chat_id", chat_id)
            self._show_chat()
            messagebox.showinfo("Telegram", f"Téléphone associé{(' : ' + name) if name else ''} ✔", parent=self)

        self._run(lambda: telegram.find_chat(token), ok, "Recherche de votre message…")

    def test(self):
        token, chat = self.token.get().strip(), self.db.get_setting("telegram_chat_id")
        self._run(lambda: telegram.send(token, chat, "✅ Suivi Commandes est bien relié à votre Telegram.\n"
                                                     "Vous recevrez ici vos rappels de commandes."),
                  lambda r: (self.bot_label.config(text=""),
                             messagebox.showinfo("Telegram", "Message envoyé : regardez votre téléphone 📱",
                                                 parent=self)),
                  "Envoi…")

    def send_today(self):
        token, chat = self.token.get().strip(), self.db.get_setting("telegram_chat_id")
        alerts = self.db.compute_alerts()
        if not alerts:
            messagebox.showinfo("Telegram", "Aucun rappel aujourd'hui.", parent=self)
            return
        text = telegram.format_alerts(alerts)
        self._run(lambda: telegram.send(token, chat, text),
                  lambda r: (self.bot_label.config(text=""), telegram.mark_sent(self.db, [a[0] for a in alerts]),
                             messagebox.showinfo("Telegram", f"{len(alerts)} rappel(s) envoyé(s).", parent=self)),
                  "Envoi…")

    def save(self):
        self.db.set_setting("telegram_token", self.token.get().strip())
        if self.enabled.get() and not self.db.get_setting("telegram_chat_id"):
            messagebox.showwarning("Telegram", "Associez d'abord votre téléphone (étape 3).", parent=self)
            return
        self.db.set_setting("telegram_enabled", "1" if self.enabled.get() else "0")
        self.destroy()
        if self.enabled.get():
            telegram.send_pending_async(self.app)


class ExitDialog(tk.Toplevel):
    """Fenêtre « Voulez-vous enregistrer avant de quitter ? » (comme Word)."""

    def __init__(self, parent, unsaved):
        super().__init__(parent)
        self.result = "cancel"
        self.title("Quitter Suivi Commandes")
        self.configure(bg=theme.CARD)
        self.resizable(False, False)
        self.transient(parent)
        body = tk.Frame(self, bg=theme.CARD, padx=24, pady=20)
        body.pack(fill="both", expand=True)
        top = tk.Frame(body, bg=theme.CARD)
        top.pack(fill="x")
        tk.Label(top, text="💾", bg=theme.CARD, font=(theme.FONT, 28)).pack(side="left", padx=(0, 14))
        txt = tk.Frame(top, bg=theme.CARD)
        txt.pack(side="left", fill="x")
        tk.Label(txt, text="Voulez-vous enregistrer avant de quitter ?", bg=theme.CARD,
                 fg=theme.PRIMARY_DARK, font=(theme.FONT, 13, "bold"), anchor="w").pack(anchor="w")
        if unsaved:
            names = "\n".join(f"   •  {n}" for n in unsaved)
            detail = ("Ces fiches contiennent des modifications NON enregistrées :\n" + names +
                      "\n\n« Enregistrer » les enregistre et crée une copie de sauvegarde.")
            color = "#b45309"
        else:
            detail = ("Toutes vos commandes sont déjà enregistrées.\n"
                      "« Enregistrer » crée en plus une copie de sauvegarde de sécurité.")
            color = theme.MUTED
        tk.Label(txt, text=detail, bg=theme.CARD, fg=color, justify="left", anchor="w",
                 font=(theme.FONT, 10)).pack(anchor="w", pady=(6, 0))
        btns = tk.Frame(body, bg=theme.CARD)
        btns.pack(fill="x", pady=(20, 0))
        ttk.Button(btns, text="Annuler", command=lambda: self._close("cancel")).pack(side="right")
        ttk.Button(btns, text="Ne pas enregistrer", command=lambda: self._close("discard")).pack(
            side="right", padx=6)
        save = ttk.Button(btns, text="💾  Enregistrer", style="Accent.TButton",
                          command=lambda: self._close("save"))
        save.pack(side="right")
        save.focus_set()
        self.bind("<Return>", lambda e: self._close("save"))
        self.bind("<Escape>", lambda e: self._close("cancel"))
        self.protocol("WM_DELETE_WINDOW", lambda: self._close("cancel"))
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 3
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.grab_set()
        self.wait_window()

    def _close(self, result):
        self.result = result
        self.destroy()


class SettingsDialog(tk.Toplevel):
    LISTS = [
        ("platforms", "Sites d'achat"),
        ("shipping_modes", "Modes de transport"),
        ("contact_methods", "Moyens de contact vendeur"),
        ("currencies", "Devises"),
    ]

    def __init__(self, parent, db, on_saved=None):
        super().__init__(parent)
        self.db = db
        self.on_saved = on_saved
        self.title("Paramètres")
        self.transient(parent)
        self.resizable(False, False)
        f = ttk.Frame(self, padding=16)
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        self.vars = {}
        r = 0
        ttk.Label(f, text="Listes (séparer par des virgules)", font=("Segoe UI", 10, "bold")).grid(
            row=r, column=0, columnspan=2, sticky="w")
        for key, label in self.LISTS:
            r += 1
            v = self.vars[key] = tk.StringVar(value=db.get_setting(key))
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 10))
            ttk.Entry(f, textvariable=v, width=70).grid(row=r, column=1, sticky="ew", pady=3)
        r += 1
        self.vars["default_currency"] = tk.StringVar(value=db.get_setting("default_currency"))
        ttk.Label(f, text="Devise par défaut").grid(row=r, column=0, sticky="w", pady=3)
        ttk.Entry(f, textvariable=self.vars["default_currency"], width=10).grid(row=r, column=1, sticky="w")

        r += 1
        ttk.Separator(f).grid(row=r, column=0, columnspan=2, sticky="ew", pady=10)
        r += 1
        ttk.Label(f, text="Rappels", font=("Segoe UI", 10, "bold")).grid(row=r, column=0, sticky="w")
        r += 1
        self.vars["default_alert_days"] = tk.StringVar(value=db.get_setting("default_alert_days"))
        ttk.Label(f, text="Prévenir X jours avant (par défaut)").grid(row=r, column=0, sticky="w", pady=3)
        ttk.Spinbox(f, from_=0, to=60, width=6, textvariable=self.vars["default_alert_days"]).grid(
            row=r, column=1, sticky="w")
        r += 1
        self.vars["check_interval_min"] = tk.StringVar(value=db.get_setting("check_interval_min"))
        ttk.Label(f, text="Vérifier les rappels toutes les (minutes)").grid(row=r, column=0, sticky="w", pady=3)
        ttk.Spinbox(f, from_=5, to=1440, width=6, textvariable=self.vars["check_interval_min"]).grid(
            row=r, column=1, sticky="w")
        if sys.platform.startswith("win"):
            r += 1
            self.autostart = tk.BooleanVar(value=os.path.exists(self._startup_file()))
            ttk.Checkbutton(f, text="Lancer le logiciel au démarrage de Windows "
                                    "(pour ne jamais rater un rappel)",
                            variable=self.autostart).grid(row=r, column=0, columnspan=2, sticky="w", pady=4)

        r += 1
        ttk.Separator(f).grid(row=r, column=0, columnspan=2, sticky="ew", pady=10)
        r += 1
        ttk.Label(f, text="Durée estimée par mode de transport (jours)",
                  font=("Segoe UI", 10, "bold")).grid(row=r, column=0, columnspan=2, sticky="w")
        self.durations = db.get_durations()
        self.dur_vars = {}
        grid = ttk.Frame(f)
        r += 1
        grid.grid(row=r, column=0, columnspan=2, sticky="w", pady=4)
        for i, mode in enumerate(db.get_list("shipping_modes")):
            v = self.dur_vars[mode] = tk.StringVar(value=str(self.durations.get(mode, "")))
            ttk.Label(grid, text=mode).grid(row=i // 2, column=(i % 2) * 2, sticky="w", padx=(0, 6), pady=2)
            ttk.Spinbox(grid, from_=1, to=365, width=6, textvariable=v).grid(
                row=i // 2, column=(i % 2) * 2 + 1, sticky="w", padx=(0, 30))

        r += 1
        ttk.Separator(f).grid(row=r, column=0, columnspan=2, sticky="ew", pady=10)
        r += 1
        ttk.Label(f, text="Mises à jour", font=("Segoe UI", 10, "bold")).grid(row=r, column=0, sticky="w")
        r += 1
        self.vars["update_url"] = tk.StringVar(value=db.get_setting("update_url"))
        ttk.Label(f, text="Adresse des mises à jour").grid(row=r, column=0, sticky="w", pady=3)
        ttk.Entry(f, textvariable=self.vars["update_url"], width=70).grid(row=r, column=1, sticky="ew")
        r += 1
        self.auto_update = tk.BooleanVar(value=db.get_setting("auto_update") == "1")
        ttk.Checkbutton(f, text="Vérifier automatiquement au démarrage (une fois par jour)",
                        variable=self.auto_update).grid(row=r, column=0, columnspan=2, sticky="w", pady=3)

        r += 1
        ttk.Label(f, foreground="#64748b",
                  text=f"Données enregistrées dans : {data_dir()}\nVersion {VERSION}").grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(12, 0))
        r += 1
        btns = ttk.Frame(f)
        btns.grid(row=r, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(btns, text="Annuler", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="Enregistrer", style="Accent.TButton", command=self.save).pack(
            side="right", padx=6)
        self.grab_set()

    @staticmethod
    def _startup_file():
        return os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu",
                            "Programs", "Startup", "SuiviCommandes.bat")

    def save(self):
        for key, v in self.vars.items():
            self.db.set_setting(key, v.get().strip())
        for mode, v in self.dur_vars.items():
            try:
                self.durations[mode] = int(v.get())
            except ValueError:
                pass
        self.db.set_setting("durations", json.dumps(self.durations))
        self.db.set_setting("auto_update", "1" if self.auto_update.get() else "0")
        if sys.platform.startswith("win"):
            path = self._startup_file()
            if self.autostart.get():
                if getattr(sys, "frozen", False):
                    cmd = f'start "" "{sys.executable}"'
                else:
                    cmd = f'start "" "{sys.executable}" "{os.path.abspath(sys.argv[0])}"'
                with open(path, "w", encoding="mbcs" if os.name == "nt" else "utf-8") as fh:
                    fh.write(f"@echo off\r\n{cmd}\r\n")
            elif os.path.exists(path):
                os.remove(path)
        if self.on_saved:
            self.on_saved()
        self.destroy()


def run():
    app = MainWindow()
    app.mainloop()
