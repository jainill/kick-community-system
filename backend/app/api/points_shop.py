
from datetime import datetime, timedelta, timezone
from backend.app.services.economy_rewards import EconomyRules, load_rules, save_rules

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from backend.app.services.shop_limit_period import LimitPeriod
from sqlalchemy import func, desc, or_, and_
from sqlalchemy.orm import Session

from backend.app.database.dependencies import get_db
from backend.app.api.auth_dependencies import (
    get_current_dashboard_user,
    require_owner_or_admin,
    require_roles,
)
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.user import User
from backend.app.models.points_account import PointsAccount
from backend.app.models.points_transaction import PointsTransaction
from backend.app.models.shop_item import ShopItem
from backend.app.models.shop_purchase import ShopPurchase
from backend.app.services.audit_service import record_audit_log
from backend.app.services.builtin_chat_commands import lock_command_namespace, validate_shop_trigger


router = APIRouter(
    prefix="/points-shop",
    tags=["Points & Shop Management"],
)

read_access = require_roles("owner", "admin", "moderator")


# -------------------------
# REQUEST SCHEMAS
# -------------------------

class PointsAdjustment(BaseModel):
    amount: int
    description: str = Field(min_length=1, max_length=500)


class ShopItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None
    price: int = Field(ge=0)
    inventory: int | None = Field(default=None, ge=0)
    enabled: bool = True
    purchase_command: str | None = Field(default=None, max_length=50)
    per_user_limit: int | None = Field(default=None, ge=1)
    per_user_limit_period: LimitPeriod = "lifetime"
    global_purchase_limit: int | None = Field(default=None, ge=1)
    options: dict | list | None = None


class ShopItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = None
    price: int | None = Field(default=None, ge=0)
    inventory: int | None = Field(default=None, ge=0)
    enabled: bool | None = None
    purchase_command: str | None = Field(default=None, max_length=50)
    per_user_limit: int | None = Field(default=None, ge=1)
    per_user_limit_period: LimitPeriod = "lifetime"
    global_purchase_limit: int | None = Field(default=None, ge=1)
    options: dict | list | None = None


# -------------------------
# POINTS OVERVIEW
# -------------------------

@router.get("/points/overview")
def points_overview(
    account: DashboardAccount = Depends(read_access),
    db: Session = Depends(get_db),
):
    streamer_id = account.streamer_id

    total_balance = (
        db.query(func.coalesce(func.sum(PointsAccount.balance), 0))
        .filter(PointsAccount.streamer_id == streamer_id)
        .scalar()
    )

    total_earned = (
        db.query(func.coalesce(func.sum(PointsAccount.lifetime_earned), 0))
        .filter(PointsAccount.streamer_id == streamer_id)
        .scalar()
    )

    total_spent = (
        db.query(func.coalesce(func.sum(PointsAccount.lifetime_spent), 0))
        .filter(PointsAccount.streamer_id == streamer_id)
        .scalar()
    )

    return {
        "success": True,
        "points": {
            "total_balance": int(total_balance or 0),
            "total_earned": int(total_earned or 0),
            "total_spent": int(total_spent or 0),
        },
    }


# -------------------------
# LEADERBOARD
# -------------------------

@router.get("/points/leaderboard")
def points_leaderboard(
    limit: int = Query(default=10, ge=1, le=100),
    account: DashboardAccount = Depends(read_access),
    db: Session = Depends(get_db),
):
    balance = func.coalesce(PointsAccount.balance, 0)
    results = (
        db.query(User, PointsAccount)
        .outerjoin(
            PointsAccount,
            (PointsAccount.user_id == User.id)
            & (PointsAccount.streamer_id == User.streamer_id),
        )
        .filter(
            User.streamer_id == account.streamer_id,
            User.status == "approved",
        )
        .order_by(balance.desc(), User.id.asc())
        .limit(limit)
        .all()
    )

    return {
        "success": True,
        "leaderboard": [
            {
                "rank": index + 1,
                "user_id": user.id,
                "kick_username": user.kick_username,
                "rainbet_username": user.rainbet_username,
                "balance": points.balance if points else 0,
                "lifetime_earned": points.lifetime_earned if points else 0,
                "lifetime_spent": points.lifetime_spent if points else 0,
            }
            for index, (user, points) in enumerate(results)
        ],
    }


# -------------------------
# MEMBER POINTS
# -------------------------

@router.get("/points/members")
def get_member_points(
    search: str = "",
    account: DashboardAccount = Depends(read_access),
    db: Session = Depends(get_db),
):
    query = db.query(User, PointsAccount).outerjoin(
        PointsAccount,
        (PointsAccount.user_id == User.id)
        & (PointsAccount.streamer_id == User.streamer_id),
    ).filter(
        User.streamer_id == account.streamer_id,
        User.status == "approved",
    )

    if search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            User.kick_username.ilike(term)
        )

    results = query.order_by(User.kick_username.asc()).limit(200).all()

    return {
        "success": True,
        "members": [
            {
                "user_id": user.id,
                "kick_username": user.kick_username,
                "rainbet_username": user.rainbet_username,
                "balance": points.balance if points else 0,
                "lifetime_earned": points.lifetime_earned if points else 0,
                "lifetime_spent": points.lifetime_spent if points else 0,
            }
            for user, points in results
        ],
    }


@router.post("/points/members/{user_id}/adjust")
def adjust_member_points(
    user_id: int,
    payload: PointsAdjustment,
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    if payload.amount == 0:
        raise HTTPException(400, "Adjustment amount cannot be zero.")

    user = db.query(User).filter(
        User.id == user_id,
        User.streamer_id == account.streamer_id,
        User.status == "approved",
    ).with_for_update().first()

    if user is None:
        raise HTTPException(404, "Approved member not found.")

    try:
        points = (
            db.query(PointsAccount)
            .filter(
                PointsAccount.streamer_id == account.streamer_id,
                PointsAccount.user_id == user.id,
            )
            .with_for_update()
            .first()
        )

        if points is None:
            if payload.amount < 0:
                raise HTTPException(400, "Member has no points to deduct.")

            points = PointsAccount(
                streamer_id=account.streamer_id,
                user_id=user.id,
                balance=0,
                lifetime_earned=0,
                lifetime_spent=0,
            )
            db.add(points)
            db.flush()

        if points.balance + payload.amount < 0:
            raise HTTPException(400, "Insufficient points balance.")

        old_balance = points.balance

        points.balance += payload.amount

        if payload.amount > 0:
            points.lifetime_earned += payload.amount
        else:
            points.lifetime_spent += abs(payload.amount)

        db.add(
            PointsTransaction(
                streamer_id=account.streamer_id,
                user_id=user.id,
                amount=payload.amount,
                transaction_type="admin_adjustment",
                description=payload.description,
            )
        )

        record_audit_log(
            db,
            streamer_id=account.streamer_id,
            action="points_adjusted",
            actor_role=account.role,
            target_type="user",
            target_id=str(user.id),
            before_data={"balance": old_balance},
            after_data={
                "balance": points.balance,
                "adjustment": payload.amount,
                "description": payload.description,
            },
            source="dashboard",
        )

        db.commit()

        return {
            "success": True,
            "message": "Points adjusted successfully.",
            "user_id": user.id,
            "balance": points.balance,
        }

    except Exception:
        db.rollback()
        raise


@router.get("/points/members/{user_id}/transactions")
def get_member_transactions(
    user_id: int,
    account: DashboardAccount = Depends(read_access),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(
        User.id == user_id,
        User.streamer_id == account.streamer_id,
    ).first()

    if user is None:
        raise HTTPException(404, "Member not found.")

    transactions = (
        db.query(PointsTransaction)
        .filter(
            PointsTransaction.streamer_id == account.streamer_id,
            PointsTransaction.user_id == user.id,
            PointsTransaction.created_at >= datetime.now(timezone.utc)-timedelta(days=30),
        )
        .order_by(
            desc(PointsTransaction.created_at),
            desc(PointsTransaction.id),
        )
        .limit(100)
        .all()
    )

    return {
        "success": True,
        "transactions": [
            {
                "id": transaction.id,
                "amount": transaction.amount,
                "transaction_type": transaction.transaction_type,
                "description": transaction.description,
                "created_at": transaction.created_at,
            }
            for transaction in transactions
        ],
    }


# -------------------------
# SHOP ITEMS
# -------------------------

@router.get("/shop/items")
def get_shop_items(
    include_disabled: bool = False,
    account: DashboardAccount = Depends(read_access),
    db: Session = Depends(get_db),
):
    query = db.query(ShopItem).filter(
        ShopItem.streamer_id == account.streamer_id
    )

    if not include_disabled:
        query = query.filter(ShopItem.enabled.is_(True))

    items = query.order_by(
        ShopItem.price.asc(),
        ShopItem.name.asc(),
    ).all()

    return {
        "success": True,
        "items": [
            {
                "id": item.id,
                "name": item.name,
                "description": item.description,
                "price": item.price,
                "inventory": item.inventory,
                "enabled": item.enabled,
                "purchase_command": item.purchase_command,
                "per_user_limit": item.per_user_limit,
                "per_user_limit_period": item.per_user_limit_period,
                "global_purchase_limit": item.global_purchase_limit,
                "options": item.options,
                "created_at": item.created_at,
            }
            for item in items
        ],
    }


@router.post("/shop/items")
def create_shop_item(
    payload: ShopItemCreate,
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    name = payload.name.strip()

    if not name:
        raise HTTPException(400, "Item name cannot be empty.")

    lock_command_namespace(db, account.streamer_id)
    try:
        purchase_trigger = validate_shop_trigger(db, account.streamer_id, payload.purchase_command)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    existing = db.query(ShopItem).filter(
        ShopItem.streamer_id == account.streamer_id,
        func.lower(ShopItem.name) == name.lower(),
    ).first()

    if existing:
        raise HTTPException(409, "A shop item with this name already exists.")

    item = ShopItem(
        streamer_id=account.streamer_id,
        **{
            **payload.dict(),
            "name": name,
            "purchase_command": purchase_trigger,
        },
    )

    db.add(item)
    db.flush()

    record_audit_log(
        db,
        streamer_id=account.streamer_id,
        action="shop_item_created",
        actor_role=account.role,
        target_type="shop_item",
        target_id=str(item.id),
        after_data={
            "name": item.name,
            "price": item.price,
            "enabled": item.enabled,
        },
        source="dashboard",
    )

    db.commit()
    db.refresh(item)

    return {
        "success": True,
        "message": "Shop item created.",
        "item_id": item.id,
    }


@router.patch("/shop/items/{item_id}")
def update_shop_item(
    item_id: int,
    payload: ShopItemUpdate,
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    lock_command_namespace(db, account.streamer_id)
    item = db.query(ShopItem).filter(
        ShopItem.id == item_id,
        ShopItem.streamer_id == account.streamer_id,
    ).first()

    if item is None:
        raise HTTPException(404, "Shop item not found.")

    changes = payload.dict(exclude_unset=True)
    if "purchase_command" in changes:
        try:
            changes["purchase_command"] = validate_shop_trigger(db, account.streamer_id, changes["purchase_command"], item)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    if "name" in changes:
        changes["name"] = changes["name"].strip()

        if not changes["name"]:
            raise HTTPException(400, "Item name cannot be empty.")

        duplicate = db.query(ShopItem).filter(
            ShopItem.streamer_id == account.streamer_id,
            func.lower(ShopItem.name) == changes["name"].lower(),
            ShopItem.id != item.id,
        ).first()

        if duplicate:
            raise HTTPException(409, "Another shop item already uses this name.")

    before = {
        "name": item.name,
        "price": item.price,
        "inventory": item.inventory,
        "enabled": item.enabled,
    }

    for field, value in changes.items():
        setattr(item, field, value)

    record_audit_log(
        db,
        streamer_id=account.streamer_id,
        action="shop_item_updated",
        actor_role=account.role,
        target_type="shop_item",
        target_id=str(item.id),
        before_data=before,
        after_data=changes,
        source="dashboard",
    )

    db.commit()

    return {
        "success": True,
        "message": "Shop item updated.",
    }


# -------------------------
# SHOP PURCHASE HISTORY
# -------------------------

@router.get("/shop/purchases")
def get_shop_purchases(
    status: str | None = None,
    account: DashboardAccount = Depends(read_access),
    db: Session = Depends(get_db),
):
    query = db.query(ShopPurchase, User, ShopItem).join(
        User,
        (User.id == ShopPurchase.user_id)
        & (User.streamer_id == ShopPurchase.streamer_id),
    ).join(
        ShopItem,
        (ShopItem.id == ShopPurchase.shop_item_id)
        & (ShopItem.streamer_id == ShopPurchase.streamer_id),
    ).filter(
        ShopPurchase.streamer_id == account.streamer_id
    )

    since = datetime.now(timezone.utc)-timedelta(days=30)
    # Keep pending, unknown or incomplete timestamps visible; preserve refund and purchase-limit evidence in the database.
    query = query.filter(or_(ShopPurchase.status.notin_(['fulfilled','refunded']),
        and_(ShopPurchase.status=='fulfilled',or_(ShopPurchase.fulfilled_at.is_(None),ShopPurchase.fulfilled_at>=since)),
        and_(ShopPurchase.status=='refunded',or_(ShopPurchase.refunded_at.is_(None),ShopPurchase.refunded_at>=since))))
    if status:
        if status not in {"pending", "fulfilled", "refunded"}:
            raise HTTPException(400, "Invalid purchase status.")
        query = query.filter(ShopPurchase.status == status)

    results = query.order_by(
        desc(ShopPurchase.purchased_at),
        desc(ShopPurchase.id),
    ).limit(200).all()

    return {
        "success": True,
        "purchases": [
            {
                "id": purchase.id,
                "user_id": user.id,
                "kick_username": user.kick_username,
                "item_id": item.id,
                "item_name": item.name,
                "quantity": purchase.quantity,
                "unit_price": purchase.unit_price,
                "total_price": purchase.total_price,
                "status": purchase.status,
                "fulfillment_notes": purchase.fulfillment_notes,
                "purchased_at": purchase.purchased_at,
                "fulfilled_at": purchase.fulfilled_at,
                "refunded_at": purchase.refunded_at,
            }
            for purchase, user, item in results
        ],
    }


@router.post("/shop/purchases/{purchase_id}/fulfill")
def fulfill_shop_purchase(
    purchase_id: int,
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    purchase = (
        db.query(ShopPurchase)
        .filter(
            ShopPurchase.id == purchase_id,
            ShopPurchase.streamer_id == account.streamer_id,
        )
        .with_for_update()
        .first()
    )

    if purchase is None:
        raise HTTPException(404, "Purchase not found.")

    if purchase.status != "pending":
        raise HTTPException(400, "Only pending purchases can be fulfilled.")

    purchase.status = "fulfilled"
    purchase.fulfilled_at = datetime.now(timezone.utc)

    record_audit_log(
        db,
        streamer_id=account.streamer_id,
        action="shop_purchase_fulfilled",
        actor_role=account.role,
        target_type="shop_purchase",
        target_id=str(purchase.id),
        after_data={"status": "fulfilled"},
        source="dashboard",
    )

    db.commit()

    return {
        "success": True,
        "message": "Purchase marked as fulfilled.",
    }


@router.post("/shop/purchases/{purchase_id}/refund")
def refund_shop_purchase(
    purchase_id: int,
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    try:
        purchase = (
            db.query(ShopPurchase)
            .filter(
                ShopPurchase.id == purchase_id,
                ShopPurchase.streamer_id == account.streamer_id,
            )
            .with_for_update()
            .first()
        )

        if purchase is None:
            raise HTTPException(404, "Purchase not found.")

        if purchase.status == "refunded":
            raise HTTPException(400, "This purchase has already been refunded.")

        points = (
            db.query(PointsAccount)
            .filter(
                PointsAccount.streamer_id == account.streamer_id,
                PointsAccount.user_id == purchase.user_id,
            )
            .with_for_update()
            .first()
        )

        if points is None:
            raise HTTPException(404, "Member points account not found.")
        if db.query(User.id).filter(User.id == purchase.user_id,
                User.streamer_id == account.streamer_id, User.status == "deleted").first():
            raise HTTPException(409, "Registration was deleted. Historical purchase refunds require manual resolution.")

        old_balance = points.balance

        points.balance += purchase.total_price
        points.lifetime_spent = max(
            0,
            points.lifetime_spent - purchase.total_price,
        )

        db.add(
            PointsTransaction(
                streamer_id=account.streamer_id,
                user_id=purchase.user_id,
                amount=purchase.total_price,
                transaction_type="shop_refund",
                description=f"Refund for shop purchase #{purchase.id}",
                reference_type="shop_purchase",
                reference_id=str(purchase.id),
            )
        )

        item = db.query(ShopItem).filter(
            ShopItem.id == purchase.shop_item_id,
            ShopItem.streamer_id == account.streamer_id,
        ).with_for_update().first()

        if item is not None and item.inventory is not None:
            item.inventory += purchase.quantity

        purchase.status = "refunded"
        purchase.refunded_at = datetime.now(timezone.utc)

        record_audit_log(
            db,
            streamer_id=account.streamer_id,
            action="shop_purchase_refunded",
            actor_role=account.role,
            target_type="shop_purchase",
            target_id=str(purchase.id),
            before_data={"balance": old_balance},
            after_data={
                "balance": points.balance,
                "refund_amount": purchase.total_price,
            },
            source="dashboard",
        )

        db.commit()

        return {
            "success": True,
            "message": "Purchase refunded successfully.",
            "refunded_points": purchase.total_price,
            "new_balance": points.balance,
        }

    except Exception:
        db.rollback()
        raise


@router.get("/economy")
def economy_settings(account: DashboardAccount = Depends(read_access), db: Session = Depends(get_db)):
    return {"rules": load_rules(db, account.streamer_id).model_dump(), "can_manage": account.role in ("owner", "admin")}


@router.put("/economy")
def update_economy(payload: EconomyRules, account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    before = save_rules(db, account.streamer_id, payload)
    record_audit_log(db, streamer_id=account.streamer_id, actor_role=account.role,
        action="economy_rules_updated", target_type="economy", before_data=before,
        after_data={**payload.model_dump(), "dashboard_account_id": account.id}, source="dashboard")
    db.commit()
    return {"rules": payload.model_dump(), "can_manage": True}
