
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    JSON,
    CheckConstraint,
)
from sqlalchemy.sql import func

from backend.app.database.base import Base


class ShopItem(Base):
    __tablename__ = "shop_items"

    id = Column(Integer, primary_key=True, index=True)

    streamer_id = Column(
        Integer,
        ForeignKey("streamers.id"),
        nullable=False,
        index=True,
    )

    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)

    price = Column(Integer, nullable=False)

    inventory = Column(Integer, nullable=True)

    enabled = Column(
        Boolean,
        default=True,
        nullable=False,
    )

    purchase_command = Column(String(50), nullable=True)

    per_user_limit = Column(Integer, nullable=True)
    per_user_limit_period = Column(String(12), nullable=False, default="lifetime", server_default="lifetime")
    global_purchase_limit = Column(Integer, nullable=True)

    options = Column(JSON, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (
        CheckConstraint("per_user_limit_period IN ('lifetime', 'daily', 'weekly', 'monthly')", name="ck_shop_item_user_limit_period"),
        CheckConstraint(
            "price >= 0",
            name="ck_shop_item_price_nonnegative",
        ),
        CheckConstraint(
            "inventory IS NULL OR inventory >= 0",
            name="ck_shop_item_inventory_nonnegative",
        ),
        CheckConstraint(
            "per_user_limit IS NULL OR per_user_limit >= 0",
            name="ck_shop_item_user_limit_nonnegative",
        ),
        CheckConstraint(
            "global_purchase_limit IS NULL OR global_purchase_limit >= 0",
            name="ck_shop_item_global_limit_nonnegative",
        ),
    )
