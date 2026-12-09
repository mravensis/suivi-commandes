"""Mode mécanicien guidé : machine à états test → mesure → interprétation → étape suivante.

Les tests proviennent des hypothèses (déterministes ou IA, déjà passées au garde-fou). Une
mesure saisie est comparée UNIQUEMENT à une référence sourcée ou saisie par le technicien ;
sans référence, le résultat est « à interpréter » et l'hypothèse n'est ni confirmée ni écartée.
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from typing import Optional

CRITICAL_SYSTEMS = ("frein", "brake", "airbag", "srs", "direction", "steering", "haute tension", "hv ", "hybrid", "hybride", "inverter")
CRITICAL_NOTE = ("Système critique : appliquer STRICTEMENT la procédure constructeur (consignation haute tension, "
                 "EPI, habilitation, outils isolés, temps d'attente de décharge). L'application ne remplace pas cette procédure.")


@dataclass
class GuidedStep:
    id: str
    hypothesis_id: str
    hypothesis_title: str
    instruction: str
    tools: list[str] = field(default_factory=list)
    conditions: str = ""
    reference: Optional[dict] = None   # {"min":..,"max":..,"unit":..,"source_url":..} ou None
    safety_notes: list[str] = field(default_factory=list)
    status: str = "pending"           # pending | done | skipped
    measurement: Optional[dict] = None
    outcome: Optional[str] = None     # supports | contradicts | inconclusive
    photos: list[str] = field(default_factory=list)


@dataclass
class GuidedSession:
    id: str
    case_id: str
    steps: list[GuidedStep]
    hypothesis_state: dict[str, str] = field(default_factory=dict)   # id -> open|confirmed|ruled_out
    log: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def start_session(case_id: str, hypotheses: list[dict]) -> GuidedSession:
    steps = []
    for h in hypotheses:
        for t in h.get("discriminating_tests", []):
            notes = [CRITICAL_NOTE] if any(k in (t + h["title"]).lower() for k in CRITICAL_SYSTEMS) else []
            steps.append(GuidedStep(id=str(uuid.uuid4())[:8], hypothesis_id=h["id"], hypothesis_title=h["title"],
                                    instruction=t, safety_notes=notes))
    return GuidedSession(id=str(uuid.uuid4()), case_id=case_id, steps=steps,
                         hypothesis_state={h["id"]: "open" for h in hypotheses})


def record_measurement(s: GuidedSession, step_id: str, value: Optional[float], unit: str = "",
                       observation: str = "", reference: Optional[dict] = None,
                       technician_verdict: Optional[str] = None, photo: Optional[str] = None) -> GuidedStep:
    step = next(x for x in s.steps if x.id == step_id)
    if reference:
        step.reference = reference
    step.measurement = {"value": value, "unit": unit, "observation": observation}
    if photo:
        step.photos.append(photo)
    ref = step.reference
    if technician_verdict in ("supports", "contradicts", "inconclusive"):
        step.outcome = technician_verdict
        s.log.append(f"{step.instruction} → verdict technicien : {technician_verdict}")
    elif value is not None and ref and ref.get("unit", "").lower() == unit.lower() and (ref.get("min") is not None or ref.get("max") is not None):
        lo, hi = ref.get("min", float("-inf")), ref.get("max", float("inf"))
        in_spec = lo <= value <= hi
        # Une mesure HORS tolérance soutient l'hypothèse de défaut du composant testé.
        step.outcome = "contradicts" if in_spec else "supports"
        s.log.append(f"{step.instruction} : {value} {unit} {'dans' if in_spec else 'HORS'} tolérance [{lo};{hi}] "
                     f"(réf. {ref.get('source_url') or 'saisie technicien'})")
    else:
        step.outcome = "inconclusive"
        s.log.append(f"{step.instruction} : mesure {value} {unit} enregistrée — aucune référence sourcée, interprétation manuelle requise")
    step.status = "done"
    _update_hypotheses(s)
    return step


def _update_hypotheses(s: GuidedSession) -> None:
    for hid in s.hypothesis_state:
        outs = [x.outcome for x in s.steps if x.hypothesis_id == hid and x.status == "done"]
        if "supports" in outs and "contradicts" not in outs:
            s.hypothesis_state[hid] = "confirmed"
        elif outs and all(o == "contradicts" for o in outs):
            s.hypothesis_state[hid] = "ruled_out"
        else:
            s.hypothesis_state[hid] = "open"


def next_step(s: GuidedSession) -> Optional[GuidedStep]:
    """Adapte l'ordre : on saute les tests des hypothèses écartées, on finit celles qui se confirment."""
    confirmed = [h for h, st in s.hypothesis_state.items() if st == "confirmed"]
    for x in s.steps:
        if x.status == "pending" and x.hypothesis_id in confirmed:
            return x
    for x in s.steps:
        if x.status == "pending" and s.hypothesis_state.get(x.hypothesis_id) != "ruled_out":
            return x
    return None
