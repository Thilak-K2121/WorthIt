import re
from typing import List, Optional, Dict, Any
from datetime import date
from decimal import Decimal, InvalidOperation
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.common import UTCDateTime

class ExtractedVariant(BaseModel):
    ram: Optional[str] = None
    storage: Optional[str] = None
    chipset: Optional[str] = None
    launch_price: Optional[Decimal] = None
    currency: Optional[str] = "INR"

    @field_validator("ram", "storage", "chipset", mode="before")
    @classmethod
    def _blank_to_none(cls, v):
        if v is None:
            return None
        return str(v).strip() or None

    @field_validator("launch_price", mode="before")
    @classmethod
    def _parse_price(cls, v):
        """LLM output varies: 59999, "59999.00" and "Rs. 59,999" all become Decimal('59999')."""
        if v is None or isinstance(v, (int, float, Decimal)):
            return v
        match = re.search(r"\d[\d,]*(?:\.\d+)?", str(v))  # first number; ignores "Rs." etc.
        try:
            return Decimal(match.group().replace(",", "")) if match else None
        except InvalidOperation:
            return None

    @field_validator("currency", mode="before")
    @classmethod
    def _default_currency(cls, v):
        return v or "INR"

class ExtractedPhoneSpec(BaseModel):
    brand: str
    model_name: str
    official_name: Optional[str] = None
    release_date: Optional[date] = None
    official_url: Optional[str] = None
    country_market: Optional[str] = "Global"
    variants: List[ExtractedVariant] = []
    source_url: str
    source_title: Optional[str] = None
    source_snippet: Optional[str] = None
    confidence_score: float = 1.0

class DiscoveryTriggerRequest(BaseModel):
    query_topic: Optional[str] = Field("latest smartphone launch 2026", examples=["latest smartphone launch 2026"])
    max_results: int = Field(5, ge=1, le=20)

class ProductSourceSummaryResponse(BaseModel):
    id: str
    product_id: Optional[str] = None
    product_name: Optional[str] = None
    brand: Optional[str] = None
    model_name: Optional[str] = None
    source_url: str
    provider: str = "TAVILY"
    raw_extracted_json: Optional[Dict[str, Any]] = None
    discovered_at: UTCDateTime
    model_config = ConfigDict(from_attributes=True)

class DiscoveryRunResponse(BaseModel):
    id: str
    started_at: UTCDateTime
    completed_at: Optional[UTCDateTime] = None
    status: str
    sources_searched: int
    extracted_count: int
    duplicates_detected: int
    new_products_created: int
    skipped_count: int = 0
    failed_count: int = 0
    error_log: Optional[str] = None
    sources: List[ProductSourceSummaryResponse] = []
    model_config = ConfigDict(from_attributes=True)
