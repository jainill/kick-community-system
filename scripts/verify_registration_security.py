"""Read-only local check; never print addresses, ciphertext or credentials."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.core.config import get_settings
from backend.app.database.connection import SessionLocal
from backend.app.models.community_registration import CommunityRegistrationEvent
from backend.app.services.community_registration import security_cipher, reveal_registration_ip
from backend.app.services.registration_vpn import vpn_mode
from ipaddress import ip_address


def main():
    settings=get_settings()
    print('VPN mode:', vpn_mode(settings))
    print('Registration IP encryption enabled:', security_cipher(settings) is not None)
    with SessionLocal() as db:
        rows=db.query(CommunityRegistrationEvent.encrypted_ip).filter(CommunityRegistrationEvent.encrypted_ip.isnot(None)).all()
        valid=0
        for (encrypted,) in rows:
            plain=reveal_registration_ip(encrypted,settings)
            try:
                if plain and ip_address(plain).is_global and plain != encrypted:
                    valid+=1
            except ValueError:
                pass
        print('Encrypted records:',len(rows))
        print('Successfully decrypted public addresses:',valid)
        if rows and valid != len(rows):
            raise SystemExit('Verification incomplete: key disabled, changed, or record invalid.')
        print('Encryption storage check:', 'PASS' if rows else 'UNTESTED (no encrypted records)')

if __name__=='__main__': main()
