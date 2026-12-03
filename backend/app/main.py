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
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app):
    from backend.app.services.chat_timer_worker import run_timers
    from backend.app.services.kick_chat_transport import kick_chat_pool
    from backend.app.services.kick_webhook_service import preload_kick_public_key
    validate_production_settings(get_settings())
    async with kick_chat_pool():
        await preload_kick_public_key()
        from backend.app.services.timer_process_guard import timer_process_guard, guarded_timer_loop
        from backend.app.database.connection import engine
        with timer_process_guard(engine, get_settings().APP_ENV == "production") as guard:
            task = asyncio.create_task(guarded_timer_loop(run_timers, guard))
            app.state.kcms_chat_timer_task = task
            try:
                yield
            finally:
                task.cancel()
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
    return await call_next(request)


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


