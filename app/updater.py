"""Mises à jour du logiciel.

Deux façons de mettre à jour :
1. Depuis un fichier : on choisit le nouveau SuiviCommandes.exe (reçu par WhatsApp, clé USB…).
2. En ligne : le logiciel lit une adresse (paramètre « update_url ») qui renvoie
   - soit un petit fichier JSON : {"version": "1.1.0", "url": "https://.../SuiviCommandes.exe",
                                   "notes": "Nouveautés…"}
   - soit l'API GitHub « releases/latest » d'un dépôt (champ tag_name + fichier .exe joint).

Avant chaque mise à jour, une sauvegarde complète des données est faite dans data/sauvegardes_auto.
Le remplacement se fait par un petit script qui attend la fermeture du logiciel, remplace l'exe
(l'ancien est gardé en .old) puis relance la nouvelle version.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from datetime import datetime
from tkinter import filedialog, messagebox

from . import VERSION
from .database import data_dir

USER_AGENT = "SuiviCommandes-updater"


def version_tuple(v):
    v = str(v).strip().lstrip("vV")
    parts = []
    for p in v.split("."):
        digits = "".join(c for c in p if c.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts + [0] * (3 - len(parts)))


def is_newer(remote, local=VERSION):
    return version_tuple(remote) > version_tuple(local)


def can_self_update():
    return getattr(sys, "frozen", False) and sys.platform.startswith("win")


# --------------------------------------------------------------------------
# Sauvegarde automatique avant mise à jour
# --------------------------------------------------------------------------

def auto_backup(prefix="avant_maj", keep=5):
    """Sauvegarde .zip dans data/sauvegardes_auto ; garde les `keep` dernières de ce type."""
    root = data_dir()
    folder = os.path.join(root, "sauvegardes_auto")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{prefix}_v{VERSION}_{datetime.now():%Y-%m-%d_%Hh%M%S}.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for d, _, files in os.walk(root):
            if os.path.abspath(d).startswith(os.path.abspath(folder)):
                continue
            for name in files:
                full = os.path.join(d, name)
                z.write(full, os.path.relpath(full, root))
    old = sorted(f for f in os.listdir(folder) if f.startswith(prefix + "_") and f.endswith(".zip"))
    for f in old[:-keep]:
        try:
            os.remove(os.path.join(folder, f))
        except OSError:
            pass
    return path


# --------------------------------------------------------------------------
# Remplacement de l'exécutable
# --------------------------------------------------------------------------

def install_exe(new_exe, on_quit):
    """Lance le script de remplacement puis ferme le logiciel (Windows, version .exe)."""
    current = sys.executable
    backup = current + ".old"
    pid = os.getpid()
    script = os.path.join(tempfile.gettempdir(), "suivicommandes_maj.bat")
    with open(script, "w", encoding="mbcs" if os.name == "nt" else "utf-8") as fh:
        fh.write(f"""@echo off
title Mise a jour de Suivi Commandes
echo Mise a jour en cours, patientez...
:wait
tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul
if not errorlevel 1 (
  timeout /t 1 /nobreak >nul
  goto wait
)
timeout /t 1 /nobreak >nul
if exist "{backup}" del /f /q "{backup}"
move /y "{current}" "{backup}" >nul
copy /y "{new_exe}" "{current}" >nul
if errorlevel 1 (
  echo Echec : restauration de l'ancienne version.
  move /y "{backup}" "{current}" >nul
  pause
)
start "" "{current}"
del "%~f0"
""")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(["cmd", "/c", script], creationflags=flags, close_fds=True)
    on_quit()


def update_from_file(parent, on_quit):
    if not can_self_update():
        messagebox.showinfo("Mise à jour",
                            "La mise à jour automatique fonctionne avec la version .exe sous Windows.\n"
                            "Ici, remplacez simplement les fichiers du programme.", parent=parent)
        return
    path = filedialog.askopenfilename(parent=parent, title="Choisir la nouvelle version",
                                      filetypes=[("Programme", "*.exe")])
    if not path:
        return
    if os.path.abspath(path) == os.path.abspath(sys.executable):
        messagebox.showwarning("Mise à jour", "C'est le programme déjà utilisé.", parent=parent)
        return
    if not messagebox.askyesno("Mise à jour",
                               "Le logiciel va se fermer, se mettre à jour puis se relancer.\n"
                               "Vos données sont conservées (et sauvegardées avant).\n\nContinuer ?",
                               parent=parent):
        return
    tmp = os.path.join(tempfile.gettempdir(), "SuiviCommandes_nouveau.exe")
    shutil.copy2(path, tmp)
    auto_backup()
    install_exe(tmp, on_quit)


# --------------------------------------------------------------------------
# Mise à jour en ligne
# --------------------------------------------------------------------------

def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_latest(url):
    """Retourne (version, url_exe, notes) depuis un manifeste JSON ou l'API GitHub."""
    data = _get_json(url)
    if "tag_name" in data:  # API GitHub
        exe = next((a["browser_download_url"] for a in data.get("assets", [])
                    if a["name"].lower().endswith(".exe")), None)
        return data["tag_name"].lstrip("vV"), exe, data.get("body") or ""
    return str(data["version"]), data.get("url"), data.get("notes", "")


def download(url, dest, progress=None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as fh:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done * 100 // total)
    if os.path.getsize(dest) < 1_000_000:
        raise IOError("Fichier téléchargé trop petit : ce n'est pas le bon programme.")


def check_online(app, silent=False):
    """Vérifie en arrière-plan, puis propose la mise à jour dans l'interface."""
    url = app.db.get_setting("update_url").strip()
    if not url:
        if not silent:
            messagebox.showinfo("Mise à jour",
                                "Aucune adresse de mise à jour n'est configurée "
                                "(Paramètres → Adresse des mises à jour).\n\n"
                                "Vous pouvez aussi installer une mise à jour depuis un fichier.",
                                parent=app)
        return

    def worker():
        try:
            result = fetch_latest(url)
            app.after(0, lambda: _on_result(app, result, silent))
        except Exception as e:  # réseau absent, adresse fausse…
            if not silent:
                app.after(0, lambda: messagebox.showerror(
                    "Mise à jour", f"Impossible de vérifier les mises à jour :\n{e}", parent=app))

    threading.Thread(target=worker, daemon=True).start()


def _on_result(app, result, silent):
    version, exe_url, notes = result
    app.db.set_setting("last_update_check", datetime.now().date().isoformat())
    if not is_newer(version):
        if not silent:
            messagebox.showinfo("Mise à jour", f"Vous avez la dernière version ({VERSION}).", parent=app)
        return
    if silent and app.db.get_setting("skipped_version") == version:
        return
    msg = f"Une nouvelle version est disponible : {version}  (vous avez {VERSION})"
    if notes:
        msg += f"\n\nNouveautés :\n{notes[:800]}"
    if not can_self_update() or not exe_url:
        messagebox.showinfo("Mise à jour", msg + "\n\nTéléchargez-la puis utilisez "
                            "« Installer depuis un fichier ».", parent=app)
        return
    answer = messagebox.askyesnocancel(
        "Mise à jour disponible",
        msg + "\n\nInstaller maintenant ?\n(Oui = installer, Non = ignorer cette version, "
              "Annuler = plus tard)", parent=app)
    if answer is None:
        return
    if answer is False:
        app.db.set_setting("skipped_version", version)
        return
    app.config(cursor="watch")
    app.stats.config(text="Téléchargement de la mise à jour… 0 %")

    def worker():
        tmp = os.path.join(tempfile.gettempdir(), "SuiviCommandes_nouveau.exe")
        try:
            download(exe_url, tmp, lambda p: app.after(
                0, lambda: app.stats.config(text=f"Téléchargement de la mise à jour… {p} %")))
            app.after(0, lambda: _finish(app, tmp))
        except Exception as e:
            app.after(0, lambda: (app.config(cursor=""), app.refresh(),
                                  messagebox.showerror("Mise à jour", f"Échec du téléchargement :\n{e}",
                                                       parent=app)))

    threading.Thread(target=worker, daemon=True).start()


def _finish(app, tmp):
    app.config(cursor="")
    auto_backup()
    messagebox.showinfo("Mise à jour", "Téléchargement terminé. Le logiciel va redémarrer.", parent=app)
    install_exe(tmp, app._quit)


def startup_check(app):
    """Vérification discrète, une fois par jour maximum."""
    if app.db.get_setting("auto_update") != "1":
        return
    if app.db.get_setting("last_update_check") == datetime.now().date().isoformat():
        return
    check_online(app, silent=True)
