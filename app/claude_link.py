"""Branchement du connecteur à Claude Desktop (modification de claude_desktop_config.json).

Le connecteur (SuiviCommandes-Claude.exe) est inclus dans SuiviCommandes.exe. Il est copié dans
<données>/connecteur/ avec la version dans son nom (pour pouvoir mettre à jour même si Claude
Desktop utilise encore l'ancienne version), puis déclaré dans la configuration de Claude Desktop.
"""
import glob
import json
import os
import shutil
import sys

from . import VERSION
from .database import app_dir, data_dir

SERVER_NAME = "suivi-commandes"
EXT = ".exe" if sys.platform.startswith("win") else ""
CONNECTOR_EXE = "SuiviCommandes-Claude" + EXT


class LinkError(Exception):
    pass


def config_paths():
    """Emplacements possibles du fichier de configuration de Claude Desktop."""
    paths = []
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
        paths.append(os.path.join(appdata, "Claude", "claude_desktop_config.json"))
        local = os.environ.get("LOCALAPPDATA", "")
        # Version Microsoft Store : dossier « virtualisé »
        for pkg in glob.glob(os.path.join(local, "Packages", "Claude_*")):
            paths.append(os.path.join(pkg, "LocalCache", "Roaming", "Claude", "claude_desktop_config.json"))
    elif sys.platform == "darwin":
        paths.append(os.path.expanduser("~/Library/Application Support/Claude/claude_desktop_config.json"))
    else:
        paths.append(os.path.expanduser("~/.config/Claude/claude_desktop_config.json"))
    return paths


def claude_desktop_found():
    return any(os.path.isdir(os.path.dirname(p)) for p in config_paths())


def _bundled_connector():
    base = getattr(sys, "_MEIPASS", None)
    if base:
        p = os.path.join(base, "connecteur", CONNECTOR_EXE)
        if os.path.exists(p):
            return p
    return None


def _command():
    """Commande que Claude Desktop doit lancer : (programme, arguments)."""
    if getattr(sys, "frozen", False):
        src = _bundled_connector()
        if not src:
            raise LinkError("Le connecteur n'est pas inclus dans cette version du logiciel.")
        folder = os.path.join(data_dir(), "connecteur")
        os.makedirs(folder, exist_ok=True)
        target = os.path.join(folder, f"SuiviCommandes-Claude-{VERSION}{EXT}")
        if not os.path.exists(target):
            shutil.copy2(src, target)
            os.chmod(target, 0o755)
        # nettoyage des anciennes versions (ignoré si encore utilisées par Claude)
        for old in glob.glob(os.path.join(folder, f"SuiviCommandes-Claude-*{EXT}")):
            if os.path.abspath(old) != os.path.abspath(target):
                try:
                    os.remove(old)
                except OSError:
                    pass
        return target, ["--data", data_dir()]
    script = os.path.join(app_dir(), "SuiviCommandes_Claude.py")
    return sys.executable, [script, "--data", data_dir()]


def _read(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        text = fh.read().strip()
    if not text:
        return {}
    try:
        cfg = json.loads(text)
    except ValueError:
        raise LinkError(f"Le fichier de configuration de Claude Desktop est illisible :\n{path}\n"
                        "Corrigez-le ou supprimez-le, puis réessayez.")
    if not isinstance(cfg, dict):
        raise LinkError(f"Configuration de Claude Desktop inattendue :\n{path}")
    return cfg


def _write(path, cfg):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        shutil.copy2(path, path + ".sauvegarde")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def install():
    """Déclare le connecteur dans Claude Desktop. Retourne la liste des fichiers modifiés."""
    command, args = _command()
    entry = {"command": command, "args": args}
    targets = [p for p in config_paths() if os.path.isdir(os.path.dirname(p))] or config_paths()[:1]
    for path in targets:
        cfg = _read(path)
        cfg.setdefault("mcpServers", {})[SERVER_NAME] = entry
        _write(path, cfg)
    return targets


def uninstall():
    for path in config_paths():
        if os.path.exists(path):
            cfg = _read(path)
            if SERVER_NAME in cfg.get("mcpServers", {}):
                del cfg["mcpServers"][SERVER_NAME]
                _write(path, cfg)


def is_installed():
    for path in config_paths():
        try:
            if SERVER_NAME in _read(path).get("mcpServers", {}):
                return True
        except (LinkError, OSError):
            pass
    return False


def refresh_if_installed():
    """Au démarrage : met à jour le connecteur après une mise à jour du logiciel
    ou un changement de dossier de données. Retourne True si la config a changé."""
    if not is_installed():
        return False
    try:
        command, args = _command()
        changed = False
        for path in config_paths():
            if not os.path.exists(path):
                continue
            cfg = _read(path)
            current = cfg.get("mcpServers", {}).get(SERVER_NAME)
            if current is not None and (current.get("command") != command or current.get("args") != args):
                cfg["mcpServers"][SERVER_NAME] = {"command": command, "args": args}
                _write(path, cfg)
                changed = True
        return changed
    except (LinkError, OSError) as e:
        sys.stderr.write(f"Connecteur Claude : {e}\n")
        return False


def log_hint():
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("APPDATA", ""), "Claude", "logs")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Logs/Claude")
    return ""



# --------------------------------------------------------------------------
# Extension Claude Desktop (.mcpb) : méthode recommandée
# --------------------------------------------------------------------------

def _manifest():
    from .claude_connector import TOOLS
    exe = "server/" + CONNECTOR_EXE
    return {
        "manifest_version": "0.3",
        "name": SERVER_NAME,
        "display_name": "Suivi Commandes",
        "version": VERSION,
        "description": "Remplir et consulter les commandes du logiciel Suivi Commandes en parlant à Claude.",
        "long_description": "Dictez une commande ou envoyez une capture/facture : Claude prépare la fiche, "
                            "vous montre les cases remplies et n'enregistre qu'après votre accord.",
        "author": {"name": "Suivi Commandes"},
        "icon": "icon.png",
        "server": {
            "type": "binary",
            "entry_point": exe,
            "mcp_config": {"command": "${__dirname}/" + exe, "args": ["--data", data_dir()]},
        },
        "tools": [{"name": t["name"], "description": t["description"]} for t in TOOLS],
        "keywords": ["commandes", "colis", "suivi"],
        "compatibility": {"platforms": ["win32"] if EXT else ["darwin", "linux"]},
    }


def build_extension():
    """Crée <données>/connecteur/SuiviCommandes.mcpb et retourne son chemin."""
    import zipfile
    src = _bundled_connector()
    if not src:
        raise LinkError("Le connecteur n'est pas inclus dans cette version du logiciel.")
    base = getattr(sys, "_MEIPASS", app_dir())
    folder = os.path.join(data_dir(), "connecteur")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "SuiviCommandes.mcpb")
    tmp = path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(_manifest(), ensure_ascii=False, indent=2))
        info = zipfile.ZipInfo("server/" + CONNECTOR_EXE)
        info.external_attr = 0o755 << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        with open(src, "rb") as fh:
            z.writestr(info, fh.read())
        icon = os.path.join(base, "icone.png")
        if os.path.exists(icon):
            z.write(icon, "icon.png")
    os.replace(tmp, path)
    return path
