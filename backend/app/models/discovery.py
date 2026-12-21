from datetime import datetime
from sqlalchemy import Column, String, DateTime, ForeignKey, Integer, JSON, Text
from sqlalchemy.orm import relationship
from app.core.database import Base, generate_uuid

class ProductDiscoveryRun(Base):
    __tablename__ = "product_discovery_runs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    status = Column(String(50), nullable=False, default="RUNNING") # RUNNING, COMPLETED, FAILED
    sources_searched = Column(Integer, default=0, nullable=False)
    extracted_count = Column(Integer, default=0, nullable=False)
    duplicates_detected = Column(Integer, default=0, nullable=False)
    new_products_created = Column(Integer, default=0, nullable=False)
    error_log = Column(Text, nullable=True)

    # Relationships
    sources = relationship("ProductSource", back_populates="discovery_run")
    raw_items = relationship("RawDiscoveryItem", back_populates="run", cascade="all, delete-orphan")

    # Derived from the staging table, so they need no extra columns on this table
    @property
    def skipped_count(self) -> int:
        return sum(1 for i in self.raw_items if i.status == RawDiscoveryItem.SKIPPED)

    @property
    def failed_count(self) -> int:
        return sum(1 for i in self.raw_items if i.status == RawDiscoveryItem.FAILED)


class RawDiscoveryItem(Base):
    """
    ETL staging row: one search result as Tavily returned it (Extract), the Gemini
    output for it (Transform) and what happened when it was loaded into the catalog.
    Keeping the raw text means a failed transform can be retried without searching again.
    """
    __tablename__ = "raw_discovery_items"

    # Status lifecycle: EXTRACTED -> TRANSFORMED -> LOADED, or SKIPPED / FAILED
    EXTRACTED = "EXTRACTED"
    TRANSFORMED = "TRANSFORMED"
    LOADED = "LOADED"
    SKIPPED = "SKIPPED"  # URL already in the catalog, or not a smartphone page
    FAILED = "FAILED"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    run_id = Column(String(36), ForeignKey("product_discovery_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    url = Column(String(1000), nullable=False, index=True)
    title = Column(String(500), nullable=True)
    snippet = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default=EXTRACTED)
    extracted_json = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    run = relationship("ProductDiscoveryRun", back_populates="raw_items")
