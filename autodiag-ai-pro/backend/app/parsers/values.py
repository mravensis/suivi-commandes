"""Interprétation des valeurs brutes Autel, sans perte d'information."""
from __future__ import annotations

import re
from typing import Optional

from app.schemas.models import ValueKind

NUMERIC_RE = re.compile(r"^[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d+)?$")
# Valeurs textuelles d'état connues (comparaison insensible à la casse).
STATE_WORDS = {
    "on", "off", "active", "inactive", "unavailable", "unsupport", "unsupported", "supported", "support",
    "yes", "no", "ok", "ng", "complete", "incomplete", "not complete", "open", "close", "closed", "valid",
    "invalid", "normal", "abnormal", "ready", "not ready", "lean", "rich", "idle", "lock", "unlock",
    "high", "low", "fail", "pass", "na", "n/a", "set", "unset", "not avl", "not available", "avail",
    "available", "running", "stop", "stopped", "enable", "enabled", "disable", "disabled", "detected",
    "not detected", "ready to start", "first", "second", "third", "fourth", "fifth", "sixth",
}


def parse_value(raw: str) -> tuple[ValueKind, Optional[float]]:
    v = (raw or "").strip()
    if not v or v in ("--", "---"):
        return ValueKind.EMPTY, None
    compact = v.replace(" ", "")
    if NUMERIC_RE.match(compact):
        return ValueKind.NUMERIC, float(compact)
    # virgule décimale isolée (ex. "12,5") — jamais de séparateur de milliers chez Autel
    if re.match(r"^[-+]?\d+,\d+$", compact):
        return ValueKind.NUMERIC, float(compact.replace(",", "."))
    if v.lower() in STATE_WORDS:
        return ValueKind.STATE, None
    return ValueKind.TEXT, None
