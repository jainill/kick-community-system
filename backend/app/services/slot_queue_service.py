"""Streamer-scoped slot queue and Discord delivery outbox."""
from datetime import datetime, timezone
from math import ceil
from sqlalchemy import func
from backend.app.models.user import User
from backend.app.models.streamer import Streamer
from backend.app.models.slot_queue import StreamerChatSettings, SlotRequest, SlotCooldown
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.notification_delivery import NotificationDelivery


def get_slot_settings(db, streamer_id: int):
    settings = db.query(StreamerChatSettings).filter(
        StreamerChatSettings.streamer_id == streamer_id
    ).first()
    if settings is None:
        settings = StreamerChatSettings(
            streamer_id=streamer_id, slot_command="!sc",
            slot_command_enabled=True, cooldown_minutes=60,
        )
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings


def _format_notification(template: str, username: str, slot_name: str, position: int):
    text = template
    for key, value in {
        "kick_username": username, "slot_name": slot_name,
        "position": str(position),
    }.items():
        text = text.replace("{" + key + "}", value)
    return text[:2000]


def normalized_slot_name(value):
    return " ".join(value.split()).casefold()


def duplicate_pending_slot(db, streamer_id, slot_name, exclude_id=None):
    query = db.query(SlotRequest.slot_name).filter_by(streamer_id=streamer_id, status="pending")
    if exclude_id is not None:
        query = query.filter(SlotRequest.id != exclude_id)
    target = normalized_slot_name(slot_name)
    return any(normalized_slot_name(name) == target for (name,) in query)


def submit_slot_request(db, streamer_id: int, kick_username: str,
                        slot_name: str, kick_message_id: str | None = None):
    username = kick_username.strip()
    slot = slot_name.strip()
    if not username or len(username) > 100:
        return "Please provide a valid Kick username."
    if not slot or len(slot) > 150:
        return "Please provide a valid slot name."
    if kick_message_id is not None and len(str(kick_message_id)) > 100:
        return "Invalid Kick message ID."
    try:
        # Initialize settings before taking any locks: get_slot_settings may
        # commit when creating the default row, and commits release row locks.
        settings = get_slot_settings(db, streamer_id)

        # Serialize all slot submissions within this streamer. This protects
        # message-ID deduplication and queue position without a schema change,
        # including simultaneous deliveries for different viewers.
        streamer = db.query(Streamer).filter(
            Streamer.id == streamer_id,
            Streamer.is_active.is_(True),
        ).with_for_update().first()
        if streamer is None:
            db.rollback()
            return "Slot requests are not available for this channel."

        settings = db.query(StreamerChatSettings).filter_by(streamer_id=streamer_id).populate_existing().one()
        user = db.query(User).filter(
            User.streamer_id == streamer_id,
            func.lower(User.kick_username) == username.lower(),
            User.status == "approved",
        ).with_for_update().first()
        if user is None:
            db.rollback()
            return "You must be registered and approved to request a slot."

        if kick_message_id:
            duplicate = db.query(SlotRequest).filter(
                SlotRequest.streamer_id == streamer_id,
                SlotRequest.kick_message_id == str(kick_message_id),
            ).first()
            if duplicate:
                db.rollback()
                return "This slot request was already received."

        if settings.prevent_duplicate_slots and duplicate_pending_slot(db, streamer_id, slot):
            db.rollback()
            return f"{slot} is already in the slot queue. Please request a different slot."

        minutes = settings.cooldown_minutes
        cooldown = db.query(SlotCooldown).filter(
            SlotCooldown.streamer_id == streamer_id,
            SlotCooldown.user_id == user.id,
        ).first()
        latest = db.query(SlotRequest).filter(
            SlotRequest.streamer_id == streamer_id,
            SlotRequest.user_id == user.id,
        ).order_by(SlotRequest.created_at.desc(), SlotRequest.id.desc()).first()
        now = datetime.now(timezone.utc)
        timestamp = cooldown.last_request_at if cooldown else (latest.created_at if latest else None)
        # A completed or removed latest request releases the user immediately.
        # A pending latest request remains subject to the full cooldown, even
        # when the user has more than one older pending request.
        cooldown_active = latest is not None and latest.status == "pending"
        if cooldown_active and timestamp is not None and minutes > 0:
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            remaining_seconds = minutes * 60 - (now - timestamp).total_seconds()
            if remaining_seconds > 0:
                remaining_minutes = ceil(remaining_seconds / 60)
                db.rollback()
                return (f"@{user.kick_username}, please wait another "
                        f"{remaining_minutes} minute(s) before calling another slot.")

        request = SlotRequest(
            streamer_id=streamer_id, user_id=user.id,
            kick_username=user.kick_username, slot_name=slot,
            status="pending", kick_message_id=str(kick_message_id) if kick_message_id else None,
            created_at=now,
        )
        db.add(request)
        if cooldown is None:
            db.add(SlotCooldown(streamer_id=streamer_id,
                                user_id=user.id, last_request_at=now))
        else:
            cooldown.last_request_at = now
        db.flush()
        position = db.query(func.count(SlotRequest.id)).filter(
            SlotRequest.streamer_id == streamer_id,
            SlotRequest.status == "pending",
            SlotRequest.id <= request.id,
        ).scalar() or 1
        notification = db.query(DiscordNotification).filter(
            DiscordNotification.streamer_id == streamer_id,
            DiscordNotification.event_type == "slot_request",
            DiscordNotification.enabled.is_(True),
        ).order_by(DiscordNotification.id.asc()).first()
        if notification is not None and notification.channel_id and notification.guild_id:
            db.add(NotificationDelivery(
                streamer_id=streamer_id, notification_id=notification.id,
                event_type="slot_request",
                idempotency_key=f"slot_request:{request.id}",
                destination_guild_id=notification.guild_id,
                destination_channel_id=notification.channel_id,
                message_content=_format_notification(
                    notification.message_template, user.kick_username, slot, position
                ),
                status="pending", attempts=0, max_attempts=3,
                payload={"request_id": request.id, "user_id": user.id},
            ))
        db.commit()
        return (f"@{user.kick_username}, {slot} added to the slot queue "
                f"at position #{position}.")
    except Exception:
        db.rollback()
        raise


def get_slot_queue(db, streamer_id: int, limit: int = 8):
    return db.query(SlotRequest).filter(
        SlotRequest.streamer_id == streamer_id,
        SlotRequest.status == "pending",
    ).order_by(SlotRequest.created_at.asc(), SlotRequest.id.asc()).limit(limit).all()
