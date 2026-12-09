"""Assistant conversationnel : contexte du dossier + nouvelle recherche si nécessaire."""
from __future__ import annotations

import json
import re
from typing import Optional

from app.agents.orchestrator import prompt
from app.research.base import LLMProvider, ProviderUnavailable
from app.research.engine import DeepResearchEngine, ResearchTopic, VehicleContext
from app.security.privacy import scrub, wrap_untrusted

NEEDS_RESEARCH_RE = re.compile(r"valeur|spécification|specification|couple|tsb|rappel|procédure|brochage|référence|"
                               r"tolérance|norme|pression .* (normale|attendue)|combien|quelle est", re.I)

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "hypotheses_update": {"type": "array", "items": {"type": "object", "properties": {
            "hypothesis": {"type": "string"}, "change": {"type": "string", "enum": ["renforcee", "affaiblie", "ecartee", "inchangee"]},
            "reason": {"type": "string"}}, "required": ["hypothesis", "change", "reason"], "additionalProperties": False}},
        "recommended_mx900_parameters": {"type": "array", "items": {"type": "string"}},
        "source_urls": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["answer", "hypotheses_update", "recommended_mx900_parameters", "source_urls"],
    "additionalProperties": False,
}


def ask(question: str, case_summary: dict, history: list[dict], llm: Optional[LLMProvider],
        research: Optional[DeepResearchEngine], vehicle: VehicleContext, mode: str = "rapide") -> dict:
    if llm is None or not llm.available():
        return {"answer": None, "error": "Aucun fournisseur IA configuré : l'assistant est indisponible (aucune réponse simulée)."}
    sources = []
    if research is not None and NEEDS_RESEARCH_RE.search(question):
        rep = research.run(ResearchTopic(id="chat", kind="question", subject=scrub(question)[:200]), vehicle, mode)
        sources = [s.model_dump(mode="json") for s in rep.sources]
    allowed = {s["url"] for s in sources} | {s["url"] for r in case_summary.get("research", []) for s in r.get("sources", [])}
    user = ("DOSSIER (JSON) :\n" + scrub(json.dumps({k: case_summary.get(k) for k in
            ("profile", "findings", "dtc_cards", "deterministic_hypotheses", "agents")}, ensure_ascii=False, default=str))[:150000]
            + "\n\nSOURCES CONSULTÉES POUR CETTE QUESTION :\n" + wrap_untrusted("web", json.dumps(sources, ensure_ascii=False)[:20000])
            + "\n\nHISTORIQUE :\n" + json.dumps(history[-10:], ensure_ascii=False)
            + "\n\nQUESTION DU TECHNICIEN :\n" + scrub(question))
    try:
        out, usage = llm.complete_json(prompt("assistant_chat"), user, ANSWER_SCHEMA, "assistant_answer")
    except ProviderUnavailable as e:
        return {"answer": None, "error": str(e)}
    removed = [u for u in out.get("source_urls", []) if u not in allowed]
    out["source_urls"] = [u for u in out.get("source_urls", []) if u in allowed]
    out["warnings"] = [f"URL non consultée retirée : {u}" for u in removed]
    out["sources"] = sources
    out["cost_usd"] = usage.est_cost_usd
    return out
