"""Read-only Discord member views; identity comes from guild and Discord user ID."""
from sqlalchemy import func
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.points_account import PointsAccount
from backend.app.services.community_points_service import get_leaderboard


def member_points_view(db, guild_id, discord_id, action):
    if action not in {'profile', 'points', 'rank', 'leaderboard', 'help'}:
        raise ValueError('Unknown member command')
    if guild_id is None:
        return 'Use this command inside a connected Discord server.'
    streamer = db.query(Streamer).filter_by(discord_guild_id=str(guild_id), is_active=True).one_or_none()
    if streamer is None:
        return 'This server is not connected to an active KCMS streamer.'
    if action == 'help':
        return 'Use the Register button to join. Commands: /profile, /points, /rank, /leaderboard, /help.'
    user = db.query(User).filter_by(streamer_id=streamer.id, discord_id=str(discord_id)).one_or_none()
    if user is None:
        return 'Register using the community Register button first.'
    if user.status != 'approved':
        return 'Your registration is not approved yet. Contact a community administrator.'
    if action == 'leaderboard':
        rows = get_leaderboard(db, streamer.id, limit=10)
        return 'Points leaderboard\n' + '\n'.join(f'{i}. {u.kick_username or "Member"}: {balance} points' for i, (u, balance) in enumerate(rows, 1))
    if action == 'profile':
        return f'Kick: {user.kick_username or "Not set"}\nRainbet: {user.rainbet_username or "Not set"}\nRegistration: Approved'
    account = db.query(PointsAccount).filter_by(streamer_id=streamer.id, user_id=user.id).one_or_none()
    balance = account.balance if account else 0
    if action == 'points':
        return f'Your balance: {balance} points.'
    higher = db.query(func.count(User.id)).outerjoin(PointsAccount, (PointsAccount.user_id == User.id) & (PointsAccount.streamer_id == User.streamer_id)).filter(User.streamer_id == streamer.id, User.status == 'approved', func.coalesce(PointsAccount.balance, 0) > balance).scalar()
    return f'Your rank: #{int(higher or 0) + 1} | {balance} points.'
