"""Public catalog, not a viewer account or purchase API."""
from urllib.parse import quote, urlsplit
from backend.app.services.builtin_chat_commands import load_builtin_commands
from backend.app.services.community_shop_service import get_shop_items
from backend.app.models.shop_purchase import ShopPurchase
from sqlalchemy import func


def _https_origin(raw):
    raw = (raw or '').strip().rstrip('/')
    try:
        p = urlsplit(raw)
        if p.scheme != 'https' or not p.hostname or p.username or p.password or p.path or p.query or p.fragment or any(c.isspace() for c in raw):
            return None
        # Access port to reject malformed authorities.
        p.port
    except ValueError:
        return None
    return raw


def public_shop_url(settings, slug):
    # The deployed dashboard serves backend HTML through its /api/ proxy.
    # Prefer its stable HTTPS origin: Discord registration may be disabled.
    dashboard = _https_origin(getattr(settings, 'DASHBOARD_PUBLIC_URL', None))
    path = '/shop/' + quote(slug, safe='')
    if dashboard:
        return dashboard + '/api' + path
    # Preserve direct HTTPS backend links for older/dev configurations.
    registration = _https_origin(getattr(settings, 'COMMUNITY_REGISTRATION_ORIGIN', None))
    return registration + path if registration else None


def catalog(db, streamer):
    config = load_builtin_commands(db, streamer.id)['buy']
    rows = []
    for item in get_shop_items(db, streamer.id):
        # Custom triggers are independent of the generic buy command, as in chat routing.
        command = item.purchase_command or (config['name'] + ' ' + item.name if config['enabled'] else None)
        available = (item.inventory is None or item.inventory > 0) and item.per_user_limit != 0 and bool(command)
        if item.global_purchase_limit is not None:
            count = db.query(func.coalesce(func.sum(ShopPurchase.quantity), 0)).filter(
                ShopPurchase.streamer_id == streamer.id, ShopPurchase.shop_item_id == item.id,
                ShopPurchase.status != 'refunded').scalar()
            available = available and count < item.global_purchase_limit
        rows.append(dict(name=item.name, description=item.description or '', price=item.price,
            inventory=item.inventory, per_user_limit=item.per_user_limit, per_user_limit_period=item.per_user_limit_period, global_purchase_limit=item.global_purchase_limit,
            command=command, available=available))
    return rows
