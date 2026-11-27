"""Canonical dashboard tab identifiers and least-privilege defaults.

Only authenticated HTTP dashboard routes are checked here; Kick chat, Discord bot,
OAuth callbacks and public overlays do not use dashboard account sessions.
"""
from fastapi import HTTPException

TABS = (
    "overview", "community", "giveaways", "points-shop", "slot-queue",
    "bonus-hunts", "predictions", "tournaments", "commands", "settings", "audit-logs",
)
DEFAULT_MODERATOR_TABS = (
    "overview", "community", "giveaways", "slot-queue",
    "bonus-hunts", "tournaments",
)

def resolved_permissions(account):
    if account.role == "owner":
        return list(TABS)
    if account.tab_permissions is None:
        return list(DEFAULT_MODERATOR_TABS)
    return [tab for tab in TABS if tab in account.tab_permissions]


def tab_for_path(path):
    # Most-specific path matching. Accounts are NEVER delegated by this filter.
    paths = (
        ("/dashboard/overview", "overview"),
        ("/dashboard/audit-logs", "audit-logs"),
        ("/dashboard/live-chat", "giveaways"),
        ("/dashboard/chat-commands", "commands"),
        ("/dashboard/onboarding", "settings"),
        ("/kick/integration", "settings"),
        ("/users", "community"),
        ("/giveaways", "giveaways"),
        ("/points-shop", "points-shop"),
        ("/slot-queue", "slot-queue"),
        ("/bonus-hunts/prediction-settings", "settings"),
        ("/bonus-hunts", "bonus-hunts"),
        ("/tournaments", "tournaments"),
    )
    if path.endswith("/predictions") or "/predictions/" in path:
        return "predictions"
    for prefix, tab in paths:
        if path == prefix or path.startswith(prefix + "/"):
            return tab
    return None


def enforce_tab_access(account, path):
    if account.role == "owner":
        return
    if path == "/dashboard/accounts" or path.startswith("/dashboard/accounts/"):
        raise HTTPException(status_code=403, detail="Team Management is Owner-only.")
    tab = tab_for_path(path)
    if tab and tab not in resolved_permissions(account):
        raise HTTPException(status_code=403, detail="This dashboard section is disabled for your account.")
