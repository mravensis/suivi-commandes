"""Modèles de données structurés (Pydantic v2) de AutoDiag AI Pro.

Principe : chaque donnée extraite conserve sa forme originale + sa provenance
(document, page). Les champs dérivés (normalisation, statut) sont séparés des champs bruts.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class DocumentType(str, Enum):
    AUTEL_LIVE_DATA = "autel_live_data"
    AUTEL_FREEZE_FRAME = "autel_freeze_frame"
    AUTEL_AUTO_SCAN = "autel_auto_scan"        # DTC multicalculateur
    AUTEL_DTC = "autel_dtc"                     # lecture de codes d'un calculateur
    AUTEL_UNKNOWN = "autel_unknown"             # rapport Autel non reconnu
    CSV = "csv"
    EXCEL = "excel"
    IMAGE = "image"
    TEXT = "text"
    UNKNOWN = "unknown"


class SourceRef(BaseModel):
    document_id: str
    page: Optional[int] = None          # 1-based
    bbox: Optional[tuple[float, float, float, float]] = None
    section: Optional[str] = None


class ValueKind(str, Enum):
    NUMERIC = "numeric"
    STATE = "state"          # On/Off/Active...
    TEXT = "text"            # texte libre (ex: "Gasoline/petrol")
    EMPTY = "empty"


class ParameterStatus(str, Enum):
    """Statut de validation d'un paramètre (Agent 2)."""
    VALID = "valid"                          # mesure exploitable
    UNSUPPORTED = "unsupported"              # explicitement non supporté par le calculateur
    UNAVAILABLE = "unavailable"              # valeur "Unavailable" ou vide
    SUSPECTED_SENTINEL = "suspected_sentinel"  # valeur bouchon probable (51199, 65535...)
    PHYSICALLY_IMPLAUSIBLE = "physically_implausible"
    STATE = "state"                          # état logique, pas une anomalie en soi
    COUNTER = "counter"
    LEARNED_VALUE = "learned_value"          # apprentissage / adaptation
    HISTORICAL = "historical"
    ACTIVE_TEST_DEPENDENT = "active_test_dependent"
    SUPPORT_FLAG = "support_flag"            # ligne "... supported"
    NEEDS_REVIEW = "needs_review"


class LiveParameter(BaseModel):
    uid: str                                 # identifiant stable doc:index
    index: int                               # ordre d'apparition (1-based) dans le document
    row_no: Optional[int] = None             # colonne "NO." Autel si présente
    original_name: str
    raw_value: str
    raw_unit: str = ""
    value_kind: ValueKind
    numeric_value: Optional[float] = None
    occurrence: int = 1                      # n-ième occurrence du même nom (doublons conservés)
    source: SourceRef
    # enrichissements
    family: Optional[str] = None
    name_fr: Optional[str] = None
    status: Optional[ParameterStatus] = None
    status_reasons: list[str] = Field(default_factory=list)
    processing_status: str = "extracted"     # extracted -> validated -> analysed


class DTCStatus(str, Enum):
    ACTIVE = "active"
    STORED = "stored"
    PENDING = "pending"
    PERMANENT = "permanent"
    INTERMITTENT = "intermittent"
    HISTORY = "history"
    FREEZE_FRAME = "freeze_frame_reference"   # DTC connu via un Freeze Frame
    UNKNOWN = "unknown"


class DTC(BaseModel):
    uid: str
    original: str                       # forme exacte du rapport, ex "P017200"
    normalized: str                     # forme normalisée, ex "P0172-00"
    base_code: Optional[str] = None     # ex "P0172"
    suffix: Optional[str] = None        # ex "00" (Failure Type Byte / sous-code)
    letter_system: Optional[str] = None # Powertrain/Body/Chassis/Network
    code_type: Optional[str] = None     # generic_sae / manufacturer / hex_uds / unknown
    format: str = "unknown"
    description_report: Optional[str] = None   # libellé fourni par la valise
    ecu: Optional[str] = None
    status: DTCStatus = DTCStatus.UNKNOWN
    status_raw: Optional[str] = None
    source: SourceRef
    processing_status: str = "extracted"


class FreezeFrame(BaseModel):
    uid: str
    dtc_original: str
    dtc_description: Optional[str] = None
    parameters: list[LiveParameter] = Field(default_factory=list)
    source: SourceRef


class VehicleHeader(BaseModel):
    """Ce que dit le rapport — rien de plus."""
    raw_vehicle_line: Optional[str] = None     # ex "08/2017-06/2018/Toyota/Hilux"
    make: Optional[str] = None
    model: Optional[str] = None
    model_period: Optional[str] = None         # période de modèle (pas la date de fabrication!)
    model_year: Optional[str] = None           # année modèle déclarée dans le chemin Autel
    engine_code: Optional[str] = None
    model_code: Optional[str] = None           # ex ZWE211 issu du chemin
    region: Optional[str] = None
    odometer_km: Optional[int] = None
    path: Optional[str] = None
    sub_model: Optional[str] = None
    # Données sensibles : extraites uniquement pour être masquées / stockées localement.
    vin_present: bool = False
    plate_present: bool = False


class ReportMeta(BaseModel):
    report_id: Optional[str] = None
    export_time: Optional[str] = None   # "Test Time" = date d'export, PAS date du défaut
    scanner: Optional[str] = None
    software_version: Optional[str] = None
    report_title: Optional[str] = None


class ParseIssue(BaseModel):
    level: Literal["info", "warning", "error"]
    message: str
    source: Optional[SourceRef] = None
    raw: Optional[str] = None


class ParsedDocument(BaseModel):
    document_id: str
    filename: str
    sha256: str
    doc_type: DocumentType
    page_count: int = 0
    extraction_method: str = "native_text"   # native_text | ocr | tabular | manual
    meta: ReportMeta = Field(default_factory=ReportMeta)
    vehicle: VehicleHeader = Field(default_factory=VehicleHeader)
    live_data: list[LiveParameter] = Field(default_factory=list)
    freeze_frames: list[FreezeFrame] = Field(default_factory=list)
    dtcs: list[DTC] = Field(default_factory=list)
    issues: list[ParseIssue] = Field(default_factory=list)
    sections: list[str] = Field(default_factory=list)
    # Séries temporelles réelles uniquement (CSV/Excel avec colonne de temps) : nom -> [(t, valeur)]
    timeseries: dict[str, list[tuple[float, float]]] = Field(default_factory=dict)
    timeseries_units: dict[str, str] = Field(default_factory=dict)
    attachments: list[dict] = Field(default_factory=list)   # photos / captures conservées comme preuves
    raw_text: Optional[str] = None                           # texte OCR / texte libre conservé
    vehicle_fingerprint: Optional[str] = None   # hash pour éviter de mélanger les véhicules

    def all_parameters(self) -> list[LiveParameter]:
        params = list(self.live_data)
        for ff in self.freeze_frames:
            params.extend(ff.parameters)
        return params


class Evidence(BaseModel):
    kind: Literal["parameter", "dtc", "freeze_frame", "source", "rule", "measurement"]
    ref: str
    statement: str


class SourceCitation(BaseModel):
    url: str
    title: str
    provider: str
    retrieved_at: datetime
    snippet: Optional[str] = None
    relevance: Literal["high", "medium", "low"] = "medium"
    source_class: str = "other"   # oem, workshop_manual, tsb, recall, supplier, pro_db, forum, case
    vehicle_compatibility: Literal["exact", "same_engine", "same_family", "generic", "unknown"] = "unknown"


class Confidence(str, Enum):
    """Niveau qualitatif — aucun pourcentage inventé."""
    STRONG = "forte"
    MODERATE = "moderee"
    WEAK = "faible"
    INSUFFICIENT = "donnees_insuffisantes"


class Hypothesis(BaseModel):
    id: str
    title: str
    category: Literal["mechanical", "electrical", "communication", "software", "fuel", "air", "exhaust", "sensor", "other"]
    role: Literal["primary", "secondary", "common_cause", "consequence", "independent", "unknown"] = "unknown"
    supporting: list[Evidence] = Field(default_factory=list)
    contradicting: list[Evidence] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    discriminating_tests: list[str] = Field(default_factory=list)
    confirmation_conditions: list[str] = Field(default_factory=list)
    confidence: Confidence = Confidence.INSUFFICIENT
    sources: list[SourceCitation] = Field(default_factory=list)
    origin: Literal["deterministic_rule", "ai_agent", "user"] = "deterministic_rule"


class Finding(BaseModel):
    """Constat déterministe sur les données (pas une conclusion de panne)."""
    id: str
    title: str
    severity: Literal["info", "attention", "important", "critique"]
    family: Optional[str] = None
    evidence: list[Evidence] = Field(default_factory=list)
    interpretation: str
    caveats: list[str] = Field(default_factory=list)


def as_jsonable(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")
