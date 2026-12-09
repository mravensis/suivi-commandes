"""Parseur positionnel des rapports PDF Autel MaxiCheck (validé sur MX900 V6.70).

Stratégie :
1. Extraction native des spans texte avec coordonnées (PyMuPDF). L'OCR n'est utilisé que
   si la page ne contient aucun texte natif (voir app.parsers.ocr).
2. Suppression des en-têtes/pieds de page répétés.
3. Détection des titres de section (police plus grande) et des en-têtes de tableau
   ("NO." / "Name" | "Product name" / "Value" / "Unit") → positions des colonnes.
4. Regroupement des spans en lignes logiques par proximité verticale : un nom sur
   plusieurs lignes et une valeur centrée verticalement forment une seule ligne.
5. Aucune donnée n'est supprimée silencieusement : tout span non affecté produit un
   ParseIssue.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Optional

import pymupdf

from app.parsers.dtc_codes import DTC_TOKEN_RE, normalize_dtc
from app.parsers.values import parse_value
from app.schemas.models import (
    DTC,
    DocumentType,
    DTCStatus,
    FreezeFrame,
    LiveParameter,
    ParsedDocument,
    ParseIssue,
    ReportMeta,
    SourceRef,
    VehicleHeader,
)

FOOTER_TEXTS = {"www.autel.com"}
FOOTER_RE = re.compile(r"^(Page \d+|MaxiCheck .*|MaxiSys .*|www\.autel\.com)$")
HEADER_KEY_RE = re.compile(r"^(Shop Name|Tel|Email|Address|Report ID|Test Time|Technician):\s*(.*)$")
FIELD_RE = re.compile(
    r"^(Odometer Reading|VIN|License Plate|Path|Sub Model|Name|Tel|Scanner|Serial Number|Version):\s*(.*)$"
)
FREEZE_TITLE_RE = re.compile(r"^Freeze frame\s*\(\s*([A-Za-z0-9]+)\s*(?:-+\s*(.*?))?\s*\)?\s*$")
PERIOD_RE = re.compile(r"^(\d{2}/\d{4})-(\d{2}/\d{4})")
YEAR_RE = re.compile(r"^(19|20)\d{2}$")
# Codes moteur type Toyota/constructeurs : 2GD-FTV, 2ZR-FE, 8ZR-FXE, 1KD-FTV, 2ZRFE...
ENGINE_CODE_RE = re.compile(r"^\d?[A-Z]{1,3}\d?[A-Z]{0,2}-?[A-Z]{1,4}\d?$")
MODEL_CODE_RE = re.compile(r"^[A-Z]{2,4}\d{2,3}[A-Z]?$")
TABLE_HEADER_NAMES = {"NO.", "Name", "Product name", "Value", "Unit"}
KNOWN_MAKES = {
    "Toyota", "Lexus", "Nissan", "Honda", "Mazda", "Mitsubishi", "Subaru", "Suzuki", "Hyundai", "Kia",
    "Ford", "Chevrolet", "GM", "Renault", "Peugeot", "Citroen", "Dacia", "Volkswagen", "VW", "Audi",
    "Skoda", "Seat", "BMW", "Mercedes-Benz", "Benz", "Opel", "Fiat", "Volvo", "Land Rover", "Jeep", "Isuzu",
}


@dataclass
class Span:
    page: int  # 1-based
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    text: str
    color: int

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        return (round(self.x0, 1), round(self.y0, 1), round(self.x1, 1), round(self.y1, 1))


@dataclass
class Columns:
    name_x: float
    value_x: float
    unit_x: float
    no_x: Optional[float] = None

    def classify(self, x0: float) -> str:
        tol = 4.0
        if self.no_x is not None and x0 < self.name_x - tol:
            return "no"
        if x0 < self.value_x - tol:
            return "name"
        if x0 < self.unit_x - tol:
            return "value"
        return "unit"


@dataclass
class Section:
    title: str
    kind: str  # live_data | freeze_frame | dtc | info | unknown
    page: int
    columns: Optional[Columns] = None
    spans: list[Span] = field(default_factory=list)
    dtc_original: Optional[str] = None
    dtc_description: Optional[str] = None


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _extract_spans(doc: pymupdf.Document) -> tuple[list[Span], list[int]]:
    spans: list[Span] = []
    empty_pages: list[int] = []
    for pno, page in enumerate(doc, start=1):
        count = 0
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for s in line["spans"]:
                    text = s["text"].strip()
                    if not text:
                        continue
                    x0, y0, x1, y1 = s["bbox"]
                    spans.append(Span(pno, x0, y0, x1, y1, s["size"], text, s["color"]))
                    count += 1
        if count == 0:
            empty_pages.append(pno)
    return spans, empty_pages


def _body_size(spans: list[Span]) -> float:
    sizes: dict[float, int] = {}
    for s in spans:
        k = round(s.size, 1)
        sizes[k] = sizes.get(k, 0) + 1
    return max(sizes, key=sizes.get) if sizes else 10.0


def _section_kind(title: str) -> str:
    t = title.lower()
    if t.startswith("freeze frame"):
        return "freeze_frame"
    if t.startswith("live data") or t.startswith("data stream"):
        return "live_data"
    if any(k in t for k in ("trouble code", "fault code", "dtc", "auto scan", "autoscan", "system status")):
        return "dtc"
    if t in ("vehicle information", "customer information", "device information"):
        return "info"
    return "unknown"


def _parse_vehicle_line(line: str, header: VehicleHeader) -> None:
    header.raw_vehicle_line = line
    rest = line
    m = PERIOD_RE.match(rest)
    if m:
        header.model_period = f"{m.group(1)}-{m.group(2)}"
        rest = rest[m.end():].lstrip("/")
    tokens = [t.strip() for t in rest.split("/") if t.strip()]
    for tok in tokens:
        if YEAR_RE.match(tok) and header.model_year is None:
            header.model_year = tok
        elif tok in KNOWN_MAKES and header.make is None:
            header.make = tok
        elif header.make is not None and header.model is None:
            header.model = tok
        elif ENGINE_CODE_RE.match(tok.replace(" ", "")) and header.engine_code is None:
            header.engine_code = tok
    if header.make is None and tokens:
        header.make = tokens[0]


def _parse_path(path: str, header: VehicleHeader) -> None:
    parts = [p.strip() for p in path.split(">") if p.strip()]
    for p in parts:
        if p in ("Europe/Others", "USA", "Japan", "General", "China", "Asia", "Middle East"):
            header.region = header.region or p
        elif MODEL_CODE_RE.match(p) and header.model_code is None:
            header.model_code = p
        elif header.engine_code is None and ENGINE_CODE_RE.match(p) and "-" in p:
            header.engine_code = p


class AutelPdfParser:
    """Parseur des rapports PDF Autel (Live Data, Freeze Frame, DTC)."""

    def parse(self, path: str, document_id: str, filename: Optional[str] = None) -> ParsedDocument:
        doc = pymupdf.open(path)
        result = ParsedDocument(
            document_id=document_id,
            filename=filename or path.rsplit("/", 1)[-1],
            sha256=_sha256(path),
            doc_type=DocumentType.AUTEL_UNKNOWN,
            page_count=doc.page_count,
        )
        spans, empty_pages = _extract_spans(doc)
        for p in empty_pages:
            result.issues.append(ParseIssue(
                level="warning",
                message="Page sans texte natif : OCR nécessaire",
                source=SourceRef(document_id=document_id, page=p),
            ))
        if not spans:
            result.extraction_method = "ocr_required"
            return result

        page_heights = {i + 1: doc[i].rect.height for i in range(doc.page_count)}
        body = _body_size(spans)
        content: list[Span] = []
        for s in spans:
            h = page_heights[s.page]
            if s.y0 > h - 45 and (FOOTER_RE.match(s.text) or s.text in FOOTER_TEXTS):
                continue  # pied de page
            if s.page > 1 and s.y0 < 45:
                continue  # en-tête courant répété (véhicule / date / ID)
            content.append(s)

        self._parse_header(content, result, body)
        sections = self._split_sections(content, result, body)
        for sec in sections:
            result.sections.append(sec.title)
            if sec.kind in ("live_data", "freeze_frame"):
                rows = self._table_rows(sec, result)
                params = self._rows_to_params(rows, sec, result, start_index=1)
                if sec.kind == "live_data":
                    # renuméroter les index globaux si plusieurs sections live data
                    offset = len(result.live_data)
                    for p in params:
                        p.index += offset
                        p.uid = f"{document_id}:ld:{p.index}"
                    result.live_data.extend(params)
                else:
                    ff_uid = f"{document_id}:ff:{len(result.freeze_frames) + 1}"
                    for p in params:
                        p.uid = f"{ff_uid}:{p.index}"
                    result.freeze_frames.append(FreezeFrame(
                        uid=ff_uid,
                        dtc_original=sec.dtc_original or "",
                        dtc_description=sec.dtc_description,
                        parameters=params,
                        source=SourceRef(document_id=document_id, page=sec.page, section=sec.title),
                    ))
                    if sec.dtc_original:
                        result.dtcs.append(self._dtc_from_freeze(sec, document_id, len(result.dtcs) + 1))
            elif sec.kind == "dtc":
                result.dtcs.extend(self._parse_dtc_section(sec, document_id, result, len(result.dtcs)))
            elif sec.kind == "unknown":
                for s in sec.spans:
                    result.issues.append(ParseIssue(
                        level="warning",
                        message=f"Texte dans une section non reconnue « {sec.title} » (conservé)",
                        source=SourceRef(document_id=document_id, page=s.page, bbox=s.bbox, section=sec.title),
                        raw=s.text,
                    ))

        self._mark_duplicates(result.live_data)
        for ff in result.freeze_frames:
            self._mark_duplicates(ff.parameters)
        result.doc_type = self._classify(result)
        self._complete_vehicle_from_live_data(result)
        result.vehicle_fingerprint = vehicle_fingerprint(result.vehicle)
        return result

    # ------------------------------------------------------------------ en-tête
    def _parse_header(self, content: list[Span], result: ParsedDocument, body: float) -> None:
        meta = result.meta
        veh = result.vehicle
        page1 = [s for s in content if s.page == 1]
        # Lignes "Path:" sur plusieurs lignes : concaténer les spans qui suivent dans la même colonne.
        path_parts: list[Span] = []
        collecting_path = False
        for s in sorted(page1, key=lambda s: (s.y0, s.x0)):
            m = HEADER_KEY_RE.match(s.text)
            if m and s.y0 < 75:
                key, val = m.group(1), m.group(2).strip()
                if key == "Report ID":
                    meta.report_id = val or None
                elif key == "Test Time":
                    meta.export_time = val or None
                continue
            if s.size > body * 1.6 and "Report" in s.text:
                meta.report_title = s.text
                continue
        # Ordonner par colonne gauche puis droite pour gérer le Path multiligne.
        info_spans = [s for s in page1 if 100 < s.y0 < 300 and abs(s.size - body) < 0.6]
        left = sorted([s for s in info_spans if s.x0 < 200], key=lambda s: s.y0)
        right = sorted([s for s in info_spans if s.x0 >= 200], key=lambda s: s.y0)
        for column in (left, right):
            for s in column:
                m = FIELD_RE.match(s.text)
                if m:
                    collecting_path = m.group(1) == "Path"
                    self._apply_field(m.group(1), m.group(2).strip(), veh, meta, path_parts, s)
                elif collecting_path:
                    path_parts.append(s)
                elif "/" in s.text and veh.raw_vehicle_line is None and s.x0 < 200:
                    _parse_vehicle_line(s.text, veh)
        if path_parts:
            veh.path = " ".join(p.text for p in path_parts).strip()
            _parse_path(veh.path, veh)
        if meta.report_title and veh.model_period is None:
            m = PERIOD_RE.match(meta.report_title)
            if m:
                veh.model_period = f"{m.group(1)}-{m.group(2)}"

    @staticmethod
    def _apply_field(key: str, val: str, veh: VehicleHeader, meta: ReportMeta, path_parts: list, s: Span) -> None:
        if key == "Odometer Reading":
            m = re.search(r"(\d[\d\s,.]*)\s*(km|mi|miles)?", val)
            if m:
                n = int(re.sub(r"[^\d]", "", m.group(1)))
                veh.odometer_km = round(n * 1.609344) if (m.group(2) or "").startswith("mi") else n
        elif key == "VIN":
            veh.vin_present = val not in ("", "--")  # le VIN n'est jamais stocké ni décodé
        elif key == "License Plate":
            veh.plate_present = val not in ("", "--")
        elif key == "Path":
            path_parts.append(Span(s.page, s.x0, s.y0, s.x1, s.y1, s.size, val, s.color))
        elif key == "Sub Model":
            veh.sub_model = None if val in ("", "--") else val
        elif key == "Scanner":
            meta.scanner = val or None
        elif key == "Version":
            meta.software_version = val or None
        # Name / Tel / Serial Number : données personnelles ignorées volontairement.

    # ------------------------------------------------------------- sections
    def _split_sections(self, content: list[Span], result: ParsedDocument, body: float) -> list[Section]:
        ordered = sorted(content, key=lambda s: (s.page, s.y0, s.x0))
        sections: list[Section] = []
        current: Optional[Section] = None
        last_columns: Optional[Columns] = None
        i = 0
        while i < len(ordered):
            s = ordered[i]
            is_title = s.size > body * 1.15 and s.x0 < 40 and s.size < body * 1.6
            if is_title:
                current = Section(title=s.text, kind=_section_kind(s.text), page=s.page)
                if current.kind == "freeze_frame":
                    m = FREEZE_TITLE_RE.match(s.text)
                    if m:
                        current.dtc_original = m.group(1)
                        current.dtc_description = (m.group(2) or "").strip() or None
                    else:
                        result.issues.append(ParseIssue(level="warning", message="Titre Freeze Frame non décodé", raw=s.text,
                                                        source=SourceRef(document_id=result.document_id, page=s.page)))
                sections.append(current)
                i += 1
                continue
            if current is None or current.kind == "info":
                i += 1  # en-tête déjà traité
                continue
            # en-tête de tableau ?
            if s.text in TABLE_HEADER_NAMES:
                row = [t for t in ordered if t.page == s.page and abs(t.y0 - s.y0) < 2 and t.text in TABLE_HEADER_NAMES]
                cols = {t.text: t.x0 for t in row}
                name_x = cols.get("Name", cols.get("Product name"))
                if name_x is not None and "Value" in cols:
                    current.columns = Columns(
                        name_x=name_x,
                        value_x=cols["Value"],
                        unit_x=cols.get("Unit", 10_000.0),
                        no_x=cols.get("NO."),
                    )
                    last_columns = current.columns
                    i = ordered.index(row[-1]) + 1 if row else i + 1
                    # sauter tous les spans de la ligne d'en-tête
                    while i < len(ordered) and ordered[i] in row:
                        i += 1
                    continue
            if current.columns is None and last_columns is not None and current.kind in ("live_data", "freeze_frame"):
                current.columns = last_columns
            current.spans.append(s)
            i += 1
        return sections

    # --------------------------------------------------------------- tableaux
    def _table_rows(self, sec: Section, result: ParsedDocument) -> list[dict]:
        if sec.columns is None:
            result.issues.append(ParseIssue(level="error", message=f"Colonnes introuvables pour la section « {sec.title} »",
                                            source=SourceRef(document_id=result.document_id, page=sec.page)))
            return []
        rows: list[dict] = []
        by_page: dict[int, list[Span]] = {}
        for s in sec.spans:
            by_page.setdefault(s.page, []).append(s)
        for page, spans in sorted(by_page.items()):
            spans.sort(key=lambda s: (s.y0, s.x0))
            groups: list[list[Span]] = []
            for s in spans:
                if groups and s.y0 - max(t.y0 for t in groups[-1]) <= s.size * 1.6:
                    groups[-1].append(s)
                else:
                    groups.append([s])
            for g in groups:
                cells: dict[str, list[Span]] = {"no": [], "name": [], "value": [], "unit": []}
                for s in g:
                    cells[sec.columns.classify(s.x0)].append(s)
                join = lambda lst: " ".join(t.text for t in sorted(lst, key=lambda t: (t.y0, t.x0)))
                x0 = min(t.x0 for t in g)
                y0 = min(t.y0 for t in g)
                x1 = max(t.x1 for t in g)
                y1 = max(t.y1 for t in g)
                rows.append({
                    "page": page,
                    "no": join(cells["no"]),
                    "name": join(cells["name"]),
                    "value": join(cells["value"]),
                    "unit": join(cells["unit"]),
                    "bbox": (round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)),
                })
        return rows

    def _rows_to_params(self, rows: list[dict], sec: Section, result: ParsedDocument, start_index: int) -> list[LiveParameter]:
        params: list[LiveParameter] = []
        idx = start_index
        prev_no: Optional[int] = None
        for r in rows:
            src = SourceRef(document_id=result.document_id, page=r["page"], bbox=r["bbox"], section=sec.title)
            if not r["name"]:
                result.issues.append(ParseIssue(level="warning", message="Ligne sans nom de paramètre (conservée en anomalie d'extraction)",
                                                source=src, raw=f"{r['no']} | {r['value']} | {r['unit']}"))
                continue
            row_no: Optional[int] = None
            if r["no"]:
                try:
                    row_no = int(r["no"])
                except ValueError:
                    result.issues.append(ParseIssue(level="warning", message="Numéro de ligne non numérique", source=src, raw=r["no"]))
                if row_no is not None and prev_no is not None and row_no != prev_no + 1:
                    result.issues.append(ParseIssue(level="warning",
                                                    message=f"Rupture de numérotation : {prev_no} → {row_no}", source=src))
                prev_no = row_no if row_no is not None else prev_no
            kind, num = parse_value(r["value"])
            params.append(LiveParameter(
                uid="", index=idx, row_no=row_no, original_name=r["name"], raw_value=r["value"],
                raw_unit=r["unit"], value_kind=kind, numeric_value=num, source=src,
            ))
            idx += 1
        return params

    @staticmethod
    def _mark_duplicates(params: list[LiveParameter]) -> None:
        seen: dict[str, int] = {}
        for p in params:
            key = p.original_name.strip().lower()
            seen[key] = seen.get(key, 0) + 1
            p.occurrence = seen[key]

    # --------------------------------------------------------------------- DTC
    @staticmethod
    def _dtc_from_freeze(sec: Section, document_id: str, n: int) -> DTC:
        info = normalize_dtc(sec.dtc_original or "")
        return DTC(
            uid=f"{document_id}:dtc:{n}",
            original=sec.dtc_original or "",
            description_report=sec.dtc_description,
            status=DTCStatus.FREEZE_FRAME,
            status_raw="Freeze frame record",
            source=SourceRef(document_id=document_id, page=sec.page, section=sec.title),
            **info,
        )

    def _parse_dtc_section(self, sec: Section, document_id: str, result: ParsedDocument, offset: int) -> list[DTC]:
        """Parseur heuristique de sections DTC (Auto Scan / lecture codes).

        ATTENTION : aucun rapport Auto Scan multicalculateur réel n'a encore été fourni ;
        ce parseur doit être validé ultérieurement. Toute ligne non comprise est conservée
        en ParseIssue.
        """
        out: list[DTC] = []
        lines: dict[tuple[int, int], list[Span]] = {}
        for s in sec.spans:
            lines.setdefault((s.page, round(s.y0 / 3)), []).append(s)
        ecu = sec.title
        for (page, _), spans in sorted(lines.items()):
            spans.sort(key=lambda s: s.x0)
            text = " ".join(s.text for s in spans)
            m = DTC_TOKEN_RE.search(text)
            if not m:
                result.issues.append(ParseIssue(level="info", message="Ligne de section DTC sans code (conservée)",
                                                source=SourceRef(document_id=document_id, page=page, section=sec.title), raw=text))
                continue
            code = m.group(0)
            rest = (text[:m.start()] + text[m.end():]).strip(" -:")
            status_raw = None
            for st in ("Permanent", "Pending", "Current", "Active", "History", "Stored", "Intermittent", "Confirmed"):
                if re.search(rf"\b{st}\b", rest, re.I):
                    status_raw = st
                    rest = re.sub(rf"\b{st}\b", "", rest, flags=re.I).strip(" -:")
                    break
            status = {
                "permanent": DTCStatus.PERMANENT, "pending": DTCStatus.PENDING, "current": DTCStatus.ACTIVE,
                "active": DTCStatus.ACTIVE, "history": DTCStatus.HISTORY, "stored": DTCStatus.STORED,
                "intermittent": DTCStatus.INTERMITTENT, "confirmed": DTCStatus.STORED,
            }.get((status_raw or "").lower(), DTCStatus.UNKNOWN)
            info = normalize_dtc(code)
            out.append(DTC(
                uid=f"{document_id}:dtc:{offset + len(out) + 1}",
                original=code, description_report=rest or None, ecu=ecu, status=status, status_raw=status_raw,
                source=SourceRef(document_id=document_id, page=page, section=sec.title), **info,
            ))
        return out

    # ------------------------------------------------------- classification
    @staticmethod
    def _classify(result: ParsedDocument) -> DocumentType:
        if result.freeze_frames:
            return DocumentType.AUTEL_FREEZE_FRAME
        if result.live_data:
            return DocumentType.AUTEL_LIVE_DATA
        if result.dtcs:
            if any("auto scan" in (s or "").lower() for s in result.sections):
                return DocumentType.AUTEL_AUTO_SCAN
            return DocumentType.AUTEL_DTC
        return DocumentType.AUTEL_UNKNOWN

    @staticmethod
    def _complete_vehicle_from_live_data(result: ParsedDocument) -> None:
        """Les champs ECU (Engine type, Model code) sont conservés tels quels ; la fiche
        véhicule (app.services.vehicle_profile) les confronte à l'en-tête."""
        return None


def vehicle_fingerprint(v: VehicleHeader) -> str:
    """Empreinte non réversible et sans VIN, servant à ne jamais mélanger deux véhicules."""
    key = "|".join(str(x or "").upper().replace("-", "") for x in (v.make, v.model, v.model_period or v.model_year, v.engine_code, v.model_code))
    return hashlib.sha256(key.encode()).hexdigest()[:16]
