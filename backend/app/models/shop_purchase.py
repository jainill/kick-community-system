
from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    Text,
    CheckConstraint,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class ShopPurchase(Base):
    __tablename__ = "shop_purchases"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    shop_item_id = Column(
        Integer,
        ForeignKey("shop_items.id"),
        nullable=False,
        index=True,
    )

    quantity = Column(Integer, default=1, nullable=False)

    unit_price = Column(Integer, nullable=False)
    total_price = Column(Integer, nullable=False)

    status = Column(
        String(20),
        default="pending",
        nullable=False,
        index=True,
    )

    fulfillment_notes = Column(Text, nullable=True)

    idempotency_key = Column(
        String(100),
        nullable=True,
    )

    purchased_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    fulfilled_at = Column(DateTime(timezone=True), nullable=True)

    refunded_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_shop_purchase_quantity_positive",
        ),
        CheckConstraint(
            "unit_price >= 0 AND total_price >= 0",
            name="ck_shop_purchase_prices_nonnegative",
        ),
        UniqueConstraint(
            "streamer_id",
            "idempotency_key",
            name="uq_streamer_shop_idempotency",
        ),
    )
