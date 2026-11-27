
from sqlalchemy import update, func

from backend.app.models.user import User
from backend.app.models.points_account import PointsAccount
from backend.app.models.points_transaction import PointsTransaction
from backend.app.models.shop_item import ShopItem
from backend.app.models.shop_purchase import ShopPurchase


def get_shop_items(db, streamer_id: int):
    return (
        db.query(ShopItem)
        .filter(
            ShopItem.streamer_id == streamer_id,
            ShopItem.enabled.is_(True),
        )
        .order_by(ShopItem.price.asc(), ShopItem.name.asc())
        .all()
    )


def purchase_shop_item(db, streamer_id: int, kick_username: str, item_name: str):
    user = (
        db.query(User)
        .filter(
            User.streamer_id == streamer_id,
            User.kick_username.ilike(kick_username),
            User.status == "approved",
        )
        .first()
    )

    if user is None:
        return "You must be registered and approved to purchase rewards."

    try:
        item = (
            db.query(ShopItem)
            .filter(
                ShopItem.streamer_id == streamer_id,
                ShopItem.name.ilike(item_name),
                ShopItem.enabled.is_(True),
            )
            .with_for_update()
            .first()
        )

        if item is None:
            return "That shop item does not exist or is unavailable."

        if item.price < 0:
            return "This shop item has an invalid price. Contact an administrator."

        if item.inventory is not None and item.inventory <= 0:
            return "That shop item is out of stock."

        if item.per_user_limit is not None:
            user_purchases = (
                db.query(func.coalesce(func.sum(ShopPurchase.quantity), 0))
                .filter(
                    ShopPurchase.streamer_id == streamer_id,
                    ShopPurchase.shop_item_id == item.id,
                    ShopPurchase.user_id == user.id,
                    ShopPurchase.status != "refunded",
                )
                .scalar()
            )

            if user_purchases >= item.per_user_limit:
                return "You have reached the purchase limit for this item."

        if item.global_purchase_limit is not None:
            total_purchases = (
                db.query(func.coalesce(func.sum(ShopPurchase.quantity), 0))
                .filter(
                    ShopPurchase.streamer_id == streamer_id,
                    ShopPurchase.shop_item_id == item.id,
                    ShopPurchase.status != "refunded",
                )
                .scalar()
            )

            if total_purchases >= item.global_purchase_limit:
                return "The purchase limit for this item has been reached."

        account = (
            db.query(PointsAccount)
            .filter(
                PointsAccount.streamer_id == streamer_id,
                PointsAccount.user_id == user.id,
            )
            .with_for_update()
            .first()
        )

        available = account.balance if account else 0

        if account is None or available < item.price:
            return (
                f"Not enough points. You have {available}; "
                f"this item costs {item.price}."
            )

        result = db.execute(
            update(PointsAccount)
            .where(
                PointsAccount.id == account.id,
                PointsAccount.balance >= item.price,
            )
            .values(
                balance=PointsAccount.balance - item.price,
                lifetime_spent=PointsAccount.lifetime_spent + item.price,
            )
            .execution_options(synchronize_session=False)
        )

        if result.rowcount != 1:
            db.rollback()
            return "Your points balance changed. Please try the purchase again."

        if item.inventory is not None:
            inventory_result = db.execute(
                update(ShopItem)
                .where(
                    ShopItem.id == item.id,
                    ShopItem.inventory > 0,
                )
                .values(inventory=ShopItem.inventory - 1)
                .execution_options(synchronize_session=False)
            )

            if inventory_result.rowcount != 1:
                db.rollback()
                return "That shop item is out of stock."

        purchase = ShopPurchase(
            streamer_id=streamer_id,
            user_id=user.id,
            shop_item_id=item.id,
            quantity=1,
            unit_price=item.price,
            total_price=item.price,
            status="pending",
        )
        db.add(purchase)
        db.flush()

        db.add(
            PointsTransaction(
                streamer_id=streamer_id,
                user_id=user.id,
                amount=-item.price,
                transaction_type="shop_purchase",
                description=f"Shop purchase: {item.name}",
                reference_type="shop_purchase",
                reference_id=str(purchase.id),
            )
        )

        db.commit()

        return (
            f"@{kick_username}, purchase successful: {item.name} "
            f"for {item.price} points. Your reward is pending."
        )

    except Exception:
        db.rollback()
        raise
