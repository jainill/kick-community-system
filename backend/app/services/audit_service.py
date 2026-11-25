
from sqlalchemy.orm import Session

from backend.app.models.audit_log import AuditLog


def record_audit_log(
    db: Session,
    streamer_id: int = None,
    action: str = None,
    actor_discord_id: str = None,
    actor_role: str = None,
    actor_platform_account_id: int = None,
    target_type: str = None,
    target_id: str = None,
    before_data: dict = None,
    after_data: dict = None,
    source: str = "discord",
):
    """
    Record an administrative action.

    Supports Discord and Platform Owner actions.
    The caller is responsible for committing the transaction.
    """

    audit_entry = AuditLog(
        streamer_id=streamer_id,
        actor_discord_id=actor_discord_id,
        actor_role=actor_role,
        actor_platform_account_id=actor_platform_account_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        before_data=before_data,
        after_data=after_data,
        source=source,
    )

    db.add(audit_entry)
    return audit_entry
