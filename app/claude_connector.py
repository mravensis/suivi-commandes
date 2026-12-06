"""Connecteur Claude Desktop (serveur MCP sur stdio, sans dépendance externe).

Principe : Claude ne peut rien enregistrer directement.
1. `preparer_commande` crée un BROUILLON et renvoie l'aperçu des cases remplies.
2. Claude montre cet aperçu et demande l'accord de l'utilisateur.
3. Seulement après « oui », `enregistrer_brouillon` enregistre la commande dans le logiciel.
"""
import json
import os
import sys
import traceback
from datetime import date, datetime, timedelta

from . import VERSION
from .database import (FINAL_STATUSES, STATUSES, Database, days_left, fmt_date,
                       parse_date, set_data_dir)

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

# nom pour Claude -> (champ interne, libellé affiché dans le logiciel)
FIELDS = {
    "produit": ("product", "Produit / description"),
    "quantite": ("quantity", "Quantité"),
    "site_achat": ("platform", "Site d'achat"),
    "numero_commande": ("order_ref", "N° de commande"),
    "lien_commande": ("order_link", "Lien de la commande"),
    "date_achat": ("purchase_date", "Date d'achat"),
    "prix_achat": ("price", "Prix d'achat"),
    "devise": ("currency", "Devise"),
    "frais_transport": ("shipping_cost", "Frais de transport"),
    "client": ("client_name", "Pour quel client"),
    "telephone_client": ("client_phone", "Téléphone du client"),
    "vendeur": ("seller_name", "Nom du vendeur / boutique"),
    "moyen_contact_vendeur": ("seller_contact_method", "Moyen de contact"),
    "contact_vendeur": ("seller_contact", "Contact du vendeur"),
    "mode_transport": ("shipping_mode", "Mode de transport"),
    "transporteur_gp": ("carrier", "Transitaire / GP / transporteur"),
    "contact_transporteur": ("carrier_contact", "Contact du transporteur / GP"),
    "numero_suivi": ("tracking_number", "N° de suivi (tracking)"),
    "date_expedition": ("ship_date", "Date d'expédition"),
    "date_arrivee_prevue": ("expected_date", "Arrivée prévue"),
    "lieu_recuperation": ("pickup_location", "Lieu de récupération"),
    "statut": ("status", "Statut"),
    "date_recuperation": ("received_date", "Date de récupération"),
    "rappel_jours_avant": ("alert_days", "Rappel (jours avant l'arrivée)"),
    "rappel_jour_arrivee": ("alert_on_day", "Rappel le jour de l'arrivée"),
    "notes": ("notes", "Notes"),
}
INTERNAL = {v[0]: k for k, v in FIELDS.items()}
DATE_FIELDS = {"purchase_date", "ship_date", "expected_date", "received_date"}
NUMBER_FIELDS = {"price", "shipping_cost"}
INT_FIELDS = {"quantity", "alert_days"}
ATTACHMENT_KINDS = ("Facture", "Photo du vendeur", "Capture d'écran", "Bon d'expédition", "Autre")

INSTRUCTIONS = """Connecteur du logiciel « Suivi Commandes » de l'utilisateur (suivi d'achats Alibaba, Amazon,
eBay… et de colis par bateau, avion/GP, express). Réponds en français.

RÈGLES OBLIGATOIRES :
1. Pour créer ou modifier une commande, appelle d'abord `preparer_commande`. Cela crée seulement un
   BROUILLON : rien n'est enregistré.
2. Montre à l'utilisateur l'aperçu renvoyé (le tableau des cases remplies, tel quel) et demande-lui
   clairement : « Voulez-vous que j'enregistre cette commande ? ».
3. N'appelle `enregistrer_brouillon` QUE si l'utilisateur répond explicitement oui. S'il corrige quelque
   chose, rappelle `preparer_commande` avec `brouillon_id` et les seules cases à changer, puis remontre
   l'aperçu. S'il refuse, appelle `annuler_brouillon`.
4. Ne devine pas : laisse vide ce que l'utilisateur n'a pas dit et qui n'est pas dans ses fichiers.
   Utilise `infos_logiciel` pour reprendre les noms exacts (sites, modes de transport, devises, clients
   déjà connus) quand c'est pertinent.
5. Dates au format JJ/MM/AAAA. Montants en nombres (ex. 450000), devise séparée (ex. FCFA).

FICHIERS : quand l'utilisateur envoie une capture, une facture ou une photo dans la conversation, lis-la
pour remplir les cases. Pour l'ENREGISTRER dans la fiche, le connecteur a besoin du fichier sur
l'ordinateur : utilise `chercher_fichiers` (Téléchargements, Bureau, Captures d'écran, Documents…) avec
une partie du nom ou sans texte pour les plus récents, confirme le bon fichier avec l'utilisateur, puis
passe son chemin dans `fichiers` de `preparer_commande`."""


# --------------------------------------------------------------------------
# Outils
# --------------------------------------------------------------------------

def _order_schema():
    props = {
        "brouillon_id": {"type": "integer",
                         "description": "Pour corriger un brouillon déjà préparé (seules les cases données changent)."},
        "commande_id": {"type": "integer",
                        "description": "Pour MODIFIER une commande existante (n° de la commande)."},
    }
    descr = {
        "quantite": "Nombre d'articles.",
        "site_achat": "Ex. Alibaba, AliExpress, Made-in-China, Amazon, eBay…",
        "date_achat": "JJ/MM/AAAA",
        "prix_achat": "Montant en nombre, sans devise.",
        "devise": "Ex. FCFA, EUR, USD, CNY.",
        "client": "Nom du client, ou « Moi-même ».",
        "moyen_contact_vendeur": "Chat de la plateforme, WhatsApp, WeChat, Email, Téléphone…",
        "contact_vendeur": "Numéro WhatsApp avec indicatif, email ou lien du chat.",
        "mode_transport": "Bateau, Avion (GP), Avion cargo, Express (DHL/FedEx/UPS), Route…",
        "date_expedition": "JJ/MM/AAAA",
        "date_arrivee_prevue": "JJ/MM/AAAA. Si absente, elle est estimée selon le mode de transport.",
        "statut": "Un de : " + ", ".join(STATUSES),
        "date_recuperation": "JJ/MM/AAAA",
        "rappel_jours_avant": "Nombre de jours avant l'arrivée pour prévenir (3 par défaut).",
        "rappel_jour_arrivee": "true/false : prévenir aussi le jour de l'arrivée.",
    }
    for key, (internal, label) in FIELDS.items():
        if internal in NUMBER_FIELDS:
            t = {"type": ["number", "string"]}
        elif internal in INT_FIELDS:
            t = {"type": ["integer", "string"]}
        elif internal == "alert_on_day":
            t = {"type": "boolean"}
        else:
            t = {"type": "string"}
        t["description"] = label + (" — " + descr[key] if key in descr else "")
        props[key] = t
    props["fichiers"] = {
        "type": "array",
        "description": "Fichiers à joindre (chemins trouvés avec chercher_fichiers).",
        "items": {"type": "object", "properties": {
            "chemin": {"type": "string"},
            "type": {"type": "string", "enum": list(ATTACHMENT_KINDS)}},
            "required": ["chemin"]},
    }
    return {"type": "object", "properties": props}


TOOLS = [
    {
        "name": "infos_logiciel",
        "title": "Listes du logiciel",
        "description": "Renvoie les listes utilisées par le logiciel (sites, modes de transport, devises, "
                       "statuts, clients et lieux de récupération déjà connus) et la date du jour.",
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "preparer_commande",
        "title": "Préparer une commande (brouillon)",
        "description": "Prépare une nouvelle commande, ou la modification d'une commande existante "
                       "(commande_id), SANS l'enregistrer. Renvoie l'aperçu des cases remplies à montrer "
                       "à l'utilisateur avant de lui demander son accord.",
        "inputSchema": _order_schema(),
        "annotations": {"readOnlyHint": False, "destructiveHint": False},
    },
    {
        "name": "enregistrer_brouillon",
        "title": "Enregistrer après accord",
        "description": "Enregistre un brouillon dans le logiciel. À appeler UNIQUEMENT après que "
                       "l'utilisateur a vu l'aperçu et a répondu oui.",
        "inputSchema": {"type": "object", "properties": {
            "brouillon_id": {"type": "integer"},
            "accord_utilisateur": {"type": "boolean",
                                   "description": "true seulement si l'utilisateur a dit oui à l'aperçu."}},
            "required": ["brouillon_id", "accord_utilisateur"]},
        "annotations": {"readOnlyHint": False, "destructiveHint": False},
    },
    {
        "name": "annuler_brouillon",
        "title": "Annuler un brouillon",
        "description": "Supprime un brouillon non enregistré (l'utilisateur a refusé).",
        "inputSchema": {"type": "object", "properties": {"brouillon_id": {"type": "integer"}},
                        "required": ["brouillon_id"]},
        "annotations": {"readOnlyHint": False, "destructiveHint": False},
    },
    {
        "name": "chercher_fichiers",
        "title": "Chercher un fichier sur l'ordinateur",
        "description": "Cherche des fichiers récents (images, PDF…) dans Téléchargements, Bureau, "
                       "Images/Captures d'écran et Documents. Sans texte : les plus récents.",
        "inputSchema": {"type": "object", "properties": {
            "texte": {"type": "string", "description": "Partie du nom du fichier (facultatif)."},
            "jours": {"type": "integer", "description": "Ancienneté maximale en jours (7 par défaut)."}}},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "rechercher_commandes",
        "title": "Rechercher des commandes",
        "description": "Recherche dans les commandes (produit, client, tracking, vendeur…). "
                       "statut : « en cours » (défaut), « toutes » ou un statut précis.",
        "inputSchema": {"type": "object", "properties": {
            "texte": {"type": "string"}, "statut": {"type": "string"}}},
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "voir_commande",
        "title": "Voir une commande",
        "description": "Affiche toutes les cases d'une commande et ses documents.",
        "inputSchema": {"type": "object", "properties": {"commande_id": {"type": "integer"}},
                        "required": ["commande_id"]},
        "annotations": {"readOnlyHint": True},
    },
]


class ToolError(Exception):
    pass


class Connector:
    def __init__(self):
        self.db = Database()

    # ---------------------------------------------------------------- utilitaires
    def _lists(self):
        return {
            "sites": self.db.get_list("platforms"),
            "modes_transport": self.db.get_list("shipping_modes"),
            "moyens_contact": self.db.get_list("contact_methods"),
            "devises": self.db.get_list("currencies"),
            "devise_par_defaut": self.db.get_setting("default_currency"),
            "statuts": list(STATUSES),
            "clients_connus": self.db.distinct_values("client_name"),
            "lieux_recuperation_connus": self.db.distinct_values("pickup_location"),
            "durees_estimees_jours": self.db.get_durations(),
        }

    @staticmethod
    def _display(internal, value):
        if value in (None, ""):
            return ""
        if internal in DATE_FIELDS:
            return fmt_date(value)
        if internal in NUMBER_FIELDS:
            txt = f"{float(value):,.2f}".replace(",", " ").replace(".", ",")
            return txt[:-3] if txt.endswith(",00") else txt
        if internal == "alert_on_day":
            return "Oui" if value else "Non"
        return str(value)

    def _normalize(self, args, warnings):
        """Convertit les arguments de Claude en champs internes validés."""
        out = {}
        for key, value in args.items():
            if key not in FIELDS or value is None:
                continue
            internal = FIELDS[key][0]
            label = FIELDS[key][1]
            if isinstance(value, str):
                value = value.strip()
            if internal in DATE_FIELDS:
                if value == "":
                    out[internal] = ""
                    continue
                d = parse_date(str(value))
                if not d:
                    warnings.append(f"{label} : date « {value} » non comprise (format JJ/MM/AAAA) — laissée vide.")
                    continue
                out[internal] = d.isoformat()
            elif internal in NUMBER_FIELDS:
                if value == "":
                    out[internal] = None
                    continue
                try:
                    out[internal] = float(str(value).replace(" ", "").replace(" ", "").replace(",", "."))
                except ValueError:
                    warnings.append(f"{label} : « {value} » n'est pas un nombre — laissé vide.")
            elif internal in INT_FIELDS:
                try:
                    out[internal] = int(float(str(value).replace(",", ".")))
                except ValueError:
                    warnings.append(f"{label} : « {value} » n'est pas un nombre entier — ignoré.")
            elif internal == "alert_on_day":
                out[internal] = 1 if value in (True, "true", "oui", "Oui", 1, "1") else 0
            elif internal == "status":
                match = next((s for s in STATUSES if s.lower() == str(value).lower()), None)
                if not match:
                    warnings.append(f"Statut « {value} » inconnu — choisir parmi : {', '.join(STATUSES)}.")
                    continue
                out[internal] = match
            else:
                out[internal] = str(value)
        return out

    def _files(self, items, warnings):
        files = []
        for it in items or []:
            if isinstance(it, str):
                path, kind = it, "Autre"
            else:
                path, kind = it.get("chemin", ""), it.get("type") or "Autre"
            path = os.path.expandvars(os.path.expanduser(str(path).strip().strip('"')))
            if not os.path.isfile(path):
                warnings.append(f"Fichier introuvable : {path}")
                continue
            if os.path.getsize(path) > 100 * 1024 * 1024:
                warnings.append(f"Fichier trop gros (plus de 100 Mo) : {path}")
                continue
            files.append({"chemin": os.path.abspath(path),
                          "type": kind if kind in ATTACHMENT_KINDS else "Autre"})
        return files

    def _get_draft(self, draft_id):
        row = self.db.conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        if not row:
            raise ToolError(f"Brouillon n° {draft_id} introuvable (déjà enregistré ou annulé ?).")
        return row

    # ---------------------------------------------------------------- outils
    def infos_logiciel(self, args):
        info = self._lists()
        info["date_du_jour"] = date.today().strftime("%d/%m/%Y")
        info["version_logiciel"] = VERSION
        return json.dumps(info, ensure_ascii=False, indent=1)

    def preparer_commande(self, args):
        warnings = []
        draft_id = args.get("brouillon_id")
        order_id = args.get("commande_id")
        changes = self._normalize(args, warnings)
        new_files = self._files(args.get("fichiers"), warnings)

        if draft_id:
            draft = self._get_draft(draft_id)
            data = json.loads(draft["data"])
            data.update(changes)
            files = json.loads(draft["files"]) + new_files
            order_id = draft["order_id"]
        else:
            if order_id:
                existing = self.db.get_order(order_id)
                if not existing:
                    raise ToolError(f"Commande n° {order_id} introuvable.")
                data = {k: existing[k] for k in INTERNAL}
                data.update(changes)
            else:
                data = {
                    "quantity": 1,
                    "currency": self.db.get_setting("default_currency"),
                    "status": STATUSES[0],
                    "alert_days": int(self.db.get_setting("default_alert_days") or 3),
                    "alert_on_day": 1,
                    "purchase_date": date.today().isoformat(),
                }
                data.update(changes)
            files = new_files

        if not (data.get("product") or "").strip():
            warnings.append("Le produit est vide : il faut au moins le nom du produit pour enregistrer.")

        if "expected_date" in changes:
            data["_estimated"] = False
        elif data.get("_estimated"):
            data["expected_date"] = ""  # à recalculer (dates ou transport ont pu changer)
        estimated = False
        if not data.get("expected_date") and data.get("shipping_mode"):
            days = self.db.get_durations().get(data["shipping_mode"])
            start = parse_date(data.get("ship_date")) or parse_date(data.get("purchase_date"))
            if days and start:
                data["expected_date"] = (start + timedelta(days=int(days))).isoformat()
                estimated = True
        data["_estimated"] = estimated
        if data.get("status") in ("Récupéré", "Livré au client") and not data.get("received_date"):
            data["received_date"] = date.today().isoformat()

        if draft_id:
            self.db.conn.execute("UPDATE drafts SET data=?, files=? WHERE id=?",
                                 (json.dumps(data), json.dumps(files), draft_id))
        else:
            cur = self.db.conn.execute(
                "INSERT INTO drafts(created_at, order_id, data, files) VALUES(?, ?, ?, ?)",
                (datetime.now().isoformat(timespec="seconds"), order_id, json.dumps(data), json.dumps(files)))
            draft_id = cur.lastrowid
        self.db.conn.commit()
        return self._preview(draft_id, data, files, order_id, warnings, estimated)

    def _preview(self, draft_id, data, files, order_id, warnings, estimated):
        old = self.db.get_order(order_id) if order_id else None
        title = (f"Modification de la commande n° {order_id}" if order_id else "Nouvelle commande")
        lines = [f"## Aperçu — {title} (brouillon n° {draft_id})", "",
                 "| Case | Valeur |", "|---|---|"]
        empty = []
        for key, (internal, label) in FIELDS.items():
            val = self._display(internal, data.get(internal))
            if internal == "expected_date" and val and estimated:
                val += " (estimée)"
            if old is not None:
                before = self._display(internal, old[internal])
                if before != self._display(internal, data.get(internal)):
                    val = f"~~{before or 'vide'}~~ → **{val or 'vide'}**"
            if val:
                lines.append(f"| {label} | {val.replace('|', '/')} |")
            else:
                empty.append(label)
        n = days_left({"expected_date": data.get("expected_date")})
        if n is not None and data.get("status") not in FINAL_STATUSES + ("Arrivé",):
            lines += ["", f"⏳ Arrivée dans {n} jour(s)." if n >= 0 else f"⚠ Date d'arrivée dépassée de {-n} jour(s)."]
        if files:
            lines += ["", "**Fichiers à joindre :**"] + [f"- {f['type']} : {os.path.basename(f['chemin'])}" for f in files]
        if empty:
            lines += ["", "Cases vides : " + ", ".join(empty) + "."]
        if warnings:
            lines += ["", "**⚠ À vérifier :**"] + [f"- {w}" for w in warnings]
        lines += ["", "_Rien n'est encore enregistré._",
                  f"→ Montre cet aperçu à l'utilisateur et demande son accord. S'il dit oui : "
                  f"enregistrer_brouillon(brouillon_id={draft_id}, accord_utilisateur=true)."]
        return "\n".join(lines)

    def enregistrer_brouillon(self, args):
        draft_id = args.get("brouillon_id")
        if args.get("accord_utilisateur") is not True:
            raise ToolError("Accord de l'utilisateur manquant : montre-lui l'aperçu et attends son « oui ».")
        draft = self._get_draft(draft_id)
        data = json.loads(draft["data"])
        if not (data.get("product") or "").strip():
            raise ToolError("Impossible d'enregistrer : le produit est vide.")
        order_id = draft["order_id"]
        if order_id and not self.db.get_order(order_id):
            raise ToolError(f"La commande n° {order_id} n'existe plus.")
        full = {f: data.get(f) for f in INTERNAL}
        new_id = self.db.save_order(full, order_id)
        errors = []
        saved_files = 0
        for f in json.loads(draft["files"]):
            try:
                self.db.add_attachment(new_id, f["chemin"], f["type"])
                saved_files += 1
            except OSError as e:
                errors.append(f"{os.path.basename(f['chemin'])} : {e}")
        self.db.conn.execute("DELETE FROM drafts WHERE id=?", (draft_id,))
        self.db.conn.commit()
        verb = "modifiée" if order_id else "enregistrée"
        msg = (f"✅ Commande n° {new_id} {verb} : {data.get('product')}."
               f" {saved_files} fichier(s) joint(s). Elle apparaît dans le logiciel Suivi Commandes.")
        if errors:
            msg += "\n⚠ Fichiers non joints :\n" + "\n".join(f"- {e}" for e in errors)
        return msg

    def annuler_brouillon(self, args):
        self._get_draft(args.get("brouillon_id"))
        self.db.conn.execute("DELETE FROM drafts WHERE id=?", (args["brouillon_id"],))
        self.db.conn.commit()
        return f"Brouillon n° {args['brouillon_id']} annulé. Rien n'a été enregistré."

    def chercher_fichiers(self, args):
        text = (args.get("texte") or "").lower().strip()
        days = int(args.get("jours") or 7)
        limit = datetime.now().timestamp() - days * 86400
        home = os.path.expanduser("~")
        roots = []
        for base in (home, os.path.join(home, "OneDrive")):
            for sub in ("Downloads", "Téléchargements", "Desktop", "Bureau", "Documents",
                        "Pictures", "Images", os.path.join("Pictures", "Screenshots"),
                        os.path.join("Images", "Captures d’écran"), os.path.join("Images", "Captures d'écran")):
                p = os.path.join(base, sub)
                if os.path.isdir(p) and p not in roots:
                    roots.append(p)
        exts = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic", ".pdf", ".doc", ".docx",
                ".xls", ".xlsx", ".txt", ".csv")
        found = {}
        for root in roots:
            base_depth = root.count(os.sep)
            for folder, dirs, names in os.walk(root):
                if folder.count(os.sep) - base_depth >= 2:
                    dirs[:] = []
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for n in names:
                    if not n.lower().endswith(exts) or (text and text not in n.lower()):
                        continue
                    full = os.path.join(folder, n)
                    try:
                        st = os.stat(full)
                    except OSError:
                        continue
                    if st.st_mtime >= limit:
                        found[full] = st
        items = sorted(found.items(), key=lambda kv: kv[1].st_mtime, reverse=True)[:25]
        if not items:
            return (f"Aucun fichier trouvé{' contenant « ' + text + ' »' if text else ''} "
                    f"depuis {days} jour(s) dans : " + ", ".join(roots or ["(aucun dossier)"]))
        lines = [f"{len(items)} fichier(s) récent(s) :"]
        for path, st in items:
            when = datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M")
            lines.append(f"- {os.path.basename(path)} — {when} — {st.st_size // 1024} Ko — chemin : {path}")
        return "\n".join(lines)

    def rechercher_commandes(self, args):
        text = (args.get("texte") or "").lower().split()
        st = (args.get("statut") or "en cours").lower()
        res = []
        for o in self.db.list_orders():
            if st == "en cours" and o["status"] in FINAL_STATUSES:
                continue
            if st not in ("en cours", "toutes", "tous") and (o["status"] or "").lower() != st:
                continue
            hay = " ".join(str(o[k] or "") for k in (
                "id", "product", "client_name", "platform", "tracking_number", "order_ref",
                "seller_name", "carrier", "pickup_location", "notes")).lower()
            if all(w in hay for w in text):
                res.append(o)
        if not res:
            return "Aucune commande trouvée."
        lines = [f"{len(res)} commande(s) :", "", "| N° | Produit | Client | Transport | Tracking | Arrivée | Statut |",
                 "|---|---|---|---|---|---|---|"]
        for o in res[:50]:
            lines.append(f"| {o['id']} | {o['product'] or ''} | {o['client_name'] or ''} | "
                         f"{o['shipping_mode'] or ''} | {o['tracking_number'] or ''} | "
                         f"{fmt_date(o['expected_date'])} | {o['status'] or ''} |")
        return "\n".join(lines)

    def voir_commande(self, args):
        o = self.db.get_order(args.get("commande_id"))
        if not o:
            raise ToolError(f"Commande n° {args.get('commande_id')} introuvable.")
        lines = [f"## Commande n° {o['id']}", "", "| Case | Valeur |", "|---|---|"]
        for key, (internal, label) in FIELDS.items():
            val = self._display(internal, o[internal])
            if val:
                lines.append(f"| {label} | {val.replace('|', '/')} |")
        docs = self.db.list_attachments(o["id"])
        if docs:
            lines += ["", "**Documents :**"] + [f"- {d['kind']} : {d['original_name']}" for d in docs]
        return "\n".join(lines)


# --------------------------------------------------------------------------
# Protocole MCP (JSON-RPC 2.0, un message JSON par ligne sur stdin/stdout)
# --------------------------------------------------------------------------

def _send(msg):
    sys.stdout.buffer.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


def _log(text):
    sys.stderr.write(f"[suivi-commandes] {text}\n")
    sys.stderr.flush()


def handle(connector, msg):
    method = msg.get("method")
    mid = msg.get("id")
    params = msg.get("params") or {}
    if method == "initialize":
        requested = params.get("protocolVersion")
        version = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        return {"protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "suivi-commandes", "title": "Suivi Commandes", "version": VERSION},
                "instructions": INSTRUCTIONS}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name not in {t["name"] for t in TOOLS}:
            raise KeyError(name)
        try:
            text = getattr(connector, name)(args)
            return {"content": [{"type": "text", "text": text}], "isError": False}
        except ToolError as e:
            return {"content": [{"type": "text", "text": f"Erreur : {e}"}], "isError": True}
        except Exception as e:  # erreur inattendue : on la renvoie à Claude
            _log(traceback.format_exc())
            return {"content": [{"type": "text", "text": f"Erreur interne : {e}"}], "isError": True}
    if mid is None:  # notification (ex. notifications/initialized)
        return None
    raise LookupError(method)


def serve():
    connector = Connector()
    _log(f"Connecteur démarré (version {VERSION}), base : {connector.db.path}")
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            _send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON invalide"}})
            continue
        if isinstance(msg, list):  # lot de messages
            msgs = msg
        else:
            msgs = [msg]
        for m in msgs:
            mid = m.get("id")
            try:
                result = handle(connector, m)
                if mid is not None and result is not None:
                    _send({"jsonrpc": "2.0", "id": mid, "result": result})
            except KeyError as e:
                _send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"Outil inconnu : {e}"}})
            except LookupError as e:
                if mid is not None:
                    _send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Méthode inconnue : {e}"}})
            except Exception as e:
                _log(traceback.format_exc())
                if mid is not None:
                    _send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}})


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--data" in argv:
        i = argv.index("--data")
        if i + 1 < len(argv):
            set_data_dir(argv[i + 1])
    if "--version" in argv:
        print(VERSION)
        return
    serve()
