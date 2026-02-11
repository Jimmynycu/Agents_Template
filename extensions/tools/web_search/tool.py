"""
Web Search Tool — Search the web with provider fallback.

Implements: docs/specs/operations.md §2
"""

import logging
from typing import List, Optional

from core.types import Context, Result, ResultStatus
from core.interfaces.tool import ITool

logger = logging.getLogger(__name__)


# =============================================================================
# Search Provider Adapters
# =============================================================================

class SearchProvider:
    """Internal adapter wrapping a single search API."""

    def __init__(self, name: str, config: dict):
        self.name = name
        self.config = config

    async def search(self, query: str, **kwargs) -> list:
        raise NotImplementedError


class TavilySearchProvider(SearchProvider):
    """Tavily API adapter. Requires TAVILY_API_KEY in config."""

    async def search(self, query: str, **kwargs) -> list:
        import aiohttp

        timeout = aiohttp.ClientTimeout(total=self.config.get("timeout_seconds", 10))
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": self.config.get("api_key", ""),
                    "query": query,
                    "max_results": kwargs.get("num_results", 5),
                },
            ) as resp:
                data = await resp.json()
                return [
                    {
                        "title": r["title"],
                        "url": r["url"],
                        "snippet": r.get("content", ""),
                    }
                    for r in data.get("results", [])
                ]


class SerperSearchProvider(SearchProvider):
    """Serper.dev API adapter. Requires SERPER_API_KEY in config."""

    async def search(self, query: str, **kwargs) -> list:
        import aiohttp

        timeout = aiohttp.ClientTimeout(total=self.config.get("timeout_seconds", 10))
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": self.config.get("api_key", "")},
                params={"q": query, "num": kwargs.get("num_results", 5)},
            ) as resp:
                data = await resp.json()
                return [
                    {
                        "title": r["title"],
                        "url": r["link"],
                        "snippet": r.get("snippet", ""),
                    }
                    for r in data.get("organic", [])
                ]


class DuckDuckGoSearchProvider(SearchProvider):
    """DuckDuckGo fallback — no API key required."""

    async def search(self, query: str, **kwargs) -> list:
        from duckduckgo_search import DDGS

        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=kwargs.get("num_results", 5)):
                results.append(
                    {"title": r["title"], "url": r["href"], "snippet": r["body"]}
                )
        return results


# Name-to-class mapping
SEARCH_PROVIDER_CLASSES: dict[str, type] = {
    "tavily": TavilySearchProvider,
    "serper": SerperSearchProvider,
    "duckduckgo": DuckDuckGoSearchProvider,
}


# =============================================================================
# WebSearchTool
# =============================================================================


class WebSearchTool(ITool):
    """
    Web search tool with provider fallback chain.

    Tries primary provider first, then fallbacks in order.
    """

    def __init__(self):
        self._providers: List[SearchProvider] = []
        self._fallback_config: dict = {}

    @property
    def name(self) -> str:
        return "web_search"

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def description(self) -> str:
        return (
            "Search the web for information. Use when you need current "
            "information not in your training data. Returns a list of search "
            "results with titles, URLs, and snippets."
        )

    @property
    def parameters(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query",
                },
                "num_results": {
                    "type": "integer",
                    "description": "Number of results to return",
                    "default": 5,
                    "minimum": 1,
                    "maximum": 20,
                },
                "search_depth": {
                    "type": "string",
                    "enum": ["basic", "advanced"],
                    "description": "Search depth. 'advanced' includes more sources.",
                    "default": "basic",
                },
            },
            "required": ["query"],
        }

    @property
    def returns(self) -> dict:
        return {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "url": {"type": "string"},
                    "snippet": {"type": "string"},
                    "score": {"type": "number", "description": "Relevance 0-1"},
                },
            },
        }

    async def initialize(self, config: dict) -> None:
        """Build provider chain from config."""
        import os

        self._fallback_config = config
        provider_names = [config.get("providers", {}).get("primary", "tavily")]
        provider_names += config.get("providers", {}).get("fallback", [])

        for pname in provider_names:
            provider_config = config.get(pname, {})
            # Resolve env vars in api_key
            api_key = provider_config.get("api_key", "")
            if isinstance(api_key, str) and api_key.startswith("${") and api_key.endswith("}"):
                provider_config["api_key"] = os.environ.get(api_key[2:-1], "")
            cls = SEARCH_PROVIDER_CLASSES.get(pname, SearchProvider)
            self._providers.append(cls(pname, provider_config))

    def get_providers(self) -> List[SearchProvider]:
        """Return providers in fallback order (primary first)."""
        return self._providers

    def _log_error(self, provider_name: str, error: Exception) -> None:
        """Log a provider-specific search failure."""
        logger.warning(f"Search provider '{provider_name}' failed: {error}")

    async def execute(self, context: Context, params: dict) -> Result:
        """Execute web search with fallback."""
        # Validate params
        if "query" not in params:
            return Result(
                status=ResultStatus.ERROR,
                data=None,
                error_message="Missing required parameter: 'query'",
                error_type="ValidationError",
            )

        for provider in self.get_providers():
            try:
                results = await provider.search(
                    params["query"],
                    num_results=params.get("num_results", 5),
                )
                return Result(status=ResultStatus.SUCCESS, data=results)
            except (KeyboardInterrupt, SystemExit, MemoryError):
                raise  # Never swallow fatal system errors
            except Exception as e:
                self._log_error(provider.name, e)
                continue

        # All failed
        return Result(
            status=ResultStatus.ERROR,
            data=None,
            error_message="All search providers failed. Check API keys.",
            error_type="SearchProviderError",
        )

    async def cleanup(self) -> None:
        """No cleanup needed."""
        pass

    async def health_check(self) -> bool:
        """Check if at least one search provider is configured."""
        return len(self._providers) > 0
