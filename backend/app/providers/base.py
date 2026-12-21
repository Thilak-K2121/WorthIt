from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from app.schemas.discovery import ExtractedPhoneSpec


class ProviderError(RuntimeError):
    """An external provider is not configured or could not be reached."""


@dataclass
class DiscoverySearchResult:
    url: str
    title: str
    snippet: str
    raw_data: Dict[str, Any] = field(default_factory=dict)


class DiscoveryProvider(ABC):
    @abstractmethod
    async def search_smartphone_launches(self, query: str, max_results: int = 5) -> List[DiscoverySearchResult]:
        """Search the web for smartphone launch announcements and spec pages."""


class ExtractorProvider(ABC):
    @abstractmethod
    async def extract_batch(self, results: List[DiscoverySearchResult]) -> List[Optional[ExtractedPhoneSpec]]:
        """
        Extract structured specs for many search results at once.
        Returns one entry per input, in the same order; None means "not a smartphone page".
        Raises ProviderError if the extractor itself is unavailable.
        """
