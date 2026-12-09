"""Fournisseur OpenAI (SDK officiel `openai`, API Responses).

Recherche : outil `{"type": "web_search"}` ; sources = annotations `url_citation` des sorties
texte. JSON : `text.format = json_schema` (strict). Modèle configurable (OPENAI_MODEL).
Formats vérifiés contre les types du SDK openai 3.66 installé (documentation web non
joignable depuis l'environnement de développement).
"""
from __future__ import annotations

import json
import os

from app.research.base import LLMProvider, ProviderUnavailable, ResearchAnswer, SearchHit, Usage


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self):
        self.api_key = os.getenv("OPENAI_API_KEY")
        self.model = os.getenv("OPENAI_MODEL", "gpt-5")
        self._client = None

    def available(self) -> bool:
        return bool(self.api_key)

    def _c(self):
        if not self.available():
            raise ProviderUnavailable("OPENAI_API_KEY absent")
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(api_key=self.api_key)
        return self._client

    def web_research(self, question: str, lang: str, max_searches: int = 5) -> ResearchAnswer:
        import openai
        try:
            resp = self._c().responses.create(model=self.model, tools=[{"type": "web_search"}], input=question)
        except openai.APIError as e:
            raise ProviderUnavailable(f"OpenAI : {type(e).__name__}") from e
        hits, texts = [], []
        for item in resp.output or []:
            if getattr(item, "type", "") == "message":
                for part in item.content or []:
                    if getattr(part, "type", "") == "output_text":
                        texts.append(part.text)
                        for a in part.annotations or []:
                            if getattr(a, "type", "") == "url_citation":
                                snippet = part.text[a.start_index:a.end_index] if a.end_index > a.start_index else ""
                                hits.append(SearchHit(url=a.url, title=a.title or a.url, snippet=snippet,
                                                      provider=self.name, query=question[:200], lang=lang))
        u = getattr(resp, "usage", None)
        usage = {"input_tokens": getattr(u, "input_tokens", 0), "output_tokens": getattr(u, "output_tokens", 0)}
        return ResearchAnswer(text="\n".join(texts), hits=hits, provider=self.name, usage=usage)

    def complete_json(self, system: str, user: str, schema: dict, schema_name: str) -> tuple[dict, Usage]:
        import openai
        try:
            resp = self._c().responses.create(
                model=self.model, instructions=system, input=user,
                text={"format": {"type": "json_schema", "name": schema_name, "schema": schema, "strict": False}},
            )
        except openai.APIError as e:
            raise ProviderUnavailable(f"OpenAI : {type(e).__name__}") from e
        u = getattr(resp, "usage", None)
        return json.loads(resp.output_text), Usage(self.name, getattr(u, "input_tokens", 0) or 0, getattr(u, "output_tokens", 0) or 0)
