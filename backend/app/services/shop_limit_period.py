"""UTC calendar purchase limits. Inventory and global limits are independent."""
from datetime import datetime, timedelta, timezone
from typing import Literal

LimitPeriod = Literal["lifetime", "daily", "weekly", "monthly"]


def period_start(period: LimitPeriod, now: datetime):
    if period == "lifetime":
        return None
    if now.tzinfo is None:
        raise ValueError("Purchase clock must be timezone aware")
    day = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "daily":
        return day
    if period == "weekly":
        return day - timedelta(days=day.weekday())
    if period == "monthly":
        return day.replace(day=1)
    raise ValueError("Invalid purchase limit period")


def period_label(period: LimitPeriod):
    return {"lifetime": "lifetime", "daily": "per day (UTC)", "weekly": "per week (UTC)", "monthly": "per month (UTC)"}[period]
