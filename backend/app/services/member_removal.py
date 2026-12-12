"""Atomic, tenant-scoped registration removal with historical records retained."""
from datetime import datetime, timezone

from backend.app.models.user import User
from backend.app.models.community_registration import CommunityRegistrationEvent
from backend.app.models.streamer import Streamer
from backend.app.models.points_account import PointsAccount
from backend.app.models.points_transaction import PointsTransaction
from backend.app.models.shop_purchase import ShopPurchase
from backend.app.models.slot_queue import SlotRequest, SlotCooldown
from backend.app.services.audit_service import record_audit_log


class MemberRemovalError(Exception):
    def __init__(self, message, status_code=409):
        super().__init__(message)
        self.status_code = status_code


def remove_member(db, streamer_id, member_id, actor_role):
    """Release one active identity. Never delete or reset other members' data.

    The caller owns the transaction; all changes and the audit record commit together.
    Lock order matches web registration and slot submissions (tenant, member).
    Points issuance, adjustments and purchases lock the member before changing its balance.
    """
    tenant = db.query(Streamer.id).filter(Streamer.id == streamer_id,
        Streamer.is_active.is_(True)).with_for_update().first()
    if tenant is None:
        raise MemberRemovalError("Streamer service unavailable.", 404)
    member = db.query(User).filter(User.streamer_id == streamer_id,
        User.id == member_id, User.status != "deleted").with_for_update().first()
    if member is None:
        raise MemberRemovalError("Member not found.", 404)
    # Do not silently cancel an unfulfilled reward or change stock/purchase history.
    if db.query(ShopPurchase.id).filter(ShopPurchase.streamer_id == streamer_id,
            ShopPurchase.user_id == member_id, ShopPurchase.status == "pending").first():
        raise MemberRemovalError("Resolve this member's pending shop purchases before deleting their registration.")
    account = db.query(PointsAccount).filter(PointsAccount.streamer_id == streamer_id,
        PointsAccount.user_id == member_id).with_for_update().first()
    now = datetime.now(timezone.utc)
    balance = int(account.balance) if account else 0
    before = {"discord_id": member.discord_id, "status": member.status,
        "kick_username": member.kick_username, "rainbet_username": member.rainbet_username,
        "balance": balance}
    if account is not None and balance:
        if account.lifetime_spent + balance > 2147483647:
            raise MemberRemovalError("Points lifetime total exceeds the supported range. Review the balance first.")
        account.balance = 0
        account.lifetime_spent += balance
        db.add(PointsTransaction(streamer_id=streamer_id, user_id=member_id,
            amount=-balance, transaction_type="member_removed",
            description="Remaining balance retired on registration deletion",
            created_at=now))
    # Keep completed/removed history and the order of every other pending request.
    removed = db.query(SlotRequest).filter(SlotRequest.streamer_id == streamer_id,
        SlotRequest.user_id == member_id, SlotRequest.status == "pending").update(
            {SlotRequest.status: "removed", SlotRequest.completed_at: now}, synchronize_session="fetch")
    db.query(SlotCooldown).filter(SlotCooldown.streamer_id == streamer_id,
        SlotCooldown.user_id == member_id).delete(synchronize_session="fetch")
    # All historical FK references keep pointing at this row. A new registration
    # gets a new internal user ID and starts with zero points. Old OAuth tickets
    # are invalidated by the archive timestamp in the registration service.
    member.archived_discord_id = member.discord_id
    member.archived_at = now
    member.discord_id = f"deleted:{member.id}"
    member.kick_user_id = None
    member.status = "deleted"
    # Remove private intelligence atomically; the existing removal audit and historical business FK row survive.
    db.query(CommunityRegistrationEvent).filter_by(streamer_id=streamer_id,user_id=member_id).delete(synchronize_session=False)
    record_audit_log(db, streamer_id=streamer_id, actor_role=actor_role,
        action="member_deleted", target_type="member", target_id=member_id,
        before_data=before, after_data={"status": "deleted", "balance": 0,
            "points_retired": balance, "pending_slot_requests_removed": removed}, source="dashboard")
    db.flush()
    return {"success": True, "message": "Member deleted. Other members and their queue requests are unchanged.",
        "points_retired": balance, "pending_slot_requests_removed": removed}
