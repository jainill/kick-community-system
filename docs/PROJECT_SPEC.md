# Kick Community Management System

## 0. Document Status and Conventions

This specification describes both original scope and newly confirmed requirements. To avoid claiming functionality that has not been verified, every feature uses one of these status labels:

| Label | Meaning |
|---|---|
| **[Specified]** | Part of the original scope. Implementation status was not recorded in earlier versions of this document and must be verified against the repository before being treated as complete. |
| **[Implemented]** | Built AND tested. Only set after verification (see Section 13). |
| **[Planned]** | Confirmed requirement that has not been built. Nothing marked Planned should be assumed to work. |

Current status: **no feature in this document is marked [Implemented].** The maintainer must review the repository and promote items from [Specified] to [Implemented] only after tests pass. New requirements in this revision (Sections 15-21 and items marked [Planned]) are design requirements only.

Change history of this document:
- Revision 1: Original specification (Sections 1-14).
- Revision 2: Added configurable chat commands, Slot Call System, expanded points/shop/giveaways, expanded dashboard, role-based permissions, audit logging, test mode, environment separation, configuration export/import, and webhook-based Kick integration rules. All original sections and requirements are preserved.

## 1. Project Overview

Build a complete community management system integrating:
- Discord
- Kick
- Rainbet username registration
- Central database
- Web-based admin dashboard

The initial deployment will support one Kick channel and one Discord server.
The architecture should allow multiple channels and servers in the future.

**[Planned]** The system must be designed so a future deployment can serve a different streamer (different Kick channel, Discord server, and configuration) without code changes. See Section 20.

## 2. Core Architecture

- Backend: Python + FastAPI
- Discord bot: Python + discord.py
- Kick integration: Official Kick Developer API
- Database: PostgreSQL
- ORM: SQLAlchemy
- Dashboard: React
- Frontend styling: Tailwind CSS
- Live updates: WebSockets

All components must use one central backend and database.

### 2.1 Architecture Rules (Revision 2)

- **[Planned]** The stack above is unchanged: Python, FastAPI, discord.py, PostgreSQL, SQLAlchemy, React, Tailwind CSS.
- **[Planned]** Kick integration must use official Kick Developer APIs and supported event webhooks only. Unofficial Kick WebSocket connections, scraping, or reverse-engineered endpoints must not be used.
- **[Planned]** Incoming Kick webhooks must have their signatures verified according to the official Kick documentation before any event is processed. Invalid or unverifiable requests are rejected and logged without exposing secrets.
- **[Planned]** Webhook handling must be idempotent: each event is recorded by its unique event/message identifier so redelivered events never create duplicate points, entries, or slot calls.
- **[Planned]** Kick chat replies (command responses) are sent through the official Kick API using the authorized bot/channel credentials. Exact endpoints, scopes, and rate limits must be confirmed against current official Kick documentation during implementation.
- **[Planned]** Dashboard WebSockets (FastAPI to React) may be used for live dashboard updates only (for example the slot-call queue, giveaway entry counts). They must not be used to connect to Kick.
- **[Planned]** All bot and feature configuration is stored in PostgreSQL and editable through the dashboard. Bot behavior must not depend on hardcoded command names, cooldowns, prices, keywords, channel IDs, or response text. Only infrastructure secrets live in environment variables.
- **[Planned]** Configuration tables are scoped to a streamer/deployment identifier to support future multi-streamer use (Section 20).

## 3. User Registration Rules

- Discord user ID is the primary registration identity.
- One Discord account can have only one profile.
- Members submit their own Kick username.
- Members submit their own Rainbet username.
- Members cannot edit their registered usernames.
- Only authorized administrators can change usernames.
- Every username change must be recorded in an audit log.
- Duplicate Discord registrations must be rejected.
- Duplicate Kick or Rainbet usernames must be flagged for admin review.
- Store Kick user ID when it can be verified through official integration.
- Historical activity must remain linked to the same user profile.

**[Planned]** Kick chat registration support: the `!signup` chat command (Section 15) directs a viewer to the registration process. Chat-based signup must not bypass the rules above (Discord identity remains primary; usernames remain non-editable by members).

## 4. Discord Bot

Member commands:
- /register
- /profile
- /points
- /rank
- /leaderboard
- /help

Admin commands:
- Search users
- Edit usernames
- View registration history
- Manage user status
- Export authorized user records

Registration must use private Discord interactions where possible.

**[Planned]** Additional Discord responsibilities:
- Send slot-call notifications to a dashboard-configured Discord channel (Section 16).
- Announce giveaway winners in a dashboard-configured Discord channel (Section 7).
- Destination channels, enabled state, and message templates are configured in the dashboard (Discord Notifications interface), not in code.
- Discord slash command behavior for points/rank/leaderboard must stay consistent with the Kick chat equivalents (same underlying points data).

## 5. Kick Bot

- Connect through supported official Kick APIs.
- Receive real-time chat events where available.
- Recognize registered Kick accounts.
- Support custom chat commands.
- Support moderation features.
- Record relevant user activity.
- Never assume chat presence proves watchtime.

**[Planned]** Clarifications for Revision 2:
- "Real-time chat events" means events delivered by official Kick webhook subscriptions. No unofficial WebSocket or scraping connection is permitted.
- "Custom chat commands" are fully configurable through the Command Manager (Section 15).
- The bot ignores its own messages and must not respond to messages it cannot verify came from the official event source.
- Commands may be restricted to registered users, where configured.
- Test mode (Section 18) must be able to run the bot against a separate Kick channel without touching production data.

## 6. Points and Rewards

- Configurable points for chat participation.
- Daily rewards.
- Event rewards.
- Levels and experience.
- Leaderboards.
- Points transaction history.
- Admin point adjustments.
- Virtual points only, with no cash-out by default.

**[Planned]** Expanded Points System requirements:

**6.1 Commands and responses**
- Points commands `!points`, `!rank`, and `!top` are configured through the Command Manager (names, aliases, cooldowns, permissions, response templates).
- Response templates support placeholders such as `{user}`, `{points}`, `{rank}`, `{position}`, and `{currency_name}`. Available placeholders are listed in the dashboard.

**6.2 Earning rules (all dashboard-configurable)**
- Chat participation: points per eligible message, with a minimum interval between rewarded messages per user to limit spam farming.
- Daily reward amount and reset rules.
- Event rewards (for example subscriptions, follows, or manual event grants) where the official Kick API/webhooks provide the event. Events not supported by official integration are granted manually by admins.
- Optional maximum points earned per user per day/period.
- Whether unregistered Kick users earn points (default: only registered users, configurable).
- Presence in chat never counts as watchtime (Section 5).

**6.3 Rewards and adjustments**
- Admins can add or remove points with a mandatory reason. Each adjustment is recorded in the transaction history and the audit log.
- Balances must never become negative unless an owner explicitly enables it.

**6.4 Transactions, rankings and leaderboards**
- Every balance change is stored as an immutable ledger entry (user, amount, type, source, reference ID, actor, timestamp, resulting balance). Balances are derived from or reconciled against the ledger.
- Leaderboards: all-time, and optionally periodic (weekly/monthly), available in the dashboard, Discord, and via `!top`.
- Rankings are consistent between `!rank`, `/rank`, and the dashboard.

**6.5 Virtual currency policy**
- Points are virtual, have no monetary value, and have no cash-out. Cash-out features must remain disabled by default and require an explicit specification change to add.

## 7. Giveaway and Raffle

- Create and manage giveaways.
- Configure entry requirements.
- Set duration and number of winners.
- Prevent duplicate entries where required.
- Record participants and timestamps.
- Record winners and winning numbers.
- Preserve historical records.

**[Planned]** Expanded Giveaway System requirements:

**7.1 Dashboard management**
- The streamer/admin creates, edits, starts, pauses, ends, and cancels giveaways from the Giveaways interface.

**7.2 Configuration (per giveaway, editable in the dashboard)**
- Entry keyword (for example a word or command typed in Kick chat).
- Duration (start/end time or length) and number of winners.
- Entry rules, such as: registered users only, minimum points, follower/subscriber requirement (only where verifiable through official APIs), account/registration age, and one entry per user versus an allowed maximum.
- Duplicate-entry rule (for example one entry per Kick user ID; configurable behavior on repeat entry: ignore silently, or reply).

**7.3 Automatic entry**
- Eligible Kick chat messages received through official webhooks automatically create entries while the giveaway is open. No manual entry is needed.
- Messages are matched and validated server-side. Entries record user identity, message/event ID, and timestamp.
- Redelivered webhook events must not create duplicate entries (Section 2.1).

**7.4 Display**
- The dashboard shows participants, per-user entry counts, total entries, and live updates via dashboard WebSockets.

**7.5 Drawing winners**
- Winners are selected randomly using a cryptographically secure source (for example Python `secrets`) among eligible entries.
- The system records winners, the winning entry/number, the draw timestamp, the acting admin, and the eligible entry list snapshot or hash so history is preserved.
- Multiple winners must be distinct unless the giveaway explicitly allows otherwise.
- Redraws (for example when a winner is absent) must be a separate, explicit, audited action that records the reason and keeps the original draw in history.

**7.6 Safeguards against accidental repeated draws**
- Giveaway status is a state machine (draft, open, closed, drawn, cancelled). A draw is only allowed from the closed (or explicitly ended) state and moves the giveaway to drawn.
- The draw endpoint is protected by a database-level lock/transaction and an idempotency key so double-clicks, retries, or concurrent requests cannot produce two draws.
- The dashboard requires a confirmation step before drawing.
- A drawn giveaway cannot be drawn again except through the audited redraw action (7.5).

**7.7 Discord announcement**
- Winners are announced in the Discord channel configured in the Discord Notifications interface, using a configurable message template. The announcement is sent once per draw; failures are logged and retryable without redrawing.

## 8. Virtual Shop

- Configurable rewards.
- Custom prices.
- Inventory management.
- Purchase history.
- Admin reward management.

**[Planned]** Expanded Virtual Shop requirements:

**8.1 Viewer access**
- The `!shop` command replies with a link to the shop page. The link and response text are configurable.

**8.2 Dashboard management**
- Admins create, edit, enable, disable, and archive items from the Shop interface.
- Item fields: name, description, price (points), inventory (including unlimited), enabled flag, per-user purchase limit, optional global limit, optional time window, optional purchase command (for example `!buyslot`), and optional fulfillment notes.

**8.3 Purchase commands**
- Purchase commands (such as `!buyslot`) are configured in the Command Manager and linked to shop items. Name, aliases, cooldown, permissions, and responses are editable. Additional purchase commands can be created without code changes.
- Purchases may be made through chat commands and/or the shop page, according to configuration.

**8.4 Records and safe point deduction**
- Every purchase is recorded (user, item, quantity, price at time of purchase, status, timestamp) and linked to its points ledger entry.
- Purchases run in a single database transaction that: locks the user balance row, verifies sufficient points, verifies inventory and purchase limits, deducts points, decrements inventory, and records the purchase and ledger entry. Any failure rolls back everything.
- Duplicate or simultaneous purchases (double-clicks, repeated commands, webhook redelivery, concurrent requests) must not spend points incorrectly or oversell inventory. This is enforced with row locks or optimistic versioning plus idempotency keys and database constraints, not only application checks.
- Failed or refunded purchases are recorded; refunds create a separate ledger entry and an audit log entry.

**8.5 Fulfillment**
- Purchases that need manual fulfillment (for example a slot request) show a status (pending, fulfilled, refunded, cancelled) in the dashboard. A purchase such as `!buyslot` may create an entry in the Slot Call queue only if configured to do so.

## 9. Bonus Hunt Tracker

Record:
- Slot name
- Provider
- Bet amount
- Opening balance
- Bonus value
- Number of bonuses
- Final balance
- Return multiplier
- Historical hunt records

## 10. Tournament System

- 1v1 battles
- Team battles
- Multiple participants
- Knockout tournaments
- League tournaments
- Configurable slot counts
- Configurable scoring
- Tie-breakers
- Manual result verification
- Historical rankings

## 11. Admin Dashboard

Sections:
- Overview
- Users
- Discord
- Kick
- Moderation
- Points
- Giveaways
- Shop
- Bonus Hunt
- Tournaments
- Analytics
- Settings

The dashboard must support searching, editing, reporting and administration according to permissions.

**[Planned]** Additional and expanded dashboard sections (Revision 2). The section list above is preserved; the following are added or expanded:

- **Slot Calls**: queue, status management, and history (Section 16).
- **Shop**: item and purchase-command management, purchase history (Section 8).
- **Giveaways**: create, configure, monitor entries, draw, history (Section 7).
- **Points**: earning rules, rewards, adjustments, transactions, leaderboards (Section 6).
- **Command Manager**: all chat commands (Section 15).
- **Discord Notifications**: destination channels, templates, enable/disable, test message (Section 17).
- **Settings**: general settings, environment/test mode indicator, roles and users with dashboard access, configuration export/import, branding and shop link (Sections 18-20).

Requirements for all dashboard interfaces:
- Every command name, alias, keyword, limit, cooldown, price, and notification setting is editable here, with server-side validation.
- All configuration is stored in PostgreSQL. Changes take effect without redeploying or restarting the bot (the bot reloads or caches configuration with invalidation).
- Access is governed by role-based permissions (Section 19). Important changes create audit log entries.
- Live views (slot queue, giveaway entries) update via dashboard WebSockets; the data remains authoritative in the backend.

## 12. Security Requirements

- Never hardcode API credentials.
- Store secrets in environment variables.
- Use role-based access control.
- Restrict sensitive Rainbet account information.
- Validate all user input.
- Record administrator actions.
- Maintain database backups.
- Use secure authentication.
- Never expose private credentials in logs.

**[Planned]** Additional safeguards (Revision 2):
- Role-based permissions: owner, admin, moderator, viewer (Section 19).
- Audit logs for important admin actions (Section 19.3).
- Secure transactions: all points-affecting operations are atomic, idempotent, and ledger-backed (Sections 6.4 and 8.4).
- Input validation on every dashboard API, chat command argument, and webhook payload: type, length, allowed characters, and size limits. Chat input such as slot names is treated as untrusted text: stored and displayed escaped, and sent to Discord with mentions disabled (no `@everyone`/role/user pings from viewer-supplied text).
- Parameterized queries only (via SQLAlchemy); no string-built SQL.
- Webhook signature verification and replay/duplicate protection (Section 2.1).
- Rate limiting on dashboard login and sensitive endpoints; per-user and global command cooldowns for chat.
- Separate credentials per environment (Section 18).
- Configuration export must never include secrets (Section 20).

## 13. Development Rules

- Build one module at a time.
- Keep code organized and maintainable.
- Use database migrations.
- Write tests for important features.
- Do not delete existing working functionality.
- Do not change architecture without updating this specification.
- Explain which files are being changed.
- Provide exact commands to run.
- Never claim a feature works without testing it.
- Use official APIs and respect platform rules.
- Update this document when project scope changes.

**[Planned]** Additional rules (Revision 2):
- A feature moves from [Planned]/[Specified] to [Implemented] in this document only after it has been built and tested. The status label must be updated in the same change.
- Tests are required for: points transactions, shop purchases (including concurrency and duplicate-request cases), giveaway entry and draw (including repeated-draw protection), command cooldowns and permissions, role permissions, and configuration import/export.
- All new tables and configuration fields are added through migrations.
- Development and testing use the test environment only (Section 18). Production credentials must never be used in development.

## 14. Development Priority

Original priority order (preserved):

1. Project foundation
2. Database
3. Discord registration
4. Admin user management
5. Kick integration
6. Chatbot and moderation
7. Points and leaderboard
8. Giveaways and raffles
9. Shop
10. Bonus hunt tracker
11. Tournaments
12. Dashboard
13. Analytics
14. Deployment and final testing

### 14.1 Updated Development Roadmap (Revision 2)

The original order is kept. New work is slotted in where it depends on earlier items. Items marked "new" are [Planned]; the original items retain their [Specified] status until verified.

| Phase | Work | Original item | Notes |
|---|---|---|---|
| 1 | Project foundation, including environment separation and test mode scaffolding (new) | 1 | Separate test/production config, credentials, databases (Section 18). |
| 2 | Database, including role, audit log, settings/configuration, and streamer-scoping tables (new) | 2 | Migrations for all new tables. Configuration lives in PostgreSQL. |
| 3 | Discord registration | 3 | Unchanged. |
| 4 | Admin user management, plus role-based permissions and audit log service (new) | 4 | Owner, admin, moderator, viewer roles in place before new admin features. |
| 5 | Kick integration via official API and webhooks (webhook verification, idempotent event intake, Kick account verification) | 5 | No unofficial WebSockets. |
| 6 | Command framework and Command Manager backend (new): parsing, aliases, cooldowns, permissions, response templates; `!signup` | 6 | Foundation for every chat feature. Chatbot and moderation continue here. |
| 7 | Points: earning rules, ledger, adjustments, `!points`, `!rank`, `!top`, leaderboards | 7 | Ledger and transaction safety are prerequisites for the shop. |
| 8 | Slot Call System (new): `!sc`, queue, Discord notifications | (new) | Depends on command framework and Discord notification settings. |
| 9 | Giveaways: dashboard-managed, keyword auto-entry, draw safeguards, Discord winner announcement | 8 | Depends on webhooks, command framework, and Discord notifications. |
| 10 | Virtual Shop: items, `!shop`, purchase commands such as `!buyslot`, safe purchases | 9 | Depends on the points ledger. |
| 11 | Bonus hunt tracker | 10 | Unchanged. |
| 12 | Tournaments | 11 | Unchanged. |
| 13 | Dashboard interfaces: Slot Calls, Shop, Giveaways, Points, Command Manager, Discord Notifications, Settings; WebSocket live updates. Interface pages are built alongside their backend modules where practical and completed/integrated here. | 12 | Each interface ships with, or soon after, its backend module. |
| 14 | Configuration export/import (new) | (new) | After configuration schemas have stabilized. |
| 15 | Analytics | 13 | Unchanged. |
| 16 | Deployment, security review, and final testing, including production/test separation checks | 14 | Includes backup and restore verification. |

## 15. Configurable Kick Chat Commands [Planned]

**15.1 Principle**
All chat commands are data, not code. Admins manage them through the Command Manager in the dashboard without editing code or redeploying. Command definitions are stored in PostgreSQL.

**15.2 Configurable properties per command**
- Primary command name (including prefix, for example `!points`).
- Aliases (zero or more).
- Enabled/disabled.
- Cooldowns: per-user and global (seconds), configurable.
- Permissions: minimum audience such as everyone, registered users, followers/subscribers (only where verifiable through official APIs), moderators, admins. Chat-side permissions are separate from dashboard roles (Section 19).
- Response template(s) with placeholders, where the command responds.
- Command-specific options (for example the slot-call Discord destination, the shop link, or the linked shop item and quantity).
- Optional usage message shown on invalid arguments.

**15.3 Validation**
- Names and aliases must be unique across all commands within a deployment; conflicts are rejected.
- Names are limited in length and allowed characters. Reserved system keywords cannot be reused unsafely.
- Response templates are validated for unknown placeholders and maximum length.

**15.4 Initial commands**

All initial command names below are defaults and are editable.

| Command | Purpose |
|---|---|
| `!signup` | Directs the viewer to registration (Section 3). |
| `!points` | Shows the viewer's points balance. |
| `!rank` | Shows the viewer's leaderboard rank. |
| `!top` | Shows the top users on the leaderboard. |
| `!shop` | Replies with the link to the shop. |
| `!sc` | Slot call: `!sc <slot name>` (Section 16). |
| `!buyslot` | Example configurable purchase command linked to a shop item (Section 8). |

Additional purchase commands can be created in the Command Manager and linked to shop items without code changes.

**15.5 Behavior**
- Disabled commands are ignored.
- Cooldown violations are handled quietly or with a configurable short reply to avoid chat spam.
- Command executions are logged (user, command, arguments, result, timestamp) for troubleshooting, with secrets excluded.
- Configuration changes are audited (Section 19.3).

## 16. Slot Call System [Planned]

**16.1 Configuration**
- The streamer configures the slot-call command (default `!sc`, with optional aliases) in the Command Manager.
- The Discord notification destination (server/channel) and message template are configured in the Discord Notifications interface.
- Optional rules: who may call (everyone or registered users), maximum calls per user in the queue, per-user cooldown, maximum slot name length, and an optional duplicate-call rule.

**16.2 Viewer flow**
- A viewer types the configured command followed by a slot name, for example `!sc <slot name>`.
- The system records: viewer identity (Kick username and Kick user ID where available; linked profile if registered), the slot name as typed (and an optional normalized form for duplicate detection), and the timestamp. The event/message ID is stored to prevent duplicates from webhook redelivery.
- The bot may reply in chat with a configurable confirmation message.

**16.3 Dashboard interface**
- Shows all calls in a queue with viewer, slot name, time, and status.
- Status values: pending, picked/up next, played, skipped, rejected (extensible via migrations).
- Queue management: change status, reorder if enabled, remove or reject calls, clear or archive the queue, search and filter.
- History: past calls remain searchable and are retained, including who changed the status.
- Updates appear live through dashboard WebSockets.

**16.4 Discord notifications**
- Each valid call sends a Discord notification containing the viewer and the requested slot, using the configured destination and template.
- Mentions are disabled in notification content so viewer-provided text cannot ping users or roles.
- Notification failures are logged and do not lose the recorded call. Retries are bounded.

## 17. Discord Notification Settings [Planned]

The Discord Notifications interface manages, per notification type (slot call, giveaway winner, and future types):
- Enabled/disabled.
- Destination Discord server and channel (from channels the bot can access).
- Message template with placeholders.
- A "send test message" action (sent to the test destination when in test mode).
- Delivery status/error visibility.

Destinations are stored in PostgreSQL and must not be hardcoded.

## 18. Environments, Test Mode and Separation [Planned]

**18.1 Separate environments**
Test and production must be fully separate:
- Separate PostgreSQL databases.
- Separate credentials and secrets (Kick app credentials, Discord bot token, database credentials, JWT/session secrets).
- Separate Kick channels (test channel versus the live channel).
- Separate Discord servers.
- Separate webhook endpoints and subscriptions.
- Separate configuration files/environment variables, with an explicit environment name (for example `APP_ENV=test|production`).

**18.2 Safety checks**
- The application refuses to start if environment settings are inconsistent (for example, a production database with test mode enabled, or the production Discord token in test).
- The dashboard clearly displays the current environment, with a visible test-mode banner.
- Test data must never be written to the production database, and the reverse.

**18.3 Test mode**
- Intended for development and QA against the test Kick channel and test Discord server.
- May include simulation tools (for example sending simulated chat events to the command pipeline) that are disabled in production.
- Test mode may relax non-security limits (for example shorter cooldowns) but must not bypass authentication, permissions, validation, or transaction safety.

## 19. Roles, Permissions and Audit Logs [Planned]

**19.1 Dashboard roles**
- **Owner**: full control, including roles, Settings, configuration export/import, and environment-sensitive settings. There is at least one owner.
- **Admin**: manage commands, points, shop, giveaways, slot calls, notifications, users, and most settings. Cannot change owner-level settings or remove owners.
- **Moderator**: operational tasks such as managing the slot-call queue, viewing giveaway entries, and basic moderation. Cannot change economy configuration, point adjustments above a limit, or system settings.
- **Viewer**: read-only dashboard access.

The exact permission matrix is stored as configurable data or defined centrally in the backend, enforced server-side on every endpoint. Hiding buttons in the frontend is not sufficient. Owner-only and sensitive actions are explicitly listed during implementation.

**19.2 Relationship to other roles**
- Dashboard roles are distinct from Kick chat audiences and Discord roles. Kick/Discord identity may be linked to dashboard accounts, but permissions come from the dashboard role.
- Rainbet account information remains restricted per Section 12.

**19.3 Audit logs**
Audit entries record actor, role, action, target, before/after values (without secrets), timestamp, and source (dashboard/bot/system). Important actions include, at minimum:
- Username changes and user status changes (original requirement).
- Point adjustments and refunds.
- Creating, editing, or deleting commands, aliases, shop items, and giveaways.
- Starting, closing, drawing, redrawing, or cancelling giveaways.
- Changes to notification destinations and settings.
- Role and permission changes, login events for privileged accounts, and configuration import/export.

Audit logs are append-only from the application's perspective and viewable by authorized roles.

## 20. Multi-Streamer Readiness and Configuration Export/Import [Planned]

**20.1 Multi-streamer readiness**
- Configuration and operational data tables are scoped by a streamer/deployment identifier, even though the initial deployment has one Kick channel and one Discord server.
- Code must not assume a single channel, server, or streamer in business logic.
- Per-streamer secrets and tokens are stored through environment variables or a secure secret store, never in exported configuration.
- Full multi-tenant hosting (several streamers on one deployment) is a future capability and is not part of the initial release. The design must simply not block it.

**20.2 Configuration export/import**
- Owners can export configuration as a versioned file (for example JSON): commands and aliases, points earning rules, shop item definitions, giveaway templates/defaults, notification templates, and general settings.
- Exports exclude: secrets and credentials, user profiles and Rainbet/Kick usernames, points balances and ledgers, purchase history, slot-call history, giveaway entries/winners, and audit logs. A separate authorized user-record export (Section 4) remains its own function.
- Import validates schema version and all values, shows a preview/diff of changes, requires confirmation, applies in a single transaction (all or nothing), and is audited.
- Environment-specific values (Discord channel IDs, Kick channel identifiers) are mapped/reassigned during import, since IDs differ between streamers and between test and production.
- Import into production requires owner permission and an explicit confirmation to prevent accidental overwrites.

## 21. Feature Status Summary

Status of features as of this revision. Update this table whenever implementation status changes (Section 13).

| Area | Status |
|---|---|
| Original scope (Sections 1-14, original items): registration, Discord bot, Kick bot, points, giveaways, shop, bonus hunt, tournaments, dashboard, security | [Specified]: status not recorded in earlier revisions; verify against the repository and promote to [Implemented] only after testing. |
| Configurable chat commands / Command Manager | [Planned] |
| `!signup`, `!points`, `!rank`, `!top`, `!shop`, `!sc`, `!buyslot` as configurable commands | [Planned] |
| Slot Call System, queue dashboard, Discord slot notifications | [Planned] |
| Expanded points rules, ledger, and leaderboards | [Planned] |
| Expanded virtual shop, purchase commands, safe purchases | [Planned] |
| Expanded giveaways: keyword auto-entry, draw safeguards, Discord winner announcement | [Planned] |
| New dashboard interfaces: Slot Calls, Command Manager, Discord Notifications; expanded Shop, Giveaways, Points, Settings | [Planned] |
| Role-based permissions (owner/admin/moderator/viewer) and expanded audit logs | [Planned] |
| Test mode and test/production separation | [Planned] |
| Configuration export/import | [Planned] |
| Official-webhook-only Kick integration rules | [Planned] |
