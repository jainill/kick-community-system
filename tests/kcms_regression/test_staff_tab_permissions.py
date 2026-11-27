"""Offline security contract: route prefix isolation and default permissions."""
import unittest
from types import SimpleNamespace
from fastapi import HTTPException
from backend.app.api.staff_permissions import (
    TABS, DEFAULT_MODERATOR_TABS, tab_for_path,
    resolved_permissions, enforce_tab_access,
)

class StaffPermissionsContract(unittest.TestCase):
    def test_owner_has_full_access(self):
        owner=SimpleNamespace(role="owner",tab_permissions=[])
        self.assertEqual(resolved_permissions(owner),list(TABS))
        enforce_tab_access(owner,"/dashboard/accounts")
        enforce_tab_access(owner,"/points-shop/points/overview")

    def test_disabled_tab_blocks_direct_api(self):
        moderator=SimpleNamespace(role="moderator",tab_permissions=["slot-queue"])
        enforce_tab_access(moderator,"/slot-queue/requests")
        with self.assertRaises(HTTPException) as rejected:
            enforce_tab_access(moderator,"/points-shop/points/members/7/adjust")
        self.assertEqual(rejected.exception.status_code,403)
        with self.assertRaises(HTTPException) as rejected:
            enforce_tab_access(moderator,"/dashboard/chat-commands")
        self.assertEqual(rejected.exception.status_code,403)
        with self.assertRaises(HTTPException) as rejected:
            enforce_tab_access(moderator,"/dashboard/accounts")
        self.assertEqual(rejected.exception.status_code,403)

    def test_legacy_moderator_defaults(self):
        moderator=SimpleNamespace(role="moderator",tab_permissions=None)
        self.assertEqual(resolved_permissions(moderator),list(DEFAULT_MODERATOR_TABS))
        self.assertNotIn("points-shop",resolved_permissions(moderator))

    def test_all_protected_paths_have_a_tab(self):
        endpoints=[
          "/dashboard/overview", "/dashboard/audit-logs", "/dashboard/live-chat/messages",
          "/dashboard/chat-commands", "/dashboard/onboarding/status", "/kick/integration/status",
          "/users", "/giveaways/history", "/points-shop/points/overview",
          "/slot-queue/requests", "/bonus-hunts", "/tournaments",
        ]
        for endpoint in endpoints:
            self.assertIsNotNone(tab_for_path(endpoint),endpoint)

    def test_prefix_boundary(self):
        self.assertIsNone(tab_for_path("/slot-queue-other"))
        self.assertIsNone(tab_for_path("/platform/streamers"))

if __name__=="__main__":unittest.main()
