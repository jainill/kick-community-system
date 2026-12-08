"""Minimal functional public shop page; design deferred to the UI batch."""
from html import escape
from secrets import token_urlsafe
from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from backend.app.database.dependencies import get_db
from backend.app.models.streamer import Streamer
from backend.app.services.public_shop import catalog
from backend.app.services.shop_limit_period import period_label
from backend.app.services.live_feature_policy import live_enabled

router = APIRouter(tags=['Public Points Shop'])


def shop_page(name, items, status=200):
    nonce = token_urlsafe(24)
    cards = []
    for item in items:
        stock = 'Unlimited stock' if item['inventory'] is None else f"{item['inventory']} available"
        limits = []
        if item['per_user_limit'] is not None:
            limits.append(f"Per viewer: {item['per_user_limit']} {period_label(item.get('per_user_limit_period', 'lifetime'))}")
        if item['global_purchase_limit'] is not None:
            limits.append(f"Total limit: {item['global_purchase_limit']}")
        command = escape(item['command'] or '', quote=True)
        control = f'<input readonly aria-label="Purchase command" value="{command}"><button type="button" class="copy">Copy command</button>' if item['available'] else '<p>Unavailable</p>'
        cards.append(f'<article><h2>{escape(item["name"])}</h2><p>{escape(item["description"])}</p><strong>{item["price"]:,} points</strong><p>{stock} · {escape(" · ".join(limits))}</p>{control}</article>')
    body = ''.join(cards) or '<p>No available rewards are listed.</p>'
    html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Points Shop</title><style nonce="{nonce}">body{{font:16px Inter,Geist,system-ui,sans-serif;background:#101010;color:#F5F5F5;margin:0;scrollbar-color:#3D3D3D #161616}}main{{max-width:960px;margin:auto;padding:32px 24px}}article{{border:1px solid #303030;border-radius:12px;padding:20px;margin:16px 0;background:#1E1E1E;overflow-wrap:anywhere}}h1{{font-size:1.8rem;letter-spacing:-.025em}}h2{{font-size:1.2rem;margin:0 0 12px}}p{{color:#C4C4C4;line-height:1.55}}input,button{{font:inherit;padding:10px 14px;border-radius:8px;border:1px solid #303030;max-width:100%;box-sizing:border-box}}input{{background:#141414;color:#F5F5F5;width:min(100%,420px)}}button{{background:#ACCF69;color:#101010;cursor:pointer;margin:8px 0 0 8px;font-weight:600;transition:background .22s,transform .18s}}button:hover{{background:#BADB7C}}button:active{{background:#9ABB59;transform:scale(.98)}}button:focus-visible,input:focus-visible{{outline:2px solid #C5EE78;outline-offset:3px}}strong{{color:#F5F5F5;font-size:1.3rem}}#notice{{min-height:1.5em;color:#86D9A0}}@media(max-width:540px){{main{{padding:20px 14px}}button{{margin-left:0}}}}@media(prefers-reduced-motion:reduce){{button{{transition:none}}}}</style></head><body><main><h1>{escape(name)} · Points Shop</h1><p>Copy a purchase command and paste it into this streamer's Kick chat. No website login or purchase is required.</p><p role="status" id="notice"></p>{body}</main><script nonce="{nonce}">document.querySelectorAll('.copy').forEach(b=>b.addEventListener('click',async()=>{{const i=b.previousElementSibling;try{{await navigator.clipboard.writeText(i.value);document.getElementById('notice').textContent='Command copied.'}}catch{{i.select();document.getElementById('notice').textContent='Select and copy the command manually.'}}}}));</script></body></html>'''
    return HTMLResponse(html, status_code=status, headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer',
        'X-Content-Type-Options':'nosniff','Content-Security-Policy':f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})


@router.get('/shop/{slug}', response_class=HTMLResponse)
def public_shop(slug: str, db: Session = Depends(get_db)):
    streamer = db.query(Streamer).filter_by(slug=slug, is_active=True).first()
    if not streamer or not live_enabled(db, streamer.id, 'points-shop'):
        return shop_page('Shop unavailable', [], 404)
    return shop_page(streamer.name, catalog(db, streamer))
