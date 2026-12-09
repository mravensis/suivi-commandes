"""Importation intelligente : détection du type et routage vers le bon parseur."""
from __future__ import annotations

import os
import tempfile

from app.parsers.autel_pdf import AutelPdfParser
from app.parsers.other_formats import ocr_pdf, parse_csv, parse_excel, parse_image, parse_manual_text
from app.schemas.models import DocumentType, ParsedDocument, ParseIssue
from app.validation.validator import validate_document

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")


def sniff(filename: str, data: bytes) -> str:
    name = filename.lower()
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:4] == b"PK\x03\x04" and name.endswith((".xlsx", ".xlsm")):
        return "excel"
    if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff" or name.endswith(IMAGE_EXT):
        return "image"
    if name.endswith((".csv", ".tsv")):
        return "csv"
    return "text"


def import_file(data: bytes, filename: str, document_id: str) -> ParsedDocument:
    kind = sniff(filename, data)
    if kind == "pdf":
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(data)
            path = f.name
        try:
            doc = AutelPdfParser().parse(path, document_id, filename)
            if doc.extraction_method == "ocr_required":
                doc = ocr_pdf(path, document_id, filename, data)
            elif doc.doc_type == DocumentType.AUTEL_UNKNOWN and not doc.live_data and not doc.dtcs:
                doc.issues.append(ParseIssue(level="warning", message="PDF non reconnu comme rapport Autel exploitable"))
        finally:
            os.unlink(path)
    elif kind == "excel":
        doc = parse_excel(data, document_id, filename)
    elif kind == "csv":
        doc = parse_csv(data, document_id, filename)
    elif kind == "image":
        doc = parse_image(data, document_id, filename)
    else:
        doc = parse_manual_text(data.decode("utf-8", errors="replace"), document_id, filename)
    return validate_document(doc)
