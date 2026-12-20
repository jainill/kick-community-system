from discord_bot.notification_worker import attach_notification_worker
from discord_bot.hunt_predictions import attach_hunt_prediction_worker, PermanentPredictionView, PERMANENT_MESSAGE

from backend.app.core.config import get_settings
from backend.app.database.connection import SessionLocal
from backend.app.schemas.user import UserRegistration
from backend.app.services.user_service import register_user

from discord import Object
from discord import app_commands
import discord

from discord_bot.commands.admin import (
    pending_users,
    approve_user,
    reject_user,
    registered_users,
    search_user,
    audit_logs,
    set_user_role
)


# Load centralized configuration
settings = get_settings()

TOKEN = settings.get_discord_bot_token()
GUILD_ID = settings.get_discord_guild_id()


class CommunityBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(intents=intents)

        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        self.add_view(RegistrationView())
        await self.tree.sync()  # Global commands for every connected streamer guild.
        if GUILD_ID:
            guild = Object(id=GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        print("Global Discord slash commands synchronized!")
        attach_notification_worker(self)
        attach_hunt_prediction_worker(self)

    async def on_ready(self):
        print(f"Bot connected as: {self.user}")
        print("StreamVolt is online!")


bot = CommunityBot()


@bot.tree.error
async def on_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    import logging
    denial_messages = {
        "This command can only be used inside the server.",
        "No active streamer configuration found for this server.",
        "You need Owner permissions.",
        "You need Admin or Owner permissions.",
        "You need Moderator, Admin or Owner permissions.",
    }
    if isinstance(error, app_commands.CheckFailure):
        message = str(error) if str(error) in denial_messages else "You do not have permission to use this command here."
    else:
        # Do not expose exception text, user input, database details or provider credentials.
        logging.getLogger(__name__).warning("Discord command failed (%s)", type(error).__name__)
        message = "StreamVolt could not complete this command. Please try again or contact community staff."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except discord.HTTPException:
        logging.getLogger(__name__).warning("Discord command error response could not be delivered")


bot.tree.add_command(pending_users)
bot.tree.add_command(approve_user)
bot.tree.add_command(reject_user)
bot.tree.add_command(registered_users)
bot.tree.add_command(search_user)
bot.tree.add_command(audit_logs)
bot.tree.add_command(set_user_role)

from discord_bot.commands.member import MEMBER_COMMANDS
for member_command in MEMBER_COMMANDS:
    bot.tree.add_command(member_command)


@bot.tree.command(
    name="ping",
    description="Check whether the community bot is online."
)
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(
        "Pong! StreamVolt is online.",
        ephemeral=True
    )


class RegistrationModal(discord.ui.Modal, title="Community Registration"):

    kick_username = discord.ui.TextInput(
        label="Your Kick Username",
        placeholder="Enter your Kick username",
        min_length=1,
        max_length=100
    )

    rainbet_username = discord.ui.TextInput(
        label="Your Rainbet Username",
        placeholder="Enter your Rainbet username",
        min_length=1,
        max_length=100
    )

    async def on_submit(self, interaction: discord.Interaction):

        if get_settings().COMMUNITY_WEB_REGISTRATION_ENABLED:
            await interaction.response.send_message("Please use the updated Register button.", ephemeral=True)
            return
        db = SessionLocal()

        try:
            registration = UserRegistration(
                discord_id=str(interaction.user.id),
                kick_username=self.kick_username.value.strip(),
                rainbet_username=self.rainbet_username.value.strip()
            )

            if interaction.guild_id is None:
                await interaction.response.send_message(
                    "Registration is only available inside a configured Discord server.",
                    ephemeral=True
                )
                return

            result = register_user(
                db,
                registration,
                str(interaction.guild_id)
            )

            if not result["success"]:
                await interaction.response.send_message(
                    result["message"],
                    ephemeral=True
                )
                return

            await interaction.response.send_message(
                result["message"],
                ephemeral=True
            )

        except Exception:
            db.rollback()

            await interaction.response.send_message(
                "Registration failed. Please contact an administrator.",
                ephemeral=True
            )

        finally:
            db.close()


class RegistrationView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Register", style=discord.ButtonStyle.primary,
                       custom_id="kcms:register:open")
    async def register_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.guild_id is None:
            await interaction.response.send_message("Use this button inside your server.", ephemeral=True)
            return
        if get_settings().COMMUNITY_WEB_REGISTRATION_ENABLED:
            from backend.app.services.community_registration import issue, RegistrationError
            db = SessionLocal()
            try:
                url = issue(db, interaction.guild_id, interaction.user.id, get_settings())
            except RegistrationError as exc:
                await interaction.response.send_message(str(exc), ephemeral=True)
                return
            except Exception:
                db.rollback()
                await interaction.response.send_message("Registration is temporarily unavailable.", ephemeral=True)
                return
            finally:
                db.close()
            view=discord.ui.View(timeout=1800)
            view.add_item(discord.ui.Button(label="Open registration", url=url))
            await interaction.response.send_message("Open registration and submit your usernames. Your private link expires 30 minutes after it is issued. Do not share it with anyone.", view=view, ephemeral=True)
            return
        await interaction.response.send_modal(RegistrationModal())


@bot.tree.command(name="setup_registration", description="Post the registration button in this channel (server admins only).")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def setup_registration(interaction: discord.Interaction):
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("Server administrator required.", ephemeral=True)
        return
    if interaction.channel is None or not hasattr(interaction.channel, "send"):
        await interaction.response.send_message("Choose a text channel.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    db = SessionLocal()
    try:
        from backend.app.models.streamer import Streamer
        streamer = db.query(Streamer).filter_by(discord_guild_id=str(interaction.guild_id), is_active=True).first()
        if streamer is None:
            await interaction.followup.send("This server isn't connected to an active StreamVolt streamer.", ephemeral=True)
            return
        # Reuse a pinned registration message when possible instead of flooding the channel.
        from backend.app.models.system_setting import SystemSetting
        setting = db.query(SystemSetting).filter_by(streamer_id=streamer.id, category="discord_registration", key="message").first()
        existing = setting.value if setting else None
        msg = None
        if isinstance(existing, dict) and str(existing.get("channel_id")) == str(interaction.channel_id):
            try:
                msg = await interaction.channel.fetch_message(int(existing["message_id"]))
            except (discord.NotFound, ValueError, KeyError):
                pass
        if msg:
            await msg.edit(content="**Community Registration**\nPress Register to enter your Kick and Rainbet usernames.", view=RegistrationView())
        else:
            msg = await interaction.channel.send("**Community Registration**\nPress Register to enter your Kick and Rainbet usernames.", view=RegistrationView())
        value = {"channel_id": str(interaction.channel_id), "message_id": str(msg.id)}
        if setting:
            setting.value = value
        else:
            db.add(SystemSetting(streamer_id=streamer.id, category="discord_registration", key="message", value=value))
        db.commit()
        await interaction.followup.send("Registration button is ready in this channel.", ephemeral=True)
    except Exception:
        db.rollback()
        import logging
        logging.getLogger(__name__).warning("Discord registration setup failed")
        await interaction.followup.send("Couldn't set up registration; check the bot log.", ephemeral=True)
    finally:
        db.close()


@bot.tree.command(name="setup_predictions", description="Post permanent prediction buttons in the configured channel (admins only).")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def setup_predictions(interaction: discord.Interaction):
    if not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("Server administrator required.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    from backend.app.models.streamer import Streamer
    from backend.app.models.system_setting import SystemSetting
    from backend.app.models.hunt_prediction import HuntPrediction
    db = SessionLocal()
    try:
        streamers = db.query(Streamer).filter_by(discord_guild_id=str(interaction.guild_id), is_active=True).limit(2).all()
        if len(streamers) != 1:
            await interaction.followup.send("Connect exactly one active StreamVolt streamer to this server first.", ephemeral=True)
            return
        streamer = streamers[0]
        from backend.app.services.live_feature_policy import live_enabled
        if not live_enabled(db, streamer.id, "predictions"):
            await interaction.followup.send("Predictions are temporarily unavailable.", ephemeral=True)
            return
        channel = db.query(SystemSetting).filter_by(streamer_id=streamer.id, category="hunt_predictions", key="discord_channel_id").first()
        if not channel or str(channel.value) != str(interaction.channel_id) or not hasattr(interaction.channel, "send"):
            await interaction.followup.send("Save this prediction channel in StreamVolt Settings first.", ephemeral=True)
            return
        if db.query(HuntPrediction).filter(HuntPrediction.streamer_id == streamer.id, HuntPrediction.status.in_(["open", "publishing"])).first():
            await interaction.followup.send("Close the current predictions before setting up permanent buttons.", ephemeral=True)
            return
        setting = db.query(SystemSetting).filter_by(streamer_id=streamer.id, category="hunt_predictions", key="permanent_message").first()
        saved = setting.value if setting else None
        previous = db.query(HuntPrediction).filter(HuntPrediction.streamer_id == streamer.id,
            HuntPrediction.guild_id == str(interaction.guild_id), HuntPrediction.channel_id == str(interaction.channel_id), HuntPrediction.message_id.isnot(None)).order_by(HuntPrediction.id.desc()).first()
        message_id = saved.get("message_id") if isinstance(saved, dict) and str(saved.get("channel_id")) == str(interaction.channel_id) else (previous.message_id if previous else None)
        msg = None
        if message_id:
            try:
                msg = await interaction.channel.fetch_message(int(message_id))
                if msg.author.id != bot.user.id:
                    msg = None
            except discord.NotFound:
                pass
        if msg:
            await msg.edit(content=PERMANENT_MESSAGE, view=PermanentPredictionView(), allowed_mentions=discord.AllowedMentions.none())
        else:
            msg = await interaction.channel.send(PERMANENT_MESSAGE, view=PermanentPredictionView(), allowed_mentions=discord.AllowedMentions.none())
        value = {"channel_id": str(interaction.channel_id), "message_id": str(msg.id)}
        if setting:
            setting.value = value
        else:
            db.add(SystemSetting(streamer_id=streamer.id, category="hunt_predictions", key="permanent_message", value=value))
        db.commit()
        await interaction.followup.send("Permanent prediction buttons are ready. Publish a planned hunt from the dashboard to open guesses.", ephemeral=True)
    except Exception:
        db.rollback()
        import logging
        logging.getLogger(__name__).warning("Discord prediction setup failed")
        await interaction.followup.send("Prediction setup failed. Check the bot terminal.", ephemeral=True)
    finally:
        db.close()


if not TOKEN:
    raise RuntimeError("DISCORD_BOT_TOKEN is missing from configuration.")

bot.run(TOKEN)
