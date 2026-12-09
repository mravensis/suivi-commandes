"""Recherche de cause racine : graphe d'anomalies + hypothèses avec preuves pour/contre.

Le niveau de confiance est QUALITATIF et dérivé de règles explicites :
- forte        : ≥2 preuves favorables indépendantes, aucune contradiction, ET ≥1 source compatible
- modérée      : ≥1 preuve favorable, aucune contradiction
- faible       : preuves favorables et contradictoires, ou seulement des indices
- insuffisant  : aucune preuve exploitable
L'accord de plusieurs agents IA n'est jamais compté comme preuve.
"""
from __future__ import annotations

from typing import Optional

from app.analysis.param_index import ParamIndex
from app.knowledge.dtc_knowledge import DTC_DB, lookup
from app.schemas.models import DTC, Confidence, Evidence, Finding, Hypothesis, LiveParameter

# Relations connues entre familles de codes (générique, non spécifique constructeur).
RELATION_RULES = [
    ({"P0172", "P0175"}, "common_cause", "Excès de richesse sur les deux bancs → cause commune probable (alimentation, purge, MAF)"),
    ({"P0171", "P0174"}, "common_cause", "Mélange pauvre sur les deux bancs → cause commune probable (prise d'air, pression carburant, MAF)"),
    ({"P0172", "P0300"}, "related", "Richesse et ratés peuvent être cause et conséquence l'un de l'autre"),
    ({"P0172", "P0420"}, "consequence", "Un excès de richesse prolongé peut dégrader le catalyseur (P0420 possiblement secondaire)"),
    ({"P0171", "P0300"}, "related", "Mélange pauvre et ratés souvent liés"),
]


def build_graph(dtcs: list[DTC], findings: list[Finding]) -> dict:
    nodes = [{"id": d.uid, "type": "dtc", "label": d.original, "base": d.base_code, "status": d.status.value, "ecu": d.ecu}
             for d in dtcs]
    nodes += [{"id": f.id, "type": "finding", "label": f.title, "severity": f.severity} for f in findings
              if f.severity in ("attention", "important", "critique")]
    edges = []
    bases = {d.base_code: d for d in dtcs if d.base_code}
    for codes, rel, why in RELATION_RULES:
        present = [c for c in codes if c in bases]
        if len(present) == len(codes):
            a, b = (bases[c] for c in sorted(codes))
            edges.append({"from": a.uid, "to": b.uid, "relation": rel, "rationale": why, "origin": "deterministic_rule"})
    for d in dtcs:
        if d.base_code in ("P0172", "P0175", "P0171", "P0174"):
            for f in findings:
                if f.family == "richesse" and f.severity in ("attention", "important"):
                    edges.append({"from": f.id, "to": d.uid, "relation": "supports",
                                  "rationale": "Les corrections de richesse enregistrées corroborent le DTC",
                                  "origin": "deterministic_rule"})
        if d.base_code and d.base_code.startswith("U"):
            for other in dtcs:
                if other is not d and other.base_code and not other.base_code.startswith("U"):
                    edges.append({"from": d.uid, "to": other.uid, "relation": "possible_cause",
                                  "rationale": "Défaut de communication : vérifier d'abord le réseau avant les défauts fonctionnels",
                                  "origin": "deterministic_rule"})
    return {"nodes": nodes, "edges": edges}


def _confidence(n_for: int, n_against: int, n_sources: int) -> Confidence:
    if n_for == 0:
        return Confidence.INSUFFICIENT if n_against == 0 else Confidence.WEAK
    if n_against > 0:
        return Confidence.WEAK
    if n_for >= 2 and n_sources >= 1:
        return Confidence.STRONG
    return Confidence.MODERATE


def hypotheses_for_dtc(dtc: DTC, params: list[LiveParameter], available_names: Optional[list[str]] = None) -> list[Hypothesis]:
    entry = lookup(dtc.base_code)
    if entry is None:
        return [Hypothesis(
            id=f"{dtc.uid}:unknown", title=f"{dtc.original} : cause à établir par recherche documentaire",
            category="other", role="unknown",
            missing_data=["Aucune connaissance locale pour ce code : recherche documentaire obligatoire"],
            confidence=Confidence.INSUFFICIENT,
        )]
    idx = ParamIndex(params)
    names = " | ".join((available_names or [p.original_name for p in params])).lower()
    out: list[Hypothesis] = []
    for cause in entry.causes:
        h = Hypothesis(id=f"{dtc.uid}:{cause.id}", title=cause.title, category=cause.category,  # type: ignore[arg-type]
                       role="primary", discriminating_tests=list(cause.tests),
                       confirmation_conditions=list(cause.confirm))
        for chk in cause.checks:
            verdict, sentence = chk.fn(idx)
            ev = Evidence(kind="rule", ref=f"{dtc.original}:{chk.description}", statement=sentence)
            if verdict == "for":
                h.supporting.append(ev)
            elif verdict == "against":
                h.contradicting.append(ev)
            else:
                h.missing_data.append(sentence)
        for kw in cause.missing_if_absent:
            if kw not in names:
                h.missing_data.append(f"Aucun paramètre « {kw} » dans les données : à enregistrer avec la valise si disponible")
        # dédoublonnage des preuves identiques
        h.supporting = list({e.statement: e for e in h.supporting}.values())
        h.confidence = _confidence(len(h.supporting), len(h.contradicting), len(h.sources))
        out.append(h)
    order = {Confidence.STRONG: 0, Confidence.MODERATE: 1, Confidence.WEAK: 2, Confidence.INSUFFICIENT: 3}
    out.sort(key=lambda h: (order[h.confidence], -len(h.supporting)))
    return out


def dtc_card(dtc: DTC) -> dict:
    """Fiche DTC : connaissances génériques clairement étiquetées."""
    e = lookup(dtc.base_code)
    card = {
        "uid": dtc.uid, "original": dtc.original, "normalized": dtc.normalized, "base_code": dtc.base_code,
        "suffix": dtc.suffix, "code_type": dtc.code_type, "letter_system": dtc.letter_system,
        "description_report": dtc.description_report, "ecu": dtc.ecu, "status": dtc.status.value,
        "source": dtc.source.model_dump(), "knowledge": None,
    }
    if e:
        card["knowledge"] = {
            "title_en": e.title_en, "title_fr": e.title_fr, "system": e.system, "mechanism": e.mechanism,
            "severity": e.severity, "symptoms": e.symptoms, "consequences": e.consequences,
            "related_codes": e.related, "tools": e.tools, "post_repair": e.post_repair,
            "verification": e.verification,
            "verification_note": "Définition SAE générique : à confirmer par sources constructeur via Deep Research",
        }
    if dtc.suffix:
        card["suffix_note"] = (f"Suffixe {dtc.suffix} : octet de type de défaut (Failure Type Byte, ISO 15031-6/UDS). "
                               "« 00 » signifie généralement « aucune sous-information » ; signification exacte selon constructeur.")
    return card


__all__ = ["build_graph", "hypotheses_for_dtc", "dtc_card", "DTC_DB"]
