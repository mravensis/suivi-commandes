"""Moteurs de recherche bruts : Tavily (SDK), Brave (REST), Firecrawl (SDK, récupération de pages).

Firecrawl n'est utilisé que pour des contenus accessibles légalement : aucun contournement
d'authentification, de paywall ou de robots. Les domaines sous abonnement (Autodata, ALLDATA,
HaynesPro, Identifix) passent exclusivement par des connecteurs autorisés (app.research.connectors).
"""
from __future__ import annotations

import os
from typing import Optional

import httpx

from app.research.base import PageFetcher, ProviderUnavailable, SearchHit, SearchProvider

BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
SUBSCRIPTION_DOMAINS = ("autodata", "alldata", "haynespro", "identifix", "workshopdata")


class TavilyProvider(SearchProvider):
    name = "tavily"

    def __init__(self):
        self.api_key = os.getenv("TAVILY_API_KEY")

    def available(self) -> bool:
        return bool(self.api_key)

    def search(self, query: str, lang: str, max_results: int = 8) -> list[SearchHit]:
        if not self.available():
            raise ProviderUnavailable("TAVILY_API_KEY absent")
        from tavily import TavilyClient
        try:
            data = TavilyClient(api_key=self.api_key).search(query=query, search_depth="advanced", max_results=max_results)
        except Exception as e:  # le SDK lève des exceptions variées (HTTP, quota)
            raise ProviderUnavailable(f"Tavily : {type(e).__name__}") from e
        return [SearchHit(url=r["url"], title=r.get("title") or r["url"], snippet=(r.get("content") or "")[:800],
                          provider=self.name, query=query, lang=lang, published=r.get("published_date"))
                for r in data.get("results", [])]


class BraveProvider(SearchProvider):
    name = "brave"

    def __init__(self):
        self.api_key = os.getenv("BRAVE_API_KEY")

    def available(self) -> bool:
        return bool(self.api_key)

    def search(self, query: str, lang: str, max_results: int = 8) -> list[SearchHit]:
        if not self.available():
            raise ProviderUnavailable("BRAVE_API_KEY absent")
        try:
            r = httpx.get(BRAVE_URL, params={"q": query, "count": max_results, "search_lang": lang},
                          headers={"X-Subscription-Token": self.api_key, "Accept": "application/json"}, timeout=20)
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise ProviderUnavailable(f"Brave : {type(e).__name__}") from e
        results = (r.json().get("web") or {}).get("results", [])
        return [SearchHit(url=x["url"], title=x.get("title") or x["url"], snippet=x.get("description", ""),
                          provider=self.name, query=query, lang=lang, published=x.get("age")) for x in results]


class FirecrawlFetcher(PageFetcher):
    name = "firecrawl"

    def __init__(self):
        self.api_key = os.getenv("FIRECRAWL_API_KEY")

    def available(self) -> bool:
        return bool(self.api_key)

    def fetch(self, url: str) -> Optional[str]:
        if any(d in url.lower() for d in SUBSCRIPTION_DOMAINS):
            return None  # contenu sous abonnement : uniquement via connecteur autorisé
        if not self.available():
            raise ProviderUnavailable("FIRECRAWL_API_KEY absent")
        from firecrawl import Firecrawl
        try:
            doc = Firecrawl(api_key=self.api_key).scrape(url, formats=["markdown"], only_main_content=True)
        except Exception as e:
            raise ProviderUnavailable(f"Firecrawl : {type(e).__name__}") from e
        return getattr(doc, "markdown", None)
