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

from . import APP_NAME, VERSION, updater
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
        self.geometry("1350x720")
        self.minsize(1000, 550)
        self._set_icon()
        self._style()
        self._toolbar()
        self._filters()
        self._alert_banner()
        self._table()
        self._statusbar()
        self.refresh()
        self.protocol("WM_DELETE_WINDOW", self._quit)
        if migrated:
            self.after(300, lambda: messagebox.showinfo(
                "Mode portable", "Vos données ont été copiées dans le dossier « data » "
                f"à côté du programme :\n{data_dir()}", parent=self))
        self.after(600, self.check_alerts)
        self.after(4000, lambda: updater.startup_check(self))
        self._cleanup_old_exe()
        self._schedule_check()

    # ------------------------------------------------------------------ interface
    def _set_icon(self):
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        try:
            self.iconphoto(True, tk.PhotoImage(file=os.path.join(base, "icone.png")))
        except tk.TclError:
            pass

    def _style(self):
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
        default = ("Segoe UI", 10) if sys.platform.startswith("win") else ("Helvetica", 10)
        self.option_add("*Font", default)
        style.configure(".", font=default)
        style.configure("Treeview", rowheight=26)
        style.configure("Treeview.Heading", font=(default[0], 10, "bold"))
        style.configure("Accent.TButton", font=(default[0], 10, "bold"))
        style.configure("Title.TLabel", font=(default[0], 16, "bold"), foreground="#1e3a8a")
        style.configure("Stat.TLabel", font=(default[0], 10), foreground="#334155")

    def _toolbar(self):
        bar = ttk.Frame(self, padding=(10, 10, 10, 4))
        bar.pack(fill="x")
        ttk.Label(bar, text="📦 Suivi de mes commandes", style="Title.TLabel").pack(side="left")
        ttk.Button(bar, text="⚙ Paramètres", command=self.open_settings).pack(side="right")
        ttk.Button(bar, text="🔄 Mises à jour", command=self.update_menu).pack(side="right", padx=(4, 0))
        ttk.Button(bar, text="💾 Sauvegarde", command=self.backup_menu).pack(side="right", padx=4)
        ttk.Button(bar, text="📊 Exporter (Excel)", command=self.export_csv).pack(side="right")

        bar2 = ttk.Frame(self, padding=(10, 4))
        bar2.pack(fill="x")
        ttk.Button(bar2, text="➕ Nouvelle commande", style="Accent.TButton",
                   command=self.new_order).pack(side="left")
        ttk.Button(bar2, text="✏ Modifier", command=self.edit_order).pack(side="left", padx=4)
        ttk.Button(bar2, text="📥 Arrivé", command=lambda: self.set_status("Arrivé")).pack(side="left")
        ttk.Button(bar2, text="✅ Récupéré", command=lambda: self.set_status("Récupéré")).pack(
            side="left", padx=4)
        ttk.Button(bar2, text="🤝 Livré au client",
                   command=lambda: self.set_status("Livré au client")).pack(side="left")
        ttk.Button(bar2, text="🔎 Suivre le colis", command=self.track).pack(side="left", padx=4)
        ttk.Button(bar2, text="🗑 Supprimer", command=self.delete_order).pack(side="left")

    def _filters(self):
        f = ttk.Frame(self, padding=(10, 4))
        f.pack(fill="x")
        ttk.Label(f, text="Rechercher :").pack(side="left")
        self.search = tk.StringVar()
        e = ttk.Entry(f, textvariable=self.search, width=28)
        e.pack(side="left", padx=(4, 12))
        self.search.trace_add("write", lambda *a: self.refresh())

        ttk.Label(f, text="Statut :").pack(side="left")
        self.status_filter = tk.StringVar(value="En cours")
        cb = ttk.Combobox(f, textvariable=self.status_filter, state="readonly", width=18,
                          values=["En cours", "Toutes"] + list(STATUSES))
        cb.pack(side="left", padx=(4, 12))
        cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())

        ttk.Label(f, text="Client :").pack(side="left")
        self.client_filter = tk.StringVar(value="Tous")
        self.client_cb = ttk.Combobox(f, textvariable=self.client_filter, state="readonly", width=18)
        self.client_cb.pack(side="left", padx=(4, 12))
        self.client_cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())

        ttk.Label(f, text="Transport :").pack(side="left")
        self.mode_filter = tk.StringVar(value="Tous")
        self.mode_cb = ttk.Combobox(f, textvariable=self.mode_filter, state="readonly", width=16)
        self.mode_cb.pack(side="left", padx=4)
        self.mode_cb.bind("<<ComboboxSelected>>", lambda e: self.refresh())

        legend = ttk.Frame(f)
        legend.pack(side="right")
        for key, label in (("late", "En retard"), ("today", "Aujourd'hui"),
                           ("soon", "Bientôt"), ("arrived", "À récupérer")):
            tk.Label(legend, text=f" {label} ", bg=COLORS[key], font=("Segoe UI", 9)).pack(
                side="left", padx=2)

    def _alert_banner(self):
        self.banner = tk.Label(self, text="", bg="#fee2e2", fg="#991b1b", anchor="w",
                               padx=12, pady=6, cursor="hand2", font=("Segoe UI", 10, "bold"))
        self.banner.bind("<Button-1>", lambda e: self.check_alerts(force=True))

    def _table(self):
        frame = ttk.Frame(self, padding=(10, 4))
        frame.pack(fill="both", expand=True)
        self.table_frame = frame
        cols = [c[0] for c in COLUMNS]
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="extended")
        for key, title, width in COLUMNS:
            self.tree.heading(key, text=title, command=lambda k=key: self.sort_by(k))
            anchor = "e" if key in ("price",) else ("center" if key in ("id", "days") else "w")
            self.tree.column(key, width=width, anchor=anchor, stretch=key in ("product", "pickup_location"))
        for tag, color in COLORS.items():
            self.tree.tag_configure(tag, background=color)
        ys = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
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
        self.stats = ttk.Label(self, style="Stat.TLabel", padding=(12, 6), anchor="w")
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
        rows.sort(key=self._sort_value, reverse=self.sort_rev)
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for o, n in rows:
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
            self.tree.insert("", "end", iid=str(o["id"]), values=values, tags=(self._row_tag(o, n),))
        keep = [s for s in selected if self.tree.exists(s)]
        if keep:
            self.tree.selection_set(keep)
        self._update_stats(orders)
        self._update_banner()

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
            elif n is not None and n <= 7:
                week += 1
            if o["price"]:
                totals[o["currency"] or ""] += o["price"] + (o["shipping_cost"] or 0)
        money = " + ".join(fmt_money(v, c) for c, v in totals.items()) or "0"
        self.stats.config(
            text=f"Commandes en cours : {len(active)}    •    Arrivent sous 7 jours : {week}    •    "
                 f"En retard : {late}    •    Arrivées à récupérer : {to_pick}    •    "
                 f"Montant en cours (achat + transport) : {money}    •    Total commandes : {len(orders)}")

    def _update_banner(self):
        alerts = self.db.compute_alerts()
        if alerts:
            self.banner.config(text=f"🔔 {len(alerts)} rappel(s) aujourd'hui : "
                               + " | ".join(a[2] for a in alerts[:2])
                               + (" …" if len(alerts) > 2 else "") + "   (cliquer pour voir)")
            self.banner.pack(fill="x", padx=10, pady=(4, 0), before=self.table_frame)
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

    def _quit(self):
        self.db.close()
        self.destroy()


class AlertWindow(tk.Toplevel):
    ICONS = {"late": "⚠", "today": "📦", "soon": "⏳"}

    def __init__(self, parent, alerts):
        super().__init__(parent)
        self.parent = parent
        self.alerts = alerts
        self.title("🔔 Rappels de commandes")
        self.transient(parent)
        self.attributes("-topmost", True)
        self.bell()
        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"Vous avez {len(alerts)} rappel(s) :",
                  font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(0, 10))
        colors = {"late": "#fecaca", "today": "#fed7aa", "soon": "#fef08a"}
        for key, o, msg, level in alerts:
            row = tk.Frame(frame, bg=colors[level], padx=10, pady=6)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=f"{self.ICONS[level]}  {msg}", bg=colors[level], anchor="w",
                     justify="left", wraplength=560).pack(side="left", fill="x", expand=True)
            tk.Button(row, text="Ouvrir", relief="groove",
                      command=lambda i=o["id"]: OrderDialog(parent, parent.db, i,
                                                            on_saved=parent.refresh)).pack(side="right")
        btns = ttk.Frame(frame)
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
