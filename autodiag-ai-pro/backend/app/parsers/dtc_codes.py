"""Normalisation des codes défaut (SAE J2012 / ISO 15031-6 / UDS ISO 14229 DTC 3 octets).

La forme originale est TOUJOURS conservée par l'appelant ; ces fonctions ne font que dériver
une forme normalisée. Exemple : P017200 → base P0172, suffixe (Failure Type Byte) 00.
"""
from __future__ import annotations

import re

LETTER_SYSTEM = {"P": "Powertrain (groupe motopropulseur)", "C": "Chassis (châssis)",
                 "B": "Body (carrosserie)", "U": "Network (réseau / communication)"}
LETTERS_BY_BITS = ["P", "C", "B", "U"]

DTC_TOKEN_RE = re.compile(
    r"\b(?:[PCBU][0-9A-F]{4}(?:[-:\s]?[0-9A-F]{2})?|0x[0-9A-F]{6}|[0-9A-F]{6}(?=\b))\b", re.I
)
SAE_RE = re.compile(r"^([PCBU])([0-3])([0-9A-F]{3})(?:[-:\s]?([0-9A-F]{2}))?$", re.I)
HEX_RE = re.compile(r"^(?:0x)?([0-9A-F]{2})([0-9A-F]{2})([0-9A-F]{2})$", re.I)


def _code_type(letter: str, digit2: str, digit3: str) -> str:
    """Catégorie SAE J2012 : générique ou spécifique constructeur."""
    d = int(digit2)
    if letter == "P":
        if d in (0, 2):
            return "generic_sae"
        if d == 1:
            return "manufacturer"
        # P3xxx : P30-P33 constructeur, P34-P39 générique
        return "generic_sae" if digit3.upper() in "456789" else "manufacturer"
    if d in (0, 3):
        return "generic_sae"
    return "manufacturer"


def normalize_dtc(code: str) -> dict:
    raw = (code or "").strip()
    m = SAE_RE.match(raw.replace(" ", ""))
    if m:
        letter, d2, rest, suffix = m.group(1).upper(), m.group(2), m.group(3).upper(), m.group(4)
        base = f"{letter}{d2}{rest}"
        return {
            "normalized": f"{base}-{suffix.upper()}" if suffix else base,
            "base_code": base,
            "suffix": suffix.upper() if suffix else None,
            "letter_system": LETTER_SYSTEM[letter],
            "code_type": _code_type(letter, d2, rest[0]),
            "format": "sae_with_failure_type" if suffix else "sae_5",
        }
    m = HEX_RE.match(raw)
    if m and (raw.lower().startswith("0x") or not raw.isdigit()):
        b1, b2, b3 = (int(g, 16) for g in m.groups())
        letter = LETTERS_BY_BITS[(b1 >> 6) & 0b11]
        d2 = (b1 >> 4) & 0b11
        base = f"{letter}{d2}{b1 & 0xF:X}{b2:02X}"
        return {
            "normalized": f"{base}-{b3:02X}",
            "base_code": base,
            "suffix": f"{b3:02X}",
            "letter_system": LETTER_SYSTEM[letter],
            "code_type": "hex_uds",
            "format": "uds_3_bytes_hex",
        }
    return {"normalized": raw.upper(), "base_code": None, "suffix": None,
            "letter_system": None, "code_type": "unknown", "format": "unknown"}
