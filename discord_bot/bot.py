
import os
from pathlib import Path
from discord import Object
from discord_bot.commands.admin import (
    pending_users,
    approve_user,
    reject_user,
    registered_users,
    search_user
)

from backend.app.database.connection import SessionLocal
from backend.app.schemas.user import UserRegistration
from backend.app.services.user_service import register_user

import discord
from discord import app_commands
from dotenv import load_dotenv


# Load environment variables from project root
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

TOKEN = os.getenv("DISCORD_BOT_TOKEN")


class CommunityBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(intents=intents)

        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        guild = Object(id=1570708599720902678)

        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)

        print("Server slash commands synchronized!")

    async def on_ready(self):
        print(f"Bot connected as: {self.user}")
        print("Kick Community Manager is online!")


bot = CommunityBot()

bot.tree.add_command(pending_users)
bot.tree.add_command(approve_user)
bot.tree.add_command(reject_user)
bot.tree.add_command(registered_users)
bot.tree.add_command(search_user)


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

            result = register_user(db, registration)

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
    raise RuntimeError("DISCORD_BOT_TOKEN is missing from .env")

bot.run(TOKEN)
