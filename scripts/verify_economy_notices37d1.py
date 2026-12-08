"""Read-only development diagnostic. Prints counts, not member IDs or secrets."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.database.connection import SessionLocal
from backend.app.models.streamer import Streamer
from backend.app.models.points_transaction import PointsTransaction
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.services.economy_rewards import load_rules, day_start
from backend.app.services.shop_notifications import POINTS, STAGE, config_for
from backend.app.services.builtin_chat_commands import load_builtin_commands
from backend.app.services.live_feature_policy import disabled_live_features
from backend.app.services.public_shop import public_shop_url
from backend.app.core.config import get_settings


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--streamer', default='development')
    args = ap.parse_args()
    with SessionLocal() as db:
        tenant = db.query(Streamer).filter_by(slug=args.streamer).one_or_none()
        if tenant is None:
            raise SystemExit('Streamer not found.')
        rules = load_rules(db, tenant.id)
        start = day_start(datetime.now(timezone.utc), rules.reset_hour_utc)
        cfg = config_for(db, tenant.id, POINTS)
        shop = load_builtin_commands(db, tenant.id)['shop']
        print('Shop command:', shop['name'], 'enabled:', shop['enabled'], 'permission:', shop['permission'], 'cooldown:', shop['cooldown_seconds'])
        print('Shop origin valid:', bool(public_shop_url(get_settings(), tenant.slug)))
        print('Live points/shop restricted:', 'points-shop' in disabled_live_features(db, tenant.id))
        print('Daily bonus enabled:', rules.daily_enabled, 'amount:', rules.daily_points, 'daily cap:', rules.daily_cap)
        print('Current reward day starts (UTC):', start.isoformat())
        print('Points notifications enabled:', bool(cfg and cfg.enabled), 'destination configured:', bool(cfg and cfg.channel_id and cfg.guild_id == tenant.discord_guild_id))
        rewards = db.query(PointsTransaction.idempotency_key).filter(PointsTransaction.streamer_id==tenant.id,
            PointsTransaction.transaction_type=='reward_daily',PointsTransaction.created_at>=start).all()
        keys = ['points_reward_collect:'+key.split(':',2)[2] for (key,) in rewards if isinstance(key,str) and key.startswith('economy:daily:') and len(key.split(':',2))==3]
        states=Counter()
        for i in range(0,len(keys),500):
            part=keys[i:i+500]
            rows=db.query(NotificationDelivery.idempotency_key,NotificationDelivery.status).filter_by(streamer_id=tenant.id,event_type=STAGE).filter(NotificationDelivery.idempotency_key.in_(part)).all()
            mapping=dict(rows)
            states.update(mapping.get(key,'no staging record') for key in part)
        states['unmatched ledger key'] += len(rewards)-len(keys)
        print('Daily rewards actually credited this reward day:', len(rewards))
        print('Daily reward staging states:', dict(states))
        notices = db.query(NotificationDelivery.status).filter_by(streamer_id=tenant.id,event_type=POINTS).filter(NotificationDelivery.created_at>=start,NotificationDelivery.message_content.contains('Daily bonus:')).all()
        print('Daily bonus summary delivery states:', dict(Counter(status for (status,) in notices)))
        print('Read-only check complete. No balances or settings changed.')
        db.rollback()

if __name__ == '__main__':
    main()
