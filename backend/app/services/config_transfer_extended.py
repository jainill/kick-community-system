"""Version 2 portable settings; never transfer stock, accounts, routes or history."""
from typing import Literal
from backend.app.services.shop_limit_period import LimitPeriod
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from backend.app.services.config_transfer import Transfer, snapshot, apply_merge, changes
from backend.app.models.shop_item import ShopItem
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.system_setting import SystemSetting
from backend.app.models.slot_queue import StreamerChatSettings
from backend.app.services.builtin_chat_commands import slot_row_for_write, validate_shop_trigger
from backend.app.services.shop_notifications import POINTS, PURCHASE, DEFAULTS, validate_template

class StrictConfig(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

class ShopDefinition(StrictConfig):
    name: str = Field(min_length=1,max_length=100)
    description: str | None = Field(default=None,max_length=4000)
    price: int = Field(ge=0,le=2147483647)
    enabled: bool = True
    purchase_command: str | None = Field(default=None,max_length=50)
    per_user_limit: int | None = Field(default=None,ge=0,le=2147483647)
    per_user_limit_period: LimitPeriod | None = None
    global_purchase_limit: int | None = Field(default=None,ge=0,le=2147483647)

class Templates(StrictConfig):
    slot: str | None = Field(default=None,min_length=1,max_length=2000)
    giveaway: str | None = Field(default=None,max_length=1200)
    prediction: str | None = Field(default=None,max_length=1200)
    points_rewards: str | None = Field(default=None,max_length=500)
    shop_purchase: str | None = Field(default=None,max_length=500)

class ExtendedTransfer(Transfer):
    schema_version: Literal[1,2]
    slot_cooldown_minutes: int | None = Field(default=None,ge=0,le=10080)
    slot_prevent_duplicate_slots: bool | None = None
    shop: list[ShopDefinition] | None = Field(default=None,max_length=200)
    notifications: Templates | None = None

DEFAULT_SLOT = 'Slot call: {kick_username} requested {slot_name} (queue #{position})'
DEFAULT_GIVEAWAY = 'Giveaway winner: {kick_username}, prize {amount} {unit}'

def notification(db, tenant, event):
    return db.query(DiscordNotification).filter_by(streamer_id=tenant,event_type=event).order_by(DiscordNotification.id).with_for_update().first()

def prediction_template(db,tenant):
    return db.query(SystemSetting).filter_by(streamer_id=tenant,category='hunt_predictions',key='winner_template').with_for_update().first()

def extended_snapshot(db,tenant):
    base=snapshot(db,tenant).model_dump()
    slot=db.query(StreamerChatSettings).filter_by(streamer_id=tenant).with_for_update().first()
    shop=db.query(ShopItem).filter_by(streamer_id=tenant).order_by(ShopItem.name,ShopItem.id).limit(201).with_for_update().all()
    s=notification(db,tenant,'slot_request');g=notification(db,tenant,'giveaway_winner');p=prediction_template(db,tenant)
    pn=notification(db,tenant,POINTS); sn=notification(db,tenant,PURCHASE)
    return ExtendedTransfer(**{**base,'schema_version':2},slot_cooldown_minutes=slot.cooldown_minutes if slot else 60,slot_prevent_duplicate_slots=bool(slot and slot.prevent_duplicate_slots),
        shop=[ShopDefinition(**{key:getattr(row,key) for key in ShopDefinition.model_fields}) for row in shop],
        notifications=Templates(slot=s.message_template if s else DEFAULT_SLOT,giveaway=(g.options or {}).get('payout_template','') if g else '',prediction=str(p.value or '') if p else '',points_rewards=pn.message_template if pn else DEFAULTS[POINTS],shop_purchase=sn.message_template if sn else DEFAULTS[PURCHASE]))

def extended_merge(db,tenant,incoming):
    if incoming.schema_version==1 and any(v is not None for v in (incoming.shop,incoming.notifications,incoming.slot_cooldown_minutes,incoming.slot_prevent_duplicate_slots)):
        raise ValueError('Version 1 cannot include version 2 sections.')
    apply_merge(db,tenant,incoming)
    if incoming.slot_cooldown_minutes is not None:
        slot=slot_row_for_write(db,tenant)
        slot.cooldown_minutes=incoming.slot_cooldown_minutes
        db.flush()
    if incoming.slot_prevent_duplicate_slots is not None:
        slot=slot_row_for_write(db,tenant)
        slot.prevent_duplicate_slots=incoming.slot_prevent_duplicate_slots
        db.flush()
    if incoming.shop is not None:
        names=[item.name.strip().lower() for item in incoming.shop]
        if any(not n for n in names) or len(set(names))!=len(names):
            raise ValueError('Duplicate or blank shop item names.')
        for definition,name in zip(incoming.shop,names):
            matches=db.query(ShopItem).filter(ShopItem.streamer_id==tenant,func.lower(ShopItem.name)==name).with_for_update().limit(2).all()
            if len(matches)>1: raise ValueError('Ambiguous existing shop item.')
            row=matches[0] if matches else None
            data=definition.model_dump();data['name']=definition.name.strip()
            # Old backups omit the period: preserve existing settings, default new items to lifetime.
            if definition.per_user_limit_period is None:
                if row is not None:
                    data.pop("per_user_limit_period", None)
                else:
                    data["per_user_limit_period"] = "lifetime"
            if row is not None and all(getattr(row,k)==v for k,v in data.items()): continue
            data['purchase_command']=validate_shop_trigger(db,tenant,definition.purchase_command,row)
            if row is None:
                # Configuration is portable; stock and purchase history are not.
                row=ShopItem(streamer_id=tenant,inventory=0,enabled=False)
                data['enabled']=False
                db.add(row)
            for k,v in data.items(): setattr(row,k,v)
            db.flush()
    if incoming.notifications is not None:
        t=incoming.notifications
        if t.prediction and not all(x in t.prediction for x in ('{balance_winners}','{highest_x_winners}')):
            raise ValueError('Prediction template requires both winner variables.')
        for event,value,default in [('slot_request',t.slot,DEFAULT_SLOT),('giveaway_winner',t.giveaway,DEFAULT_GIVEAWAY)]:
            if value is None: continue
            row=notification(db,tenant,event)
            if row is None:
                if value==(DEFAULT_SLOT if event=='slot_request' else ''): continue
                # Store a disabled draft without importing any Discord destination.
                row=DiscordNotification(streamer_id=tenant,event_type=event,guild_id='',channel_id='',message_template=default,enabled=False)
                db.add(row)
            if event=='slot_request': row.message_template=value
            else: row.options={**(row.options or {}),'payout_template':value.strip()}
            db.flush()
        for kind,value in [(POINTS,t.points_rewards),(PURCHASE,t.shop_purchase)]:
            if value is None: continue
            value=validate_template(kind,value)
            row=notification(db,tenant,kind)
            if row is None:
                if value==DEFAULTS[kind]: continue
                row=DiscordNotification(streamer_id=tenant,event_type=kind,guild_id='',channel_id='',message_template=value,enabled=False)
                db.add(row)
            else: row.message_template=value
            db.flush()
        if t.prediction is not None:
            row=prediction_template(db,tenant)
            if row: row.value=t.prediction.strip()
            elif t.prediction.strip(): db.add(SystemSetting(streamer_id=tenant,category='hunt_predictions',key='winner_template',value=t.prediction.strip()))
            db.flush()

def extended_changes(before,after):
    result=changes(before,after)
    old={x.name.lower():x for x in before.shop or []};new={x.name.lower():x for x in after.shop or []}
    result.update(slot_settings_changed=(before.slot_cooldown_minutes,before.slot_prevent_duplicate_slots)!=(after.slot_cooldown_minutes,after.slot_prevent_duplicate_slots),
        shop_added=sorted(new[k].name for k in new.keys()-old.keys()),shop_updated=sorted(new[k].name for k in new.keys()&old.keys() if new[k]!=old[k]),
        notifications_changed=[k for k in Templates.model_fields if getattr(before.notifications,k)!=getattr(after.notifications,k)])
    return result
