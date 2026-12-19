"""Exercise actual webhook dispatch and command permission functions offline.

External I/O and persistence services are substituted; no provider or DB connection.
"""
import ast
from collections import OrderedDict
from contextlib import nullcontext
import logging
from pathlib import Path
import re
from threading import Lock
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock

ROOT = Path(__file__).resolve().parents[2]


def load(path, names, ns):
    file = ROOT / path
    nodes = []
    for node in ast.parse(file.read_text(encoding="utf-8")).body:
        name = getattr(node, "name", None)
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        if name in names:
            nodes.append(node)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(file), "exec"), ns)


class Field:
    def __init__(self, name):
        self.name = name

    def __eq__(self, value):
        return lambda row: getattr(row, self.name) == value

    def is_(self, value):
        return self == value

    def isnot(self, value):
        return lambda row: getattr(row, self.name) is not value

    def ilike(self, value):
        return lambda row: getattr(row, self.name).lower() == value.lower()


class User:
    id = Field("id")
    streamer_id = Field("streamer_id")
    kick_username = Field("kick_username")
    status = Field("status")


class ChatCommand:
    streamer_id = Field("streamer_id")
    enabled = Field("enabled")


class PlatformKickBot:
    id = Field("id")
    is_connected = Field("is_connected")


class ShopItem:
    streamer_id = Field("streamer_id")
    enabled = Field("enabled")
    purchase_command = Field("purchase_command")


class PointsAccount:
    streamer_id = Field("streamer_id")
    user_id = Field("user_id")


class Query:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *predicates):
        return Query([r for r in self.rows if all(p(r) for p in predicates)])

    def all(self):
        return self.rows

    def first(self):
        return next(iter(self.rows), None)


class CommandAccessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        ns = dict(re=re, time=time, Lock=Lock, OrderedDict=OrderedDict,
                  Session=object, ChatCommand=ChatCommand, User=User,
                  PointsAccount=PointsAccount, PlatformKickBot=PlatformKickBot,
                  ShopItem=ShopItem, func=NS(lower=lambda field: field))
        load("backend/app/services/custom_chat_commands.py",
             {"_is_moderator", "_last", "_lock", "render_response", "handle_custom_command"}, ns)
        # Separate real cooldown namespaces, just as in the imported modules.
        custom_ns = ns
        ns = dict(custom_ns)
        load("backend/app/services/builtin_chat_commands.py",
             {"SPECS", "FIXED", "RESERVED_DEFAULTS", "PERMISSIONS", "TOKEN",
              "_last", "_cooldown_lock", "default_config", "triggers", "resolve_builtin",
              "can_invoke_builtin", "render_builtin_response", "command_help"}, ns)
        self.configs = {key: dict(ns["default_config"](key), key=key, configured=False)
                        for key in ns["SPECS"]}
        self.streamer = NS(id=7, slug="client")
        self.env = NS(APP_ENV="production")
        self.flags = {}
        self.disabled = set()
        self.commands = [NS(id=4, streamer_id=7, enabled=True, name="!hello", aliases=["!hi"],
                            permission="viewer", cooldown_seconds=0, response="Hello {username} {points}")]
        self.users = []
        self.accounts = []
        self.items = []
        self.bot = NS(id=1, is_connected=True, kick_user_id="999")
        self.db = Mock()
        self.db.query.side_effect = lambda model: Query({
            ChatCommand: self.commands, ShopItem: self.items, PlatformKickBot: [self.bot],
            User: self.users, User.id.name: self.users, PointsAccount: self.accounts
        }[model.name if isinstance(model, Field) else model])
        ns.update(
            logging=logging, logger=logging.getLogger(__name__), get_settings=lambda: self.env,
            dotenv_values=lambda _: self.flags, timed_stage=lambda _: nullcontext(),
            get_valid_kick_credentials=AsyncMock(return_value={"kick_user_id": "100"}),
            disabled_live_features=lambda *_: self.disabled,
            load_rules=Mock(return_value=NS(chat_enabled=True, chat_points=2, daily_enabled=False)),
            award_chat=Mock(return_value=[]), confirm_from_chat=Mock(return_value=False),
            get_slot_settings=Mock(return_value=NS(slot_command="!sc", slot_command_enabled=True)),
            load_builtin_commands=Mock(return_value=self.configs),
            enter_giveaway=Mock(side_effect=lambda **kw: "Your giveaway entry has been accepted!" if kw["message"] == "!win" else None),
            send_kcms_chat_reply=AsyncMock(), handle_signup=Mock(return_value="signup result"),
            get_user_points=Mock(return_value=10), get_user_rank=Mock(return_value=(1, 10)),
            get_leaderboard=Mock(return_value=[]), compose_shop_reply=Mock(return_value=("shop", None)),
            send_shop_reply=AsyncMock(), purchase_shop_item=Mock(return_value="purchase result"),
            get_slot_queue=Mock(return_value=[]), submit_slot_request=Mock(return_value="slot result"),
            trial_enabled=Mock(return_value=False), send_mixed_reply=AsyncMock()
        )
        load("backend/app/api/kick_webhooks.py",
             {"find_shop_command_item", "reward_sender_allowed", "giveaway_sender_allowed", "process_chat_message"}, ns)
        self.ns = ns

    async def chat(self, message, uid=100, username="owner", badges=None):
        await self.ns["process_chat_message"](self.db, self.streamer,
            {"sender": {"user_id": uid, "username": username, "badges": badges or []},
             "content": message, "broadcaster": {"user_id": 100}}, "test-event")

    async def test_broadcaster_default_commands(self):
        for msg in ("!signup", "!points", "!rank", "!top", "!shop", "!ping", "!help", "!queue"):
            await self.chat(msg)
        for name in ("handle_signup", "get_user_points", "get_user_rank", "get_leaderboard", "get_slot_queue"):
            self.ns[name].assert_called_once()
        self.ns["send_shop_reply"].assert_awaited_once()
        self.assertEqual(self.ns["send_kcms_chat_reply"].await_count, 7)
        self.ns["award_chat"].assert_not_called()
        self.ns["enter_giveaway"].assert_not_called()

    async def test_builtin_permissions_and_registered_tenant(self):
        cfg = self.configs["points"]
        cfg["permission"] = "registered"
        self.users.append(NS(id=1, streamer_id=8, kick_username="owner", status="approved"))
        await self.chat("!points")
        self.ns["get_user_points"].assert_not_called()
        self.users.append(NS(id=2, streamer_id=7, kick_username="owner", status="approved"))
        await self.chat("!points")
        self.ns["get_user_points"].assert_called_once_with(self.db, 7, "owner")
        for permission in ("moderator", "broadcaster"):
            cfg["permission"] = permission
            await self.chat("!points")
            await self.chat("!points", uid=200)
        self.assertEqual(self.ns["get_user_points"].call_count, 3)
        cfg["enabled"] = False
        await self.chat("!points")
        self.assertEqual(self.ns["get_user_points"].call_count, 3)

    async def test_builtin_alias_cooldown_and_tenant(self):
        self.configs["points"].update(aliases=["!balance"], cooldown_seconds=60)
        await self.chat("!balance")
        await self.chat("!points")
        self.ns["get_user_points"].assert_called_once()
        self.streamer.id = 8
        await self.chat("!points")
        self.assertEqual(self.ns["get_user_points"].call_count, 2)

    async def test_custom_access_and_cooldown(self):
        cmd = self.commands[0]
        cmd.cooldown_seconds = 60
        self.users.append(NS(id=2, streamer_id=7, kick_username="owner", status="approved"))
        self.accounts.append(NS(streamer_id=7, user_id=2, balance=25))
        await self.chat("!hi")
        await self.chat("!hello")
        reply = self.ns["send_kcms_chat_reply"]
        reply.assert_awaited_once_with(db=self.db, broadcaster_user_id=100, message="Hello owner 25")
        self.ns["award_chat"].assert_not_called()
        cmd.cooldown_seconds = 0
        for permission in ("moderator", "broadcaster"):
            cmd.permission = permission
            await self.chat("!hello", uid=200)
            await self.chat("!hello")
        self.assertEqual(reply.await_count, 3)
        cmd.enabled = False
        await self.chat("!hello")
        cmd.enabled = True
        self.streamer.id = 8
        await self.chat("!hello")
        self.assertEqual(reply.await_count, 3)

    async def test_purchase_and_slot_rules_delegate(self):
        self.items = [NS(streamer_id=8, enabled=True, purchase_command="!foreign", name="foreign"),
                      NS(streamer_id=7, enabled=True, purchase_command="!reward", name="reward")]
        self.ns["purchase_shop_item"].return_value = "Not enough points."
        self.ns["submit_slot_request"].return_value = "Slot request cooldown active."
        await self.chat("!buy reward")
        await self.chat("!reward")
        await self.chat("!foreign")
        self.assertEqual(self.ns["purchase_shop_item"].call_count, 2)
        self.ns["purchase_shop_item"].assert_called_with(self.db, 7, "owner", "reward", notify=True, kick_message_id="test-event")
        await self.chat("!sc game")
        self.ns["submit_slot_request"].assert_called_once_with(self.db, 7, "owner", "game", kick_message_id="test-event")
        self.assertEqual(self.ns["send_kcms_chat_reply"].await_args.kwargs["message"], "Slot request cooldown active.")
        await self.chat("!buy")
        await self.chat("!sc")
        self.assertEqual(self.ns["purchase_shop_item"].call_count, 2)
        self.ns["submit_slot_request"].assert_called_once()

    async def test_live_feature_gates(self):
        self.disabled.update(("points-shop", "slot-queue", "commands", "giveaways"))
        for msg in ("!points", "!shop", "!buy reward", "!queue", "!sc game", "!hello", "!win", "ordinary"):
            await self.chat(msg)
        for name in ("get_user_points", "compose_shop_reply", "purchase_shop_item", "get_slot_queue", "submit_slot_request", "enter_giveaway", "award_chat", "confirm_from_chat"):
            self.ns[name].assert_not_called()
        self.ns["send_kcms_chat_reply"].assert_not_awaited()

    async def test_production_giveaway_and_rewards_remain_blocked(self):
        self.flags["KCMS_ALLOW_BROADCASTER_GIVEAWAY_TEST"] = "1"
        self.streamer.slug = "development"
        await self.chat("!win")
        await self.chat("ordinary")
        self.ns["enter_giveaway"].assert_not_called()
        self.ns["award_chat"].assert_not_called()
        self.assertEqual(self.ns["confirm_from_chat"].call_count, 2)

    async def test_dev_giveaway_and_rewards(self):
        self.env.APP_ENV = "development"
        self.streamer.slug = "development"
        await self.chat("!win")
        self.ns["enter_giveaway"].assert_not_called()
        self.flags["KCMS_ALLOW_BROADCASTER_GIVEAWAY_TEST"] = "1"
        await self.chat("!win")
        self.ns["enter_giveaway"].assert_called_once_with(db=self.db, streamer_id=7, kick_username="owner", message="!win", kick_message_id="test-event")
        await self.chat("ordinary")
        self.ns["award_chat"].assert_called_once()
        self.streamer.slug = "client"
        self.ns["enter_giveaway"].reset_mock()
        await self.chat("!win")
        self.ns["enter_giveaway"].assert_not_called()

    async def test_viewer_and_bot(self):
        await self.chat("!win", uid=200, username="viewer")
        self.ns["enter_giveaway"].assert_called_once()
        await self.chat("!points", uid=200, username="viewer")
        self.ns["get_user_points"].assert_called_once()
        await self.chat("hello", uid=200, username="viewer")
        self.ns["award_chat"].assert_called_once()
        count = self.ns["send_kcms_chat_reply"].await_count
        for msg in ("!points", "!hello", "!win", "hello"):
            await self.chat(msg, uid=999, username="bot")
        self.ns["award_chat"].assert_called_once()
        self.ns["get_user_points"].assert_called_once()
        self.assertEqual(self.ns["send_kcms_chat_reply"].await_count, count)


if __name__ == "__main__":
    unittest.main(verbosity=2)
