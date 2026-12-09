"""Fournisseur Google Gemini (SDK officiel `google-genai`), ancrage Google Search.

Sources = `candidates[0].grounding_metadata.grounding_chunks[].web.{uri,title}`.
Les URI d'ancrage Gemini peuvent être des redirections : elles sont conservées telles quelles
et marquées comme telles. Modèle configurable (GEMINI_MODEL).
"""
from __future__ import annotations

import json
import os

from app.research.base import LLMProvider, ProviderUnavailable, ResearchAnswer, SearchHit, Usage


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY")
        self.model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        self._client = None

    def available(self) -> bool:
        return bool(self.api_key)

    def _c(self):
        if not self.available():
            raise ProviderUnavailable("GEMINI_API_KEY absent")
        if self._client is None:
            from google import genai
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def web_research(self, question: str, lang: str, max_searches: int = 5) -> ResearchAnswer:
        from google.genai import errors, types
        try:
            resp = self._c().models.generate_content(
                model=self.model, contents=question,
                config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())]),
            )
        except errors.APIError as e:
            raise ProviderUnavailable(f"Gemini : {e.code}") from e
        hits = []
        cand = (resp.candidates or [None])[0]
        gm = getattr(cand, "grounding_metadata", None)
        for ch in (getattr(gm, "grounding_chunks", None) or []):
            web = getattr(ch, "web", None)
            if web and web.uri:
                hits.append(SearchHit(url=web.uri, title=web.title or web.uri, snippet="(URI d'ancrage Gemini)",
                                      provider=self.name, query=question[:200], lang=lang))
        return ResearchAnswer(text=resp.text or "", hits=hits, provider=self.name)

    def complete_json(self, system: str, user: str, schema: dict, schema_name: str) -> tuple[dict, Usage]:
        from google.genai import errors, types
        try:
            resp = self._c().models.generate_content(
                model=self.model, contents=user,
                config=types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json",
                                                   response_json_schema=schema),
            )
        except errors.APIError as e:
            raise ProviderUnavailable(f"Gemini : {e.code}") from e
        return json.loads(resp.text), Usage(self.name)
