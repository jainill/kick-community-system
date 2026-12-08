
from sqlalchemy import func

from backend.app.models.user import User
from backend.app.models.points_account import PointsAccount


def get_user_points(db, streamer_id: int, kick_username: str) -> int | None:
    user = (
        db.query(User)
        .filter(
            User.streamer_id == streamer_id,
            func.lower(User.kick_username) == func.lower(kick_username),
            User.status == "approved",
        )
        .first()
    )

    if user is None:
        return None

    account = (
        db.query(PointsAccount)
        .filter(
            PointsAccount.streamer_id == streamer_id,
            PointsAccount.user_id == user.id,
        )
        .first()
    )

    return account.balance if account else 0


def get_user_rank(db, streamer_id: int, kick_username: str):
    user = (
        db.query(User)
        .filter(
            User.streamer_id == streamer_id,
            func.lower(User.kick_username) == func.lower(kick_username),
            User.status == "approved",
        )
        .first()
    )

    if user is None:
        return None

    account = (
        db.query(PointsAccount)
        .filter(
            PointsAccount.streamer_id == streamer_id,
            PointsAccount.user_id == user.id,
        )
        .first()
    )

    points = account.balance if account else 0

    # Match leaderboard eligibility: unapproved accounts must not affect ranks.
    higher_count = (
        db.query(func.count(User.id))
        .outerjoin(
            PointsAccount,
            (PointsAccount.user_id == User.id)
            & (PointsAccount.streamer_id == User.streamer_id),
        )
        .filter(
            User.streamer_id == streamer_id,
            User.status == "approved",
            func.coalesce(PointsAccount.balance, 0) > points,
        )
        .scalar()
    )

    return int(higher_count or 0) + 1, points


def get_leaderboard(db, streamer_id: int, limit: int = 10):
    # Approved members without an account have zero points, not no rank.
    balance = func.coalesce(PointsAccount.balance, 0).label("balance")
    return (
        db.query(User, balance)
        .outerjoin(
            PointsAccount,
            (PointsAccount.user_id == User.id)
            & (PointsAccount.streamer_id == User.streamer_id),
        )
        .filter(
            User.streamer_id == streamer_id,
            User.status == "approved",
        )
        .order_by(balance.desc(), User.id.asc())
        .limit(limit)
        .all()
    )
