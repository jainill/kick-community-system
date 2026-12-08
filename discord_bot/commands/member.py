"""Private member commands, with database work off the Discord event loop."""
import asyncio
import discord
from discord import app_commands
from backend.app.database.connection import SessionLocal
from backend.app.services.discord_member_points import member_points_view
from backend.app.services.live_feature_policy import live_enabled
from backend.app.models.streamer import Streamer


def _read(guild_id, discord_id, action):
    with SessionLocal() as db:
        if action in {"points", "rank", "leaderboard"} and guild_id is not None:
            tenant = db.query(Streamer.id).filter_by(discord_guild_id=str(guild_id), is_active=True).scalar()
            if tenant and not live_enabled(db, tenant, "points-shop"):
                return "Points commands are temporarily unavailable."
        return member_points_view(db, guild_id, discord_id, action)


async def _reply(interaction, action):
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        result = await asyncio.to_thread(_read, interaction.guild_id, interaction.user.id, action)
    except Exception:
        result = 'Unable to retrieve community information. Please try again later.'
    # Split after escaping, since user-supplied names may contain markdown.
    safe = discord.utils.escape_markdown(result)
    for offset in range(0, len(safe), 1800):
        await interaction.followup.send(safe[offset:offset + 1800], ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


def make_command(name, description):
    async def callback(interaction: discord.Interaction):
        await _reply(interaction, name)
    return app_commands.Command(name=name, description=description, callback=app_commands.guild_only()(callback))


MEMBER_COMMANDS = tuple(make_command(name, description) for name, description in (
    ('profile', 'View your registered community profile'),
    ('points', 'View your points balance'),
    ('rank', 'View your points rank'),
    ('leaderboard', 'View the community points leaderboard'),
    ('help', 'View community command help'),
))
