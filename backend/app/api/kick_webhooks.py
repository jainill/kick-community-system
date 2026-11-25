from dotenv import dotenv_values
import json
import logging

from fastapi import APIRouter, HTTPException, Request

from backend.app.database.connection import SessionLocal
from backend.app.services.live_chat_store import record_chat_message
from backend.app.models.streamer import Streamer
from backend.app.services.kick_webhook_service import verify_kick_webhook
from backend.app.services.kick_token_service import get_valid_kick_credentials
from backend.app.services.kick_chat_service import send_kcms_chat_reply
from backend.app.models.platform_kick_bot import PlatformKickBot
from backend.app.services.kick_command_service import handle_signup
from backend.app.services.custom_chat_commands import handle_custom_command
from backend.app.services.community_points_service import (
    get_user_points, get_user_rank, get_leaderboard,
)
from backend.app.services.community_shop_service import (
    get_shop_items, purchase_shop_item,
)
from backend.app.services.giveaway_claim_service import confirm_from_chat
from backend.app.services.giveaway_service import enter_giveaway, normalize_giveaway_keyword
from backend.app.models.giveaway import Giveaway
from backend.app.services.slot_queue_service import (
    get_slot_settings, submit_slot_request, get_slot_queue,
)

router = APIRouter(tags=["Kick Webhooks"])
logger = logging.getLogger(__name__)


async def process_chat_message(db, streamer, payload, message_id):
    sender = payload.get("sender") or {}
    username = sender.get("username", "")
    message = (payload.get("content") or "").strip()

    if not message:
        return

    credentials = await get_valid_kick_credentials(db, streamer.id)
    if credentials is None:
        return

    logger.warning(
        "KCMS DEBUG chat sender=%s command=%s broadcaster=%s",
        username,
        message.split(maxsplit=1)[0].lower(),
        str(sender.get("user_id")) == str(credentials["kick_user_id"]),
    )

    # The KCMS platform bot must never process its own outgoing messages.
    platform_bot = db.query(PlatformKickBot).filter(
        PlatformKickBot.id == 1,
        PlatformKickBot.is_connected.is_(True),
    ).first()
    if platform_bot and str(sender.get("user_id")) == str(platform_bot.kick_user_id):
        return

    # Confirm a pending 30-second winner claim, including when the winner is
    # the broadcaster in our development workspace. Do not reply to claim messages.
    if confirm_from_chat(db, streamer.id, sender.get("user_id"), username):
        logger.info("Winner chat confirmation received for streamer %s", streamer.id)

    if str(sender.get("user_id")) == str(credentials["kick_user_id"]):
        import os

        slot_settings = get_slot_settings(db, streamer.id)
        allow_dev_slot_test = (
            streamer.slug == "development"
            and dotenv_values(".env").get("KCMS_ALLOW_BROADCASTER_SLOT_TEST") == "1"
            and slot_settings.slot_command_enabled
            and message.lower().startswith(slot_settings.slot_command.lower() + " ")
        )

        # Development-only: broadcaster may test an active giveaway keyword.
        # This never enables broadcaster giveaway entries for client streamers.
        allow_dev_giveaway_test = False
        if (
            streamer.slug == "development"
            and dotenv_values(".env").get("KCMS_ALLOW_BROADCASTER_GIVEAWAY_TEST") == "1"
        ):
            active_giveaway = db.query(Giveaway).filter(
                Giveaway.streamer_id == streamer.id,
                Giveaway.is_active.is_(True),
            ).order_by(Giveaway.id.desc()).first()
            if active_giveaway:
                allow_dev_giveaway_test = (
                    normalize_giveaway_keyword(message)
                    == normalize_giveaway_keyword(active_giveaway.keyword)
                )

        # Allow testing configured custom commands from the broadcaster only
        # for the isolated development tenant, under an explicit local flag.
        allow_dev_custom_command_test = False
        if (
            streamer.slug == "development"
            and dotenv_values(".env").get("KCMS_ALLOW_BROADCASTER_COMMAND_TEST") == "1"
        ):
            from backend.app.models.chat_command import ChatCommand

            trigger = message.split(maxsplit=1)[0].casefold()
            if trigger.startswith("!"):
                configured_commands = db.query(ChatCommand).filter(
                    ChatCommand.streamer_id == streamer.id,
                    ChatCommand.enabled.is_(True),
                ).all()
                allow_dev_custom_command_test = any(
                    trigger == (command.name or "").casefold()
                    or trigger in [str(alias).casefold() for alias in (command.aliases or [])]
                    for command in configured_commands
                )

        if not (allow_dev_slot_test or allow_dev_giveaway_test or allow_dev_custom_command_test):
            return


    command_word = message.split(maxsplit=1)[0].lower()
    slot_settings = get_slot_settings(db, streamer.id)
    known_commands = {
        "!ping", "!help", "!signup", "!points",
        "!rank", "!top", "!shop", "!buy", "!queue",
    }

    if slot_settings.slot_command_enabled:
        known_commands.add(slot_settings.slot_command.lower())

    giveaway_response = None
    if command_word not in known_commands:
        giveaway_response = enter_giveaway(
            db=db,
            streamer_id=streamer.id,
            kick_username=username,
            message=message,
            kick_message_id=message_id,
        )
    if giveaway_response:
        broadcaster = payload.get("broadcaster") or {}
        broadcaster_id = broadcaster.get("user_id")

        if broadcaster_id is not None:
            await send_kcms_chat_reply(
                db=db,
                broadcaster_user_id=int(broadcaster_id),
                message=giveaway_response,

            )
        return

    parts = message.split(maxsplit=1)
    command = parts[0].lower()
    argument = parts[1].strip() if len(parts) > 1 else ""

    settings = get_slot_settings(db, streamer.id)

    if command == "!ping":
        response = "Pong! Kick Community Manager is online."

    elif command == "!help":
        response = (
            f"Commands: !ping, !help, !signup, !points, !rank, "
            f"!top, !shop, !buy <item>, {settings.slot_command} <slot>, !queue."
        )

    elif command == "!signup":
        response = handle_signup(db, streamer.id, username)

    elif command == "!points":
        points = get_user_points(db, streamer.id, username)
        response = (
            f"@{username}, you have {points} points."
            if points is not None
            else "You are not registered in this community."
        )

    elif command == "!rank":
        result = get_user_rank(db, streamer.id, username)
        response = (
            f"@{username}, your rank is #{result[0]} with {result[1]} points."
            if result is not None
            else "You are not registered in this community."
        )

    elif command == "!top":
        leaderboard = get_leaderboard(db, streamer.id)
        if not leaderboard:
            response = "The leaderboard is currently empty."
        else:
            entries = [
                f"{index}. {user.kick_username}: {points}"
                for index, (user, points) in enumerate(leaderboard, start=1)
            ]
            response = "Top members: " + " | ".join(entries)

    elif command == "!shop":
        items = get_shop_items(db, streamer.id)
        if not items:
            response = "The community shop is currently empty."
        else:
            entries = [
                f"{item.name}: {item.price} points"
                for item in items[:8]
            ]
            response = "Community shop: " + " | ".join(entries)

    elif command == "!buy":
        response = (
            purchase_shop_item(db, streamer.id, username, argument)
            if argument
            else "Usage: !buy <item name>"
        )

    elif command == "!queue":
        queue = get_slot_queue(db, streamer.id)
        if not queue:
            response = "The slot queue is currently empty."
        else:
            entries = [
                f"{index}. {item.kick_username}: {item.slot_name}"
                for index, item in enumerate(queue, start=1)
            ]
            response = "Slot queue: " + " | ".join(entries)

    elif command == settings.slot_command.lower() and settings.slot_command_enabled:
        response = (
            submit_slot_request(db, streamer.id, username, argument, kick_message_id=message_id)
            if argument
            else f"Usage: {settings.slot_command} <slot name>"
        )

    else:
        response = handle_custom_command(
            db, streamer.id, message, sender, credentials["kick_user_id"]
        )
        if not response:
            return

    broadcaster = payload.get("broadcaster") or {}
    broadcaster_id = broadcaster.get("user_id")
    if broadcaster_id is None:
        return

    await send_kcms_chat_reply(
        db=db,
        broadcaster_user_id=int(broadcaster_id),
        message=response,

    )


@router.post("/webhooks/kick")
async def receive_kick_webhook(request: Request):
    raw_body = await request.body()
    message_id = request.headers.get("Kick-Event-Message-Id")
    timestamp = request.headers.get("Kick-Event-Message-Timestamp")
    signature = request.headers.get("Kick-Event-Signature")
    event_type = request.headers.get("Kick-Event-Type")

    verified = await verify_kick_webhook(
        raw_body=raw_body,
        message_id=message_id,
        timestamp=timestamp,
        signature=signature,
    )
    if not verified:
        raise HTTPException(status_code=401, detail="Invalid Kick webhook signature.")

    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Invalid webhook payload.")

    logger.warning("KCMS DEBUG webhook event=%s", event_type)
    if event_type != "chat.message.sent":
        return {"success": True, "ignored": True}

    broadcaster = payload.get("broadcaster") or {}
    broadcaster_id = broadcaster.get("user_id")
    if broadcaster_id is None:
        return {"success": True, "ignored": True}

    db = SessionLocal()
    try:
        streamer = (
            db.query(Streamer)
            .filter(
                Streamer.kick_channel_id == str(broadcaster_id),
                Streamer.is_active.is_(True),
            )
            .first()
        )

        logger.warning(
            "KCMS DEBUG streamer matched=%s",
            streamer.slug if streamer else "NONE",
        )
        if streamer is None:
            return {"success": True, "ignored": True}

        # Save verified events before command filtering, including bot and broadcaster chat.
        record_chat_message(streamer.id, payload, message_id)

        try:
            await process_chat_message(db, streamer, payload, message_id)
        except Exception:
            db.rollback()
            logger.exception(
                "Kick chat processing failed for streamer %s", streamer.id
            )

        return {"success": True, "accepted": True}
    finally:
        db.close()
