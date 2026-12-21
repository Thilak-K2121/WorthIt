from typing import List, Optional
from sqlalchemy.orm import Session
from app.models.suggestion import ProductSuggestion
from app.schemas.suggestion import ProductSuggestionCreate, ProductSuggestionReview
from app.services.deduplication_service import DeduplicationService
from app.services.product_service import ProductService

class DuplicateProductError(ValueError):
    """Raised when an approved/renamed name collides with an existing catalog entry."""


class SuggestionService:
    @staticmethod
    def create_suggestion(db: Session, suggestion_in: ProductSuggestionCreate) -> ProductSuggestion:
        # Check if already in catalog
        existing, _ = DeduplicationService.find_existing_duplicate(db, suggestion_in.brand, suggestion_in.model_name)
        status = "DUPLICATE" if existing else "PENDING"
        target_id = existing.id if existing else None

        suggestion = ProductSuggestion(
            brand=DeduplicationService.normalize_brand(suggestion_in.brand),
            model_name=suggestion_in.model_name.strip(),
            variant_details=suggestion_in.variant_details,
            official_url=suggestion_in.official_url,
            notes=suggestion_in.notes,
            status=status,
            target_product_id=target_id,
        )
        db.add(suggestion)
        db.commit()
        db.refresh(suggestion)
        return suggestion

    @staticmethod
    def list_suggestions(db: Session, status: Optional[str] = None, skip: int = 0, limit: int = 50) -> List[ProductSuggestion]:
        query = db.query(ProductSuggestion)
        if status:
            query = query.filter(ProductSuggestion.status == status)
        return query.order_by(ProductSuggestion.created_at.desc()).offset(skip).limit(limit).all()

    @staticmethod
    def review_suggestion(db: Session, suggestion_id: str, review: ProductSuggestionReview) -> Optional[ProductSuggestion]:
        suggestion = db.query(ProductSuggestion).filter(ProductSuggestion.id == suggestion_id).first()
        if not suggestion:
            return None

        if review.action == "APPROVE":
            # Apply the admin's corrections first, so the suggestion record matches what was published
            if review.brand is not None and review.brand.strip():
                suggestion.brand = DeduplicationService.normalize_brand(review.brand)
            if review.model_name is not None and review.model_name.strip():
                suggestion.model_name = review.model_name.strip()
            if review.variant_details is not None:
                suggestion.variant_details = review.variant_details.strip() or None

            existing, _ = DeduplicationService.find_existing_duplicate(db, suggestion.brand, suggestion.model_name)
            if existing:
                db.rollback()
                raise DuplicateProductError(
                    f"'{existing.brand} {existing.model_name}' is already in the catalog. "
                    "Edit the name, or mark this suggestion as a duplicate."
                )

            # Promote to the catalog; "RAM / storage" details become its default variant
            parts = [p.strip() for p in (suggestion.variant_details or "").split("/") if p.strip()]
            new_product = ProductService.add_product(
                db,
                suggestion.brand,
                suggestion.model_name,
                variants=[{
                    "ram": parts[0] if parts else "8GB",
                    "storage": parts[1] if len(parts) > 1 else "128GB",
                    "chipset": "Standard Processor",
                    "launch_price": 0,
                }],
                official_url=suggestion.official_url,
                status="ACTIVE",
                discovery_source="USER_SUGGESTED",
            )

            suggestion.status = "APPROVED"
            suggestion.target_product_id = new_product.id
        elif review.action == "MARK_DUPLICATE":
            suggestion.status = "DUPLICATE"
            suggestion.target_product_id = review.target_product_id
        else: # REJECT
            suggestion.status = "REJECTED"

        db.commit()
        db.refresh(suggestion)
        return suggestion
