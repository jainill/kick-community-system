from dotenv import dotenv_values
import json
import logging
from backend.app.services.performance_timing import webhook_timing, timed_stage

from fastapi import APIRouter, HTTPException, Request

from backend.app.database.connection import SessionLocal
from backend.app.core.config import get_settings
from backend.app.services.live_chat_store import record_chat_message
from backend.app.services.economy_rewards import award_chat, load_rules
from backend.app.models.streamer import Streamer
from backend.app.services.kick_webhook_service import verify_kick_webhook
from backend.app.services.kick_token_service import get_valid_kick_credentials
from backend.app.services.kick_chat_service import send_kcms_chat_reply
from backend.app.services.mixed_chat_delivery import send_mixed_reply, trial_enabled
from backend.app.models.platform_kick_bot import PlatformKickBot
from backend.app.services.kick_command_service import handle_signup
from backend.app.services.custom_chat_commands import handle_custom_command
from backend.app.services.builtin_chat_commands import (
    SPECS, FIXED, RESERVED_DEFAULTS, load_builtin_commands, resolve_builtin, triggers,
    can_invoke_builtin, render_builtin_response, command_help,
)
from backend.app.services.webhook_delivery_guard import fresh_timestamp, claim_chat_event, finish_chat_event
from backend.app.services.community_points_service import (
    get_user_points, get_user_rank, get_leaderboard,
)
from backend.app.services.shop_chat_reply import compose_shop_reply, send_shop_reply, delivery_ack
from backend.app.services.live_feature_policy import disabled_live_features
from backend.app.services.shop_notifications import stage_reward_notice
from backend.app.services.community_shop_service import (
    get_shop_items, purchase_shop_item,
)
from backend.app.services.giveaway_claim_service import confirm_from_chat
from backend.app.services.giveaway_service import enter_giveaway, normalize_giveaway_keyword
from backend.app.models.giveaway import Giveaway
from backend.app.models.shop_item import ShopItem
from backend.app.services.slot_queue_service import (
    get_slot_settings, submit_slot_request, get_slot_queue,
)

router = APIRouter(tags=["Kick Webhooks"])
logger = logging.getLogger(__name__)


def find_shop_command_item(db, streamer_id: int, trigger: str):
    """Resolve a configured shop purchase trigger within the current tenant."""
    if not trigger.startswith("!"):
        return None
    candidates = (
        db.query(ShopItem)
        .filter(
            ShopItem.streamer_id == streamer_id,
            ShopItem.enabled.is_(True),
            ShopItem.purchase_command.isnot(None),
        )
        .all()
    )
    for item in candidates:
        if (item.purchase_command or "").strip().casefold() == trigger.casefold():
            return item
    return None


def reward_sender_allowed(sender_id, broadcaster_id, streamer_slug, app_env):
    """Permit broadcaster reward testing only in the development workspace."""
    return str(sender_id) != str(broadcaster_id) or (
        app_env == "development" and streamer_slug == "development"
    )


async def process_chat_message(db, streamer, payload, message_id):
    sender = payload.get("sender") or {}
    content = payload.get("content")
    if not isinstance(sender, dict) or not isinstance(content, str):
        return
    username = sender.get("username", "")
    message = content.strip()

    if not message:
        return

    credentials = await get_valid_kick_credentials(db, streamer.id)
    if credentials is None:
        return


    # The KCMS platform bot must never process its own outgoing messages.
    platform_bot = db.query(PlatformKickBot).filter(
        PlatformKickBot.id == 1,
        PlatformKickBot.is_connected.is_(True),
    ).first()
    if platform_bot and str(sender.get("user_id")) == str(platform_bot.kick_user_id):
        return

    disabled_live = disabled_live_features(db, streamer.id)

    # Reward only ordinary viewer messages; never interfere with existing command processing.
    if not message.startswith("!") and reward_sender_allowed(
        sender.get("user_id"), credentials["kick_user_id"], streamer.slug, get_settings().APP_ENV
    ):
        try:
            if "points-shop" in disabled_live:
                rules = None
            else:
                rules = load_rules(db, streamer.id)
            with timed_stage("economy_rewards"):
                if rules and ((rules.chat_enabled and rules.chat_points) or (rules.daily_enabled and rules.daily_points)):
                    # Same checkout, no savepoint for disabled tenants. This is before
                    # any command/giveaway side effects; a failed grant cannot block them.
                    savepoint = db.begin_nested()
                    awards = award_chat(db, streamer.id, sender, message, message_id, rules=rules)
                    if awards:
                        try:
                            with db.begin_nested():
                                staged = stage_reward_notice(db, streamer.id, username, message_id, awards, rules.chat_interval_seconds)
                                db.flush()
                                if 'daily' in awards:
                                    logger.info("Daily reward notice staging for streamer %s: %s", streamer.id, staged)
                        except Exception:
                            logger.warning("Reward notification queueing failed for streamer %s", streamer.id)
                        savepoint.commit()
                        db.commit()
                    else:
                        savepoint.rollback()
        except Exception:
            db.rollback()
            logger.warning("Chat reward processing failed for streamer %s", streamer.id)

    command_word = message.split(maxsplit=1)[0].casefold()
    shop_command_item = find_shop_command_item(db, streamer.id, command_word)
    slot_settings = get_slot_settings(db, streamer.id)
    configs = load_builtin_commands(db, streamer.id, slot_settings)
    builtin = resolve_builtin(configs, command_word)
    shop_attempt = command_word == "!shop" or bool(builtin and builtin["key"] == "shop")
    shop_trace = shop_attempt and get_settings().APP_ENV == "development" and streamer.slug == "development"
    trace_logger = logging.getLogger("uvicorn.error")
    if shop_trace:
        trace_logger.info("Shop command received for streamer %s; resolved=%s", streamer.id, bool(builtin and builtin["key"] == "shop"))
    # Keep the pre-existing shop-before-slot precedence for any legacy collision.
    # New collisions are rejected by every dashboard configuration writer.
    if builtin and builtin['key'] == 'slot' and shop_command_item is not None:
        builtin = None

    # Confirm a pending 30-second winner claim, including when the winner is
    # the broadcaster in our development workspace. Do not reply to claim messages.
    if "giveaways" not in disabled_live and confirm_from_chat(db, streamer.id, sender.get("user_id"), username):
        logger.info("Winner chat confirmation received for streamer %s", streamer.id)

    if str(sender.get("user_id")) == str(credentials["kick_user_id"]):
        allow_dev_slot_test = (
            streamer.slug == "development"
            and dotenv_values(".env").get("KCMS_ALLOW_BROADCASTER_SLOT_TEST") == "1"
            and slot_settings.slot_command_enabled
            and builtin is not None and builtin['key'] == 'slot'
            and len(message.split(maxsplit=1)) == 2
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

        # Built-in points/shop commands are normally ignored from the broadcaster
        # to avoid accidental self-interactions. Permit them ONLY in the isolated
        # development tenant when the existing explicit test flag is set.
        # Other streamer tenants retain their current broadcaster filtering.
        allow_dev_points_shop_test = (
            streamer.slug == "development"
            and dotenv_values(".env").get("KCMS_ALLOW_BROADCASTER_COMMAND_TEST") == "1"
            and builtin is not None and builtin['key'] in {"signup", "points", "rank", "top", "shop", "buy"}
        )
        # Explicit moderator/broadcaster permission can authorize the broadcaster.
        # With default permissions the original broadcaster filter is unchanged.
        allow_explicit_builtin = bool(builtin and builtin['configured'] and builtin['enabled']
                                      and builtin['permission'] in {'moderator', 'broadcaster'})

        if not (
            allow_dev_slot_test
            or allow_dev_giveaway_test
            or allow_dev_custom_command_test
            or allow_dev_points_shop_test
            or allow_explicit_builtin
            or (
                shop_command_item is not None
                and streamer.slug == "development"
                and dotenv_values(".env").get("KCMS_ALLOW_BROADCASTER_COMMAND_TEST") == "1"
            )
        ):
            if shop_trace:
                trace_logger.info("Shop command excluded by broadcaster policy for streamer %s", streamer.id)
            return


    command_word = message.split(maxsplit=1)[0].casefold()
    known_commands = set(RESERVED_DEFAULTS)
    for config in configs.values():
        if config['key'] != 'slot' or config['enabled'] or config['configured']:
            known_commands.update(triggers(config))
    # Retired default names do not silently activate a different command.
    if builtin is None and command_word in RESERVED_DEFAULTS - FIXED:
        if shop_trace:
            trace_logger.info("Shop default trigger is not configured for streamer %s", streamer.id)
        return

    if shop_command_item is not None:
        known_commands.add(command_word)

    giveaway_response = None
    if "giveaways" not in disabled_live and command_word not in known_commands:
        giveaway_response = enter_giveaway(
            db=db,
            streamer_id=streamer.id,
            kick_username=username,
            message=message,
            kick_message_id=message_id,
        )
    if giveaway_response:
        if giveaway_response in {"Your giveaway entry has been accepted!", "You are already entered in this giveaway."}:
            return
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
    command = parts[0].casefold()
    argument = parts[1].strip() if len(parts) > 1 else ""
    settings = slot_settings
    fields = {}
    split_eligible = bool(builtin and builtin.get("response"))
    if builtin is not None:
        # Apply enabled, permission and shared alias cooldown BEFORE any side effects.
        if not can_invoke_builtin(db, streamer.id, builtin, sender, credentials["kick_user_id"]):
            if builtin['key'] == 'shop' and shop_trace:
                trace_logger.info("Shop command not permitted for streamer %s (enabled/permission/cooldown)", streamer.id)
            return
        command = settings.slot_command.lower() if builtin['key'] == 'slot' else SPECS[builtin['key']][0]

    if "points-shop" in disabled_live and (command in {"!points", "!rank", "!top", "!shop", "!buy"} or shop_command_item is not None):
        if command == "!shop" and shop_trace:
            trace_logger.info("Shop command disabled by live policy for streamer %s", streamer.id)
        return
    if "slot-queue" in disabled_live and (command == "!queue" or (builtin and builtin['key'] == 'slot') or command == settings.slot_command.lower()):
        return

    if command == "!ping":
        response = "Pong! Kick Community Manager is online."

    elif command == "!help":
        response = command_help(configs)

    elif command == "!signup":
        response = handle_signup(db, streamer.id, username)

    elif command == "!points":
        points = get_user_points(db, streamer.id, username)
        if points is not None:
            fields['points'] = points
        response = (
            f"@{username}, you have {points} points."
            if points is not None
            else "You are not registered in this community."
        )

    elif command == "!rank":
        result = get_user_rank(db, streamer.id, username)
        if result is not None:
            fields.update(rank=result[0], points=result[1])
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
                f"{index} {user.kick_username} {points}"
                for index, (user, points) in enumerate(leaderboard, start=1)
            ]
            fields['leaderboard'] = "  ".join(entries)
            response = "Top members  " + fields['leaderboard']

    elif command == "!shop":
        response, shop_link = compose_shop_reply(db, streamer, get_settings(), builtin, username, argument)
        broadcaster_id = (payload.get("broadcaster") or {}).get("user_id")
        if broadcaster_id is not None:
            if shop_trace:
                trace_logger.info("Shop reply dispatch for streamer %s; link_present=%s; length=%s", streamer.id, bool(shop_link), len(response))
            result = await send_shop_reply(send_kcms_chat_reply, db, streamer.id, int(broadcaster_id), response, shop_link)
            if shop_trace:
                trace_logger.info("Shop reply acknowledgement for streamer %s: %s", streamer.id, delivery_ack(result))
        else:
            logger.warning("Shop reply missing broadcaster for streamer %s", streamer.id)
        return

    elif command == "!buy":
        response = (
            purchase_shop_item(db, streamer.id, username, argument, notify=True, kick_message_id=message_id)
            if argument
            else f"Usage: {configs['buy']['name']} <item name>"
        )

    elif shop_command_item is not None and command != "!buy":
        response = purchase_shop_item(
            db, streamer.id, username, shop_command_item.name, notify=True, kick_message_id=message_id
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
        if "commands" in disabled_live:
            return
        split_eligible = True
        response = handle_custom_command(
            db, streamer.id, message, sender, credentials["kick_user_id"]
        )
        if not response:
            return

    # Kick may retry a webhook after a network timeout. The queue already
    # accepted this message; do not create an extra "duplicate" chat reply.
    if response in ("This slot request was already received.", "This purchase was already received."):
        return
    response = render_builtin_response(builtin, response, username, argument, fields)

    broadcaster = payload.get("broadcaster") or {}
    broadcaster_id = broadcaster.get("user_id")
    if broadcaster_id is None:
        return

    if split_eligible and trial_enabled(streamer, get_settings()):
        await send_mixed_reply(send_kcms_chat_reply, db, int(broadcaster_id), response, enabled=True)
    else:
        await send_kcms_chat_reply(
            db=db,
            broadcaster_user_id=int(broadcaster_id),
            message=response,
        )


MAX_WEBHOOK_BODY_BYTES = 2 * 1024 * 1024


async def read_bounded_webhook_body(request: Request) -> bytes:
    # Check actual streamed bytes, not just the untrusted Content-Length.
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) > MAX_WEBHOOK_BODY_BYTES - len(body):
            raise HTTPException(413, "Webhook payload too large.")
        body.extend(chunk)
    return bytes(body)


@router.post("/webhooks/kick")
async def receive_kick_webhook(request: Request):
    with webhook_timing():
        raw_body = await read_bounded_webhook_body(request)
        message_id = request.headers.get("Kick-Event-Message-Id")
        timestamp = request.headers.get("Kick-Event-Message-Timestamp")
        signature = request.headers.get("Kick-Event-Signature")
        event_type = request.headers.get("Kick-Event-Type")

        if not message_id or not message_id.strip() or len(message_id) > 100 or not fresh_timestamp(timestamp):
            raise HTTPException(status_code=401, detail="Missing or stale Kick webhook timestamp or event ID.")

        with timed_stage("signature"):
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

        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Invalid webhook payload.")
        if event_type != "chat.message.sent":
            return {"success": True, "ignored": True}

        broadcaster = payload.get("broadcaster") or {}
        if not isinstance(broadcaster, dict):
            raise HTTPException(status_code=400, detail="Invalid broadcaster in webhook payload.")
        broadcaster_id = broadcaster.get("user_id")
        if broadcaster_id is None:
            return {"success": True, "ignored": True}

        db = SessionLocal()
        try:
            with timed_stage("streamer_lookup"):
                streamer = (
                    db.query(Streamer)
                    .filter(
                        Streamer.kick_channel_id == str(broadcaster_id),
                        Streamer.is_active.is_(True),
                    )
                    .first()
                )

            if streamer is None:
                return {"success": True, "ignored": True}
            streamer_id = streamer.id

            # Claim the signed delivery durably BEFORE any business side effects.
            # The existing unique constraint prevents concurrent and post-restart repeats.
            try:
                with timed_stage("claim"):
                    if not claim_chat_event(db, streamer_id, message_id):
                        return {"success": True, "duplicate": True}
            except Exception as exc:
                db.rollback()
                logger.exception("Could not claim Kick event for streamer %s", streamer_id)
                raise HTTPException(status_code=503, detail="Webhook storage temporarily unavailable.") from exc

            failed = False
            try:
                with timed_stage("dispatch"):
                    record_chat_message(streamer_id, payload, message_id)
                    await process_chat_message(db, streamer, payload, message_id)
            except Exception:
                db.rollback()
                failed = True
                logger.exception("Kick chat processing failed for streamer %s", streamer_id)
            try:
                with timed_stage("finish"):
                    finish_chat_event(db, streamer_id, message_id, failed=failed)
            except Exception:
                db.rollback()
                failed = True
                logger.exception("Could not update Kick delivery status for streamer %s", streamer_id)
            # At-most-once: a partial purchase/slot/etc. may already have committed.
            # A retry cannot safely repeat the business operation or chat reply.
            return {"success": True, "accepted": True, "processing_failed": failed}
        finally:
            db.close()
