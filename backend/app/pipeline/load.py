"""Load: write transformed specs into the catalog, one transaction per item."""

import datetime
from typing import List

from sqlalchemy.orm import Session

from app.core.logging import logger
from app.models.discovery import ProductDiscoveryRun, RawDiscoveryItem
from app.models.product import ProductSource
from app.schemas.discovery import ExtractedPhoneSpec
from app.services.deduplication_service import DeduplicationService
from app.services.product_service import ProductService


def load(db: Session, run: ProductDiscoveryRun, items: List[RawDiscoveryItem]) -> None:
    """
    For each item: attach the source to the matching catalog phone, or create the
    phone (with variants) if it is new. Each item commits on its own, so one bad
    record is marked FAILED without undoing the phones loaded before it.
    """
    for item in items:
        try:
            spec = ExtractedPhoneSpec.model_validate(item.extracted_json)
            product, _ = DeduplicationService.find_existing_duplicate(db, spec.brand, spec.model_name)
            if product:
                run.duplicates_detected += 1
            else:
                product = ProductService.add_product(
                    db,
                    spec.brand,
                    spec.model_name,
                    variants=[v.model_dump() for v in spec.variants],
                    official_name=spec.official_name,
                    release_date=spec.release_date or datetime.date.today(),
                    country_market=spec.country_market or "Global",
                    official_url=spec.official_url or item.url,
                    status="ACTIVE",  # browsable at once; admins can rename or delete it
                    discovery_source="AUTOMATED",
                )
                run.new_products_created += 1

            db.add(ProductSource(
                product=product,
                discovery_run=run,
                source_url=item.url,
                provider="TAVILY",
                raw_extracted_json=item.extracted_json,
            ))
            item.status = RawDiscoveryItem.LOADED
            db.commit()
        except Exception as e:
            db.rollback()  # also restores the run counters to their committed values
            logger.warning(f"Load failed for {item.url}: {e}")
            item.status, item.error = RawDiscoveryItem.FAILED, f"Load failed: {e}"
            db.commit()
