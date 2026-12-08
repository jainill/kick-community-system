"""Independent live integration switches; dashboard restrictions stay dashboard-only."""
from backend.app.models.system_setting import SystemSetting
from backend.app.services.platform_operations import CATEGORY

FEATURES = ('points-shop', 'slot-queue', 'giveaways', 'predictions', 'commands')
KEY = 'live_disabled_features'


def disabled_live_features(db, tenant):
    row = db.query(SystemSetting).filter_by(streamer_id=tenant, category=CATEGORY, key=KEY).first()
    value = row.value if row else []
    if not isinstance(value, list) or any(x not in FEATURES for x in value):
        # Corrupt policy should not silently enable features.
        return frozenset(FEATURES)
    return frozenset(value)


def live_enabled(db, tenant, feature):
    return feature not in disabled_live_features(db, tenant)
