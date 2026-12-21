"""Extract: search the web and stage every result in raw_discovery_items."""

from typing import List

from sqlalchemy.orm import Session

from app.models.discovery import ProductDiscoveryRun, RawDiscoveryItem
from app.models.product import ProductSource
from app.providers.base import DiscoveryProvider


async def extract(
    db: Session,
    run: ProductDiscoveryRun,
    search: DiscoveryProvider,
    query: str,
    max_results: int,
) -> List[RawDiscoveryItem]:
    """
    Stages the search results and returns the ones that still need transforming.

    URLs already cited by a catalog product (or repeated within this search) are
    staged as SKIPPED, so re-running the same query spends no Gemini quota on them.
    """
    results = await search.search_smartphone_launches(query, max_results=max_results)
    run.sources_searched = len(results)

    urls = {r.url for r in results}
    known_urls = {
        url for (url,) in db.query(ProductSource.source_url).filter(ProductSource.source_url.in_(urls))
    } if urls else set()

    seen = set()
    items = []
    for r in results:
        item = RawDiscoveryItem(run=run, url=r.url, title=(r.title or "")[:500], snippet=r.snippet)
        if r.url in known_urls:
            item.status, item.error = RawDiscoveryItem.SKIPPED, "URL already cited in the catalog"
        elif r.url in seen:
            item.status, item.error = RawDiscoveryItem.SKIPPED, "Repeated URL in this search"
        seen.add(r.url)
        items.append(item)

    db.add_all(items)
    db.commit()
    return [i for i in items if i.status == RawDiscoveryItem.EXTRACTED]
