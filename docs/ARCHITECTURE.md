\# StreamVolt Architecture



Last reviewed: 2026-12-30



\## 1. System Overview



StreamVolt is organized into several cooperating parts:



\- A FastAPI backend that provides API endpoints and application services.

\- A React and TypeScript dashboard built with Vite.

\- A PostgreSQL database accessed through SQLAlchemy.

\- Alembic migrations for database schema changes.

\- A Discord bot and supporting Discord integration services.

\- A Kick integration layer for authentication, chat, webhooks and platform communication.

\- OBS overlay functionality for streaming workflows.

\- Deployment and operational scripts.



This document describes the architecture visible in the repository. It is not a substitute for inspecting the implementation before making changes.



\## 2. Backend



Primary location: `backend/`



The backend uses FastAPI.



Important areas:



| Directory | Responsibility |

|---|---|

| `backend/app/api/` | API routers and endpoint handling |

| `backend/app/core/` | Configuration and production safety |

| `backend/app/database/` | Database connection and dependencies |

| `backend/app/models/` | SQLAlchemy database models |

| `backend/app/schemas/` | Request and response schemas |

| `backend/app/services/` | Business logic and integrations |

| `backend/alembic/` | Database migration history |



Main application entry point:



`backend/app/main.py`



The main application registers API routers and manages application startup and shutdown.



\### Application lifecycle



The application lifecycle includes security and configuration validation, initialization of integration services, and background operational tasks.



Startup behavior includes items such as:



\- Production settings validation

\- Owner security validation

\- Kick chat pool initialization

\- Kick public key preload

\- Guarded chat timer processing

\- Registration and operational retention cleanup

\- Service expiration processing

\- Owner security digest tasks



Do not rewrite or bypass startup and shutdown behavior without inspecting its dependencies and failure handling.



\## 3. Dashboard



Primary location: `dashboard/`



The dashboard uses:



\- React

\- TypeScript

\- Vite

\- React Router

\- Axios

\- Lucide React



Important locations:



| Location | Responsibility |

|---|---|

| `dashboard/src/App.tsx` | Main application component |

| `dashboard/src/main.tsx` | Frontend entry point |

| `dashboard/src/components/` | Dashboard and feature components |

| `dashboard/src/services/` | API and frontend service helpers |

| `dashboard/src/` CSS files | Application styling |



The dashboard communicates with the backend through its API layer.



\### Development API routing



The Vite configuration proxies `/api` requests to:



`http://localhost:8000`



The proxy removes the `/api` prefix before forwarding requests.



Inspect the actual Vite configuration before changing proxy behavior or API paths.



\## 4. Database



The application uses PostgreSQL.



Database-related implementation is located in:



\- `backend/app/database/`

\- `backend/app/models/`

\- `backend/alembic/`



SQLAlchemy is used for database access and models. Alembic manages schema migrations.



Important rules:



\- Inspect existing models before changing database behavior.

\- Inspect migration history before creating a migration.

\- Preserve existing migration history.

\- Consider tenant isolation and authorization in every relevant query.

\- Never assume a development database and production database are interchangeable.

\- Never reset or delete production data without explicit approval.

\- Take and verify backups before risky database operations.



\## 5. Kick Integration



Kick-related implementation is distributed across:



\- `backend/app/api/`

\- `backend/app/services/`

\- `kick\_bot/`



The repository includes code for areas such as:



\- Kick authentication and OAuth

\- API communication

\- Chat transport and commands

\- Webhooks and event handling

\- Connection and token management

\- Subscription handling

\- Live chat integration



Inspect the relevant service, API router and frontend component together before changing an integration workflow.



Do not assume that source-code presence proves a live Kick connection works.



\## 6. Discord Integration



Primary location: `discord\_bot/`



The repository contains:



\- `discord\_bot/bot.py`

\- `discord\_bot/hunt\_predictions.py`

\- `discord\_bot/notification\_worker.py`

\- `discord\_bot/commands/`



The backend also contains Discord-related services for OAuth, notifications and member-related operations.



Check both backend and bot behavior before changing shared workflows.



\## 7. OBS and Streaming Features



OBS overlay functionality is implemented through backend API/services and dashboard components.



Relevant dashboard components include the OBS overlay functionality under:



`dashboard/src/components/`



Inspect the corresponding backend routes and services before changing overlay behavior. Preserve existing integration contracts and URLs unless a change is explicitly approved.



\## 8. Deployment and Operations



Primary location: `deployment/`



The repository includes deployment and operational resources such as:



\- Backend and dashboard Dockerfiles

\- Nginx configuration

\- Service controller scripts

\- Production and dependency audits

\- Operational checks and preflight scripts



Additional operational scripts are located in:



`scripts/`



These include database backup and restore verification utilities.



Deployment configuration and production infrastructure are sensitive areas. Do not modify them as part of unrelated feature or documentation work.



\## 9. Tests



Primary location:



`tests/`



The repository includes regression, security, integration-oriented and feature-specific test modules.



The offline regression suite is located at:



`tests/kcms\_regression/`



Run it from the repository root:



```powershell

python .\\tests\\kcms\_regression\\run\_checks.py

```



The offline suite does not connect to PostgreSQL, Kick or Discord. Passing it does not establish that the full application or external integrations work.



For dashboard changes, also run:



```powershell

cd .\\dashboard

npm run build

```



Run relevant tests for the specific backend, integration or feature being changed.



\## 10. Change Boundaries



Before changing any part of the system:



1\. Identify the relevant frontend, backend, service and database dependencies.

2\. Inspect existing behavior and API contracts.

3\. Check whether other features depend on the affected code.

4\. Identify security, tenant isolation and data migration risks.

5\. Propose the smallest safe change.



After changing code:



1\. Review the complete Git diff.

2\. Run relevant tests.

3\. Build the dashboard when frontend code changes.

4\. Report failures and unverified behavior honestly.

5\. Update documentation if the architecture has materially changed.



Preserve existing functionality and avoid unrelated refactoring.
