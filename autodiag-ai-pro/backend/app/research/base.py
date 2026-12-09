"""Interfaces interchangeables des fournisseurs de recherche et d'IA."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


class ProviderUnavailable(RuntimeError):
    """Fournisseur non configuré ou en erreur : on n'invente JAMAIS de résultat de remplacement."""


@dataclass
class SearchHit:
    url: str
    title: str
    snippet: str
    provider: str
    query: str
    lang: str
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    published: Optional[str] = None
    content: Optional[str] = None   # texte complet si récupéré (Firecrawl)
    injection_flagged: bool = False


@dataclass
class ResearchAnswer:
    text: str
    hits: list[SearchHit]
    provider: str
    usage: dict[str, Any] = field(default_factory=dict)


@dataclass
class Usage:
    provider: str
    input_tokens: int = 0
    output_tokens: int = 0
    searches: int = 0
    est_cost_usd: float = 0.0


class SearchProvider(ABC):
    """Moteur de recherche classique (résultats bruts)."""
    name: str = "abstract"

    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def search(self, query: str, lang: str, max_results: int = 8) -> list[SearchHit]: ...


class LLMProvider(ABC):
    """Modèle IA : recherche web intégrée + génération JSON validée."""
    name: str = "abstract"

    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def web_research(self, question: str, lang: str, max_searches: int = 5) -> ResearchAnswer: ...

    @abstractmethod
    def complete_json(self, system: str, user: str, schema: dict, schema_name: str) -> tuple[dict, Usage]: ...


class PageFetcher(ABC):
    name: str = "abstract"

    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def fetch(self, url: str) -> Optional[str]: ...
