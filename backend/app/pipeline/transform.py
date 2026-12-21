"""
Transform: turn staged search results into validated smartphone specs.

Speed: results go to Gemini in batches (one request per BATCH_SIZE results) and
the batches run concurrently, instead of one request per result with a pause
between each. Five results take one Gemini call instead of five.
"""

import asyncio
from typing import List

from sqlalchemy.orm import Session

from app.models.discovery import RawDiscoveryItem
from app.providers.base import DiscoverySearchResult, ExtractorProvider

BATCH_SIZE = 8              # results per Gemini request
MAX_CONCURRENT_BATCHES = 3  # parallel requests; keeps us inside the free-tier RPM limit


async def transform(db: Session, items: List[RawDiscoveryItem], extractor: ExtractorProvider) -> List[RawDiscoveryItem]:
    """
    Extracts specs for the staged items and returns those that describe a smartphone
    (status TRANSFORMED, spec in extracted_json). A batch whose Gemini call fails marks
    only its own items FAILED; the other batches carry on.
    """
    batches = [items[i:i + BATCH_SIZE] for i in range(0, len(items), BATCH_SIZE)]
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_BATCHES)

    async def run_batch(batch: List[RawDiscoveryItem]):
        async with semaphore:
            return await extractor.extract_batch(
                [DiscoverySearchResult(url=i.url, title=i.title or "", snippet=i.snippet or "") for i in batch]
            )

    outcomes = await asyncio.gather(*(run_batch(b) for b in batches), return_exceptions=True)

    transformed = []
    for batch, outcome in zip(batches, outcomes):
        if isinstance(outcome, BaseException):
            for item in batch:
                item.status, item.error = RawDiscoveryItem.FAILED, f"Extraction failed: {outcome}"
            continue
        for item, spec in zip(batch, outcome):
            if spec is None:
                item.status, item.error = RawDiscoveryItem.SKIPPED, "Not a specific smartphone"
            else:
                item.status = RawDiscoveryItem.TRANSFORMED
                item.extracted_json = spec.model_dump(mode="json")
                transformed.append(item)

    db.commit()
    return transformed
