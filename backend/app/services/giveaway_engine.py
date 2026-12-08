"""Versioned equal-probability selection; no caller-provided entropy."""
import hashlib
import hmac
import secrets
from sqlalchemy import text
from backend.app.models.audit_log import AuditLog
from backend.app.models.giveaway import Giveaway
from backend.app.models.giveaway_entry import GiveawayEntry
from backend.app.models.giveaway_draw import GiveawayDraw
from backend.app.models.system_setting import SystemSetting
from backend.app.models.streamer import Streamer

ALGORITHMS = ("secure_sample_v1", "fisher_yates_v1", "hash_rank_v1")
DEFAULT = ALGORITHMS[0]
MODES = ALGORITHMS + ("rotation_v1",)
CATEGORY = "giveaway_engine"
INHERIT = "inherit"
DEFAULT_EVENT = "platform_giveaway_default_changed"


def lock_streamer(db, streamer_id):
    return db.query(Streamer).filter(Streamer.id == streamer_id).with_for_update().populate_existing().first()


def setting(db, streamer_id, key):
    return db.query(SystemSetting).filter_by(streamer_id=streamer_id, category=CATEGORY, key=key).first()


def platform_mode(db):
    # The immutable global owner configuration journal avoids using a tenant's
    # settings as platform-wide state. These events must never be purged.
    row = db.query(AuditLog).filter_by(streamer_id=None, action=DEFAULT_EVENT,
        source="platform", target_type="giveaway_engine", target_id="default").order_by(AuditLog.id.desc()).first()
    value = (row.after_data or {}).get("mode") if row else DEFAULT
    if value not in MODES:
        raise ValueError("Invalid platform giveaway default.")
    return value


def lock_platform_default(db):
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(1262701907, 3901)"))


def configured_mode(db, streamer_id):
    row = setting(db, streamer_id, "mode")
    value = row.value if row else INHERIT
    if value not in MODES + (INHERIT,):
        raise ValueError("Invalid stored giveaway engine configuration.")
    return value


def mode(db, streamer_id):
    value = configured_mode(db, streamer_id)
    return platform_mode(db) if value == INHERIT else value


def queue_state(db, streamer_id):
    queue = db.query(Giveaway).filter_by(streamer_id=streamer_id,is_active=True).order_by(Giveaway.id.desc()).first()
    if queue is None:
        return None, False
    control = db.query(SystemSetting).filter_by(streamer_id=streamer_id,
        category="giveaway_control",key=str(queue.id)).first()
    paused = bool(control and isinstance(control.value, dict) and control.value.get("paused"))
    has_entries = db.query(GiveawayEntry.id).filter_by(streamer_id=streamer_id,giveaway_id=queue.id).first() is not None
    has_draws = db.query(GiveawayDraw.id).filter_by(streamer_id=streamer_id,giveaway_id=queue.id).first() is not None
    # A genuinely fresh paused queue is safe to repin. Prior cycles remain immutable.
    return queue, not paused or has_entries or has_draws


def store(db, streamer_id, key, value):
    row = setting(db, streamer_id, key)
    if row is None:
        row = SystemSetting(streamer_id=streamer_id, category=CATEGORY, key=key, value=value)
        db.add(row)
    else:
        row.value = value
    db.flush()


def pin(db, streamer_id, giveaway_id):
    chosen = mode(db, streamer_id)
    if chosen == "rotation_v1":
        chosen = secrets.choice(ALGORITHMS)
    store(db, streamer_id, "draw:" + str(giveaway_id), chosen)
    return chosen


def pinned(db, streamer_id, giveaway_id):
    row = setting(db, streamer_id, "draw:" + str(giveaway_id))
    value = row.value if row else DEFAULT  # Legacy giveaways retain original engine.
    if value not in ALGORITHMS:
        raise ValueError("Invalid pinned giveaway engine.")
    return value


def select_winners(eligible, count, algorithm):
    if not 1 <= count <= min(25, len(eligible)):
        raise ValueError("Invalid winner count.")
    if len({r["user_id"] for r in eligible}) != len(eligible):
        raise ValueError("Duplicate eligible participant.")
    if algorithm == DEFAULT:
        return secrets.SystemRandom().sample(eligible, count)
    if algorithm == "fisher_yates_v1":
        pool = list(eligible)
        for i in range(count):
            j = i + secrets.randbelow(len(pool) - i)
            pool[i], pool[j] = pool[j], pool[i]
        return pool[:count]
    if algorithm == "hash_rank_v1":
        return select_with_transcript(eligible, count, algorithm)[0]
    raise ValueError("Unknown giveaway engine.")


def hash_rank(eligible, count, seed):
    ranked = [(hmac.digest(seed, str(r["user_id"]).encode("ascii"), hashlib.sha256), r) for r in eligible]
    if len({d for d, _ in ranked}) != len(ranked):
        raise ValueError("Digest collision.")
    return [r for _, r in sorted(ranked, key=lambda pair: pair[0])[:count]]


def select_with_transcript(eligible, count, algorithm):
    if not 1 <= count <= min(25, len(eligible)) or len({r["user_id"] for r in eligible}) != len(eligible):
        raise ValueError("Invalid eligible set or winner count.")
    if algorithm != "hash_rank_v1":
        return select_winners(eligible, count, algorithm), None
    while True:
        seed = secrets.token_bytes(32)
        try:
            winners = hash_rank(eligible, count, seed)
        except ValueError:
            continue
        return winners, {"scheme":"hash_rank_v1_replay", "seed_hex":seed.hex()}
