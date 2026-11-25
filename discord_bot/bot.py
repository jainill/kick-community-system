from discord_bot.notification_worker import attach_notification_worker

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
        await self.tree.sync()  # Global commands for every connected streamer guild.
        if GUILD_ID:
            guild = Object(id=GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        print("Global Discord slash commands synchronized!")
        attach_notification_worker(self)

    async def on_ready(self):
        print(f"Bot connected as: {self.user}")
        print("Kick Community Manager is online!")


bot = CommunityBot()

bot.tree.add_command(pending_users)
bot.tree.add_command(approve_user)
bot.tree.add_command(reject_user)
bot.tree.add_command(registered_users)
bot.tree.add_command(search_user)
bot.tree.add_command(audit_logs)
bot.tree.add_command(set_user_role)


@bot.tree.command(
    name="ping",
    description="Check whether the community bot is online."
)
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(
        "Pong! Kick Community Manager is online.",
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


@bot.tree.command(
    name="register",
    description="Register your Kick and Rainbet usernames."
)
async def register(interaction: discord.Interaction):
    await interaction.response.send_modal(RegistrationModal())


if not TOKEN:
    raise RuntimeError("DISCORD_BOT_TOKEN is missing from configuration.")

bot.run(TOKEN)
