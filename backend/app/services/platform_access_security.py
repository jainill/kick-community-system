"""Optional owner IP restrictions; trust only ASGI client addresses."""
from ipaddress import ip_address, ip_network
from fastapi import HTTPException

def networks(settings):
    value = getattr(settings, 'PLATFORM_IP_ALLOWLIST', None)
    if value is None:
        return []
    try:
        return [ip_network(x.strip(), strict=True) for x in value.split(',')]
    except ValueError:
        raise RuntimeError('Invalid PLATFORM_IP_ALLOWLIST configuration') from None


def validate_owner_security(settings):
    if getattr(settings, 'OWNER_EMAIL_LOGIN_ALERTS', False) or getattr(settings, 'OWNER_EMAIL_SECURITY_ALERTS', False):
        from backend.app.services.owner_email import validate_email_settings
        validate_email_settings(settings)
    networks(settings)


def require_allowed_ip(request, settings):
    allowed = networks(settings)
    if not allowed:
        return
    try:
        address = ip_address(request.client.host)
        if any(address in network for network in allowed):
            return
    except (ValueError, AttributeError):
        pass
    raise HTTPException(403, 'Platform access is not permitted from this connection.')


