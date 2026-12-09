"""Schémas JSON des sorties IA (validés par Pydantic) + garde-fou déterministe."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

ConfidenceStr = Literal["forte", "moderee", "faible", "donnees_insuffisantes"]


class TestStep(BaseModel):
    name: str
    tools: list[str] = Field(default_factory=list)
    conditions: str = ""
    method: str = ""
    expected_result: str = ""
    source_urls: list[str] = Field(default_factory=list)
    safety_critical: bool = False


class AIHypothesis(BaseModel):
    title: str
    category: Literal["mechanical", "electrical", "communication", "software", "fuel", "air", "exhaust", "sensor", "other"]
    role: Literal["primary", "secondary", "common_cause", "consequence", "independent", "unknown"] = "unknown"
    mechanism: str
    supporting_refs: list[str] = Field(default_factory=list)
    contradicting_refs: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)
    tests: list[TestStep] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)
    confidence: ConfidenceStr = "donnees_insuffisantes"


class ExpertOutput(BaseModel):
    hypotheses: list[AIHypothesis]
    notes: list[str] = Field(default_factory=list)


class CorrelationItem(BaseModel):
    dtc_or_finding_ref: str
    classification: Literal["primary", "secondary", "common_cause", "consequence", "independent", "unknown"]
    rationale: str
    related_refs: list[str] = Field(default_factory=list)


class CorrelationOutput(BaseModel):
    items: list[CorrelationItem]
    freeze_vs_live: list[str] = Field(default_factory=list)


class Challenge(BaseModel):
    hypothesis_title: str
    verdict: Literal["maintenue", "affaiblie", "rejetee"]
    objections: list[str]
    evidence_refs: list[str] = Field(default_factory=list)
    alternative: str = ""


class CounterOutput(BaseModel):
    challenges: list[Challenge]


class RepairStep(BaseModel):
    order: int
    action: str
    condition: str = ""
    tools: list[str] = Field(default_factory=list)
    safety_notes: list[str] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)


class ExtraParameter(BaseModel):
    parameter: str
    recording_conditions: str
    reason: str


class SynthesisOutput(BaseModel):
    technical_summary: str
    ranked_hypotheses: list[str]
    diagnostic_plan: list[RepairStep]
    conditional_solutions: list[str]
    post_repair_checks: list[str]
    uncertainties: list[str]
    extra_parameters_mx900: list[ExtraParameter] = Field(default_factory=list)
    client_summary: str


SCHEMAS = {
    "expert": ExpertOutput, "correlation": CorrelationOutput, "counter": CounterOutput, "synthesis": SynthesisOutput,
}


def json_schema(name: str) -> dict:
    return SCHEMAS[name].model_json_schema()


# ------------------------------------------------------------------ garde-fou
NUMERIC_SPEC_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s?(?:kpa|bar|mpa|psi|v|mv|ohm|Ω|nm|n·m|°c|ms|µs|us|a|ma|rpm|tr/min|g/s|%)\b", re.I)


def guard(obj: dict, allowed_urls: set[str], allowed_refs: set[str]) -> tuple[dict, list[str]]:
    """Retire URL non consultées et références inexistantes ; signale les valeurs non sourcées."""
    warnings: list[str] = []

    def walk(node, path=""):
        if isinstance(node, dict):
            has_sources = any(u in allowed_urls for u in (node.get("source_urls") or []))
            for k, v in list(node.items()):
                if k == "source_urls" and isinstance(v, list):
                    kept = [u for u in v if u in allowed_urls]
                    for u in v:
                        if u not in allowed_urls:
                            warnings.append(f"URL non consultée retirée ({path}) : {u}")
                    node[k] = kept
                elif k.endswith("_refs") and isinstance(v, list):
                    kept = [r for r in v if r in allowed_refs]
                    for r in v:
                        if r not in allowed_refs:
                            warnings.append(f"Référence de preuve inexistante retirée ({path}.{k}) : {r}")
                    node[k] = kept
                elif k == "dtc_or_finding_ref" and isinstance(v, str) and v not in allowed_refs:
                    warnings.append(f"Référence inexistante ({path}) : {v}")
                elif isinstance(v, str) and k in ("expected_result", "method", "action", "mechanism") and not has_sources:
                    if NUMERIC_SPEC_RE.search(v):
                        warnings.append(f"Valeur chiffrée sans source ({path}.{k}) : « {v[:120]} » — à vérifier")
                walk(v, f"{path}.{k}")
        elif isinstance(node, list):
            for i, x in enumerate(node):
                walk(x, f"{path}[{i}]")

    walk(obj)
    # Une hypothèse sans aucune preuve valide ne peut pas être au-dessus de « faible ».
    for h in obj.get("hypotheses", []) or []:
        if not h.get("supporting_refs") and h.get("confidence") in ("forte", "moderee"):
            h["confidence"] = "faible"
            warnings.append(f"Confiance abaissée (aucune preuve valide) : {h.get('title')}")
        if h.get("confidence") == "forte" and not h.get("source_urls"):
            h["confidence"] = "moderee"
            warnings.append(f"Confiance « forte » sans source compatible abaissée : {h.get('title')}")
    return obj, warnings
