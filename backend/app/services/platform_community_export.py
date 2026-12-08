"""Platform-authenticated registration export; no points or activity analytics."""
import csv
import io
from backend.app.models.user import User
from backend.app.services.audit_service import record_audit_log

EXPORT_LIMIT = 10000

def csv_safe(value):
    text = '' if value is None else str(value)
    if text.startswith(('\t','\r','\n')) or text.lstrip().startswith(('=','+','-','@')):
        return "'" + text
    return text

def export_registered_members(db, streamer_id, platform_account):
    from backend.app.models.platform_account import PlatformAccount
    if not isinstance(platform_account, PlatformAccount) or not platform_account.is_active:
        raise PermissionError('Platform account required')
    members = db.query(User).filter(User.streamer_id == streamer_id, User.status != "deleted").order_by(User.id).limit(EXPORT_LIMIT + 1).all()
    if len(members) > EXPORT_LIMIT:
        raise ValueError('Export exceeds 10,000 records')
    out = io.StringIO(newline='')
    writer = csv.writer(out)
    writer.writerow(['Kick username','Status','Registered'])
    for member in members:
        writer.writerow([csv_safe(member.kick_username), csv_safe(member.status), csv_safe(member.created_at.isoformat() if member.created_at else '')])
    record_audit_log(db, streamer_id=streamer_id, action='community_exported', actor_platform_account_id=platform_account.id,
                     target_type='community', after_data={'count':len(members)}, source='platform')
    return '\ufeff' + out.getvalue()
