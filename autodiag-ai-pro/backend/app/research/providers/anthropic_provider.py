"""Fournisseur Anthropic Claude (SDK officiel `anthropic`).

- Recherche : outil serveur `web_search_20260318` ; sources lues dans les blocs
  `web_search_tool_result` et les citations des blocs texte. Gestion de `pause_turn`.
- JSON : `output_config.format` (json_schema). Les sorties structurées étant incompatibles
  avec les citations, recherche et synthèse JSON sont deux appels distincts.
- Refus : `stop_reason == "refusal"` traité explicitement ; repli serveur activé
  (`fallbacks="default"`, bêta `server-side-fallback-2026-07-01`).
"""
from __future__ import annotations

import json
import os
from typing import Any

from app.research.base import LLMProvider, ProviderUnavailable, ResearchAnswer, SearchHit, Usage

# Tarifs indicatifs (USD / million de tokens) — configurables, à tenir à jour.
PRICE_IN = float(os.getenv("ANTHROPIC_PRICE_IN_PER_MTOK", "4.0"))
PRICE_OUT = float(os.getenv("ANTHROPIC_PRICE_OUT_PER_MTOK", "20.0"))
PRICE_SEARCH = float(os.getenv("ANTHROPIC_PRICE_PER_SEARCH", "0.01"))
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, api_key: str | None = None, model: str | None = None, effort: str | None = None):
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self.model = model or os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5")
        self.effort = effort or os.getenv("ANTHROPIC_EFFORT", "high")
        self._client = None

    def available(self) -> bool:
        return bool(self.api_key)

    def _c(self):
        if not self.available():
            raise ProviderUnavailable("ANTHROPIC_API_KEY absent")
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic(api_key=self.api_key)
        return self._client

    def _create(self, **kw) -> Any:
        return self._c().beta.messages.create(
            model=self.model, betas=[FALLBACK_BETA], fallbacks="default",
            output_config={**kw.pop("output_config", {}), "effort": self.effort}, **kw)

    def _usage(self, resp, searches: int = 0) -> Usage:
        u = getattr(resp, "usage", None)
        i = getattr(u, "input_tokens", 0) or 0
        o = getattr(u, "output_tokens", 0) or 0
        return Usage(self.name, i, o, searches, round(i / 1e6 * PRICE_IN + o / 1e6 * PRICE_OUT + searches * PRICE_SEARCH, 5))

    def web_research(self, question: str, lang: str, max_searches: int = 5) -> ResearchAnswer:
        import anthropic
        messages: list[dict] = [{"role": "user", "content": question}]
        tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": max_searches}]
        hits: list[SearchHit] = []
        texts: list[str] = []
        total = Usage(self.name)
        try:
            for _ in range(4):  # reprises pause_turn bornées
                resp = self._create(max_tokens=16000, tools=tools, messages=messages)
                if resp.stop_reason == "refusal":
                    raise ProviderUnavailable("Requête refusée par le modèle (stop_reason=refusal)")
                n_search = 0
                for block in resp.content:
                    btype = getattr(block, "type", "")
                    if btype == "web_search_tool_result":
                        content = getattr(block, "content", None)
                        if isinstance(content, list):  # succès = liste ; erreur = objet
                            n_search += 1
                            for r in content:
                                hits.append(SearchHit(url=r.url, title=r.title or r.url, snippet="",
                                                      provider=self.name, query=question[:200], lang=lang,
                                                      published=getattr(r, "page_age", None)))
                    elif btype == "text":
                        texts.append(block.text)
                        for c in getattr(block, "citations", None) or []:
                            url = getattr(c, "url", None)
                            if url:
                                hits.append(SearchHit(url=url, title=getattr(c, "title", "") or url,
                                                      snippet=getattr(c, "cited_text", "") or "",
                                                      provider=self.name, query=question[:200], lang=lang))
                u = self._usage(resp, n_search)
                total.input_tokens += u.input_tokens
                total.output_tokens += u.output_tokens
                total.searches += u.searches
                total.est_cost_usd += u.est_cost_usd
                if resp.stop_reason != "pause_turn":
                    break
                messages = [messages[0], {"role": "assistant", "content": resp.content}]
        except anthropic.APIStatusError as e:  # erreurs HTTP typées
            raise ProviderUnavailable(f"Anthropic HTTP {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderUnavailable("Anthropic injoignable") from e
        return ResearchAnswer(text="\n".join(texts), hits=hits, provider=self.name, usage=total.__dict__)

    def complete_json(self, system: str, user: str, schema: dict, schema_name: str) -> tuple[dict, Usage]:
        import anthropic
        try:
            resp = self._create(
                max_tokens=16000, system=system, messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            )
        except anthropic.APIStatusError as e:
            raise ProviderUnavailable(f"Anthropic HTTP {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderUnavailable("Anthropic injoignable") from e
        if resp.stop_reason == "refusal":
            raise ProviderUnavailable("Requête refusée par le modèle (stop_reason=refusal)")
        if resp.stop_reason == "max_tokens":
            raise ProviderUnavailable("Réponse tronquée (max_tokens)")
        text = next(b.text for b in resp.content if b.type == "text")
        return json.loads(text), self._usage(resp)
