"""Fail-closed, transactional deletion of one suspended tenant."""
from sqlalchemy import MetaData, and_, func, or_, select, text


REQUIRED = frozenset("""
audit_logs bonus_hunts chat_commands community_registration_events
community_registration_sessions config_history dashboard_accounts dashboard_sessions
discord_notifications discord_oauth_states giveaway_draws giveaway_entries giveaways
hunt_prediction_guesses hunt_predictions kick_connections kick_oauth_states
notification_deliveries owner_security_events points_accounts points_transactions
shop_items shop_purchases slot_calls slot_cooldowns slot_requests streamer_chat_settings
streamers system_settings tournament_participants tournaments users webhook_events
""".split())
OPTIONAL = frozenset({"community_points"})


class DeletionBlocked(Exception):
    pass


def _schema(conn):
    metadata = MetaData()
    metadata.reflect(bind=conn)
    tables = {t.name: t for t in metadata.tables.values()}
    if not REQUIRED <= tables.keys():
        raise DeletionBlocked("Database schema does not match the supported deletion schema.")
    owned = {name: tables[name] for name in REQUIRED | OPTIONAL if name in tables}
    for name, table in tables.items():
        if name not in owned and (
            "streamer_id" in table.c or any(fk.column.table.name in owned for fk in table.foreign_keys)
        ):
            raise DeletionBlocked("Unexpected tenant relationships; deletion stopped.")
    for name, table in owned.items():
        if ("id" if name == "streamers" else "streamer_id") not in table.c:
            raise DeletionBlocked("Missing tenant ownership column; deletion stopped.")
    return owned


def _scope(table, streamer_id):
    return table.c["id" if table.name == "streamers" else "streamer_id"] == streamer_id


def _order(owned):
    # Children first; self references are checked separately for tenant isolation.
    remaining = set(owned)
    edges = {
        name: {fk.column.table.name for fk in table.foreign_keys
               if fk.column.table.name in owned and fk.column.table.name != name}
        for name, table in owned.items()
    }
    result = []
    while remaining:
        parents = set().union(*(edges[name] & remaining for name in remaining))
        leaves = sorted(remaining - parents)
        if not leaves:
            raise DeletionBlocked("Cyclic tenant relationships; deletion stopped.")
        result.extend(leaves)
        remaining.difference_update(leaves)
    return [name for name in result if name != "streamers"] + ["streamers"]


def _check_isolation(conn, owned, streamer_id):
    for name, child in owned.items():
        for fk in child.foreign_key_constraints:
            parent = fk.referred_table
            if parent.name not in owned:
                continue
            alias = parent.alias()
            join = and_(*(element.parent == alias.c[element.column.name] for element in fk.elements))
            child_scope = _scope(child, streamer_id)
            child_key = child.c["id" if name == "streamers" else "streamer_id"]
            parent_key = alias.c["id" if parent.name == "streamers" else "streamer_id"]
            # Reject surviving rows which would be cascaded, nulled or orphaned.
            outside = or_(~child_scope, child_key.is_(None))
            stmt = select(1).select_from(child.join(alias, join)).where(
                outside, parent_key == streamer_id
            ).limit(1)
            if conn.execute(stmt).first() is not None:
                raise DeletionBlocked("A record outside this streamer references its data; deletion stopped.")
    security = owned["owner_security_events"]
    if conn.execute(select(1).where(_scope(security, streamer_id), security.c.scope == "platform").limit(1)).first():
        raise DeletionBlocked("Platform security records reference this streamer; deletion stopped.")


def _counts(conn, owned, streamer_id):
    return {name: conn.execute(select(func.count()).select_from(table).where(
        _scope(table, streamer_id))).scalar_one() for name, table in sorted(owned.items())}


def _target(conn, owned, streamer_id):
    table = owned["streamers"]
    return conn.execute(select(table.c.slug, table.c.is_active).where(
        _scope(table, streamer_id))).mappings().one_or_none()


def preview_streamer_deletion(conn, streamer_id):
    owned = _schema(conn)
    target = _target(conn, owned, streamer_id)
    if target is None:
        return None
    if target["is_active"]:
        raise DeletionBlocked("Suspend the streamer before deleting it.")
    counts = _counts(conn, owned, streamer_id)
    return {"slug": target["slug"], "counts": counts, "total": sum(counts.values())}


def delete_streamer_data(conn, streamer_id, confirmation, expected_counts):
    """Caller commits once, including deletion audit. Never commits here."""
    owned = _schema(conn)
    if conn.dialect.name == "postgresql":
        conn.execute(text("SET LOCAL lock_timeout = '5s'"))
        quote = conn.dialect.identifier_preparer.format_table
        names = ", ".join(quote(owned[name]) for name in sorted(owned))
        conn.execute(text("LOCK TABLE " + names + " IN SHARE ROW EXCLUSIVE MODE"))
    elif conn.dialect.name != "sqlite":
        raise DeletionBlocked("Unsupported database engine.")
    target = _target(conn, owned, streamer_id)
    if target is None:
        raise DeletionBlocked("Streamer no longer exists.")
    if target["is_active"]:
        raise DeletionBlocked("Suspend the streamer before deleting it.")
    if confirmation != target["slug"]:
        raise DeletionBlocked("Streamer slug confirmation does not match.")
    counts = _counts(conn, owned, streamer_id)
    if counts != expected_counts:
        raise DeletionBlocked("Streamer data changed. Reopen the deletion preview.")
    _check_isolation(conn, owned, streamer_id)
    for name in _order(owned):
        table = owned[name]
        conn.execute(table.delete().where(_scope(table, streamer_id)))
    if any(_counts(conn, owned, streamer_id).values()):
        raise DeletionBlocked("Not all streamer data was removed; deletion stopped.")
    return counts
