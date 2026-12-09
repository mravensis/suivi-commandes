"""Anonymise un rapport PDF Autel en masquant les données personnelles.

Masque : VIN, immatriculation, numéro de série de la valise, nom et téléphone client,
coordonnées de l'atelier. Le texte masqué est remplacé par un marqueur fixe afin que la
structure du rapport (et donc les parseurs) reste identique.

Usage : python -I tools/anonymize_pdf.py <entree.pdf> <sortie.pdf>
"""
from __future__ import annotations

import re
import sys

import pymupdf

# Étiquettes dont la valeur doit être masquée. "Name:" et "Tel:" couvrent le client,
# "Shop Name:", "Email:", "Address:" couvrent l'atelier.
SENSITIVE_LABELS = (
    "VIN:",
    "License Plate:",
    "Serial Number:",
    "Shop Name:",
    "Name:",
    "Tel:",
    "Email:",
    "Address:",
    "Technician:",
)
PLACEHOLDER = "ANONYMIZED"


def _redacted_text(text: str) -> str | None:
    stripped = text.strip()
    for label in SENSITIVE_LABELS:
        if stripped.startswith(label):
            value = stripped[len(label):].strip()
            if value in ("", "--"):
                return None  # rien de personnel
            return f"{label} {PLACEHOLDER}"
    return None


def anonymize(src: str, dst: str) -> int:
    doc = pymupdf.open(src)
    count = 0
    for page in doc:
        pending: list[tuple[pymupdf.Rect, str, float]] = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    new = _redacted_text(span["text"])
                    if new is not None:
                        pending.append((pymupdf.Rect(span["bbox"]), new, span["size"]))
        for rect, _, _ in pending:
            page.add_redact_annot(rect, fill=(1, 1, 1))
        if pending:
            page.apply_redactions()
        for rect, new, size in pending:
            page.insert_text((rect.x0, rect.y1 - size * 0.25), new, fontsize=size, fontname="helv")
            count += 1
    # métadonnées du document
    doc.set_metadata({k: "" for k in (doc.metadata or {})})
    doc.save(dst, garbage=4, deflate=True)
    return count


def verify_clean(path: str, forbidden: list[str]) -> list[str]:
    text = "".join(p.get_text() for p in pymupdf.open(path))
    return [f for f in forbidden if f and re.search(re.escape(f), text)]


if __name__ == "__main__":
    n = anonymize(sys.argv[1], sys.argv[2])
    print(f"{n} champs masqués -> {sys.argv[2]}")
