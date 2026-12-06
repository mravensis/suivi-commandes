"""Fenêtre d'ajout / modification d'une commande."""
import os
import re
import tkinter as tk
from datetime import date, timedelta
from tkinter import filedialog, messagebox, ttk

from .database import STATUSES
from . import theme
from .widgets import DateEntry, open_path, open_url

ATTACHMENT_KINDS = ("Facture", "Photo du vendeur", "Capture d'écran", "Bon d'expédition", "Autre")


class OrderDialog(tk.Toplevel):
    def __init__(self, parent, db, order_id=None, on_saved=None):
        super().__init__(parent)
        self.db = db
        self.order_id = order_id
        self.on_saved = on_saved
        self.pending_files = []  # documents ajoutés avant le 1er enregistrement
        self.title(f"Commande #{order_id}" if order_id else "Nouvelle commande")
        self.geometry("820x640")
        self.minsize(700, 560)
        self.transient(parent)
        self.configure(bg=theme.BG)

        head = tk.Frame(self, bg=theme.HEADER_BG, padx=18, pady=10)
        head.pack(fill="x")
        self.head_title = tk.Label(head, bg=theme.HEADER_BG, fg="white", font=(theme.FONT, 14, "bold"),
                                   text=f"📦  Commande n° {order_id}" if order_id else "➕  Nouvelle commande")
        self.head_title.pack(side="left")
        self.dirty_label = tk.Label(head, text="", bg=theme.HEADER_BG, fg="#fde68a",
                                    font=(theme.FONT, 9, "bold"))
        self.dirty_label.pack(side="right")

        self.vars = {}
        self.dates = {}

        bar = ttk.Frame(self, padding=(14, 10))
        bar.pack(fill="x", side="bottom")
        ttk.Button(bar, text="Fermer", command=self.ask_close).pack(side="right")
        ttk.Button(bar, text="💾  Enregistrer", style="Accent.TButton",
                   command=self.save).pack(side="right", padx=6)
        ttk.Label(bar, text="Ctrl+S pour enregistrer", style="Muted.TLabel").pack(side="left")

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=14, pady=(12, 0))
        self._tab_order(nb)
        self._tab_seller(nb)
        self._tab_shipping(nb)
        self._tab_docs(nb)
        self._tab_notes(nb)

        self._load()
        self._initial = self._snapshot()
        self.bind("<Control-s>", lambda e: self.save())
        self.bind("<Escape>", lambda e: self.ask_close())
        self.protocol("WM_DELETE_WINDOW", self.ask_close)
        self._watch_dirty()

    # ------------------------------------------------------------------ modifications non enregistrées
    def _snapshot(self):
        return (tuple(v.get() for v in self.vars.values()),
                tuple(d.var.get() for d in self.dates.values()),
                self.alert_on_day.get(), self.notes.get("1.0", "end").strip(), len(self.pending_files))

    def is_dirty(self):
        try:
            return self._snapshot() != self._initial
        except tk.TclError:
            return False

    def display_name(self):
        name = self.vars["product"].get().strip() or "(sans nom)"
        return f"Commande n° {self.order_id} : {name}" if self.order_id else f"Nouvelle commande : {name}"

    def _watch_dirty(self):
        if not self.winfo_exists():
            return
        dirty = self.is_dirty()
        self.dirty_label.config(text="● Modifications non enregistrées" if dirty else "")
        base = f"Commande #{self.order_id}" if self.order_id else "Nouvelle commande"
        self.title(("* " if dirty else "") + base)
        self._watch_id = self.after(400, self._watch_dirty)

    def destroy(self):
        if getattr(self, "_watch_id", None):
            try:
                self.after_cancel(self._watch_id)
            except tk.TclError:
                pass
        super().destroy()

    def ask_close(self):
        """Fermer la fiche : si elle a été modifiée, demander comme dans Word."""
        if not self.is_dirty():
            self.destroy()
            return
        answer = messagebox.askyesnocancel(
            "Enregistrer les modifications ?",
            f"Voulez-vous enregistrer les modifications de :\n« {self.display_name()} » ?\n\n"
            "Oui = enregistrer   •   Non = abandonner les modifications   •   Annuler = revenir à la fiche",
            icon="warning", parent=self)
        if answer is None:
            return
        if answer:
            self.save()
        else:
            self.destroy()

    # ------------------------------------------------------------------ outils
    def _form(self, nb, title):
        frame = ttk.Frame(nb, padding=14)
        frame.columnconfigure(1, weight=1)
        nb.add(frame, text=title)
        return frame

    def _row(self, frame, label, widget, row, extra=None):
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 10))
        widget.grid(row=row, column=1, sticky="ew", pady=4)
        if extra is not None:
            extra.grid(row=row, column=2, sticky="w", padx=(6, 0), pady=4)

    def _entry(self, frame, key, label, row, extra=None, width=40):
        v = self.vars[key] = tk.StringVar()
        self._row(frame, label, ttk.Entry(frame, textvariable=v, width=width), row, extra)
        return v

    def _combo(self, frame, key, label, values, row, extra=None, readonly=False):
        v = self.vars[key] = tk.StringVar()
        cb = ttk.Combobox(frame, textvariable=v, values=values,
                          state="readonly" if readonly else "normal")
        self._row(frame, label, cb, row, extra)
        return cb

    def _date(self, frame, key, label, row, extra=None, on_change=None):
        d = self.dates[key] = DateEntry(frame, on_change=on_change)
        self._row(frame, label, d, row, extra)
        return d

    # ------------------------------------------------------------------ onglets
    def _tab_order(self, nb):
        f = self._form(nb, "🛒 Commande")
        self._entry(f, "product", "Produit / description *", 0)
        self._entry(f, "quantity", "Quantité", 1, width=10)
        self._combo(f, "platform", "Site d'achat", self.db.get_list("platforms"), 2)
        self._entry(f, "order_ref", "N° de commande", 3)
        self._entry(f, "order_link", "Lien de la commande", 4,
                    extra=ttk.Button(f, text="Ouvrir 🔗",
                                     command=lambda: open_url(self.vars["order_link"].get().strip())))
        self._date(f, "purchase_date", "Date d'achat", 5)
        self._entry(f, "price", "Prix d'achat", 6, width=15)
        self._combo(f, "currency", "Devise", self.db.get_list("currencies"), 7)
        self._entry(f, "shipping_cost", "Frais de transport", 8, width=15)
        ttk.Separator(f).grid(row=9, column=0, columnspan=3, sticky="ew", pady=10)
        self._combo(f, "client_name", "Pour quel client",
                    ["Moi-même"] + self.db.distinct_values("client_name"), 10)
        self._entry(f, "client_phone", "Téléphone du client", 11,
                    extra=ttk.Button(f, text="WhatsApp",
                                     command=lambda: self._whatsapp(self.vars["client_phone"].get())))
        self.vars["client_name"].trace_add("write", self._autofill_client)

    def _tab_seller(self, nb):
        f = self._form(nb, "🏪 Vendeur")
        self._entry(f, "seller_name", "Nom du vendeur / boutique", 0)
        self._combo(f, "seller_contact_method", "Moyen de contact",
                    self.db.get_list("contact_methods"), 1)
        self._entry(f, "seller_contact", "Contact (n°, email, lien chat)", 2,
                    extra=ttk.Button(f, text="Contacter", command=self._contact_seller))
        ttk.Label(f, foreground="#64748b", wraplength=520, justify="left",
                  text="Astuce : pour WhatsApp, mettez le numéro avec l'indicatif (ex. +86 138...). "
                       "Pour le chat Alibaba, collez le lien de la conversation.").grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(12, 0))

    def _tab_shipping(self, nb):
        f = self._form(nb, "🚢 Transport & suivi")
        self._combo(f, "shipping_mode", "Mode de transport",
                    self.db.get_list("shipping_modes"), 0)
        self._entry(f, "carrier", "Transitaire / GP / transporteur", 1)
        self._entry(f, "carrier_contact", "Contact du transporteur / GP", 2,
                    extra=ttk.Button(f, text="WhatsApp",
                                     command=lambda: self._whatsapp(self.vars["carrier_contact"].get())))
        self._entry(f, "tracking_number", "N° de suivi (tracking)", 3,
                    extra=ttk.Button(f, text="Suivre 🔎", command=self._track))
        self._date(f, "ship_date", "Date d'expédition", 4)
        self._date(f, "expected_date", "Arrivée prévue", 5,
                   extra=ttk.Button(f, text="Estimer", command=self._estimate),
                   on_change=self._update_countdown)
        self.countdown = ttk.Label(f, font=("Segoe UI", 10, "bold"))
        self.countdown.grid(row=6, column=1, sticky="w")
        self._combo(f, "pickup_location", "Lieu de récupération",
                    self.db.distinct_values("pickup_location"), 7)
        self._combo(f, "status", "Statut", STATUSES, 8, readonly=True)
        self._date(f, "received_date", "Date de récupération", 9)

        ttk.Separator(f).grid(row=10, column=0, columnspan=3, sticky="ew", pady=10)
        ttk.Label(f, text="🔔 Rappels", font=("Segoe UI", 10, "bold")).grid(row=11, column=0, sticky="w")
        box = ttk.Frame(f)
        box.grid(row=12, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Label(box, text="Me prévenir").pack(side="left")
        self.vars["alert_days"] = tk.StringVar()
        ttk.Spinbox(box, from_=0, to=60, width=5, textvariable=self.vars["alert_days"]).pack(
            side="left", padx=5)
        ttk.Label(box, text="jour(s) avant l'arrivée").pack(side="left")
        self.alert_on_day = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="Me prévenir aussi le jour de l'arrivée",
                        variable=self.alert_on_day).grid(row=13, column=0, columnspan=3, sticky="w")
        self.dates["expected_date"].var.trace_add("write", lambda *a: self._update_countdown())

    def _tab_docs(self, nb):
        f = ttk.Frame(nb, padding=14)
        nb.add(f, text="📎 Factures & photos")
        top = ttk.Frame(f)
        top.pack(fill="x")
        ttk.Label(top, text="Type :").pack(side="left")
        self.kind_var = tk.StringVar(value=ATTACHMENT_KINDS[0])
        ttk.Combobox(top, textvariable=self.kind_var, values=ATTACHMENT_KINDS, width=18,
                     state="readonly").pack(side="left", padx=5)
        ttk.Button(top, text="➕ Ajouter des fichiers", command=self._add_files).pack(side="left", padx=5)
        ttk.Button(top, text="Supprimer", command=self._delete_file).pack(side="right")
        ttk.Button(top, text="Ouvrir", command=self._open_file).pack(side="right", padx=5)

        self.docs = ttk.Treeview(f, columns=("kind", "name", "date"), show="headings", height=12)
        for c, t, w in (("kind", "Type", 140), ("name", "Fichier", 380), ("date", "Ajouté le", 130)):
            self.docs.heading(c, text=t)
            self.docs.column(c, width=w, anchor="w")
        self.docs.pack(fill="both", expand=True, pady=10)
        self.docs.bind("<Double-1>", lambda e: self._open_file())
        ttk.Label(f, foreground="#64748b",
                  text="Les fichiers sont copiés dans la base du logiciel : "
                       "vous pouvez supprimer l'original sans problème.").pack(anchor="w")

    def _tab_notes(self, nb):
        f = ttk.Frame(nb, padding=14)
        nb.add(f, text="📝 Notes")
        self.notes = tk.Text(f, wrap="word", height=15, font=("Segoe UI", 10))
        self.notes.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ actions
    def _whatsapp(self, number):
        digits = re.sub(r"\D", "", number or "")
        if digits:
            open_url(f"https://wa.me/{digits}")
        else:
            messagebox.showinfo("WhatsApp", "Aucun numéro renseigné.", parent=self)

    def _contact_seller(self):
        method = self.vars["seller_contact_method"].get()
        contact = self.vars["seller_contact"].get().strip()
        if not contact:
            messagebox.showinfo("Contact", "Aucun contact renseigné.", parent=self)
        elif method == "WhatsApp":
            self._whatsapp(contact)
        elif "@" in contact and " " not in contact and "/" not in contact:
            open_url(f"mailto:{contact}")
        elif "." in contact or "://" in contact:
            open_url(contact)
        else:
            self.clipboard_clear()
            self.clipboard_append(contact)
            messagebox.showinfo("Contact", f"Contact copié dans le presse-papiers :\n{contact}",
                                parent=self)

    def _track(self):
        num = self.vars["tracking_number"].get().strip()
        if num:
            open_url(f"https://t.17track.net/fr#nums={num}")
        else:
            messagebox.showinfo("Suivi", "Aucun numéro de suivi.", parent=self)

    def _estimate(self):
        mode = self.vars["shipping_mode"].get()
        days = self.db.get_durations().get(mode)
        if days is None:
            messagebox.showinfo("Estimer", "Choisissez d'abord un mode de transport "
                                "(durées réglables dans Paramètres).", parent=self)
            return
        start = (self.dates["ship_date"].get_date() or self.dates["purchase_date"].get_date()
                 or date.today())
        self.dates["expected_date"].set_date(start + timedelta(days=int(days)))

    def _update_countdown(self):
        d = self.dates["expected_date"].get_date()
        if not d:
            self.countdown.config(text="")
            return
        n = (d - date.today()).days
        if n > 0:
            self.countdown.config(text=f"⏳ Encore {n} jour(s)", foreground="#2563eb")
        elif n == 0:
            self.countdown.config(text="📦 Arrive aujourd'hui !", foreground="#ea580c")
        else:
            self.countdown.config(text=f"⚠ Date dépassée de {-n} jour(s)", foreground="#dc2626")

    def _autofill_client(self, *args):
        name = self.vars["client_name"].get()
        if name and not self.vars["client_phone"].get():
            row = self.db.conn.execute(
                "SELECT client_phone FROM orders WHERE client_name=? AND client_phone != '' "
                "ORDER BY id DESC LIMIT 1", (name,)).fetchone()
            if row:
                self.vars["client_phone"].set(row[0])

    def _refresh_docs(self):
        self.docs.delete(*self.docs.get_children())
        if self.order_id:
            for a in self.db.list_attachments(self.order_id):
                self.docs.insert("", "end", iid=f"db{a['id']}",
                                 values=(a["kind"], a["original_name"],
                                         a["added_at"].replace("T", " ")[:16]))
        for i, (path, kind) in enumerate(self.pending_files):
            self.docs.insert("", "end", iid=f"new{i}",
                             values=(kind, os.path.basename(path), "(à enregistrer)"))

    def _add_files(self):
        paths = filedialog.askopenfilenames(
            parent=self, title="Choisir des fichiers",
            filetypes=[("Images et documents", "*.png *.jpg *.jpeg *.gif *.webp *.bmp *.pdf "
                        "*.doc *.docx *.xls *.xlsx *.txt"), ("Tous les fichiers", "*.*")])
        for p in paths:
            if self.order_id:
                self.db.add_attachment(self.order_id, p, self.kind_var.get())
            else:
                self.pending_files.append((p, self.kind_var.get()))
        self._refresh_docs()

    def _selected_doc(self):
        sel = self.docs.selection()
        return sel[0] if sel else None

    def _open_file(self):
        iid = self._selected_doc()
        if not iid:
            return
        if iid.startswith("db"):
            row = self.db.conn.execute("SELECT * FROM attachments WHERE id=?",
                                       (int(iid[2:]),)).fetchone()
            path = self.db.attachment_path(row)
        else:
            path = self.pending_files[int(iid[3:])][0]
        if os.path.exists(path):
            open_path(path)
        else:
            messagebox.showerror("Fichier", "Fichier introuvable.", parent=self)

    def _delete_file(self):
        iid = self._selected_doc()
        if not iid or not messagebox.askyesno("Supprimer", "Supprimer ce document ?", parent=self):
            return
        if iid.startswith("db"):
            self.db.delete_attachment(int(iid[2:]))
        else:
            del self.pending_files[int(iid[3:])]
        self._refresh_docs()

    # ------------------------------------------------------------------ données
    def _load(self):
        o = self.db.get_order(self.order_id) if self.order_id else None
        if o:
            for k, v in self.vars.items():
                val = o[k]
                if k in ("price", "shipping_cost") and val is not None:
                    val = f"{val:g}"
                v.set("" if val is None else str(val))
            for k, d in self.dates.items():
                d.set_iso(o[k])
            self.alert_on_day.set(bool(o["alert_on_day"]))
            self.notes.insert("1.0", o["notes"] or "")
        else:
            self.vars["quantity"].set("1")
            self.vars["currency"].set(self.db.get_setting("default_currency"))
            self.vars["status"].set(STATUSES[0])
            self.vars["alert_days"].set(self.db.get_setting("default_alert_days"))
            self.dates["purchase_date"].set_date(date.today())
        self._refresh_docs()
        self._update_countdown()

    @staticmethod
    def _number(text):
        text = (text or "").replace(" ", "").replace(" ", "").replace(",", ".")
        if not text:
            return None
        return float(text)

    def save(self, quiet=False):
        """Enregistre la fiche. Retourne True si c'est fait."""
        data = {k: v.get().strip() for k, v in self.vars.items()}
        if not data["product"]:
            messagebox.showwarning("Champ manquant", "Indiquez au moins le produit.", parent=self)
            return False
        for key, d in self.dates.items():
            if not d.is_valid():
                messagebox.showwarning("Date invalide",
                                       f"Date incorrecte : « {d.var.get()} » (format JJ/MM/AAAA).",
                                       parent=self)
                return False
            data[key] = d.get_iso()
        try:
            data["price"] = self._number(data["price"])
            data["shipping_cost"] = self._number(data["shipping_cost"])
            data["quantity"] = int(data["quantity"] or 1)
            data["alert_days"] = int(data["alert_days"] or 0)
        except ValueError:
            messagebox.showwarning("Nombre invalide",
                                   "Vérifiez le prix, les frais, la quantité et le nombre de jours.",
                                   parent=self)
            return False
        data["alert_on_day"] = 1 if self.alert_on_day.get() else 0
        data["notes"] = self.notes.get("1.0", "end").strip()
        if data["status"] in ("Récupéré", "Livré au client") and not data["received_date"]:
            data["received_date"] = date.today().isoformat()

        self.order_id = self.db.save_order(data, self.order_id)
        for path, kind in self.pending_files:
            try:
                self.db.add_attachment(self.order_id, path, kind)
            except OSError as e:
                messagebox.showerror("Document", f"Impossible de copier {path} :\n{e}", parent=self)
        self.pending_files = []
        if self.on_saved:
            self.on_saved()
        self.destroy()
        return True

