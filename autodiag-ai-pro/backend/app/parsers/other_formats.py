"""Importeurs CSV, Excel, texte/mesures manuelles, images (OCR) et PDF génériques/scannés.

Aucune ligne n'est supprimée silencieusement : toute ligne non interprétable devient un
ParseIssue avec son contenu brut.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from typing import Optional

from app.parsers.values import parse_value
from app.schemas.models import DocumentType, LiveParameter, ParsedDocument, ParseIssue, SourceRef

NAME_COLS = {"name", "nom", "parameter", "paramètre", "parametre", "pid", "item", "product name", "data stream", "description"}
VALUE_COLS = {"value", "valeur", "val", "reading", "mesure"}
UNIT_COLS = {"unit", "unité", "unite", "units"}
TIME_COLS = {"time", "temps", "t", "timestamp", "time(s)", "time (s)", "sec", "s", "elapsed"}
MANUAL_RE = re.compile(r"^\s*(?P<name>[^:=\t]+?)\s*[:=\t]\s*(?P<value>[-+]?[\d.,]+|[A-Za-zÀ-ÿ/ ]+?)\s*(?P<unit>[^\d\s][^\s]*)?\s*$")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _doc(document_id: str, filename: str, data: bytes, t: DocumentType, method: str) -> ParsedDocument:
    return ParsedDocument(document_id=document_id, filename=filename, sha256=_sha(data), doc_type=t, extraction_method=method)


def _mark_dups(params: list[LiveParameter]) -> None:
    seen: dict[str, int] = {}
    for p in params:
        k = p.original_name.lower()
        seen[k] = seen.get(k, 0) + 1
        p.occurrence = seen[k]


def _rows_to_doc(rows: list[list[str]], doc: ParsedDocument, sheet: Optional[str] = None) -> None:
    rows = [r for r in rows if any((c or "").strip() for c in r)]
    if not rows:
        doc.issues.append(ParseIssue(level="warning", message="Fichier vide"))
        return
    header = [(c or "").strip().lower() for c in rows[0]]
    def col(cands):
        for i, h in enumerate(header):
            if h in cands:
                return i
        return None
    ni, vi, ui, ti = col(NAME_COLS), col(VALUE_COLS), col(UNIT_COLS), col(TIME_COLS)
    if ti is not None and len(header) >= 2 and ni is None:
        # Série temporelle : colonne de temps + une colonne par paramètre
        for j, h in enumerate(rows[0]):
            if j == ti:
                continue
            name = (h or f"col{j}").strip()
            unit_m = re.search(r"\(([^)]+)\)\s*$", name)
            series = []
            for k, r in enumerate(rows[1:], start=2):
                try:
                    t = float(str(r[ti]).replace(",", "."))
                    _, v = parse_value(str(r[j]) if j < len(r) else "")
                except (ValueError, IndexError):
                    doc.issues.append(ParseIssue(level="warning", message=f"Ligne {k} non numérique (conservée)", raw=str(r)))
                    continue
                if v is not None:
                    series.append((t, v))
            doc.timeseries[name] = series
            if unit_m:
                doc.timeseries_units[name] = unit_m.group(1)
        return
    if ni is None or vi is None:
        ni, vi = 0, 1 if len(header) > 1 else None
        start = 0 if not any(h in NAME_COLS | VALUE_COLS for h in header) else 1
    else:
        start = 1
    for k, r in enumerate(rows[start:], start=start + 1):
        name = (r[ni] if ni is not None and ni < len(r) else "").strip()
        value = (r[vi] if vi is not None and vi < len(r) else "").strip()
        unit = (r[ui] if ui is not None and ui < len(r) else "").strip()
        src = SourceRef(document_id=doc.document_id, page=None, section=f"{sheet or 'csv'} ligne {k}")
        if not name:
            doc.issues.append(ParseIssue(level="warning", message=f"Ligne {k} sans nom", source=src, raw=str(r)))
            continue
        kind, num = parse_value(value)
        doc.live_data.append(LiveParameter(uid=f"{doc.document_id}:ld:{len(doc.live_data) + 1}", index=len(doc.live_data) + 1,
                                           original_name=name, raw_value=value, raw_unit=unit, value_kind=kind,
                                           numeric_value=num, source=src))


def parse_csv(data: bytes, document_id: str, filename: str) -> ParsedDocument:
    doc = _doc(document_id, filename, data, DocumentType.CSV, "tabular")
    text = data.decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    _rows_to_doc(list(csv.reader(io.StringIO(text), dialect)), doc)
    _mark_dups(doc.live_data)
    return doc


def parse_excel(data: bytes, document_id: str, filename: str) -> ParsedDocument:
    import openpyxl
    doc = _doc(document_id, filename, data, DocumentType.EXCEL, "tabular")
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    for ws in wb.worksheets:
        rows = [["" if c is None else str(c) for c in row] for row in ws.iter_rows(values_only=True)]
        _rows_to_doc(rows, doc, sheet=ws.title)
    _mark_dups(doc.live_data)
    return doc


def parse_manual_text(text: str, document_id: str, filename: str = "saisie.txt") -> ParsedDocument:
    doc = _doc(document_id, filename, text.encode(), DocumentType.TEXT, "manual")
    doc.raw_text = text
    for k, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        m = MANUAL_RE.match(line)
        src = SourceRef(document_id=document_id, section=f"ligne {k}")
        if not m:
            doc.issues.append(ParseIssue(level="info", message="Ligne de texte libre conservée (non structurée)", source=src, raw=line))
            continue
        kind, num = parse_value(m.group("value"))
        doc.live_data.append(LiveParameter(uid=f"{document_id}:m:{len(doc.live_data) + 1}", index=len(doc.live_data) + 1,
                                           original_name=m.group("name").strip(), raw_value=m.group("value").strip(),
                                           raw_unit=(m.group("unit") or "").strip(), value_kind=kind, numeric_value=num, source=src))
    _mark_dups(doc.live_data)
    return doc


def ocr_image_bytes(data: bytes) -> Optional[str]:
    try:
        import pytesseract
        from PIL import Image
        return pytesseract.image_to_string(Image.open(io.BytesIO(data)), lang="fra+eng")
    except Exception:  # binaire tesseract absent ou image illisible
        return None


def parse_image(data: bytes, document_id: str, filename: str) -> ParsedDocument:
    doc = _doc(document_id, filename, data, DocumentType.IMAGE, "ocr")
    doc.attachments.append({"filename": filename, "sha256": doc.sha256, "kind": "photo_or_screenshot"})
    text = ocr_image_bytes(data)
    if text is None:
        doc.issues.append(ParseIssue(level="warning", message="OCR indisponible : image conservée comme pièce jointe uniquement"))
        return doc
    doc.raw_text = text
    sub = parse_manual_text(text, document_id, filename)
    doc.live_data = sub.live_data
    doc.issues += [ParseIssue(level="info", message="Données issues d'OCR : à relire avant exploitation")] + sub.issues
    return doc


def ocr_pdf(path: str, document_id: str, filename: str, data: bytes) -> ParsedDocument:
    """PDF scanné : rendu des pages puis OCR."""
    import pymupdf
    doc = _doc(document_id, filename, data, DocumentType.UNKNOWN, "ocr")
    texts = []
    pdf = pymupdf.open(path)
    doc.page_count = pdf.page_count
    for page in pdf:
        t = ocr_image_bytes(page.get_pixmap(dpi=200).tobytes("png"))
        if t is None:
            doc.issues.append(ParseIssue(level="error", message="OCR indisponible pour un PDF scanné"))
            return doc
        texts.append(t)
    doc.raw_text = "\n".join(texts)
    sub = parse_manual_text(doc.raw_text, document_id, filename)
    doc.live_data, doc.issues = sub.live_data, doc.issues + sub.issues
    return doc
