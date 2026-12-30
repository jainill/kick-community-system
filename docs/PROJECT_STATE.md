\# StreamVolt Project State



Last reviewed: 2026-12-30



\## Project Overview



StreamVolt is a community management platform originally developed as Kick Community Management System (KCMS).



The project is actively developed. The presence of source files does not independently establish that a feature is complete or production-ready.



\## Technology Stack



| Area | Technology |

|---|---|

| Backend | Python, FastAPI |

| Frontend | React 19, TypeScript, Vite |

| Database | PostgreSQL |

| ORM and migrations | SQLAlchemy, Alembic |

| Discord integration | discord.py |

| Kick integration | Kick API, OAuth, webhooks and chat services |

| Frontend routing | React Router |

| HTTP client | Axios |



Refer to the actual dependency manifests before changing versions or assuming compatibility.



\## Existing Feature Areas



The repository contains implementation code related to:



\- Dashboard authentication and account management

\- Community registration and onboarding

\- Streamer and platform-owner management

\- Staff permissions and audit logs

\- Community points and economy

\- Shop items and purchases

\- Giveaways and giveaway management

\- Slot queue and slot-call notifications

\- Bonus hunts and hunt predictions

\- Tournaments and participants

\- Built-in and custom chat commands

\- Kick connections, OAuth, webhooks and live chat

\- Discord commands and notifications

\- OBS overlays

\- Configuration transfer

\- Platform operations and service management

\- Owner database management and security controls



These are repository-level feature observations, not a claim that every feature has been fully tested or is production-ready.



\## Verification Results



\### 2026-12-30 workspace checks



| Check | Result | Scope |

|---|---|---|

| Offline regression suite | PASS: 11 tests | Offline contract and logic checks |

| Dashboard production build | PASS | TypeScript build and Vite production bundle |

| Dashboard lint | FAIL: 118 errors, 11 warnings | Existing checkout findings; no lint fixes were made |

| Git workspace | Clean before documentation changes | No tracked changes on the documentation branch |



\### Regression test limitations



The offline regression suite does not connect to PostgreSQL, Kick or Discord.



It does not replace:

\- Authenticated API testing

\- Database integration testing

\- Permission enforcement testing

\- Live Kick chat or webhook verification

\- Live Discord integration testing

\- Production deployment verification



Do not describe these areas as verified based only on the offline suite.



\## Known Development Notes



\- The backend registers multiple API routers through `backend/app/main.py`.

\- Application startup includes security validation and background service initialization.

\- The dashboard uses Vite and proxies API requests to the backend during development.

\- The dashboard lint command currently reports existing issues. Do not assume these were introduced by documentation work.

\- The historical `docs/PROJECT\_SPEC.md` describes earlier requirements and should not be treated as an authoritative description of current implementation.



\## Development Commands



Run the offline regression suite from the repository root:



```powershell

python .\\tests\\kcms\_regression\\run\_checks.py

```



Build the dashboard:



```powershell

cd .\\dashboard

npm run build

```



Run dashboard lint:



```powershell

npm run lint

```



Return to the repository root after dashboard commands:



```powershell

cd ..

```



\## Status Classification



Use these distinctions when reporting project status:



\- \*\*Code present:\*\* Relevant implementation exists in the repository.

\- \*\*Tested:\*\* A relevant automated test actually passed.

\- \*\*Live verified:\*\* The behavior was exercised against the relevant running service or integration.

\- \*\*Unverified:\*\* Available evidence is insufficient to establish behavior.



Never upgrade a feature's status without supporting evidence.



\## Change Management



\- Preserve existing functionality and compatibility.

\- Avoid broad refactoring during feature work.

\- Inspect existing tests and implementation before modifications.

\- Review migrations and security implications before database changes.

\- Do not modify production data or deployment configuration without explicit approval.

\- Keep changes focused and review the Git diff before committing.
