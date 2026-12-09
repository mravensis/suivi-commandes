"""Fiche véhicule : chaque champ porte sa valeur, sa provenance et son statut.

Statuts : report (en-tête du rapport), ecu (déclaré par le calculateur), derived (dérivation
déterministe documentée), researched (source Internet citée), user (saisie technicien),
unknown (inconnu — affiché comme tel), conflict (sources en désaccord — variantes affichées).

Règles : pas de décodage VIN ; année modèle ≠ période de production ≠ date de fabrication ;
la date exacte de fabrication n'est jamais déduite. Couleur, finition, équipements : jamais.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from app.analysis.param_index import ParamIndex
from app.research.engine import VehicleContext
from app.schemas.models import ParsedDocument

TOYOTA_ENGINE_RE = re.compile(r"^(\d[A-Z]{2})([A-Z]{1,4})$")
MAKE_LOGOS = {"toyota": "toyota.svg", "lexus": "lexus.svg"}
RESEARCHABLE = ["generation", "displacement_cc", "power", "engine_family_description"]


def field(value: Any, status: str, source: Optional[str] = None, note: Optional[str] = None,
          variants: Optional[list] = None) -> dict:
    return {"value": value, "status": status, "source": source, "note": note, "variants": variants or []}


def format_engine_code(raw: str, make: Optional[str]) -> tuple[str, Optional[str]]:
    """2GDFTV → 2GD-FTV pour Toyota (format constructeur : <cylindrée/série><famille>-<suffixes>)."""
    if (make or "").lower() in ("toyota", "lexus") and "-" not in raw:
        m = TOYOTA_ENGINE_RE.match(raw.upper())
        if m:
            return f"{m.group(1)}-{m.group(2)}", "Trait d'union inséré selon la convention de nommage Toyota"
    return raw, None


def _ecu(idx: ParamIndex, pattern: str):
    p = idx.first(pattern, usable_only=False)
    if p is None or p.raw_value.strip().upper() in ("", "NA", "--", "UNSUPPORT", "UNAVAILABLE"):
        return None
    return p


def build_profile(docs: list[ParsedDocument], user_overrides: Optional[dict] = None) -> dict:
    """Construit la fiche à partir de TOUS les documents d'un même dossier véhicule."""
    if not docs:
        return {}
    prof: dict[str, dict] = {}
    conflicts: list[str] = []

    def put(key: str, value: Any, status: str, source: str, note: Optional[str] = None):
        if value in (None, ""):
            return
        cur = prof.get(key)
        if cur is None or cur["status"] == "unknown":
            prof[key] = field(value, status, source, note)
            return
        if str(cur["value"]).upper().replace("-", "") != str(value).upper().replace("-", ""):
            cur["variants"].append({"value": value, "status": status, "source": source})
            if cur["status"] != "conflict":
                conflicts.append(key)
            cur["note"] = (cur["note"] + " ; " if cur["note"] else "") + "Valeurs divergentes selon les sources"

    for d in docs:
        src = f"{d.document_id} (en-tête p.1)"
        v = d.vehicle
        put("make", v.make, "report", src)
        put("model", v.model, "report", src)
        put("model_period", v.model_period, "report", src, "Période de modèle sélectionnée dans la valise — pas une date de fabrication")
        put("model_year_selected", v.model_year, "report", src, "Année modèle choisie dans le chemin de sélection Autel")
        if v.engine_code:
            code, note = format_engine_code(v.engine_code, v.make)
            put("engine_code", code, "report" if note is None else "derived", src, note)
        put("model_code", v.model_code, "report", f"{d.document_id} (chemin de sélection)")
        put("region", v.region, "report", src)
        if v.odometer_km is not None:
            put("odometer_km", v.odometer_km, "report", f"{src}, relevé du {d.meta.export_time or '?'}")

        idx = ParamIndex(d.all_parameters())
        for key, pat, note in (
            ("engine_code", r"^engine type$", None),
            ("model_code_ecu", r"^model code$", "Préfixe de code modèle renvoyé par le calculateur"),
            ("model_year_ecu", r"^model year$", "Année modèle déclarée par le calculateur (calibrage) — à ne pas confondre avec la période"),
            ("cylinders", r"^cylinder number$", None),
            ("transmission", r"^transmission type$", None),
            ("fuel", r"^system identification$|^current fuel type$", None),
            ("destination", r"^destination$", "Code de marché constructeur"),
        ):
            p = _ecu(idx, pat)
            if p is None:
                continue
            val: Any = p.raw_value
            n = note
            if key == "engine_code":
                val, fmt_note = format_engine_code(p.raw_value, v.make)
                n = fmt_note
            if key == "cylinders" and p.numeric_value is not None:
                val = int(p.numeric_value)
            put(key, val, "ecu", f"{p.uid} p.{p.source.page}", n)

    # Dérivations prudentes
    model = str(prof.get("model", {}).get("value") or "")
    if "fuel" not in prof and re.search(r"\b(HV|Hybrid)\b", model, re.I):
        prof["fuel"] = field("Hybride essence (déduit de la désignation « HV »)", "derived", "désignation modèle",
                             "Désignation HV = Hybrid Vehicle chez Toyota ; à confirmer")
    if prof.get("fuel", {}).get("value") == "Gasoline/petrol":
        prof["fuel"]["value"] = "Essence (Gasoline/petrol)"
        if re.search(r"\b(HV|Hybrid)\b", model, re.I):
            prof["fuel"]["note"] = "Moteur thermique essence d'un véhicule hybride (HV)"

    # Champs jamais déduits du rapport
    prof.setdefault("manufacture_date", field(None, "unknown", None,
                                              "Date exacte de fabrication non vérifiable sans plaque constructeur (VIN non décodé par choix)"))
    for k in RESEARCHABLE:
        prof.setdefault(k, field(None, "unknown", None, "À compléter par recherche ciblée modèle + code moteur"))
    for k in ("color", "trim", "equipment"):
        prof[k] = field(None, "not_applicable", None, "Jamais déduit : ne figure pas dans les rapports")

    if user_overrides:
        for k, val in user_overrides.items():
            prof[k] = field(val, "user", "saisie technicien")

    # Conflit année modèle ECU vs période
    my = prof.get("model_year_ecu", {}).get("value")
    per = prof.get("model_period", {}).get("value")
    if my and per:
        m = re.match(r"\d{2}/(\d{4})-\d{2}/(\d{4})", str(per))
        if m and not (int(m.group(1)) <= int(float(my)) <= int(m.group(2))):
            conflicts.append("model_year_ecu_vs_period")
    logo = MAKE_LOGOS.get(str(prof.get("make", {}).get("value", "")).lower())
    return {
        "fields": prof,
        "conflicts": sorted(set(conflicts)),
        "logo_asset": logo,
        "sources_documents": [d.document_id for d in docs],
        "research_needed": [k for k in RESEARCHABLE if prof[k]["status"] == "unknown"],
        "visual": visual_descriptor(prof),
    }


def visual_descriptor(prof: dict) -> dict:
    """Descripteur pour l'affichage 3D/photo : jamais de couleur/finition inventée."""
    make = prof.get("make", {}).get("value")
    model = prof.get("model", {}).get("value")
    period = prof.get("model_period", {}).get("value") or prof.get("model_year_selected", {}).get("value")
    return {
        "query": " ".join(str(x) for x in (make, model, period) if x),
        "model_asset_key": f"{str(make or '').lower()}_{re.sub(r'[^a-z0-9]+', '_', str(model or '').lower())}",
        "illustrative_only": True,
        "disclaimer": "Représentation illustrative de la génération identifiée — couleur, finition et équipements "
                      "du véhicule réel non connus.",
    }


def vehicle_context(profile: dict) -> VehicleContext:
    f = profile.get("fields", {})
    g = lambda k: (f.get(k) or {}).get("value")
    return VehicleContext(make=g("make"), model=g("model"), generation=g("generation"),
                          period=g("model_period") or g("model_year_selected"), engine_code=g("engine_code"),
                          model_code=g("model_code") or g("model_code_ecu"), fuel=g("fuel"), transmission=g("transmission"))


def same_vehicle(a: ParsedDocument, b: ParsedDocument) -> tuple[bool, str]:
    """Garde-fou anti-mélange. Refuse si marque/modèle/moteur diffèrent explicitement."""
    va, vb = a.vehicle, b.vehicle
    def norm(x): return (x or "").upper().replace("-", "").replace(" ", "")
    for attr in ("make", "model"):
        x, y = norm(getattr(va, attr)), norm(getattr(vb, attr))
        if x and y and x != y:
            return False, f"{attr} différent : {getattr(va, attr)} ≠ {getattr(vb, attr)}"
    ea = norm(va.engine_code) or norm(_ecu_engine(a))
    eb = norm(vb.engine_code) or norm(_ecu_engine(b))
    if ea and eb and ea != eb:
        return False, f"code moteur différent : {ea} ≠ {eb}"
    return True, "compatible"


def _ecu_engine(d: ParsedDocument) -> Optional[str]:
    p = ParamIndex(d.all_parameters()).first(r"^engine type$", usable_only=False)
    return p.raw_value if p else None
