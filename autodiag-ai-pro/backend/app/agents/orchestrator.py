"""Orchestration des 8 agents.

1 Extraction (déterministe, parseurs)      5 Expertise électrique (IA)
2 Validation (déterministe)                 6 Corrélation (déterministe + IA)
3 Recherche documentaire (moteur Deep R.)   7 Contre-expertise (IA)
4 Expertise mécanique (IA)                  8 Synthèse / plan de réparation (IA, sinon déterministe)

Les agents IA partagent un même modèle avec des instructions distinctes. Leur accord n'est
jamais compté comme preuve : la confiance finale dépend des preuves déterministes et des
sources. L'état est sauvegardé après chaque étape (reprise possible).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from pydantic import ValidationError

from app.agents.schemas import SCHEMAS, guard, json_schema
from app.analysis.findings import analyse_document, compare_params
from app.analysis.root_cause import build_graph, dtc_card, hypotheses_for_dtc
from app.research.base import LLMProvider, ProviderUnavailable
from app.research.engine import DeepResearchEngine, ResearchTopic
from app.schemas.models import Finding, ParsedDocument
from app.security.privacy import scrub
from app.services.vehicle_profile import build_profile, vehicle_context
from app.validation.validator import cross_document_repeated_values, validate_document

PROMPTS = Path(__file__).parent / "prompts"
Progress = Callable[[str, float], None]

MODE_AGENTS = {
    "rapide": ["synthesis"],
    "approfondi": ["mechanical", "electrical", "correlation", "synthesis"],
    "expertise_max": ["mechanical", "electrical", "correlation", "counter", "synthesis"],
}


def prompt(name: str) -> str:
    return (PROMPTS / "_common.md").read_text() + "\n\n" + (PROMPTS / f"{name}.md").read_text()


@dataclass
class CaseState:
    case_id: str
    mode: str
    stages_done: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    cost_usd: float = 0.0

    def save(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{self.case_id}.json").write_text(json.dumps(self.__dict__, default=str, ensure_ascii=False))

    @classmethod
    def load(cls, directory: Path, case_id: str) -> Optional["CaseState"]:
        p = directory / f"{case_id}.json"
        return cls(**json.loads(p.read_text())) if p.exists() else None


class Orchestrator:
    def __init__(self, research: Optional[DeepResearchEngine], llm: Optional[LLMProvider],
                 state_dir: str = ".cache/cases"):
        self.research = research
        self.llm = llm if (llm and llm.available()) else None
        self.state_dir = Path(state_dir)

    # ---------------------------------------------------------------- pipeline
    def run(self, case_id: str, docs: list[ParsedDocument], mode: str = "approfondi",
            progress: Optional[Progress] = None, resume: bool = True) -> dict:
        prog = progress or (lambda msg, frac: None)
        st = (CaseState.load(self.state_dir, case_id) if resume else None) or CaseState(case_id, mode)
        if st.mode != mode:
            st = CaseState(case_id, mode)

        # Agent 1 + 2 : extraction déjà faite (docs) → validation
        prog("Agent 2 — validation des paramètres", 0.05)
        for d in docs:
            validate_document(d)
        st.data["repeated_values_across_vehicles"] = cross_document_repeated_values(docs)

        # Constats déterministes + fiche véhicule
        prog("Analyse déterministe", 0.10)
        findings: list[Finding] = []
        for d in docs:
            findings += analyse_document(d)
        profile = build_profile(docs)
        dtcs = [x for d in docs for x in d.dtcs]
        params = [p for d in docs for p in d.all_parameters()]
        st.data["profile"] = profile
        st.data["findings"] = [f.model_dump(mode="json") for f in findings]
        st.data["dtc_cards"] = [dtc_card(x) for x in dtcs]
        st.data["graph"] = build_graph(dtcs, findings)
        det_hyps = []
        for x in dtcs:
            ff_params = [p for d in docs for ff in d.freeze_frames if ff.dtc_original == x.original for p in ff.parameters]
            det_hyps += hypotheses_for_dtc(x, ff_params or params)
        st.data["deterministic_hypotheses"] = [h.model_dump(mode="json") for h in det_hyps]
        st.data["processing_status"] = {
            "parameters": {p.uid: p.processing_status for p in params},
            "dtcs": {x.uid: x.processing_status for x in dtcs},
        }
        live = [d for d in docs if d.live_data]
        ffs = [d for d in docs if d.freeze_frames]
        if live and ffs:
            st.data["freeze_vs_live"] = compare_params(ffs[0].freeze_frames[0].parameters, live[0].live_data)
        st.save(self.state_dir)

        # Agent 3 : recherche documentaire
        v = vehicle_context(profile)
        if "research" not in st.stages_done:
            reports = []
            topics = [ResearchTopic(id=x.uid, kind="dtc", subject=f"{x.base_code or x.original} {x.description_report or ''}".strip(),
                                    keywords=[x.base_code or x.original]) for x in dtcs]
            for f in findings:
                if f.severity in ("important", "critique"):
                    topics.append(ResearchTopic(id=f.id, kind="finding", subject=f.title, keywords=[f.family or ""]))
            if not topics:
                topics.append(ResearchTopic(id="profile", kind="vehicle_profile",
                                            subject=f"{v.engine_code or ''} fiche technique cylindrée puissance génération"))
            for i, t in enumerate(topics):
                prog(f"Agent 3 — recherche : {t.subject}", 0.15 + 0.35 * i / max(len(topics), 1))
                if self.research is None:
                    reports.append({"topic": t.__dict__, "limitations": ["Moteur de recherche non configuré"], "sources": [], "queries": []})
                    continue
                r = self.research.run(t, v, mode)
                st.cost_usd += r.cost_usd
                reports.append(r.to_dict())
            st.data["research"] = reports
            st.stages_done.append("research")
            st.save(self.state_dir)

        allowed_urls = {s["url"] for r in st.data["research"] for s in r.get("sources", [])}
        allowed_refs = {p.uid for p in params} | {x.uid for x in dtcs} | {f.id for f in findings}
        context = self._context(st, docs)

        # Agents IA
        st.data.setdefault("agents", {})
        if self.llm is None:
            st.data["ai_status"] = "unavailable"
            st.warnings.append("Aucun fournisseur IA configuré : seules les analyses déterministes sont présentées.")
            st.data["agents"]["synthesis"] = deterministic_synthesis(st.data)
        else:
            st.data["ai_status"] = "ok"
            plan = MODE_AGENTS[mode]
            for i, agent in enumerate(plan):
                if f"agent:{agent}" in st.stages_done:
                    continue
                prog(f"Agent IA — {agent}", 0.55 + 0.4 * i / len(plan))
                try:
                    out = self._call(agent, context, st)
                    out, warns = guard(out, allowed_urls, allowed_refs)
                    st.warnings += [f"[{agent}] {w}" for w in warns]
                    st.data["agents"][agent] = out
                    st.stages_done.append(f"agent:{agent}")
                except (ProviderUnavailable, ValidationError, json.JSONDecodeError) as e:
                    st.warnings.append(f"[{agent}] échec : {e}. Étape non produite (aucun résultat simulé).")
                st.save(self.state_dir)
            if "synthesis" not in st.data["agents"]:
                st.data["agents"]["synthesis"] = deterministic_synthesis(st.data)
        prog("Terminé", 1.0)
        st.data["mode"] = mode
        st.data["warnings"] = st.warnings
        st.data["cost_usd"] = round(st.cost_usd, 4)
        st.save(self.state_dir)
        return st.data

    # ----------------------------------------------------------------- helpers
    def _context(self, st: CaseState, docs: list[ParsedDocument]) -> str:
        """Contexte anonymisé et compact transmis aux agents IA."""
        usable = []
        for d in docs:
            for p in d.all_parameters():
                usable.append({"uid": p.uid, "name": p.original_name, "value": p.raw_value, "unit": p.raw_unit,
                               "status": p.status.value if p.status else None, "family": p.family})
        ctx = {
            "vehicle": {k: v.get("value") for k, v in st.data["profile"]["fields"].items() if v.get("value") is not None
                        and k not in ("odometer_km",)},
            "dtcs": st.data["dtc_cards"],
            "findings": st.data["findings"],
            "relation_graph": st.data["graph"],
            "deterministic_hypotheses": st.data["deterministic_hypotheses"],
            "parameters": usable,
            "sources_consulted": [{"url": s["url"], "title": s["title"], "class": s["source_class"],
                                   "compatibility": s["vehicle_compatibility"], "snippet": s.get("snippet", "")}
                                  for r in st.data["research"] for s in r.get("sources", [])][:60],
            "research_limitations": sorted({l for r in st.data["research"] for l in r.get("limitations", [])}),
        }
        return scrub(json.dumps(ctx, ensure_ascii=False))

    def _call(self, agent: str, context: str, st: CaseState) -> dict:
        names = {"mechanical": ("agent4_mechanical", "expert"), "electrical": ("agent5_electrical", "expert"),
                 "correlation": ("agent6_correlation", "correlation"), "counter": ("agent7_counter", "counter"),
                 "synthesis": ("agent8_synthesis", "synthesis")}
        pname, schema_name = names[agent]
        user = "DONNÉES DU DOSSIER (JSON) :\n" + context
        if agent in ("counter", "synthesis"):
            prev = {k: v for k, v in st.data["agents"].items() if k != "synthesis"}
            user += "\n\nSORTIES DES AUTRES AGENTS (à vérifier, pas des preuves) :\n" + json.dumps(prev, ensure_ascii=False)
        raw, usage = self.llm.complete_json(prompt(pname), user, json_schema(schema_name), schema_name)
        st.cost_usd += usage.est_cost_usd
        return SCHEMAS[schema_name].model_validate(raw).model_dump()


def deterministic_synthesis(data: dict) -> dict:
    """Synthèse sans IA : uniquement règles et données (étiquetée comme telle)."""
    hyps = data.get("deterministic_hypotheses", [])
    steps = []
    order = 1
    for h in hyps:
        for t in h.get("discriminating_tests", [])[:2]:
            steps.append({"order": order, "action": t, "condition": f"Pour évaluer : {h['title']}", "tools": [],
                          "safety_notes": [], "source_urls": []})
            order += 1
    return {
        "origin": "deterministic",
        "technical_summary": " ; ".join(f["title"] + " — " + f["interpretation"] for f in data.get("findings", [])
                                       if f["severity"] in ("attention", "important", "critique")) or "Aucun constat significatif.",
        "ranked_hypotheses": [f"{h['title']} ({h['confidence']})" for h in hyps],
        "diagnostic_plan": steps,
        "conditional_solutions": [f"Si {c} → traiter : {h['title']}" for h in hyps for c in h.get("confirmation_conditions", [])],
        "post_repair_checks": ["Effacer les DTC, réaliser un cycle de conduite complet et relire DTC, Freeze Frame et corrections de richesse",
                               "Ne pas considérer la disparition immédiate d'un DTC après effacement comme une preuve de réparation"],
        "uncertainties": sorted({m for h in hyps for m in h.get("missing_data", [])}),
        "extra_parameters_mx900": [],
        "client_summary": "Analyse automatique des données de diagnostic. Des contrôles complémentaires sont nécessaires avant toute réparation.",
    }
