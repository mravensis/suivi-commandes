"""Base de données locale (SQLite) + dossier des documents.

Les données sont stockées en dehors du programme, ce qui permet de remplacer
l'exécutable par une nouvelle version sans rien perdre.
Les mises à jour de structure sont gérées par MIGRATIONS (PRAGMA user_version).
"""
import json
import os
import shutil
import sqlite3
import sys
import uuid
from datetime import date, datetime

# --------------------------------------------------------------------------
# Emplacement des données
# --------------------------------------------------------------------------

def app_dir():
    """Dossier où se trouve le programme (.exe ou script)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def portable_dir():
    return os.path.join(app_dir(), "data")


def user_dir():
    """Dossier des données en mode normal (AppData sous Windows)."""
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "SuiviCommandes")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/SuiviCommandes")
    return os.path.expanduser("~/.suivi_commandes")


def is_portable():
    return os.path.isdir(portable_dir())


_DATA_DIR_OVERRIDE = None


def set_data_dir(path):
    """Force le dossier des données (utilisé par le connecteur Claude)."""
    global _DATA_DIR_OVERRIDE
    _DATA_DIR_OVERRIDE = path


def data_dir():
    """Mode portable : si un dossier 'data' existe à côté du programme, on l'utilise.
    Sinon : dossier utilisateur (AppData sous Windows)."""
    if _DATA_DIR_OVERRIDE:
        os.makedirs(_DATA_DIR_OVERRIDE, exist_ok=True)
        return _DATA_DIR_OVERRIDE
    path = portable_dir() if is_portable() else user_dir()
    os.makedirs(path, exist_ok=True)
    return path


def migrate_to_portable():
    """Si le dossier 'data' (portable) est vide alors que des données existent dans AppData,
    on les y copie. Retourne True si une copie a été faite."""
    if not is_portable():
        return False
    src, dst = user_dir(), portable_dir()
    if os.path.abspath(src) == os.path.abspath(dst):
        return False
    if os.path.exists(os.path.join(dst, "commandes.db")):
        return False
    if not os.path.exists(os.path.join(src, "commandes.db")):
        return False
    copy_tree(src, dst)
    return True


def copy_tree(src, dst):
    for folder, _, files in os.walk(src):
        rel = os.path.relpath(folder, src)
        if rel.split(os.sep)[0] == "sauvegardes_auto":
            continue
        os.makedirs(os.path.join(dst, rel), exist_ok=True)
        for name in files:
            shutil.copy2(os.path.join(folder, name), os.path.join(dst, rel, name))


def check_backup_source(source):
    """Vérifie une sauvegarde : fichier .zip, fichier .db ou dossier de données.
    Retourne (type, message d'erreur ou None)."""
    if os.path.isdir(source):
        db = os.path.join(source, "commandes.db")
        if not os.path.exists(db):
            return "dir", "Ce dossier ne contient pas de fichier « commandes.db »."
        return "dir", _check_sqlite(db)
    if source.lower().endswith(".zip"):
        import zipfile
        try:
            with zipfile.ZipFile(source) as z:
                if "commandes.db" not in z.namelist():
                    return "zip", "Ce .zip n'est pas une sauvegarde de Suivi Commandes."
        except zipfile.BadZipFile:
            return "zip", "Fichier .zip abîmé ou illisible."
        return "zip", None
    return "db", _check_sqlite(source)


def _check_sqlite(path):
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            conn.execute("SELECT COUNT(*) FROM orders").fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return "Ce fichier n'est pas une base de Suivi Commandes."
    return None


def import_data(source, kind):
    """Remplace les données actuelles par la sauvegarde (la base doit être fermée)."""
    import zipfile
    root = os.path.realpath(data_dir())
    if kind == "zip":
        with zipfile.ZipFile(source) as z:
            for n in z.namelist():
                target = os.path.realpath(os.path.join(root, n))
                if target.startswith(root + os.sep):
                    z.extract(n, root)
    elif kind == "db":
        shutil.copy2(source, os.path.join(root, "commandes.db"))
    else:
        if os.path.realpath(source) != root:
            copy_tree(source, root)


def attachments_dir():
    path = os.path.join(data_dir(), "documents")
    os.makedirs(path, exist_ok=True)
    return path


# --------------------------------------------------------------------------
# Constantes métier
# --------------------------------------------------------------------------

FINAL_STATUSES = ("Récupéré", "Livré au client", "Annulé")
STATUSES = ("Commandé", "Expédié par le vendeur", "En transit", "Arrivé",
            "Récupéré", "Livré au client", "Annulé")

DEFAULT_SETTINGS = {
    "platforms": "Alibaba, AliExpress, Made-in-China, Amazon, eBay, Temu, Shein, Autre",
    "shipping_modes": "Bateau, Avion (GP), Avion cargo, Express (DHL/FedEx/UPS), Route, Autre",
    "contact_methods": "Chat de la plateforme, WhatsApp, WeChat, Email, Téléphone, Autre",
    "currencies": "FCFA, EUR, USD, CNY",
    "default_currency": "FCFA",
    "default_alert_days": "3",
    # durée estimée (jours) par mode de transport
    "durations": json.dumps({
        "Bateau": 45, "Avion (GP)": 7, "Avion cargo": 10,
        "Express (DHL/FedEx/UPS)": 5, "Route": 15, "Autre": 20,
    }),
    "alerts_ack": "{}",
    "check_interval_min": "60",
    # mises à jour
    "update_url": "https://api.github.com/repos/mravensis/suivi-commandes/releases/latest",
    "auto_update": "1",
    "last_update_check": "",
    "skipped_version": "",
    # Telegram
    "telegram_enabled": "0",
    "telegram_token": "",
    "telegram_chat_id": "",
    "telegram_sent": "{}",
}

ORDER_FIELDS = [
    "product", "quantity", "platform", "order_ref", "order_link",
    "seller_name", "seller_contact_method", "seller_contact",
    "purchase_date", "price", "currency", "shipping_cost",
    "client_name", "client_phone",
    "shipping_mode", "carrier", "carrier_contact", "tracking_number",
    "ship_date", "expected_date", "pickup_location", "status",
    "received_date", "alert_days", "alert_on_day", "notes",
]

MIGRATIONS = [
    # v1
    """
    CREATE TABLE orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT, updated_at TEXT,
        product TEXT, quantity INTEGER DEFAULT 1,
        platform TEXT, order_ref TEXT, order_link TEXT,
        seller_name TEXT, seller_contact_method TEXT, seller_contact TEXT,
        purchase_date TEXT, price REAL, currency TEXT, shipping_cost REAL,
        client_name TEXT, client_phone TEXT,
        shipping_mode TEXT, carrier TEXT, carrier_contact TEXT, tracking_number TEXT,
        ship_date TEXT, expected_date TEXT, pickup_location TEXT,
        status TEXT, received_date TEXT,
        alert_days INTEGER DEFAULT 3, alert_on_day INTEGER DEFAULT 1,
        notes TEXT
    );
    CREATE TABLE attachments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
        kind TEXT, stored_name TEXT, original_name TEXT, added_at TEXT
    );
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);
    """,
    # v2 : brouillons préparés par Claude, en attente de l'accord de l'utilisateur
    """
    CREATE TABLE drafts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT,
        order_id INTEGER,
        data TEXT,
        files TEXT
    );
    """,
    # Pour ajouter une évolution plus tard : ajouter une chaîne ici, ex.
    # "ALTER TABLE orders ADD COLUMN weight_kg REAL;"
]


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------

def parse_date(text):
    """'25/12/2026' ou '2026-12-25' -> date, sinon None."""
    if not text:
        return None
    text = text.strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def fmt_date(iso):
    d = parse_date(iso)
    return d.strftime("%d/%m/%Y") if d else ""


def days_left(order):
    d = parse_date(order["expected_date"])
    return (d - date.today()).days if d else None


# --------------------------------------------------------------------------
# Accès base
# --------------------------------------------------------------------------

class Database:
    def __init__(self, path=None):
        self.path = path or os.path.join(data_dir(), "commandes.db")
        self.conn = sqlite3.connect(self.path, timeout=15)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def _migrate(self):
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        for i in range(version, len(MIGRATIONS)):
            self.conn.executescript(MIGRATIONS[i])
            self.conn.execute(f"PRAGMA user_version = {i + 1}")
        self.conn.commit()

    def close(self):
        self.conn.close()

    # ---- paramètres -------------------------------------------------------
    def get_setting(self, key):
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else DEFAULT_SETTINGS.get(key, "")

    def set_setting(self, key, value):
        self.conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (key, str(value)))
        self.conn.commit()

    def get_list(self, key):
        return [x.strip() for x in self.get_setting(key).split(",") if x.strip()]

    def get_durations(self):
        try:
            return json.loads(self.get_setting("durations"))
        except ValueError:
            return json.loads(DEFAULT_SETTINGS["durations"])

    # ---- commandes --------------------------------------------------------
    def list_orders(self):
        return self.conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()

    def get_order(self, order_id):
        return self.conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()

    def save_order(self, data, order_id=None):
        now = datetime.now().isoformat(timespec="seconds")
        values = [data.get(f) for f in ORDER_FIELDS]
        if order_id:
            sets = ", ".join(f"{f}=?" for f in ORDER_FIELDS)
            self.conn.execute(f"UPDATE orders SET {sets}, updated_at=? WHERE id=?",
                              values + [now, order_id])
        else:
            cols = ", ".join(ORDER_FIELDS)
            marks = ", ".join("?" for _ in ORDER_FIELDS)
            cur = self.conn.execute(
                f"INSERT INTO orders ({cols}, created_at, updated_at) VALUES ({marks}, ?, ?)",
                values + [now, now])
            order_id = cur.lastrowid
        self.conn.commit()
        return order_id

    def update_status(self, order_id, status, received_date=None):
        self.conn.execute("UPDATE orders SET status=?, received_date=COALESCE(?, received_date), "
                          "updated_at=? WHERE id=?",
                          (status, received_date, datetime.now().isoformat(timespec="seconds"), order_id))
        self.conn.commit()

    def delete_order(self, order_id):
        for att in self.list_attachments(order_id):
            self._remove_file(att["stored_name"])
        self.conn.execute("DELETE FROM orders WHERE id=?", (order_id,))
        self.conn.commit()
        folder = os.path.join(attachments_dir(), str(order_id))
        shutil.rmtree(folder, ignore_errors=True)

    def distinct_values(self, field):
        rows = self.conn.execute(
            f"SELECT DISTINCT {field} FROM orders WHERE {field} IS NOT NULL AND {field} != '' "
            f"ORDER BY {field} COLLATE NOCASE").fetchall()
        return [r[0] for r in rows]

    # ---- documents --------------------------------------------------------
    def list_attachments(self, order_id):
        return self.conn.execute("SELECT * FROM attachments WHERE order_id=? ORDER BY id",
                                 (order_id,)).fetchall()

    def add_attachment(self, order_id, src_path, kind):
        folder = os.path.join(attachments_dir(), str(order_id))
        os.makedirs(folder, exist_ok=True)
        original = os.path.basename(src_path)
        stored = os.path.join(str(order_id), f"{uuid.uuid4().hex[:8]}_{original}")
        shutil.copy2(src_path, os.path.join(attachments_dir(), stored))
        self.conn.execute(
            "INSERT INTO attachments(order_id, kind, stored_name, original_name, added_at) "
            "VALUES(?, ?, ?, ?, ?)",
            (order_id, kind, stored, original, datetime.now().isoformat(timespec="seconds")))
        self.conn.commit()

    def attachment_path(self, att):
        return os.path.join(attachments_dir(), att["stored_name"])

    def delete_attachment(self, att_id):
        row = self.conn.execute("SELECT * FROM attachments WHERE id=?", (att_id,)).fetchone()
        if row:
            self._remove_file(row["stored_name"])
            self.conn.execute("DELETE FROM attachments WHERE id=?", (att_id,))
            self.conn.commit()

    def _remove_file(self, stored_name):
        try:
            os.remove(os.path.join(attachments_dir(), stored_name))
        except OSError:
            pass

    # ---- alertes ----------------------------------------------------------
    def compute_alerts(self):
        """Liste (clé, commande, message, niveau) des alertes du jour."""
        alerts = []
        for o in self.list_orders():
            if o["status"] in FINAL_STATUSES:
                continue
            n = days_left(o)
            if n is None:
                continue
            name = f"#{o['id']} {o['product'] or ''}".strip()
            who = f" (client : {o['client_name']})" if o["client_name"] else ""
            where = f" — à récupérer : {o['pickup_location']}" if o["pickup_location"] else ""
            if n < 0 and o["status"] != "Arrivé":
                alerts.append((f"{o['id']}:late", o,
                               f"{name}{who} est EN RETARD de {-n} jour(s){where}", "late"))
            elif n == 0 and o["alert_on_day"]:
                alerts.append((f"{o['id']}:today", o,
                               f"{name}{who} arrive AUJOURD'HUI{where}", "today"))
            elif 0 < n <= (o["alert_days"] or 0):
                alerts.append((f"{o['id']}:soon{n}", o,
                               f"{name}{who} arrive dans {n} jour(s) "
                               f"(le {fmt_date(o['expected_date'])}){where}", "soon"))
        return alerts

    def unacknowledged_alerts(self):
        today = date.today().isoformat()
        try:
            ack = json.loads(self.get_setting("alerts_ack"))
        except ValueError:
            ack = {}
        return [a for a in self.compute_alerts() if ack.get(a[0]) != today]

    def acknowledge(self, keys):
        today = date.today().isoformat()
        try:
            ack = json.loads(self.get_setting("alerts_ack"))
        except ValueError:
            ack = {}
        ack = {k: v for k, v in ack.items() if v == today}  # nettoyage
        for k in keys:
            ack[k] = today
        self.set_setting("alerts_ack", json.dumps(ack))
