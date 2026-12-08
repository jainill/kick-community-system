"""Optional registration-time network check; never sends account identifiers."""
from ipaddress import ip_address
import aiohttp


def vpn_mode(settings):
    mode = getattr(settings, 'COMMUNITY_VPN_MODE', 'disabled')
    if mode not in ('disabled', 'monitor', 'block'):
        raise RuntimeError('Invalid COMMUNITY_VPN_MODE configuration')
    if mode != 'disabled':
        key = getattr(settings, 'PROXYCHECK_API_KEY', None)
        if not key or not key.get_secret_value().strip():
            raise RuntimeError('Proxycheck API key required for VPN checks')
    return mode


def classify(data, address):
    if not isinstance(data, dict) or data.get('status') not in ('ok', 'warning'):
        return 'unavailable'
    try:
        # Normalize equivalent IPv6 spellings without accepting another address.
        result = next(v for k, v in data.items() if ':' in k or '.' in k
                      if ip_address(k) == ip_address(address))
        d = result['detections']
        values = [d[k] for k in ('vpn', 'proxy', 'tor')]
        if any(type(v) is not bool for v in values):
            return 'unavailable'
        if any(values):
            return 'detected' if type(d.get('confidence')) is int and d['confidence'] >= 90 else 'uncertain'
        # Hosting is a separate network category, not a confirmed VPN/proxy.
        hosting = d.get('hosting')
        if hosting is not None and type(hosting) is not bool:
            return 'unavailable'
        network = result.get('network')
        network_type = network.get('type') if isinstance(network, dict) else None
        if hosting is True or (isinstance(network_type, str) and network_type.casefold() == 'hosting'):
            return 'hosting'
        return 'clear'
    except (ValueError, StopIteration, KeyError, TypeError, AttributeError):
        return 'unavailable'


async def check_connection(request, settings):
    if vpn_mode(settings) == 'disabled':
        return 'disabled'
    try:
        ip = ip_address(request.client.host)
        if not ip.is_global:
            return 'unavailable'
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as http:
            async with http.get(f'https://proxycheck.io/v3/{ip}', params={
                'key': settings.PROXYCHECK_API_KEY.get_secret_value(), 'tag': '0', 'ver': '24-June-2026'},
                allow_redirects=False) as response:
                if response.status != 200:
                    return 'unavailable'
                return classify(await response.json(), str(ip))
    except Exception:
        # Do not log provider URL, key, IP or returned metadata.
        return 'unavailable'
