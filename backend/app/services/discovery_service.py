from typing import List, Optional
from sqlalchemy.orm import Session, selectinload
from app.models.discovery import ProductDiscoveryRun
from app.models.product import ProductSource


class DiscoveryService:
    """Read side of discovery runs. Runs themselves are executed by app.pipeline.etl."""

    @staticmethod
    def _query(db: Session):
        return db.query(ProductDiscoveryRun).options(
            selectinload(ProductDiscoveryRun.sources).joinedload(ProductSource.product),
            selectinload(ProductDiscoveryRun.raw_items),  # for skipped_count / failed_count
        )

    @classmethod
    def list_runs(cls, db: Session, skip: int = 0, limit: int = 20) -> List[ProductDiscoveryRun]:
        return cls._query(db).order_by(ProductDiscoveryRun.started_at.desc()).offset(skip).limit(limit).all()

    @classmethod
    def get_run(cls, db: Session, run_id: str) -> Optional[ProductDiscoveryRun]:
        return cls._query(db).filter(ProductDiscoveryRun.id == run_id).first()
