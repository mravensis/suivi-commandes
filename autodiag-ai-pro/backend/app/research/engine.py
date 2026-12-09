"""Agent 3 — Moteur Deep Research itératif.

Cycles : initial → causes → valeurs constructeur → procédures → cas similaires →
preuves contradictoires → (vérification de compatibilité + synthèse côté orchestrateur).

Garanties :
- Requêtes anonymisées (aucun VIN, plaque, nom, n° de série).
- Cache disque + déduplication des requêtes ; budget de requêtes et de coût par mode.
- Arrêt anticipé quand les preuves sont suffisantes (sauf Expertise MAX qui va au bout).
- Aucun résultat inventé : si aucun fournisseur n'est disponible, le rapport le dit.
- Chaque source est classée (OEM, TSB, rappel, équipementier, forum...) et sa compatibilité
  avec le véhicule est évaluée sur des critères explicites (code moteur, modèle, génération).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from app.research.base import LLMProvider, PageFetcher, ProviderUnavailable, SearchHit, SearchProvider
from app.schemas.models import SourceCitation
from app.security.privacy import neutralize_untrusted, scrub

MODES = {
    # mode: (cycles, requêtes max, coût max USD, langues, recherche LLM)
    "rapide": (["initial", "causes"], 8, 0.50, ["fr", "en"], False),
    "approfondi": (["initial", "causes", "values", "procedures", "cases"], 24, 2.00, ["fr", "en", "de"], True),
    "expertise_max": (["initial", "causes", "values", "procedures", "cases", "contradictions", "compatibility"],
                      60, 6.00, ["fr", "en", "de", "es", "ja"], True),
}

SOURCE_CLASSES: list[tuple[str, list[str]]] = [
    ("oem", ["toyota-tech.eu", "techinfo.toyota.com", "toyota.com", "toyota.eu", "toyota-europe.com", "lexus.com",
             "nissan-techinfo", "service.gm.com", "motorcraftservice.com", "erwin.volkswagen", "bmwtechinfo",
             "startekinfo", "hondaweb", "mazdaserviceinfo", "public.servicebox.peugeot", "renault.fr/dialogys"]),
    ("recall", ["nhtsa.gov/recalls", "rappel.conso.gouv.fr", "kba.de", "recalls.gov", "mlit.go.jp"]),
    ("tsb", ["nhtsa.gov", "static.nhtsa.gov", "tsbsearch", "/tsb"]),
    ("supplier", ["denso", "bosch", "ngk", "ntk", "delphi", "continental", "valeo", "hella", "aisin", "mahle",
                  "pierburg", "garrett", "febi", "sensata", "standardbrand", "walkerproducts"]),
    ("workshop_manual", ["autodata", "alldata", "haynespro", "identifix", "workshopdata", "mitchell1", "prodemand"]),
    ("pro_db", ["obd-codes.com", "engine-codes.com", "autocodes.com", "repairpal.com", "fixdapp", "obdii.com",
                "picoauto.com", "scannerdanner", "aa1car.com", "autoserviceprofessional", "motor.com",
                "iatn.net", "diagnose.de", "kfz-tech.de", "ouest-diag", "autotechlabs"]),
    ("forum", ["forum", "toyotanation", "priuschat", "clubhybrid", "corollaforum", "hiluxclub", "4x4community",
               "reddit.com", "ih8mud", "forum-auto", "caradisiac", "motor-talk.de", "pickuptrucktalk", "2carpros"]),
    ("video", ["youtube.com", "youtu.be"]),
]
SEARCH_COST_USD = float(os.getenv("SEARCH_COST_PER_QUERY_USD", "0.008"))
CLASS_RANK = {"oem": 0, "workshop_manual": 1, "tsb": 2, "recall": 3, "supplier": 4, "pro_db": 5, "forum": 7, "video": 8, "other": 6}


@dataclass
class VehicleContext:
    make: Optional[str] = None
    model: Optional[str] = None
    generation: Optional[str] = None
    period: Optional[str] = None
    engine_code: Optional[str] = None
    model_code: Optional[str] = None
    fuel: Optional[str] = None
    transmission: Optional[str] = None

    def label(self) -> str:
        return " ".join(x for x in (self.make, self.model, self.period or "", self.engine_code or "") if x).strip()

    def engine_variants(self) -> list[str]:
        if not self.engine_code:
            return []
        e = self.engine_code.upper()
        compact = e.replace("-", "")
        return list({e, compact})


@dataclass
class ResearchTopic:
    id: str
    kind: str                  # dtc | finding | component | vehicle_profile | question
    subject: str               # ex. "P0172 System too rich bank 1"
    keywords: list[str] = field(default_factory=list)


@dataclass
class QueryRecord:
    cycle: str
    query: str
    lang: str
    provider: str
    status: str                # ok | cached | error | skipped_budget | unavailable
    n_results: int = 0
    error: Optional[str] = None


@dataclass
class ResearchReport:
    topic: ResearchTopic
    mode: str
    queries: list[QueryRecord] = field(default_factory=list)
    sources: list[SourceCitation] = field(default_factory=list)
    llm_notes: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    stopped_early: bool = False

    def to_dict(self) -> dict:
        return {
            "topic": asdict(self.topic), "mode": self.mode,
            "queries": [asdict(q) for q in self.queries],
            "sources": [s.model_dump(mode="json") for s in self.sources],
            "llm_notes": self.llm_notes, "limitations": list(dict.fromkeys(self.limitations)),
            "cost_usd": round(self.cost_usd, 4), "stopped_early": self.stopped_early,
        }


TEMPLATES = {
    "initial": {
        "fr": "{subject} {vehicle}",
        "en": "{subject} {vehicle}",
        "de": "{subject} {vehicle} Fehler",
        "es": "{subject} {vehicle} avería",
        "ja": "{subject} {vehicle} 故障",
    },
    "causes": {
        "fr": "{subject} {engine} causes diagnostic",
        "en": "{subject} {engine} causes diagnosis",
        "de": "{subject} {engine} Ursache Diagnose",
        "es": "{subject} {engine} causas diagnóstico",
        "ja": "{subject} {engine} 原因",
    },
    "values": {
        "fr": "{engine} valeurs spécifications constructeur {keywords}",
        "en": "{engine} specification values {keywords} repair manual",
        "de": "{engine} Sollwerte {keywords}",
        "es": "{engine} valores especificación {keywords}",
        "ja": "{engine} 規定値 {keywords}",
    },
    "procedures": {
        "fr": "{subject} {make} procédure de diagnostic {engine}",
        "en": "{subject} {make} diagnostic procedure {engine} TSB",
        "de": "{subject} {make} Prüfablauf {engine}",
        "es": "{subject} {make} procedimiento diagnóstico {engine}",
        "ja": "{subject} {make} 診断手順",
    },
    "cases": {
        "fr": "{subject} {model} {engine} résolu",
        "en": "{subject} {model} {engine} fixed solved",
        "de": "{subject} {model} {engine} gelöst",
        "es": "{subject} {model} {engine} solucionado",
        "ja": "{subject} {model} 解決",
    },
    "contradictions": {
        "fr": "{subject} {engine} fausse alerte faux diagnostic",
        "en": "{subject} {engine} misdiagnosis not the cause",
        "de": "{subject} {engine} Fehldiagnose",
        "es": "{subject} {engine} diagnóstico erróneo",
        "ja": "{subject} {engine} 誤診",
    },
    "compatibility": {
        "fr": "{model} {engine} {period} génération différences",
        "en": "{model} {engine} {period} generation differences",
        "de": "{model} {engine} {period} Baureihe",
        "es": "{model} {engine} {period} generación",
        "ja": "{model} {engine} 型式",
    },
}


def classify_source(url: str) -> str:
    u = url.lower()
    for cls, needles in SOURCE_CLASSES:
        if any(n in u for n in needles):
            return cls
    return "other"


def compatibility(hit: SearchHit, v: VehicleContext) -> str:
    """exact (modèle + code moteur), same_engine, same_family (modèle seul), generic, unknown."""
    text = f"{hit.title} {hit.snippet} {hit.url}".upper()
    text_c = text.replace("-", "")
    eng = any(e.replace("-", "") in text_c for e in v.engine_variants()) if v.engine_code else False
    mdl = bool(v.model) and v.model.upper().split()[0] in text
    code = bool(v.model_code) and v.model_code.upper() in text
    if (eng and mdl) or code:
        return "exact"
    if eng:
        return "same_engine"
    if mdl:
        return "same_family"
    if v.make and v.make.upper() in text:
        return "generic"
    return "unknown"


class ResearchCache:
    def __init__(self, directory: Optional[str] = None, ttl_days: int = 30):
        self.dir = Path(directory or os.getenv("RESEARCH_CACHE_DIR", ".cache/research"))
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ttl = ttl_days * 86400

    def _path(self, key: str) -> Path:
        return self.dir / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    def get(self, key: str) -> Optional[list[dict]]:
        p = self._path(key)
        if not p.exists() or time.time() - p.stat().st_mtime > self.ttl:
            return None
        return json.loads(p.read_text())

    def put(self, key: str, hits: list[SearchHit]) -> None:
        data = [{**asdict(h), "retrieved_at": h.retrieved_at.isoformat()} for h in hits]
        self._path(key).write_text(json.dumps(data))


class DeepResearchEngine:
    def __init__(self, search_providers: list[SearchProvider], llm_providers: list[LLMProvider],
                 fetcher: Optional[PageFetcher] = None, cache: Optional[ResearchCache] = None,
                 max_cost_usd: Optional[float] = None):
        self.search_providers = [p for p in search_providers if p.available()]
        self.llm_providers = [p for p in llm_providers if p.available()]
        self.fetcher = fetcher if fetcher and fetcher.available() else None
        self.cache = cache or ResearchCache()
        self.max_cost_usd = max_cost_usd
        self._seen_queries: set[str] = set()

    # ----------------------------------------------------------- planification
    def plan(self, topic: ResearchTopic, v: VehicleContext, mode: str) -> list[tuple[str, str, str]]:
        cycles, _, _, langs, _ = MODES[mode]
        fields = {
            "subject": topic.subject, "vehicle": v.label(), "engine": v.engine_code or v.label(),
            "make": v.make or "", "model": v.model or "", "period": v.period or "",
            "keywords": " ".join(topic.keywords[:4]),
        }
        out = []
        for cycle in cycles:
            for lang in langs:
                q = re.sub(r"\s+", " ", TEMPLATES[cycle][lang].format(**fields)).strip()
                out.append((cycle, lang, scrub(q)))
        return out

    # --------------------------------------------------------------- exécution
    def run(self, topic: ResearchTopic, v: VehicleContext, mode: str = "approfondi",
            progress=None) -> ResearchReport:
        if mode not in MODES:
            raise ValueError(f"Mode inconnu : {mode}")
        cycles, max_queries, max_cost, _, use_llm = MODES[mode]
        max_cost = min(max_cost, self.max_cost_usd) if self.max_cost_usd else max_cost
        rep = ResearchReport(topic=topic, mode=mode)
        if not self.search_providers and not self.llm_providers:
            rep.limitations.append("Aucun fournisseur de recherche configuré (clés API absentes) : aucune recherche "
                                   "Internet n'a été effectuée. Aucun résultat n'est simulé.")
            return rep
        hits: dict[str, SearchHit] = {}
        plan = self.plan(topic, v, mode)
        n_exec = 0
        for i, (cycle, lang, query) in enumerate(plan):
            if progress:
                progress(f"Recherche {cycle} [{lang}]", i / max(len(plan), 1))
            key = query.lower()
            if key in self._seen_queries:
                continue
            self._seen_queries.add(key)
            if n_exec >= max_queries or rep.cost_usd >= max_cost:
                rep.queries.append(QueryRecord(cycle, query, lang, "-", "skipped_budget"))
                continue
            for prov in self.search_providers:  # bascule vers le suivant en cas d'échec
                cache_key = f"{prov.name}|{lang}|{query}"
                cached = self.cache.get(cache_key)
                if cached is not None:
                    for h in cached:
                        h["retrieved_at"] = datetime.fromisoformat(h["retrieved_at"])
                        hits.setdefault(h["url"], SearchHit(**h))
                    rep.queries.append(QueryRecord(cycle, query, lang, prov.name, "cached", len(cached)))
                    break
                try:
                    res = prov.search(query, lang)
                except ProviderUnavailable as e:
                    rep.queries.append(QueryRecord(cycle, query, lang, prov.name, "error", error=str(e)))
                    rep.limitations.append(f"{prov.name} indisponible : {e}")
                    continue
                n_exec += 1
                rep.cost_usd += SEARCH_COST_USD
                for h in res:
                    h.snippet, h.injection_flagged = neutralize_untrusted(h.snippet, 800)
                    hits.setdefault(h.url, h)
                self.cache.put(cache_key, res)
                rep.queries.append(QueryRecord(cycle, query, lang, prov.name, "ok", len(res)))
                break
            if mode != "expertise_max" and self._sufficient(hits, v):
                rep.stopped_early = True
                break
        # Recherche web via LLM (une question synthétique par cycle clé)
        if use_llm and self.llm_providers and rep.cost_usd < max_cost:
            llm = self.llm_providers[0]
            question = scrub(
                f"Recherche documentaire automobile. Véhicule : {v.label()} (code modèle {v.model_code or 'inconnu'}). "
                f"Sujet : {topic.subject}. Trouve la documentation constructeur, bulletins techniques (TSB), rappels, "
                "documentation équipementier et cas résolus spécifiques à ce moteur/génération. Cite précisément "
                "chaque source. Signale toute incompatibilité de génération ou de moteur. N'invente aucune valeur.")
            try:
                ans = llm.web_research(question, "fr", max_searches=5 if mode == "approfondi" else 10)
                rep.cost_usd += float(ans.usage.get("est_cost_usd", 0) or 0)
                for h in ans.hits:
                    h.snippet, h.injection_flagged = neutralize_untrusted(h.snippet, 800)
                    hits.setdefault(h.url, h)
                rep.llm_notes.append(neutralize_untrusted(ans.text, 6000)[0])
                rep.queries.append(QueryRecord("llm_web", question[:300], "fr", llm.name, "ok", len(ans.hits)))
            except ProviderUnavailable as e:
                rep.queries.append(QueryRecord("llm_web", question[:300], "fr", llm.name, "error", error=str(e)))
                rep.limitations.append(f"{llm.name} indisponible : {e}")
        rep.sources = self._rank(hits, v)
        if not rep.sources:
            rep.limitations.append("Aucune source trouvée pour ce sujet.")
        elif not any(s.vehicle_compatibility in ("exact", "same_engine") for s in rep.sources):
            rep.limitations.append("Aucune source spécifique au moteur/modèle : conclusions à considérer comme génériques.")
        if not any(s.source_class in ("oem", "workshop_manual", "tsb") for s in rep.sources):
            rep.limitations.append("Aucune documentation constructeur/atelier trouvée : les valeurs de référence "
                                   "restent à obtenir via un accès autorisé (TIS constructeur, Autodata, HaynesPro...).")
        return rep

    def _sufficient(self, hits: dict[str, SearchHit], v: VehicleContext) -> bool:
        good = [h for h in hits.values() if compatibility(h, v) in ("exact", "same_engine")
                and classify_source(h.url) in ("oem", "workshop_manual", "tsb", "supplier", "pro_db")]
        return len({urlparse(h.url).netloc for h in good}) >= 3

    @staticmethod
    def _rank(hits: dict[str, SearchHit], v: VehicleContext) -> list[SourceCitation]:
        out = []
        for h in hits.values():
            cls = classify_source(h.url)
            comp = compatibility(h, v)
            relevance = "high" if comp in ("exact", "same_engine") and CLASS_RANK[cls] <= 5 else \
                "medium" if comp in ("exact", "same_engine", "same_family") else "low"
            out.append(SourceCitation(
                url=h.url, title=h.title[:300], provider=h.provider, retrieved_at=h.retrieved_at,
                snippet=(h.snippet or "")[:600] + (" [contenu suspect neutralisé]" if h.injection_flagged else ""),
                relevance=relevance, source_class=cls, vehicle_compatibility=comp,
            ))
        order = {"high": 0, "medium": 1, "low": 2}
        out.sort(key=lambda s: (order[s.relevance], CLASS_RANK.get(s.source_class, 6)))
        return out


def build_default_engine() -> DeepResearchEngine:
    from app.research.providers.anthropic_provider import AnthropicProvider
    from app.research.providers.gemini_provider import GeminiProvider
    from app.research.providers.openai_provider import OpenAIProvider
    from app.research.providers.search_providers import BraveProvider, FirecrawlFetcher, TavilyProvider
    order = [p.strip() for p in os.getenv("LLM_PROVIDER_ORDER", "anthropic,openai,gemini").split(",")]
    llm_map = {"anthropic": AnthropicProvider, "openai": OpenAIProvider, "gemini": GeminiProvider}
    s_order = [p.strip() for p in os.getenv("SEARCH_PROVIDER_ORDER", "tavily,brave").split(",")]
    s_map = {"tavily": TavilyProvider, "brave": BraveProvider}
    return DeepResearchEngine(
        search_providers=[s_map[n]() for n in s_order if n in s_map],
        llm_providers=[llm_map[n]() for n in order if n in llm_map],
        fetcher=FirecrawlFetcher(),
        max_cost_usd=float(os.getenv("RESEARCH_MAX_COST_USD", "0") or 0) or None,
    )
