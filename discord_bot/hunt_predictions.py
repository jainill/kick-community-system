from backend.app.services.live_feature_policy import live_enabled
"""Persistent Discord buttons and modal guesses for KCMS bonus hunts.

The backend creates events; this worker publishes them using the connected Discord
bot. Modal submissions are validated against registered/approved members in the
streamer's own Discord guild. No viewer dashboard login required.
"""
import asyncio
import logging
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import discord
from discord.ext import tasks
from sqlalchemy.orm import Session

from backend.app.database.connection import SessionLocal
from backend.app.models.bonus_hunt import BonusHunt
from backend.app.models.hunt_prediction import HuntPrediction, HuntPredictionGuess
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.system_setting import SystemSetting
from backend.app.api.hunt_predictions import highest_multiplier, winners

logger = logging.getLogger(__name__)


def render_prediction_template(template, fields, default):
    if not template: return default
    if not all(token in template for token in ("{balance_winners}", "{highest_x_winners}")): return default
    custom = re.sub(r"\{(hunt|balance|highest_x|balance_winners|highest_x_winners)\}", lambda m: str(fields[m.group(1)]), template)
    return custom if len(custom) <= 1900 else default


def now():
    return datetime.now(timezone.utc)


class GuessModal(discord.ui.Modal):
    def __init__(self, prediction_id: int, category: str):
        label = "Final Balance" if category == "balance" else "Highest X Multiplier"
        super().__init__(title=f"Guess the {label}", timeout=300)
        self.prediction_id = prediction_id
        self.category = category
        self.guess = discord.ui.TextInput(label=label, placeholder="Example: 1250.50" if category == "balance" else "Example: 187.25", min_length=1, max_length=24)
        self.add_item(self.guess)

    async def on_submit(self, interaction: discord.Interaction):
        value = self.guess.value.strip()
        precision = 2
        # No scientific notation, signs or ambiguous locale formats.
        if not re.fullmatch(rf"\d{{1,12}}(?:\.\d{{1,{precision}}})?", value):
            await interaction.response.send_message(f"Enter a positive number with up to {precision} decimal places.", ephemeral=True)
            return
        try:
            number = Decimal(value)
            if not number.is_finite() or number < 0 or number > Decimal("100000000000"):
                raise InvalidOperation()
        except (InvalidOperation, ValueError):
            await interaction.response.send_message("Invalid prediction amount.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        db: Session = SessionLocal()
        try:
            # Lock the event so close and guess submission cannot race.
            event = db.query(HuntPrediction).filter_by(id=self.prediction_id).with_for_update().first()
            streamer = db.query(Streamer).filter_by(id=event.streamer_id).first() if event else None
            if not event or event.status != "open" or not streamer or not streamer.is_active or str(streamer.discord_guild_id) != event.guild_id:
                await interaction.followup.send("Predictions are closed.", ephemeral=True)
                return
            if not live_enabled(db, event.streamer_id, "predictions"):
                await interaction.followup.send("Predictions are temporarily unavailable.", ephemeral=True)
                return
            if interaction.guild_id != int(event.guild_id):
                await interaction.followup.send("This prediction belongs to another Discord server.", ephemeral=True)
                return
            member = db.query(User).filter_by(streamer_id=event.streamer_id, discord_id=str(interaction.user.id), status="approved").first()
            if member is None:
                await interaction.followup.send("Register using the Register button in your server before guessing.", ephemeral=True)
                return
            row = db.query(HuntPredictionGuess).filter_by(prediction_id=event.id, streamer_id=event.streamer_id, discord_user_id=str(interaction.user.id), category=self.category).first()
            if row is None:
                row = HuntPredictionGuess(prediction_id=event.id, streamer_id=event.streamer_id,
                    discord_user_id=str(interaction.user.id), category=self.category, value=number)
                db.add(row)
            else:
                await interaction.followup.send("You already submitted a guess in this category. Only authorized dashboard staff can correct it.", ephemeral=True)
                return
            db.commit()
            await interaction.followup.send(f"Saved your {'Balance' if self.category=='balance' else 'Highest X'} guess: **{number:.2f}**. Your guess is locked.", ephemeral=True)
        except Exception:
            db.rollback()
            logger.exception("Prediction submission failed")
            await interaction.followup.send("Couldn't save this guess. Please try again.", ephemeral=True)
        finally:
            db.close()


def existing_guess_value(db, event, user_id, category):
    row = db.query(HuntPredictionGuess).filter_by(prediction_id=event.id,
        streamer_id=event.streamer_id, discord_user_id=str(user_id), category=category).first()
    return None if row is None else str(row.value)


def locked_guess_message(value):
    return f"You already submitted a guess in this category: **{Decimal(value):.2f}**. Only authorized dashboard staff can correct it."


class PredictionView(discord.ui.View):
    def __init__(self, prediction_id: int):
        super().__init__(timeout=None)
        for category, label, emoji in (("balance", "Guess Balance", "💰"), ("highest_x", "Guess Highest X", "🏆")):
            button = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.primary, custom_id=f"kcms:prediction:{prediction_id}:{category}")
            async def handle(interaction: discord.Interaction, kind=category):
                db = SessionLocal()
                try:
                    event = db.query(HuntPrediction).filter_by(id=prediction_id).first()
                    if not event or event.status != "open" or interaction.guild_id != int(event.guild_id) or not live_enabled(db, event.streamer_id, "predictions"):
                        await interaction.response.send_message("Predictions are closed or unavailable.", ephemeral=True)
                        return
                    previous = existing_guess_value(db, event, interaction.user.id, kind)
                    if previous is not None:
                        await interaction.response.send_message(locked_guess_message(previous), ephemeral=True)
                        return
                finally:
                    db.close()
                await interaction.response.send_modal(GuessModal(prediction_id, kind))
            button.callback = handle
            self.add_item(button)


def active_prediction_id(guild_id, channel_id):
    if not guild_id or not channel_id:
        return None
    with SessionLocal() as db:
        events = db.query(HuntPrediction).join(Streamer, Streamer.id == HuntPrediction.streamer_id).filter(
            HuntPrediction.guild_id == str(guild_id), HuntPrediction.channel_id == str(channel_id),
            HuntPrediction.status == "open", Streamer.is_active.is_(True),
            Streamer.discord_guild_id == str(guild_id)).limit(2).all()
        if len(events) != 1:
            return None
        event = events[0]
        if not live_enabled(db, event.streamer_id, "predictions"):
            return None
        setting = db.query(SystemSetting).filter_by(streamer_id=event.streamer_id,
            category="hunt_predictions", key="discord_channel_id").first()
        return event.id if setting and str(setting.value) == str(channel_id) else None


def permanent_guess_lookup(guild_id, channel_id, user_id, category):
    event_id = active_prediction_id(guild_id, channel_id)
    if event_id is None:
        return None, None
    with SessionLocal() as db:
        event = db.query(HuntPrediction).filter_by(id=event_id, status="open", guild_id=str(guild_id), channel_id=str(channel_id)).first()
        if event is None:
            return None, None
        return event.id, existing_guess_value(db, event, user_id, category)


class PermanentPredictionView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def open_guess(self, interaction, category):
        try:
            event_id, previous = await asyncio.wait_for(asyncio.to_thread(permanent_guess_lookup,
                interaction.guild_id, interaction.channel_id, interaction.user.id, category), timeout=2.0)
        except Exception:
            logger.exception("Prediction lookup failed")
            await interaction.response.send_message("Predictions are temporarily unavailable. Try again.", ephemeral=True)
            return
        if event_id is None:
            await interaction.response.send_message("No predictions are open in this channel right now.", ephemeral=True)
            return
        if previous is not None:
            await interaction.response.send_message(locked_guess_message(previous), ephemeral=True)
            return
        await interaction.response.send_modal(GuessModal(event_id, category))

    @discord.ui.button(label="Guess Balance", emoji="💰", style=discord.ButtonStyle.primary,
                       custom_id="kcms:prediction:permanent:balance")
    async def balance(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.open_guess(interaction, "balance")

    @discord.ui.button(label="Guess Highest X", emoji="🏆", style=discord.ButtonStyle.primary,
                       custom_id="kcms:prediction:permanent:highest_x")
    async def highest_x(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.open_guess(interaction, "highest_x")


PERMANENT_MESSAGE = ("🎯 **Bonus Hunt Predictions**\n"
    "Use the buttons below when predictions are open. One guess per category; "
    "your guess is locked after submission.")


def _event_message(hunt: BonusHunt):
    return (f"🎯 **{discord.utils.escape_markdown(hunt.title)} | Bonus Hunt Predictions**\n"
            "Click a button to guess the final balance or highest X multiplier.\n"
            "One guess per category. Open before the hunt starts.")


async def _get_channel(bot: discord.Client, guild_id: str, channel_id: str):
    guild = bot.get_guild(int(guild_id))
    if guild is None:
        raise RuntimeError("Discord bot is not connected to this streamer's guild")
    channel = guild.get_channel(int(channel_id)) or await guild.fetch_channel(int(channel_id))
    if not hasattr(channel, "send"):
        raise RuntimeError("Selected Discord channel cannot accept messages")
    return channel


def attach_hunt_prediction_worker(bot: discord.Client):
    bot.add_view(PermanentPredictionView())
    # Persistent buttons are restored after Discord bot restarts. No DB write in setup_hook.
    db = SessionLocal()
    try:
        events = db.query(HuntPrediction).filter(HuntPrediction.status == "open", HuntPrediction.message_id.isnot(None)).order_by(HuntPrediction.id.desc()).all()
        restored = set()
        for event in events:
            if event.message_id not in restored:
                bot.add_view(PredictionView(event.id), message_id=int(event.message_id))
                restored.add(event.message_id)
    except Exception:
        logger.exception("Unable to restore hunt prediction buttons. Run the migration first.")
    finally:
        db.close()

    @tasks.loop(seconds=10)
    async def prediction_worker():
        db = SessionLocal()
        try:
            pending = db.query(HuntPrediction).filter_by(status="publishing").order_by(HuntPrediction.id).limit(10).all()
            settled = db.query(HuntPrediction).filter(HuntPrediction.status == "settled", HuntPrediction.results_announced_at.is_(None)).order_by(HuntPrediction.id).limit(10).all()
            jobs = [("publish", x.id) for x in pending] + [("results", x.id) for x in settled]
        except Exception:
            logger.exception("Unable to fetch prediction jobs")
            jobs = []
        finally:
            db.close()
        for mode, event_id in jobs:
            db = SessionLocal()
            try:
                event = db.query(HuntPrediction).filter_by(id=event_id).first()
                streamer = db.query(Streamer).filter_by(id=event.streamer_id).first() if event else None
                hunt = db.query(BonusHunt).filter_by(id=event.hunt_id, streamer_id=event.streamer_id).first() if event else None
                if not event or not streamer or not streamer.is_active or str(streamer.discord_guild_id) != event.guild_id or not hunt:
                    continue
                if mode == "publish" and not live_enabled(db, event.streamer_id, "predictions"):
                    continue
                if mode == "publish" and event.status == "publishing":
                    channel = await _get_channel(bot, event.guild_id, event.channel_id)
                    # Reuse the most recent prediction message in this streamer/channel.
                    previous = db.query(HuntPrediction).filter(HuntPrediction.streamer_id == event.streamer_id,
                        HuntPrediction.channel_id == event.channel_id,
                        HuntPrediction.id != event.id, HuntPrediction.message_id.isnot(None)).order_by(HuntPrediction.id.desc()).first()
                    sent = None
                    permanent = db.query(SystemSetting).filter_by(streamer_id=event.streamer_id,
                        category="hunt_predictions", key="permanent_message").first()
                    saved = permanent.value if permanent else None
                    use_permanent = isinstance(saved, dict) and str(saved.get("channel_id")) == event.channel_id
                    if use_permanent:
                        try:
                            sent = await channel.fetch_message(int(saved["message_id"]))
                            if sent.author.id != bot.user.id:
                                raise RuntimeError("Configured prediction message is not owned by this bot")
                            await sent.edit(content=PERMANENT_MESSAGE, view=PermanentPredictionView(), allowed_mentions=discord.AllowedMentions.none())
                        except discord.NotFound:
                            sent = await channel.send(PERMANENT_MESSAGE, view=PermanentPredictionView(), allowed_mentions=discord.AllowedMentions.none())
                            permanent.value = {"channel_id": event.channel_id, "message_id": str(sent.id)}
                            db.flush()
                    if previous and sent is None:
                        try:
                            existing = await channel.fetch_message(int(previous.message_id))
                            await existing.edit(content=_event_message(hunt), view=PredictionView(event.id), allowed_mentions=discord.AllowedMentions.none())
                            sent = existing
                        except discord.NotFound:
                            pass
                    if sent is None:
                        sent = await channel.send(_event_message(hunt), view=PredictionView(event.id), allowed_mentions=discord.AllowedMentions.none())
                    # Lock to avoid overwriting a concurrently closed event.
                    db.expire_all()
                    record = db.query(HuntPrediction).filter_by(id=event_id).with_for_update().first()
                    record.message_id = str(sent.id)
                    record.published_at = now()
                    record.status = "open" if record.status == "publishing" else record.status
                    record.last_error = None
                    db.commit()
                    if not use_permanent:
                        bot.add_view(PredictionView(event_id), message_id=sent.id)
                elif mode == "results" and event.status == "settled":
                    rows = db.query(HuntPredictionGuess).filter_by(prediction_id=event.id, streamer_id=event.streamer_id).all()
                    balance_winners = winners(rows, "balance", Decimal(event.final_balance))
                    x_winners = winners(rows, "highest_x", Decimal(event.final_highest_x))
                    def describe(items):
                        if not items:
                            return "No valid guesses"
                        return ", ".join(f"<@{r['discord_user_id']}> ({Decimal(r['guess']):.2f})" for r in items[:20])
                    content = (f"🏅 **Bonus Hunt Predictions Results: {discord.utils.escape_markdown(hunt.title)}**\n"
                               f"Final Balance: **{Decimal(event.final_balance):.2f}**\nClosest: {describe(balance_winners)}\n"
                               f"Highest X: **{Decimal(event.final_highest_x):.2f}x**\nClosest: {describe(x_winners)}")
                    template = db.query(SystemSetting).filter_by(streamer_id=event.streamer_id, category="hunt_predictions", key="winner_template").first()
                    if template and template.value:
                        fields = {"hunt":discord.utils.escape_markdown(hunt.title), "balance":f"{event.final_balance:.2f}",
                                  "highest_x":f"{event.final_highest_x:.2f}x", "balance_winners":describe(balance_winners), "highest_x_winners":describe(x_winners)}
                        content = render_prediction_template(str(template.value), fields, content)
                    if len(content) > 1900:
                        # Keep both categories even if an unusually large tie would exceed Discord limits.
                        content = (f"Bonus Hunt Predictions Results: {discord.utils.escape_markdown(hunt.title)[:200]}\n"
                                   f"Balance: {event.final_balance:.2f} | Closest: {describe(balance_winners)[:600]}\n"
                                   f"Highest X: {event.final_highest_x:.2f}x | Closest: {describe(x_winners)[:600]}\n"
                                   "Full winner list is in the dashboard.")
                    channel = await _get_channel(bot, event.guild_id, event.channel_id)
                    await channel.send(content, allowed_mentions=discord.AllowedMentions.none())
                    db.query(HuntPrediction).filter_by(id=event_id).update({"results_announced_at": now()})
                    db.commit()
            except Exception as exc:
                db.rollback()
                logger.exception("Hunt prediction Discord job failed")
                try:
                    record = db.query(HuntPrediction).filter_by(id=event_id).first()
                    if record:
                        record.last_error = str(exc)[:1000]
                        db.commit()
                except Exception:
                    db.rollback()
            finally:
                db.close()

    @prediction_worker.before_loop
    async def ready():
        await bot.wait_until_ready()

    if not prediction_worker.is_running():
        prediction_worker.start()
