
import os
from pathlib import Path

import discord
from discord import app_commands
from dotenv import load_dotenv
from sqlalchemy.orm import Session

from backend.app.database.connection import SessionLocal
from backend.app.models.user import User


# Load environment variables
BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")

ADMIN_ROLE_ID = os.getenv("COMMUNITY_ADMIN_ROLE_ID")


# Admin permission check
def is_community_admin():
    async def predicate(interaction: discord.Interaction):

        if not ADMIN_ROLE_ID:
            raise app_commands.CheckFailure(
                "Admin role is not configured."
            )

        if not isinstance(interaction.user, discord.Member):
            raise app_commands.CheckFailure(
                "This command can only be used inside the server."
            )

        try:
            admin_role_id = int(ADMIN_ROLE_ID)
        except ValueError:
            raise app_commands.CheckFailure(
                "Admin role configuration is invalid."
            )

        has_admin_role = any(
            role.id == admin_role_id
            for role in interaction.user.roles
        )

        if not has_admin_role:
            raise app_commands.CheckFailure(
                "You don't have permission to use this command."
            )

        return True

    return app_commands.check(predicate)


# View registrations requiring admin review
@app_commands.command(
    name="pending_users",
    description="View registrations awaiting admin review."
)
@is_community_admin()
async def pending_users(interaction: discord.Interaction):

    db = SessionLocal()

    try:
        users = (
            db.query(User)
            .filter(User.status == "review")
            .order_by(User.created_at.asc())
            .limit(10)
            .all()
        )

        if not users:
            await interaction.response.send_message(
                "There are no registrations awaiting review.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="Registrations Awaiting Admin Review",
            description="Showing up to 10 registrations.",
            color=discord.Color.orange()
        )

        for user in users:

            duplicate_kick = None
            duplicate_rainbet = None

            if user.kick_username:
                duplicate_kick = (
                    db.query(User)
                    .filter(
                        User.id != user.id,
                        User.kick_username.ilike(user.kick_username)
                    )
                    .first()
                )

            if user.rainbet_username:
                duplicate_rainbet = (
                    db.query(User)
                    .filter(
                        User.id != user.id,
                        User.rainbet_username.ilike(
                            user.rainbet_username
                        )
                    )
                    .first()
                )

            reasons = []

            if duplicate_kick:
                reasons.append(
                    f"Kick username matches Database ID {duplicate_kick.id}"
                )

            if duplicate_rainbet:
                reasons.append(
                    f"Rainbet username matches Database ID {duplicate_rainbet.id}"
                )

            reason_text = (
                "\n".join(reasons)
                if reasons
                else "No duplicate currently found."
            )

            embed.add_field(
                name=f"Database ID: {user.id}",
                value=(
                    f"**Discord ID:** `{user.discord_id}`\n"
                    f"**Kick Username:** {user.kick_username or 'Not provided'}\n"
                    f"**Rainbet Username:** {user.rainbet_username or 'Not provided'}\n"
                    f"**Review Reason:** {reason_text}"
                ),
                inline=False
            )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    except Exception:
        await interaction.response.send_message(
            "Unable to retrieve registrations.",
            ephemeral=True
        )

    finally:
        db.close()


# Approve a registration
@app_commands.command(
    name="approve_user",
    description="Approve a registration awaiting review."
)
@app_commands.describe(
    user_id="Database ID shown by /pending_users"
)
@is_community_admin()
async def approve_user(
    interaction: discord.Interaction,
    user_id: int
):

    db = SessionLocal()

    try:
        user = db.query(User).filter(User.id == user_id).first()

        if not user:
            await interaction.response.send_message(
                "User not found. Check the database ID.",
                ephemeral=True
            )
            return

        if user.status != "review":
            await interaction.response.send_message(
                f"This registration cannot be approved because its current status is **{user.status}**.",
                ephemeral=True
            )
            return

        user.status = "approved"
        db.commit()

        await interaction.response.send_message(
            f"Registration approved for **{user.kick_username}**.",
            ephemeral=True
        )

    except Exception:
        db.rollback()
        await interaction.response.send_message(
            "Unable to approve this registration.",
            ephemeral=True
        )

    finally:
        db.close()


# Reject a registration
@app_commands.command(
    name="reject_user",
    description="Reject a registration awaiting review."
)
@app_commands.describe(
    user_id="Database ID shown by /pending_users"
)
@is_community_admin()
async def reject_user(
    interaction: discord.Interaction,
    user_id: int
):

    db = SessionLocal()

    try:
        user = db.query(User).filter(User.id == user_id).first()

        if not user:
            await interaction.response.send_message(
                "User not found. Check the database ID.",
                ephemeral=True
            )
            return

        if user.status != "review":
            await interaction.response.send_message(
                f"This registration cannot be rejected because its current status is **{user.status}**.",
                ephemeral=True
            )
            return

        user.status = "rejected"
        db.commit()

        await interaction.response.send_message(
            f"Registration rejected for **{user.kick_username}**.",
            ephemeral=True
        )

    except Exception:
        db.rollback()
        await interaction.response.send_message(
            "Unable to reject this registration.",
            ephemeral=True
        )

    finally:
        db.close()



@app_commands.command(
    name="registered_users",
    description="View successfully registered community users."
)
@is_community_admin()
async def registered_users(interaction: discord.Interaction):

    db = SessionLocal()

    try:
        users = (
            db.query(User)
            .filter(User.status == "approved")
            .order_by(User.created_at.desc())
            .limit(10)
            .all()
        )

        if not users:
            await interaction.response.send_message(
                "There are no approved registrations yet.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="Registered Community Users",
            description="Showing the latest 10 approved registrations.",
            color=discord.Color.green()
        )

        for user in users:
            embed.add_field(
                name=f"Database ID: {user.id}",
                value=(
                    f"**Discord ID:** `{user.discord_id}`\n"
                    f"**Kick Username:** {user.kick_username}\n"
                    f"**Rainbet Username:** {user.rainbet_username}"
                ),
                inline=False
            )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    except Exception:
        await interaction.response.send_message(
            "Unable to retrieve registered users.",
            ephemeral=True
        )

    finally:
        db.close()



@app_commands.command(
    name="search_user",
    description="Search registrations by Discord ID or Kick username."
)
@app_commands.describe(
    discord_id="The member's Discord ID",
    kick_username="The member's Kick username"
)
@is_community_admin()
async def search_user(
    interaction: discord.Interaction,
    discord_id: str = None,
    kick_username: str = None
):

    if not discord_id and not kick_username:
        await interaction.response.send_message(
            "Provide a Discord ID or Kick username to search.",
            ephemeral=True
        )
        return

    db = SessionLocal()

    try:
        query = db.query(User)

        if discord_id and kick_username:
            query = query.filter(
                User.discord_id == discord_id,
                User.kick_username.ilike(kick_username.strip())
            )
        elif discord_id:
            query = query.filter(User.discord_id == discord_id)
        else:
            query = query.filter(
                User.kick_username.ilike(kick_username.strip())
            )

        users = (
            query.order_by(User.created_at.desc())
            .limit(10)
            .all()
        )

        if not users:
            await interaction.response.send_message(
                "No matching registrations found.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="Registration Search Results",
            color=discord.Color.blue()
        )

        for user in users:
            embed.add_field(
                name=f"Database ID: {user.id}",
                value=(
                    f"**Discord ID:** `{user.discord_id}`\n"
                    f"**Kick Username:** {user.kick_username or 'Not provided'}\n"
                    f"**Rainbet Username:** {user.rainbet_username or 'Not provided'}\n"
                    f"**Status:** {user.status}"
                ),
                inline=False
            )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    except Exception:
        await interaction.response.send_message(
            "Unable to search registrations.",
            ephemeral=True
        )

    finally:
        db.close()
