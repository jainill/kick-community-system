
from sqlalchemy import update, func
from hashlib import sha256
from datetime import datetime, timezone
from backend.app.services.shop_limit_period import period_start, period_label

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


def purchase_shop_item(db, streamer_id: int, kick_username: str, item_name: str, *, notify=False, kick_message_id=None):
    user = (
        db.query(User)
        .filter(
            User.streamer_id == streamer_id,
            func.lower(User.kick_username) == kick_username.lower(),
            User.status == "approved",
        )
        .with_for_update()
        .first()
    )

    if user is None:
        return "You must be registered and approved to purchase rewards."

    try:
        event_key = 'kick:' + sha256(str(kick_message_id).encode()).hexdigest() if kick_message_id else None
        if event_key and db.query(ShopPurchase.id).filter_by(streamer_id=streamer_id,idempotency_key=event_key).first():
            db.rollback()
            return "This purchase was already received."
        item = (
            db.query(ShopItem)
            .filter(
                ShopItem.streamer_id == streamer_id,
                func.lower(ShopItem.name) == item_name.lower(),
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

        purchase_time = datetime.now(timezone.utc)
        if item.per_user_limit is not None:
            window = period_start(item.per_user_limit_period, purchase_time)
            user_query = (
                db.query(func.coalesce(func.sum(ShopPurchase.quantity), 0))
                .filter(
                    ShopPurchase.streamer_id == streamer_id,
                    ShopPurchase.shop_item_id == item.id,
                    ShopPurchase.user_id == user.id,
                    ShopPurchase.status != "refunded",
                )
            )
            if window is not None:
                user_query = user_query.filter(ShopPurchase.purchased_at >= window)
            user_purchases = user_query.scalar()

            if user_purchases >= item.per_user_limit:
                if window is None:
                    return "You have reached the purchase limit for this item."
                return f"You have reached the purchase limit for this item ({period_label(item.per_user_limit_period)})."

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
            idempotency_key=event_key,
            purchased_at=purchase_time,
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

        if notify:
            from backend.app.services.shop_notifications import queue_purchase_notice
            try:
                with db.begin_nested():
                    queue_purchase_notice(db, streamer_id, user.kick_username, item.name, item.price, purchase.id)
                    db.flush()
            except Exception:
                import logging
                logging.getLogger(__name__).warning('Purchase notification queueing failed for streamer %s', streamer_id)
        db.commit()

        return (
            f"@{kick_username}, purchase successful: {item.name} "
            f"for {item.price} points. Your reward is pending."
        )

    except Exception:
        db.rollback()
        raise
