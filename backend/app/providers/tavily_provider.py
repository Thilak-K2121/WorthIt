import httpx
from typing import List
from app.providers.base import DiscoveryProvider, DiscoverySearchResult, ProviderError
from app.core.config import settings


class TavilyProvider(DiscoveryProvider):
    BASE_URL = "https://api.tavily.com/search"
    DOMAINS = ["gsmarena.com", "theverge.com", "gadgets360.com", "androidcentral.com", "9to5google.com", "xda-developers.com"]

    def __init__(self, api_key: str = ""):
        self.api_key = api_key or settings.TAVILY_API_KEY

    async def search_smartphone_launches(self, query: str, max_results: int = 5) -> List[DiscoverySearchResult]:
        if not self.api_key:
            raise ProviderError("TAVILY_API_KEY is not set, so web search cannot run.")

        payload = {
            "api_key": self.api_key,
            "query": f"{query} smartphone launch specs announcement",
            "search_depth": "advanced",
            "include_domains": self.DOMAINS,
            "max_results": max_results,
        }
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(self.BASE_URL, json=payload)
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as e:
            raise ProviderError(f"Tavily search failed: {e}") from e

        return [
            DiscoverySearchResult(
                url=item.get("url", ""),
                title=item.get("title", ""),
                snippet=item.get("content", ""),
                raw_data=item,
            )
            for item in data.get("results", [])
            if item.get("url")
        ]
