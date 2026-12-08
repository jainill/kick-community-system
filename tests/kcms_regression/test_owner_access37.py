import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pydantic import SecretStr
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from backend.app.models.platform_account import PlatformAccount
from backend.app.services.platform_access_security import (
    require_allowed_ip, validate_owner_security,
)

class OwnerAccessTests(unittest.TestCase):
    def test_allowlist_ipv4_ipv6_and_forged_headers(self):
        settings = SimpleNamespace(PLATFORM_IP_ALLOWLIST='192.0.2.0/24,2001:db8::/32')
        for host in ('192.0.2.3', '2001:db8::5'):
            require_allowed_ip(SimpleNamespace(client=SimpleNamespace(host=host)), settings)
        for host in ('198.51.100.1', '127.0.0.1', 'invalid'):
            with self.assertRaises(HTTPException) as ctx:
                require_allowed_ip(SimpleNamespace(client=SimpleNamespace(host=host), headers={'X-Forwarded-For':'192.0.2.3'}), settings)
            self.assertEqual(ctx.exception.status_code, 403)
        require_allowed_ip(SimpleNamespace(client=None), SimpleNamespace())

    def test_invalid_configuration_fails_closed(self):
        with self.assertRaises(RuntimeError):
            validate_owner_security(SimpleNamespace(PLATFORM_IP_ALLOWLIST='invalid'))

    def test_migration(self):
        from importlib import import_module
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from sqlalchemy import inspect, text
        migration = import_module('backend.alembic.versions.c37a01f2b393_owner_totp_counter')
        engine = create_engine('sqlite://')
        with engine.begin() as conn:
            conn.execute(text('CREATE TABLE platform_accounts (id INTEGER PRIMARY KEY)'))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                self.assertIn('last_totp_counter', [c['name'] for c in inspect(conn).get_columns('platform_accounts')])
                migration.downgrade()
                self.assertNotIn('last_totp_counter', [c['name'] for c in inspect(conn).get_columns('platform_accounts')])
        engine.dispose()
