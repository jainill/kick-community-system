"""Deliver queued Discord notifications using the existing connected bot.

Retries are bounded. Send is at-least-once: a crash after Discord accepts a
message but before the database commit can cause a duplicate on recovery.
"""
import logging
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import tasks
from sqlalchemy import or_

from backend.app.database.connection import SessionLocal
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.models.streamer import Streamer

logger = logging.getLogger(__name__)


def attach_notification_worker(bot: discord.Client):
    @tasks.loop(seconds=10)
    async def deliver_pending_notifications():
        # Claim one eligible record before making an external API call.
        db = SessionLocal()
        delivery_id = None
        guild_id = None
        channel_id = None
        content = None
        try:
            now = datetime.now(timezone.utc)
            delivery = db.query(NotificationDelivery).join(
                Streamer, Streamer.id == NotificationDelivery.streamer_id
            ).filter(
                Streamer.is_active.is_(True),
                NotificationDelivery.status == "pending",
                NotificationDelivery.attempts < NotificationDelivery.max_attempts,
                or_(NotificationDelivery.next_retry_at.is_(None), NotificationDelivery.next_retry_at <= now),
            ).order_by(NotificationDelivery.created_at, NotificationDelivery.id).with_for_update(skip_locked=True).first()
            if delivery is None:
                return
            # The target guild must still be associated with this streamer.
            streamer = db.query(Streamer).filter(Streamer.id == delivery.streamer_id).first()
            if streamer is None or streamer.discord_guild_id != delivery.destination_guild_id:
                delivery.status = "failed"
                delivery.last_error = "Notification guild no longer matches streamer configuration."
                db.commit()
                return
            delivery.status = "sending"
            delivery.attempts += 1
            delivery_id = delivery.id
            guild_id = int(delivery.destination_guild_id)
            channel_id = int(delivery.destination_channel_id)
            content = delivery.message_content
            db.commit()
        except Exception:
            db.rollback()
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
                if delivery.attempts >= delivery.max_attempts:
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
