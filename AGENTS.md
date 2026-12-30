# StreamVolt AI Agent Instructions

## Project Identity
StreamVolt is a community management platform originally developed as Kick Community Management System (KCMS).

The project includes:
- FastAPI backend
- React, TypeScript and Vite dashboard
- PostgreSQL database with SQLAlchemy and Alembic
- Discord bot and integration
- Kick API, OAuth, webhooks and chat integration
- OBS overlays and community management features

## Mandatory Working Rules

1. Inspect the existing implementation before proposing or making changes.
2. Preserve existing features, APIs, routes, permissions, integrations and database behavior.
3. Prefer small, targeted changes over rewrites or broad refactoring.
4. Do not remove, rename or replace existing functionality without explicit approval.
5. Do not assume a feature works merely because its files or components exist.
6. Clearly distinguish implemented code, automated test coverage and verified live behavior.
7. Never invent successful test results or claim a test passed unless it actually ran.
8. Explain the purpose and impact of a proposed change before risky modifications.
9. Create a backup or Git checkpoint before significant or risky changes.
10. Inspect the Git diff and run relevant tests after modifications.
11. Keep unrelated files and changes untouched.

## Security Rules

- Never expose, copy or commit secrets, tokens, passwords, private keys or production credentials.
- Never weaken authentication, authorization, tenant isolation or security controls.
- Treat user input and external API responses as untrusted.
- Do not bypass existing security checks to make tests pass.
- Do not change production security settings without explicit approval.

## Database Rules

- Never reset, drop, truncate or overwrite a production database.
- Inspect existing models and migrations before proposing schema changes.
- Preserve existing data and migration history.
- Explain migration risks and backup requirements before database modifications.
- Do not run destructive database commands without explicit approval.

## Testing Rules

- Run relevant tests from the repository root unless their instructions specify otherwise.
- Run the dashboard build when frontend code changes.
- Report test failures and warnings honestly.
- Offline regression checks do not prove database, authenticated API, Discord, Kick or production behavior.
- Do not claim live integration verification without actually performing it.

## Workflow

Before changing code:
1. Inspect the relevant files and existing behavior.
2. Identify dependencies and possible regressions.
3. Explain the proposed minimal change.
4. Wait for approval when the change is risky or outside the requested scope.

After changing code:
1. Review the complete diff.
2. Run relevant tests.
3. Report changed files and test results.
4. Identify anything that remains unverified.

## Documentation

- Use `docs/PROJECT_STATE.md` for verified project status.
- Use `docs/ARCHITECTURE.md` for architectural guidance.
- Treat historical specifications as requirements history, not proof of current implementation.
- Update documentation when a meaningful implementation change makes it inaccurate.

## Scope Protection

Do not modify production deployments, production databases, credentials, hosting configuration or unrelated application code unless explicitly requested and approved.

When uncertain, inspect first and ask before making a potentially destructive change.
