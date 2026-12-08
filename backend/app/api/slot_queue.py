"""Streamer-scoped Slot Queue dashboard API."""
from datetime import datetime, timezone
import re
import secrets
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from backend.app.database.dependencies import get_db
from backend.app.api.auth_dependencies import require_owner, require_owner_or_admin, require_roles
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.streamer import Streamer
from backend.app.models.slot_queue import SlotRequest, SlotCooldown
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.models.audit_log import AuditLog
from backend.app.services.slot_queue_service import get_slot_settings, submit_slot_request, duplicate_pending_slot
from backend.app.services.audit_service import record_audit_log
from backend.app.services.builtin_chat_commands import (
    lock_command_namespace, slot_row_for_write, validate_slot_trigger,
)

router = APIRouter(prefix="/slot-queue", tags=["Slot Queue"])
read_access = require_roles("owner", "admin", "moderator")
write_access = require_roles("owner", "admin", "moderator")
DEFAULT_TEMPLATE = "Slot call: {kick_username} requested {slot_name} (queue #{position})"


class SettingsUpdate(BaseModel):
    slot_command: str = Field(min_length=2, max_length=30)
    slot_command_enabled: bool
    cooldown_minutes: int = Field(ge=0, le=10080)
    prevent_duplicate_slots: bool | None = None
    discord_channel_id: str | None = Field(default=None, max_length=32)
    discord_notification_enabled: bool = False
    discord_message_template: str = Field(default=DEFAULT_TEMPLATE, min_length=1, max_length=2000)


class GuildUpdate(BaseModel):
    discord_guild_id: str = Field(min_length=17, max_length=20)


class ManualRequest(BaseModel):
    kick_username: str = Field(min_length=1, max_length=100)
    slot_name: str = Field(min_length=1, max_length=150)


class RenamePendingRequest(BaseModel):
    slot_name: str = Field(min_length=1, max_length=150)


def serialize_request(request: SlotRequest):
    return {"id": request.id, "user_id": request.user_id,
            "kick_username": request.kick_username, "slot_name": request.slot_name,
            "status": request.status, "created_at": request.created_at,
            "completed_at": request.completed_at}


def mask_guild(value):
    return f"****{str(value)[-4:]}" if value else "Not configured"


@router.get("/settings")
def get_settings(account: DashboardAccount = Depends(read_access), db: Session = Depends(get_db)):
    settings = get_slot_settings(db, account.streamer_id)
    notification = db.query(DiscordNotification).filter(
        DiscordNotification.streamer_id == account.streamer_id,
        DiscordNotification.event_type == "slot_request",
    ).order_by(DiscordNotification.id.asc()).first()
    streamer = db.query(Streamer).filter(Streamer.id == account.streamer_id).first()
    return {"success": True, "settings": {
        "slot_command": settings.slot_command,
        "slot_command_enabled": settings.slot_command_enabled,
        "cooldown_minutes": settings.cooldown_minutes,
        "prevent_duplicate_slots": settings.prevent_duplicate_slots,
        "discord_guild_masked": mask_guild(streamer.discord_guild_id if streamer else None),
        "can_edit_discord_guild": account.role == "owner",
        "discord_channel_id": notification.channel_id if notification else "",
        "discord_notification_enabled": notification.enabled if notification else False,
        "discord_message_template": notification.message_template if notification else DEFAULT_TEMPLATE,
    }}


@router.patch("/settings")
def update_settings(payload: SettingsUpdate,
                    account: DashboardAccount = Depends(require_owner_or_admin),
                    db: Session = Depends(get_db)):
    command = payload.slot_command.strip().lower()
    if not re.fullmatch(r"![a-z0-9_]{1,29}", command):
        raise HTTPException(400, "Command must begin with ! and contain letters, digits, or underscores.")
    channel = (payload.discord_channel_id or "").strip()
    if channel and (not channel.isdigit() or not 17 <= len(channel) <= 20):
        raise HTTPException(400, "Discord channel ID must be a 17-20 digit number.")
    lock_command_namespace(db, account.streamer_id)
    streamer = db.query(Streamer).filter(Streamer.id == account.streamer_id).first()
    if payload.discord_notification_enabled and (not channel or not streamer or not streamer.discord_guild_id):
        raise HTTPException(400, "Configure the Discord server and notification channel first.")
    settings = slot_row_for_write(db, account.streamer_id)
    try:
        validate_slot_trigger(db, account.streamer_id, command, settings.slot_command)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    notification = db.query(DiscordNotification).filter(
        DiscordNotification.streamer_id == account.streamer_id,
        DiscordNotification.event_type == "slot_request",
    ).order_by(DiscordNotification.id.asc()).first()
    before = {"slot_command": settings.slot_command,
              "enabled": settings.slot_command_enabled,
              "cooldown_minutes": settings.cooldown_minutes,
              "prevent_duplicate_slots": settings.prevent_duplicate_slots}
    try:
        settings.slot_command = command
        settings.slot_command_enabled = payload.slot_command_enabled
        settings.cooldown_minutes = payload.cooldown_minutes
        if payload.prevent_duplicate_slots is not None:
            settings.prevent_duplicate_slots = payload.prevent_duplicate_slots
        if notification is None and channel:
            notification = DiscordNotification(
                streamer_id=account.streamer_id, event_type="slot_request",
                guild_id=str(streamer.discord_guild_id), channel_id=channel,
                message_template=payload.discord_message_template,
                enabled=payload.discord_notification_enabled,
            )
            db.add(notification)
        elif notification is not None:
            notification.guild_id = str(streamer.discord_guild_id or "")
            notification.channel_id = channel
            notification.message_template = payload.discord_message_template
            notification.enabled = payload.discord_notification_enabled and bool(channel)
        record_audit_log(db, streamer_id=account.streamer_id,
            action="slot_queue_settings_updated", actor_role=account.role,
            target_type="slot_queue", before_data=before,
            after_data={"slot_command": command,
                "enabled": settings.slot_command_enabled,
                "cooldown_minutes": payload.cooldown_minutes,
                "prevent_duplicate_slots": settings.prevent_duplicate_slots,
                "notifications_enabled": payload.discord_notification_enabled},
            source="dashboard")
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"success": True, "message": "Slot Queue settings saved."}


@router.patch("/discord-server")
def update_discord_server(payload: GuildUpdate,
                          account: DashboardAccount = Depends(require_owner),
                          db: Session = Depends(get_db)):
    """Only the streamer owner may change this tenant's linked Discord server."""
    new_id = payload.discord_guild_id.strip()
    if not new_id.isdigit():
        raise HTTPException(400, "Discord Server ID must contain only numbers.")
    try:
        streamer = db.query(Streamer).filter(
            Streamer.id == account.streamer_id,
            Streamer.is_active.is_(True),
        ).with_for_update().first()
        if streamer is None:
            raise HTTPException(404, "Streamer not found.")
        if streamer.discord_guild_id == new_id:
            return {"success": True, "message": "Discord server is unchanged."}
        duplicate = db.query(Streamer).filter(
            Streamer.discord_guild_id == new_id, Streamer.id != streamer.id
        ).first()
        if duplicate:
            raise HTTPException(409, "This Discord server belongs to another streamer.")
        old_masked = mask_guild(streamer.discord_guild_id)
        streamer.discord_guild_id = new_id
        # Never automatically send to the old channel after linking a new guild.
        notifications = db.query(DiscordNotification).filter(
            DiscordNotification.streamer_id == account.streamer_id,
            DiscordNotification.event_type == "slot_request",
        ).all()
        for notification in notifications:
            notification.guild_id = new_id
            notification.channel_id = ""
            notification.enabled = False
        record_audit_log(db, streamer_id=account.streamer_id,
            action="slot_queue_discord_server_changed", actor_role=account.role,
            target_type="streamer", target_id=str(streamer.id),
            before_data={"discord_guild_masked": old_masked},
            after_data={"discord_guild_masked": mask_guild(new_id),
                        "notifications_enabled": False}, source="dashboard")
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Discord server is already linked to another streamer.")
    except Exception:
        db.rollback()
        raise
    return {"success": True,
            "message": "Discord server updated. Configure a new channel and ensure the bot has joined the server."}


@router.get("/requests")
def list_requests(status: str = Query(default="pending"),
                  limit: int = Query(default=100, ge=1, le=200),
                  account: DashboardAccount = Depends(read_access),
                  db: Session = Depends(get_db)):
    if status not in {"pending", "completed", "removed", "all"}:
        raise HTTPException(400, "Invalid queue status.")
    query = db.query(SlotRequest).filter(SlotRequest.streamer_id == account.streamer_id)
    if status != "all":
        query = query.filter(SlotRequest.status == status)
    if status == "pending":
        query = query.order_by(SlotRequest.created_at.asc(), SlotRequest.id.asc())
    else:
        query = query.order_by(SlotRequest.created_at.desc(), SlotRequest.id.desc())
    return {"success": True, "requests": [serialize_request(row) for row in query.limit(limit).all()]}


@router.post("/requests")
def add_manual_request(payload: ManualRequest,
                       account: DashboardAccount = Depends(write_access),
                       db: Session = Depends(get_db)):
    username = payload.kick_username.strip()
    slot_name = payload.slot_name.strip()
    if not username or not slot_name:
        raise HTTPException(400, "Kick username and slot name are required.")
    message = submit_slot_request(db, account.streamer_id, username, slot_name)
    if "added to the slot queue" not in message:
        raise HTTPException(400, message)
    return {"success": True, "message": message}


def finish_request(db: Session, account: DashboardAccount, request: SlotRequest, status: str):
    if request.status != "pending":
        raise HTTPException(409, "Only pending requests can be changed.")
    request.status = status
    request.completed_at = datetime.now(timezone.utc)
    # Only finishing the newest request resets its cooldown. Completing an
    # older pending request must not cancel a newer request's cooldown.
    newest_id = db.query(SlotRequest.id).filter(
        SlotRequest.streamer_id == account.streamer_id,
        SlotRequest.user_id == request.user_id,
    ).order_by(SlotRequest.created_at.desc(), SlotRequest.id.desc()).first()
    if newest_id is not None and newest_id[0] == request.id:
        db.query(SlotCooldown).filter(
            SlotCooldown.streamer_id == account.streamer_id,
            SlotCooldown.user_id == request.user_id,
        ).delete(synchronize_session=False)
    record_audit_log(db, streamer_id=account.streamer_id,
        action=f"slot_request_{status}", actor_role=account.role,
        target_type="slot_request", target_id=str(request.id),
        after_data={"status": status, "slot_name": request.slot_name},
        source="dashboard")
    db.commit()
    return {"success": True, "request": serialize_request(request)}


@router.patch("/requests/{request_id}")
def rename_pending_request(request_id: int, payload: RenamePendingRequest,
                           account: DashboardAccount = Depends(write_access),
                           db: Session = Depends(get_db)):
    """Correct a pending slot name without changing its queue position."""
    name = payload.slot_name.strip()
    if not name:
        raise HTTPException(400, "Slot name cannot be blank.")
    try:
        lock_command_namespace(db, account.streamer_id)
        request = db.query(SlotRequest).filter(
            SlotRequest.id == request_id,
            SlotRequest.streamer_id == account.streamer_id,
        ).with_for_update().first()
        if request is None:
            raise HTTPException(404, "Slot request not found.")
        if request.status != "pending":
            raise HTTPException(409, "Only pending requests can be edited.")
        if name == request.slot_name:
            return {"success": True, "request": serialize_request(request)}
        from backend.app.services.builtin_chat_commands import read_slot_settings
        settings = read_slot_settings(db, account.streamer_id)
        if settings and settings.prevent_duplicate_slots and duplicate_pending_slot(db, account.streamer_id, name, exclude_id=request.id):
            raise HTTPException(409, "This slot is already in the queue.")
        previous = request.slot_name
        request.slot_name = name
        record_audit_log(db, streamer_id=account.streamer_id,
            action="slot_request_renamed", actor_role=account.role,
            target_type="slot_request", target_id=str(request.id),
            before_data={"slot_name": previous}, after_data={"slot_name": name},
            source="dashboard")
        db.commit()
        return {"success": True, "request": serialize_request(request)}
    except Exception:
        db.rollback()
        raise


@router.post("/requests/{request_id}/complete")
def complete_request(request_id: int,
                     account: DashboardAccount = Depends(write_access),
                     db: Session = Depends(get_db)):
    request = db.query(SlotRequest).filter(
        SlotRequest.id == request_id, SlotRequest.streamer_id == account.streamer_id
    ).with_for_update().first()
    if request is None:
        raise HTTPException(404, "Slot request not found.")
    return finish_request(db, account, request, "completed")


@router.post("/requests/{request_id}/remove")
def remove_request(request_id: int,
                   account: DashboardAccount = Depends(write_access),
                   db: Session = Depends(get_db)):
    request = db.query(SlotRequest).filter(
        SlotRequest.id == request_id, SlotRequest.streamer_id == account.streamer_id
    ).with_for_update().first()
    if request is None:
        raise HTTPException(404, "Slot request not found.")
    return finish_request(db, account, request, "removed")


@router.post("/advance")
def advance_queue(account: DashboardAccount = Depends(write_access),
                  db: Session = Depends(get_db)):
    request = db.query(SlotRequest).filter(
        SlotRequest.streamer_id == account.streamer_id,
        SlotRequest.status == "pending",
    ).order_by(SlotRequest.created_at.asc(), SlotRequest.id.asc()).with_for_update().first()
    if request is None:
        raise HTTPException(404, "Slot queue is empty.")
    return finish_request(db, account, request, "completed")


@router.post("/pick-random")
def pick_random(account: DashboardAccount = Depends(write_access),
                db: Session = Depends(get_db)):
    """Unbiased random pending request selection, without consuming it."""
    try:
        # Lock pending requests while picking to serialize with completion.
        candidates = db.query(SlotRequest).filter(
            SlotRequest.streamer_id == account.streamer_id,
            SlotRequest.status == "pending",
        ).order_by(SlotRequest.id.asc()).with_for_update().all()
        if not candidates:
            raise HTTPException(404, "No pending requests to select.")
        selected = secrets.choice(candidates)
        snapshot = serialize_request(selected)
        record_audit_log(db, streamer_id=account.streamer_id,
            action="slot_request_randomly_selected", actor_role=account.role,
            target_type="slot_request", target_id=str(selected.id),
            after_data={"request_id": selected.id,
                        "kick_username": selected.kick_username,
                        "slot_name": selected.slot_name,
                        "candidate_count": len(candidates)},
            source="dashboard")
        db.commit()
        return {"success": True, "request": snapshot,
                "candidate_count": len(candidates)}
    except Exception:
        db.rollback()
        raise


@router.get("/last-pick")
def last_random_pick(account: DashboardAccount = Depends(read_access),
                     db: Session = Depends(get_db)):
    event = db.query(AuditLog).filter(
        AuditLog.streamer_id == account.streamer_id,
        AuditLog.action == "slot_request_randomly_selected",
    ).order_by(AuditLog.id.desc()).first()
    return {"success": True, "selection": event.after_data if event else None,
            "selected_at": event.created_at if event else None}


@router.delete("/history")
def clear_history(status: str = Query(default="all"),
                  account: DashboardAccount = Depends(require_owner_or_admin),
                  db: Session = Depends(get_db)):
    if status not in {"all", "completed", "removed"}:
        raise HTTPException(400, "Only completed/removed history can be cleared.")
    allowed = ["completed", "removed"] if status == "all" else [status]
    try:
        count = db.query(SlotRequest).filter(
            SlotRequest.streamer_id == account.streamer_id,
            SlotRequest.status.in_(allowed),
        ).delete(synchronize_session=False)
        record_audit_log(db, streamer_id=account.streamer_id,
            action="slot_queue_history_cleared", actor_role=account.role,
            target_type="slot_queue", after_data={"status": status, "deleted": count},
            source="dashboard")
        db.commit()
        return {"success": True, "deleted": count,
                "message": f"Deleted {count} finished slot request(s). Pending requests were preserved."}
    except Exception:
        db.rollback()
        raise


@router.get("/notifications")
def notification_history(account: DashboardAccount = Depends(read_access),
                         db: Session = Depends(get_db)):
    deliveries = db.query(NotificationDelivery).filter(
        NotificationDelivery.streamer_id == account.streamer_id,
        NotificationDelivery.event_type == "slot_request",
    ).order_by(NotificationDelivery.id.desc()).limit(30).all()
    return {"success": True, "deliveries": [
        {"id": d.id, "status": d.status, "attempts": d.attempts,
         "last_error": d.last_error, "created_at": d.created_at,
         "delivered_at": d.delivered_at} for d in deliveries]}
