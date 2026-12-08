
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import get_settings
from backend.app.database.base import Base

settings = get_settings()

DATABASE_URL = settings.database_url

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


# Import all models so SQLAlchemy can detect them.
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.audit_log import AuditLog
from backend.app.models.system_setting import SystemSetting
from backend.app.models.chat_command import ChatCommand
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.slot_call import SlotCall
from backend.app.models.points_transaction import PointsTransaction
from backend.app.models.points_account import PointsAccount
from backend.app.models.shop_item import ShopItem
from backend.app.models.shop_purchase import ShopPurchase
from backend.app.models.giveaway import Giveaway
from backend.app.models.giveaway_entry import GiveawayEntry
from backend.app.models.giveaway_draw import GiveawayDraw
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.models.webhook_event import WebhookEvent
from backend.app.models.config_history import ConfigHistory
from backend.app.models.bonus_hunt import BonusHunt
from backend.app.models.tournament import Tournament
from backend.app.models.tournament_participant import TournamentParticipant
from backend.app.models.kick_connection import KickConnection
from backend.app.models.kick_oauth_state import KickOAuthState
from backend.app.models.dashboard_session import DashboardSession
from backend.app.models.discord_oauth_state import DiscordOAuthState
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.platform_session import PlatformSession

from backend.app.models.hunt_prediction import HuntPrediction, HuntPredictionGuess
from backend.app.models.owner_security_event import OwnerSecurityEvent

from backend.app.models.community_registration import CommunityRegistrationSession, CommunityRegistrationEvent

from backend.app.models.owner_alert_dispatch import OwnerAlertDispatch
