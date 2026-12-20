from backend.app.api.kick_integration import router as kick_integration_router
from backend.app.api.slot_queue import router as slot_queue_router
from backend.app.api.platform_kick_bot import router as platform_kick_bot_router

from fastapi import FastAPI, Request
from backend.app.core.production_safety import (
    validate_production_settings, production_request_allowed, readiness_status,
)
from fastapi.responses import JSONResponse
from backend.app.core.config import get_settings
import asyncio
import logging
from contextlib import asynccontextmanager

async def registration_retention_loop():
    from backend.app.database.connection import SessionLocal
    from backend.app.services.community_registration import cleanup
    from backend.app.services.operational_retention import cleanup_operational
    from datetime import datetime, timezone
    last_operational_day = None
    def purge():
        nonlocal last_operational_day
        with SessionLocal() as db:
            cleanup(db)
            from datetime import datetime, timedelta, timezone
            from backend.app.models.notification_delivery import NotificationDelivery
            from backend.app.services.shop_notifications import STAGE
            db.query(NotificationDelivery).filter(NotificationDelivery.event_type==STAGE,
                NotificationDelivery.status.in_(['batched','cancelled']),
                NotificationDelivery.created_at < datetime.now(timezone.utc)-timedelta(days=7)).delete(synchronize_session=False)
            db.commit()
            day = datetime.now(timezone.utc).date()
            if last_operational_day != day:
                counts = cleanup_operational(db)
                last_operational_day = day
                if any(counts.values()):
                    logging.getLogger(__name__).info('StreamVolt operational retention: %s', counts)
    while True:
        try:
            await asyncio.to_thread(purge)
        except Exception:
            logging.getLogger(__name__).warning('Registration retention cleanup failed')
        await asyncio.sleep(3600)

async def owner_security_digest_loop():
    from backend.app.database.connection import SessionLocal
    from backend.app.services.owner_security_digest import dispatch_security_digest
    def send():
        with SessionLocal() as db: dispatch_security_digest(db, get_settings())
    while True:
        try:
            await asyncio.to_thread(send)
        except Exception:
            logging.getLogger(__name__).warning('Security digest processing failed')
        await asyncio.sleep(60)

async def service_expiration_loop():
    from backend.app.database.connection import SessionLocal
    from backend.app.services.service_policy import enforce_expirations
    def enforce():
        with SessionLocal() as db: enforce_expirations(db)
    while True:
        try:
            await asyncio.to_thread(enforce)
        except Exception:
            logging.getLogger(__name__).warning('Service expiration check failed')
        await asyncio.sleep(30)

@asynccontextmanager
async def lifespan(app):
    from backend.app.services.chat_timer_worker import run_timers
    from backend.app.services.kick_chat_transport import kick_chat_pool
    from backend.app.services.kick_webhook_service import preload_kick_public_key
    from backend.app.services.community_registration import RegistrationAccessLogFilter
    access_logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RegistrationAccessLogFilter) for f in access_logger.filters):
        access_logger.addFilter(RegistrationAccessLogFilter())
    validate_production_settings(get_settings())
    from backend.app.services.platform_access_security import validate_owner_security
    validate_owner_security(get_settings())
    from backend.app.services.registration_vpn import vpn_mode
    vpn_mode(get_settings())
    async with kick_chat_pool():
        await preload_kick_public_key()
        from backend.app.services.timer_process_guard import timer_process_guard, guarded_timer_loop
        from backend.app.database.connection import engine
        with timer_process_guard(engine, get_settings().APP_ENV == "production") as guard:
            task = asyncio.create_task(guarded_timer_loop(run_timers, guard))
            app.state.kcms_chat_timer_task = task
            retention_task = asyncio.create_task(registration_retention_loop())
            expiry_task = asyncio.create_task(service_expiration_loop())
            digest_task = asyncio.create_task(owner_security_digest_loop())
            try:
                yield
            finally:
                digest_task.cancel()
                expiry_task.cancel()
                retention_task.cancel()
                task.cancel()
                try:
                    await digest_task
                except asyncio.CancelledError:
                    pass
                try:
                    await expiry_task
                except asyncio.CancelledError:
                    pass
                try:
                    await retention_task
                except asyncio.CancelledError:
                    pass
                try:
                    await task
                except asyncio.CancelledError:
                    pass

from fastapi.middleware.cors import CORSMiddleware
from backend.app.api.giveaways import router as giveaways_router

from backend.app.api.users import router as users_router
from backend.app.api.auth import router as auth_router
from backend.app.api.platform_auth import router as platform_auth_router
from backend.app.api.dashboard_accounts import router as dashboard_accounts_router
from backend.app.api.platform_streamers import router as platform_streamers_router
from backend.app.api.points_shop import router as points_shop_router

app = FastAPI(
    title="Kick Community Management System",
    description="Central backend for Discord, Kick and community management.",
    version="1.0.0",
    lifespan=lifespan,
)

@app.middleware("http")
async def production_browser_guard(request: Request, call_next):
    settings = get_settings()
    if settings.APP_ENV == "production" and not production_request_allowed(
        request.method, request.url.path, request.headers.get("origin"), settings.cors_origins()
    ):
        return JSONResponse({"detail": "Request not allowed."}, status_code=403)
    response = await call_next(request)
    if request.url.path == "/platform" or request.url.path.startswith("/platform/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(users_router)
app.include_router(auth_router)
app.include_router(platform_auth_router)
app.include_router(dashboard_accounts_router)
app.include_router(platform_streamers_router)
app.include_router(points_shop_router)
app.include_router(slot_queue_router)
app.include_router(platform_kick_bot_router)
app.include_router(kick_integration_router)


@app.get("/")
async def root():
    return {
        "message": "Kick Community Management System is running!",
        "status": "online",
    }


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "backend": "online",
    }

@app.get("/ready", include_in_schema=False)
def readiness_check(request: Request):
    from backend.app.database.connection import engine
    status = readiness_status(engine, getattr(request.app.state, "kcms_chat_timer_task", None))
    return JSONResponse(status, status_code=200 if status["status"] == "ready" else 503,
                        headers={"Cache-Control": "no-store"})


from backend.app.api.kick_webhooks import router as kick_webhooks_router
app.include_router(kick_webhooks_router)


app.include_router(giveaways_router)

from backend.app.api.dashboard_overview import router as dashboard_overview_router
app.include_router(dashboard_overview_router)

from backend.app.api.audit_logs import router as audit_logs_router
app.include_router(audit_logs_router)

from backend.app.api.live_chat import router as live_chat_router
app.include_router(live_chat_router)

from backend.app.api.chat_commands import router as chat_commands_router
app.include_router(chat_commands_router)

# Run one ASGI worker until timer leadership is implemented.

from backend.app.api.bonus_hunts import router as bonus_hunts_router
from backend.app.api.tournaments import router as tournaments_router
from backend.app.api.hunt_predictions import router as hunt_predictions_router
app.include_router(hunt_predictions_router)
app.include_router(bonus_hunts_router)
app.include_router(tournaments_router)

from backend.app.api.onboarding import router as onboarding_router
app.include_router(onboarding_router)
from backend.app.api.config_transfer import router as config_transfer_router
app.include_router(config_transfer_router)

from backend.app.api.owner_control import router as owner_control_router
app.include_router(owner_control_router)

from backend.app.api.community_registration import router as community_registration_router
app.include_router(community_registration_router)

from backend.app.api.public_shop import router as public_shop_router
app.include_router(public_shop_router)

from backend.app.api.economy_notifications import router as economy_notifications_router
app.include_router(economy_notifications_router)


from backend.app.api.obs_overlays import router as obs_overlays_router
app.include_router(obs_overlays_router)

from backend.app.api.owner_database import router as owner_database_router
app.include_router(owner_database_router)
from backend.app.api.service_management import router as service_management_router
app.include_router(service_management_router)
