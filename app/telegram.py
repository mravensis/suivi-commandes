"""Rappels sur le téléphone via un robot Telegram (gratuit).

L'utilisateur crée son robot avec @BotFather, colle le jeton dans le logiciel, puis envoie
/start à son robot : le logiciel récupère alors l'identifiant de la conversation (chat_id).
Aucun numéro de téléphone n'est utilisé ni stocké.
"""
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

API = os.environ.get("SUIVI_TELEGRAM_API", "https://api.telegram.org")
ICONS = {"late": "⚠️", "today": "📦", "soon": "⏳"}


class TelegramError(Exception):
    pass


def _call(token, method, params=None, timeout=20):
    token = (token or "").strip()
    if not token or ":" not in token:
        raise TelegramError("Jeton du robot manquant ou incorrect (il ressemble à 123456789:ABC-...).")
    url = f"{API}/bot{token}/{method}"
    data = urllib.parse.urlencode(params or {}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "SuiviCommandes"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            res = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            res = json.loads(e.read().decode("utf-8"))
        except ValueError:
            raise TelegramError(f"Erreur Telegram ({e.code}).")
        if e.code == 401:
            raise TelegramError("Jeton refusé par Telegram : vérifiez-le (copiez-le depuis @BotFather).")
        raise TelegramError(res.get("description") or f"Erreur Telegram ({e.code}).")
    except OSError as e:
        raise TelegramError(f"Pas de connexion à Telegram : {e}")
    if not res.get("ok"):
        raise TelegramError(res.get("description") or "Réponse inattendue de Telegram.")
    return res["result"]


def bot_name(token):
    me = _call(token, "getMe")
    return me.get("username") or me.get("first_name") or "robot"


def find_chat(token):
    """Retourne (chat_id, nom) de la dernière personne qui a écrit au robot, ou None."""
    updates = _call(token, "getUpdates", {"limit": 50, "timeout": 0})
    for u in reversed(updates):
        msg = u.get("message") or u.get("edited_message") or {}
        chat = msg.get("chat") or {}
        if chat.get("id") is not None and chat.get("type") == "private":
            name = " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x)
            return str(chat["id"]), name or chat.get("username") or ""
    return None


def send(token, chat_id, text):
    if not chat_id:
        raise TelegramError("Téléphone non associé : envoyez /start à votre robot puis cliquez « Associer ».")
    for part in [text[i:i + 3900] for i in range(0, len(text), 3900)] or [""]:
        _call(token, "sendMessage", {"chat_id": chat_id, "text": part, "disable_web_page_preview": "true"})


def format_alerts(alerts):
    lines = [f"🔔 Suivi Commandes — {len(alerts)} rappel(s)", ""]
    for _, o, msg, level in alerts:
        lines.append(f"{ICONS.get(level, '•')} {msg}")
        extra = []
        if o["shipping_mode"]:
            extra.append(o["shipping_mode"])
        if o["tracking_number"]:
            extra.append(f"tracking {o['tracking_number']}")
        if o["carrier"]:
            extra.append(f"GP/transporteur : {o['carrier']}")
        if extra:
            lines.append("    " + " · ".join(extra))
        lines.append("")
    return "\n".join(lines).strip()


def pending_alerts(db):
    """Rappels du jour pas encore envoyés sur Telegram."""
    today = date.today().isoformat()
    try:
        sent = json.loads(db.get_setting("telegram_sent") or "{}")
    except ValueError:
        sent = {}
    return [a for a in db.compute_alerts() if sent.get(a[0]) != today]


def mark_sent(db, keys):
    today = date.today().isoformat()
    try:
        sent = json.loads(db.get_setting("telegram_sent") or "{}")
    except ValueError:
        sent = {}
    sent = {k: v for k, v in sent.items() if v == today}
    for k in keys:
        sent[k] = today
    db.set_setting("telegram_sent", json.dumps(sent))


def send_pending_async(app):
    """Envoie en arrière-plan les nouveaux rappels du jour (si Telegram est activé)."""
    db = app.db
    if db.get_setting("telegram_enabled") != "1":
        return
    token, chat_id = db.get_setting("telegram_token"), db.get_setting("telegram_chat_id")
    if not token or not chat_id:
        return
    alerts = pending_alerts(db)
    if not alerts:
        return
    text = format_alerts(alerts)
    keys = [a[0] for a in alerts]

    def worker():
        try:
            send(token, chat_id, text)
            app.after(0, lambda: mark_sent(app.db, keys))
        except TelegramError as e:
            app.after(0, lambda: app.stats.config(text=f"📱 Telegram : envoi impossible ({e}). "
                                                       "Nouvel essai à la prochaine vérification."))

    threading.Thread(target=worker, daemon=True).start()
