
import discord
from discord import app_commands
from backend.app.services.audit_service import record_audit_log
from backend.app.core.config import get_settings
from backend.app.database.connection import SessionLocal
from backend.app.models.user import User
from backend.app.models.streamer import Streamer
from backend.app.models.audit_log import AuditLog


settings = get_settings()

def is_community_owner():
    async def predicate(interaction: discord.Interaction):
        if not isinstance(interaction.user, discord.Member):
            raise app_commands.CheckFailure(
                "This command can only be used inside the server."
            )

        owner_role_id = settings.COMMUNITY_OWNER_ROLE_ID

        discord_role_ids = {
            role.id for role in interaction.user.roles
        }

        has_discord_permission = (
            owner_role_id is not None
            and owner_role_id in discord_role_ids
        )

        has_database_permission = False

        with SessionLocal() as db:
            streamer = get_current_streamer(db, interaction)

            if streamer:
                user = db.query(User).filter(
                    User.streamer_id == streamer.id,
                    User.discord_id == str(interaction.user.id),
                    User.status == "approved"
                ).first()

                if user and user.role == "owner":
                    has_database_permission = True

        if not (
            has_discord_permission or has_database_permission
        ):
            raise app_commands.CheckFailure(
                "You need Owner permissions."
            )

        return True

    return app_commands.check(predicate)

def is_community_moderator():
    async def predicate(interaction: discord.Interaction):
        if not isinstance(interaction.user, discord.Member):
            raise app_commands.CheckFailure(
                "This command can only be used inside the server."
            )

        owner_role_id = settings.COMMUNITY_OWNER_ROLE_ID
        admin_role_id = settings.COMMUNITY_ADMIN_ROLE_ID
        moderator_role_id = settings.COMMUNITY_MODERATOR_ROLE_ID

        discord_role_ids = {
            role.id for role in interaction.user.roles
        }

        allowed_discord_roles = {
            role_id
            for role_id in (
                owner_role_id,
                admin_role_id,
                moderator_role_id,
            )
            if role_id
        }

        has_discord_permission = bool(
            discord_role_ids.intersection(allowed_discord_roles)
        )

        has_database_permission = False

        with SessionLocal() as db:
            streamer = get_current_streamer(db, interaction)

            if streamer:
                user = db.query(User).filter(
                    User.streamer_id == streamer.id,
                    User.discord_id == str(interaction.user.id),
                    User.status == "approved"
                ).first()

                if user and user.role in (
                    "owner",
                    "admin",
                    "moderator"
                ):
                    has_database_permission = True

        if not (has_discord_permission or has_database_permission):
            raise app_commands.CheckFailure(
                "You need Moderator, Admin or Owner permissions."
            )

        return True

    return app_commands.check(predicate)

def is_community_admin():
    async def predicate(interaction: discord.Interaction):
        if not isinstance(interaction.user, discord.Member):
            raise app_commands.CheckFailure(
                "This command can only be used inside the server."
            )

        owner_role_id = settings.COMMUNITY_OWNER_ROLE_ID
        admin_role_id = settings.COMMUNITY_ADMIN_ROLE_ID

        discord_role_ids = {
            role.id for role in interaction.user.roles
        }

        allowed_discord_roles = {
            role_id
            for role_id in (owner_role_id, admin_role_id)
            if role_id
        }

        has_discord_permission = bool(
            discord_role_ids.intersection(allowed_discord_roles)
        )

        has_database_permission = False

        with SessionLocal() as db:
            streamer = get_current_streamer(db, interaction)

            if streamer:
                user = db.query(User).filter(
                    User.streamer_id == streamer.id,
                    User.discord_id == str(interaction.user.id),
                    User.status == "approved"
                ).first()

                if user and user.role in ("owner", "admin"):
                    has_database_permission = True

        if not (
            has_discord_permission or has_database_permission
        ):
            raise app_commands.CheckFailure(
                "You need Admin or Owner permissions."
            )

        return True

    return app_commands.check(predicate)

def get_current_streamer(db: SessionLocal, interaction: discord.Interaction):
    return db.query(Streamer).filter(
        Streamer.discord_guild_id == str(interaction.guild_id),
        Streamer.is_active.is_(True)
    ).first()


# View registrations requiring admin review
@app_commands.command(
    name="pending_users",
    description="View registrations awaiting admin review."
)
@is_community_admin()
async def pending_users(interaction: discord.Interaction):

    db = SessionLocal()

    try:
        streamer = get_current_streamer(db, interaction)

        if not streamer:
            await interaction.response.send_message(
                "No active streamer configuration found for this server.",
                ephemeral=True
            )
            return

        users = (
            db.query(User)
            .filter(
                User.streamer_id == streamer.id,
                User.status == "review"
            )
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
                        User.streamer_id == streamer.id,
                        User.id != user.id,
                        User.status != "deleted",
                        User.kick_username.ilike(user.kick_username)
                    )
                    .first()
                )

            if user.rainbet_username:
                duplicate_rainbet = (
                    db.query(User)
                    .filter(
                        User.streamer_id == streamer.id,
                        User.id != user.id,
                        User.status != "deleted",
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
        streamer = get_current_streamer(db, interaction)

        if not streamer:
            await interaction.response.send_message(
                "No active streamer configuration found for this server.",
                ephemeral=True
            )
            return

        user = db.query(User).filter(
            User.id == user_id,
            User.streamer_id == streamer.id,
            User.status != "deleted",
        ).with_for_update().first()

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

        old_status = user.status
        user.status = "approved"

        record_audit_log(
            db=db,
            streamer_id=streamer.id,
            action="user.approved",
            actor_discord_id=str(interaction.user.id),
            actor_role="admin",
            target_type="user",
            target_id=user.id,
            before_data={"status": old_status},
            after_data={"status": user.status},
        )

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
    description="Reject a registration awaiting admin review."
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
        streamer = get_current_streamer(db, interaction)

        if not streamer:
            await interaction.response.send_message(
                "No active streamer configuration found for this server.",
                ephemeral=True
            )
            return

        user = db.query(User).filter(
            User.id == user_id,
            User.streamer_id == streamer.id,
            User.status != "deleted",
        ).with_for_update().first()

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

        old_status = user.status
        user.status = "rejected"

        record_audit_log(
            db=db,
            streamer_id=streamer.id,
            action="user.rejected",
            actor_discord_id=str(interaction.user.id),
            actor_role="admin",
            target_type="user",
            target_id=user.id,
            before_data={"status": old_status},
            after_data={"status": user.status},
        )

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


# View approved registrations
@app_commands.command(
    name="registered_users",
    description="View successfully registered community users."
)
@is_community_admin()
async def registered_users(interaction: discord.Interaction):

    db = SessionLocal()

    try:
        streamer = get_current_streamer(db, interaction)

        if not streamer:
            await interaction.response.send_message(
                "No active streamer configuration found for this server.",
                ephemeral=True
            )
            return

        users = (
            db.query(User)
            .filter(
                User.streamer_id == streamer.id,
                User.status == "approved"
            )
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


# Search registrations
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
        streamer = get_current_streamer(db, interaction)

        if not streamer:
            await interaction.response.send_message(
                "No active streamer configuration found for this server.",
                ephemeral=True
            )
            return

        query = db.query(User).filter(
            User.streamer_id == streamer.id,
            User.status != "deleted",
        )

        if discord_id and kick_username:
            query = query.filter(
                User.discord_id == discord_id,
                User.kick_username.ilike(kick_username.strip())
            )
        elif discord_id:
            query = query.filter(
                User.discord_id == discord_id
            )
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

@app_commands.command(
    name="audit_logs",
    description="View recent administrative activity."
)
@is_community_admin()
async def audit_logs(interaction: discord.Interaction):

    db = SessionLocal()

    try:
        streamer = get_current_streamer(db, interaction)

        if not streamer:
            await interaction.response.send_message(
                "No active streamer configuration found.",
                ephemeral=True
            )
            return

        logs = (
            db.query(AuditLog)
            .filter(AuditLog.streamer_id == streamer.id)
            .order_by(AuditLog.created_at.desc())
            .limit(10)
            .all()
        )

        if not logs:
            await interaction.response.send_message(
                "No administrative activity recorded yet.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="Recent Administrative Activity",
            description="Showing the latest 10 actions.",
            color=discord.Color.blue()
        )

        for log in logs:
            embed.add_field(
                name=f"{log.action} | ID: {log.id}",
                value=(
                    f"**Actor:** `{log.actor_discord_id or 'System'}`\n"
                    f"**Role:** {log.actor_role or 'Unknown'}\n"
                    f"**Target:** {log.target_type or 'N/A'} "
                    f"`{log.target_id or 'N/A'}`\n"
                    f"**Time:** {log.created_at.strftime('%d-%m-%Y %H:%M:%S') if log.created_at else 'Unknown'}"
                ),
                inline=False
            )

        await interaction.response.send_message(
            embed=embed,
            ephemeral=True
        )

    except Exception:
        await interaction.response.send_message(
            "Unable to retrieve audit logs.",
            ephemeral=True
        )

    finally:
        db.close()


@app_commands.command(
    name="set_user_role",
    description="Change a registered community member's role."
)
@app_commands.describe(
    user_id="Database ID of the registered member",
    role="New community role"
)
@app_commands.choices(
    role=[
        app_commands.Choice(name="Viewer", value="viewer"),
        app_commands.Choice(name="Moderator", value="moderator"),
        app_commands.Choice(name="Admin", value="admin"),
    ]
)
@is_community_admin()

async def set_user_role(
    interaction: discord.Interaction,
    user_id: int,
    role: app_commands.Choice[str]
):
    db = SessionLocal()

    try:
        streamer = get_current_streamer(db, interaction)

        if not streamer:
            await interaction.response.send_message(
                "No active streamer configuration found.",
                ephemeral=True
            )
            return

        # Determine whether the acting user is an Owner.
        owner_role_id = settings.COMMUNITY_OWNER_ROLE_ID

        has_discord_owner_role = (
            isinstance(interaction.user, discord.Member)
            and owner_role_id is not None
            and any(
                discord_role.id == owner_role_id
                for discord_role in interaction.user.roles
            )
        )

        actor = db.query(User).filter(
            User.streamer_id == streamer.id,
            User.discord_id == str(interaction.user.id),
            User.status == "approved"
        ).first()

        is_owner = (
            has_discord_owner_role
            or (actor is not None and actor.role == "owner")
        )

        new_role = role.value

        # Admins cannot assign the Admin role.
        if new_role == "admin" and not is_owner:
            await interaction.response.send_message(
                "Only an Owner can assign the Admin role.",
                ephemeral=True
            )
            return

        user = db.query(User).filter(
            User.id == user_id,
            User.streamer_id == streamer.id,
            User.status != "deleted",
        ).with_for_update().first()

        if not user:
            await interaction.response.send_message(
                "Registered user not found.",
                ephemeral=True
            )
            return

        # Protect existing Owner accounts from role changes.
        if user.role == "owner":
            await interaction.response.send_message(
                "Owner accounts cannot be modified using this command.",
                ephemeral=True
            )
            return
        if user.role == "admin" and not is_owner:
            await interaction.response.send_message(
                "Only an Owner can modify Admin accounts.",
                ephemeral=True
            )
            return

        if user.discord_id == str(interaction.user.id):
            await interaction.response.send_message(
                "You cannot change your own role.",
                ephemeral=True
            )
            return

        old_role = user.role

        if old_role == new_role:
            await interaction.response.send_message(
                "This member already has that role.",
                ephemeral=True
            )
            return

        user.role = new_role

        record_audit_log(
            db=db,
            streamer_id=streamer.id,
            action="user.role_changed",
            actor_discord_id=str(interaction.user.id),
            actor_role="owner" if is_owner else "admin",
            target_type="user",
            target_id=user.id,
            before_data={"role": old_role},
            after_data={"role": new_role},
        )

        db.commit()

        await interaction.response.send_message(
            f"Role updated for **{user.kick_username}**: "
            f"**{old_role} → {new_role}**.",
            ephemeral=True
        )

    except Exception:
        db.rollback()
        await interaction.response.send_message(
            "Unable to update the member's role.",
            ephemeral=True
        )

    finally:
        db.close()
