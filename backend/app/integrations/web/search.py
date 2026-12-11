"""Web search for research agents. Provider-neutral; Brave Search API supported (`WEB_SEARCH_PROVIDER=brave`).
Without a configured provider, research agents work from the curated `research_sources` list instead."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import settings


class WebSearchUnavailable(Exception):
    pass


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str
    age: str | None = None


class SearchProvider(Protocol):
    async def search(self, query: str, count: int) -> list[SearchResult]: ...


class BraveSearch:
    URL = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None) -> None:
        self.api_key = api_key
        self.client = client or httpx.AsyncClient(timeout=settings.WEB_FETCH_TIMEOUT_SECONDS)

    async def search(self, query: str, count: int) -> list[SearchResult]:
        try:
            resp = await self.client.get(self.URL, params={"q": query, "count": max(1, min(count, 20)),
                                                           "country": "NG", "safesearch": "strict"},
                                         headers={"X-Subscription-Token": self.api_key, "Accept": "application/json"})
        except httpx.HTTPError as exc:
            raise WebSearchUnavailable("The search provider could not be reached.") from exc
        if resp.status_code >= 400:
            raise WebSearchUnavailable(f"The search provider returned HTTP {resp.status_code}.")
        results = (resp.json().get("web") or {}).get("results") or []
        return [SearchResult(title=str(r.get("title") or "")[:300], url=str(r.get("url") or ""),
                             snippet=str(r.get("description") or "")[:500], age=r.get("age"))
                for r in results if str(r.get("url") or "").startswith(("http://", "https://"))]


_provider: SearchProvider | None = None


def get_search() -> SearchProvider:
    global _provider
    if _provider is None:
        if settings.WEB_SEARCH_PROVIDER == "brave" and settings.BRAVE_SEARCH_API_KEY:
            _provider = BraveSearch(settings.BRAVE_SEARCH_API_KEY)
        else:
            raise WebSearchUnavailable("No web search provider is configured; use the curated research sources.")
    return _provider


def set_search(provider: SearchProvider | None) -> None:
    global _provider
    _provider = provider
