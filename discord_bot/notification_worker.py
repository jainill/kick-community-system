"""Deliver queued Discord notifications using the existing connected bot.

Legacy notices retain bounded retries. New economy notices never blindly
retry a send whose outcome is uncertain.
"""
import logging
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import tasks
from sqlalchemy import or_

from backend.app.database.connection import SessionLocal
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.models.streamer import Streamer
from backend.app.services.shop_notifications import batch_due_rewards, current_destination, POINTS, PURCHASE

logger = logging.getLogger(__name__)

ACTIVE_POLL_SECONDS = 1
MAX_IDLE_POLL_SECONDS = 5


def next_poll_interval(previous, worked):
    """Back off empty polls only; restore normal throughput on work or error."""
    return ACTIVE_POLL_SECONDS if worked else min(MAX_IDLE_POLL_SECONDS, previous * 2)


def attach_notification_worker(bot: discord.Client):
    @tasks.loop(seconds=ACTIVE_POLL_SECONDS)
    async def deliver_pending_notifications():
        # Claim one eligible record before making an external API call.
        db = SessionLocal()
        worked = False
        delivery_id = None
        guild_id = None
        channel_id = None
        content = None
        try:
            now = datetime.now(timezone.utc)
            recovered = db.query(NotificationDelivery).filter(
                NotificationDelivery.event_type.in_((POINTS, PURCHASE)),
                NotificationDelivery.status == "sending",
                NotificationDelivery.next_retry_at <= now,
            ).update({"status": "uncertain", "last_error": "Send interrupted; not automatically retried."}, synchronize_session=False)
            worked = bool(recovered)
            db.commit()
            # Commit batch construction before claiming a delivery. Bounded work
            # keeps reward bursts from starving ordinary notifications.
            for _ in range(5):
                if not batch_due_rewards(db, now):
                    db.rollback()
                    break
                worked = True
                db.commit()
            delivery = db.query(NotificationDelivery).join(
                Streamer, Streamer.id == NotificationDelivery.streamer_id
            ).filter(
                Streamer.is_active.is_(True),
                NotificationDelivery.status == "pending",
                NotificationDelivery.attempts < NotificationDelivery.max_attempts,
                or_(NotificationDelivery.next_retry_at.is_(None), NotificationDelivery.next_retry_at <= now),
            ).order_by(NotificationDelivery.created_at, NotificationDelivery.id).with_for_update(skip_locked=True).first()
            if delivery is None:
                deliver_pending_notifications.change_interval(seconds=next_poll_interval(
                    deliver_pending_notifications.seconds, worked))
                return
            deliver_pending_notifications.change_interval(seconds=ACTIVE_POLL_SECONDS)
            # The target guild must still be associated with this streamer.
            streamer = db.query(Streamer).filter(Streamer.id == delivery.streamer_id).first()
            if streamer is None or streamer.discord_guild_id != delivery.destination_guild_id:
                delivery.status = "failed"
                delivery.last_error = "Notification guild no longer matches streamer configuration."
                db.commit()
                return
            if not current_destination(db, delivery):
                delivery.status = "cancelled"
                delivery.last_error = "Notification settings changed or disabled."
                db.commit()
                return
            delivery.status = "sending"
            delivery.attempts += 1
            if delivery.event_type in (POINTS, PURCHASE):
                delivery.next_retry_at = now + timedelta(minutes=5)
            delivery_id = delivery.id
            guild_id = int(delivery.destination_guild_id)
            channel_id = int(delivery.destination_channel_id)
            content = delivery.message_content
            db.commit()
        except Exception:
            db.rollback()
            deliver_pending_notifications.change_interval(seconds=ACTIVE_POLL_SECONDS)
            logger.exception("Failed to claim notification delivery")
            return
        finally:
            db.close()

        if delivery_id is None:
            return

        sent_id = None
        send_error = None
        try:
            guild = bot.get_guild(guild_id)
            if guild is None:
                raise RuntimeError("Bot is not connected to the configured Discord server.")
            channel = guild.get_channel(channel_id) or await guild.fetch_channel(channel_id)
            if not hasattr(channel, "send"):
                raise RuntimeError("Configured channel does not support messages.")
            sent = await channel.send(content, allowed_mentions=discord.AllowedMentions.none())
            sent_id = str(sent.id)
        except Exception as exc:
            send_error = str(exc)[:2000]
            logger.warning("Discord delivery %s failed: %s", delivery_id, send_error)

        db = SessionLocal()
        try:
            delivery = db.query(NotificationDelivery).filter(NotificationDelivery.id == delivery_id).first()
            if delivery is None:
                return
            if sent_id:
                delivery.status = "sent"
                delivery.discord_message_id = sent_id
                delivery.delivered_at = datetime.now(timezone.utc)
                delivery.last_error = None
            else:
                delivery.last_error = send_error
                if delivery.event_type in (POINTS, PURCHASE):
                    # A transport failure can occur after acceptance by Discord.
                    # Do not automatically resend an uncertain new economy notice.
                    delivery.status = "uncertain"
                elif delivery.attempts >= delivery.max_attempts:
                    delivery.status = "failed"
                else:
                    delivery.status = "pending"
                    delivery.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=30 * delivery.attempts)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Failed to record notification delivery result")
        finally:
            db.close()

    @deliver_pending_notifications.before_loop
    async def before_delivery_loop():
        await bot.wait_until_ready()

    if not deliver_pending_notifications.is_running():
        deliver_pending_notifications.start()
