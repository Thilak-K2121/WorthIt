"""ETL entry point: runs Extract -> Transform -> Load and records the run."""

import datetime
import time
from typing import Optional

from sqlalchemy.orm import Session

from app.core.logging import logger
from app.models.discovery import ProductDiscoveryRun, RawDiscoveryItem
from app.pipeline.extract import extract
from app.pipeline.load import load
from app.pipeline.transform import transform
from app.providers.base import DiscoveryProvider, ExtractorProvider, ProviderError
from app.providers.gemini_provider import GeminiExtractor
from app.providers.tavily_provider import TavilyProvider


async def run_etl(
    db: Session,
    query_topic: str,
    max_results: int = 5,
    search: Optional[DiscoveryProvider] = None,
    extractor: Optional[ExtractorProvider] = None,
) -> ProductDiscoveryRun:
    search = search or TavilyProvider()
    extractor = extractor or GeminiExtractor()

    run = ProductDiscoveryRun(status="RUNNING", started_at=datetime.datetime.utcnow())
    db.add(run)
    db.commit()
    db.refresh(run)
    logger.info(f"ETL run #{run.id} started: {query_topic!r}")

    timings = {}
    try:
        t = time.perf_counter()
        staged = await extract(db, run, search, query_topic, max_results)
        timings["extract"] = time.perf_counter() - t

        t = time.perf_counter()
        transformed = await transform(db, staged, extractor)
        run.extracted_count = len(transformed)
        timings["transform"] = time.perf_counter() - t

        failed = [i for i in staged if i.status == RawDiscoveryItem.FAILED]
        if staged and len(failed) == len(staged):
            # Nothing could be extracted at all (e.g. no API key): the run itself failed
            raise ProviderError(failed[0].error)

        t = time.perf_counter()
        load(db, run, transformed)
        timings["load"] = time.perf_counter() - t

        run.status = "COMPLETED"
    except Exception as e:
        db.rollback()
        logger.error(f"ETL run #{run.id} failed: {e}")
        run.status = "FAILED"
        run.error_log = str(e)

    run.completed_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(run)
    logger.info(
        f"ETL run #{run.id} {run.status}: {run.new_products_created} new, "
        f"{run.duplicates_detected} duplicates, {run.skipped_count} skipped, {run.failed_count} failed | "
        + ", ".join(f"{k} {v:.1f}s" for k, v in timings.items())
    )
    return run
