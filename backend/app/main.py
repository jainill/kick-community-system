from backend.app.api.kick_integration import router as kick_integration_router
from backend.app.api.slot_queue import router as slot_queue_router
from backend.app.api.platform_kick_bot import router as platform_kick_bot_router

from fastapi import FastAPI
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
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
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

from backend.app.api.kick_webhooks import router as kick_webhooks_router
app.include_router(kick_webhooks_router)


app.include_router(giveaways_router)

from backend.app.api.dashboard_overview import router as dashboard_overview_router
app.include_router(dashboard_overview_router)

from backend.app.api.live_chat import router as live_chat_router
app.include_router(live_chat_router)

from backend.app.api.chat_commands import router as chat_commands_router
app.include_router(chat_commands_router)

import asyncio
from contextlib import asynccontextmanager
# The timer runs only once per ASGI process. Use one Uvicorn worker for local development.
@app.on_event("startup")
async def start_kcms_chat_timers():
    from backend.app.services.chat_timer_worker import run_timers
    app.state.kcms_chat_timer_task = asyncio.create_task(run_timers())

@app.on_event("shutdown")
async def stop_kcms_chat_timers():
    task = getattr(app.state, "kcms_chat_timer_task", None)
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

from backend.app.api.bonus_hunts import router as bonus_hunts_router
from backend.app.api.tournaments import router as tournaments_router
app.include_router(bonus_hunts_router)
app.include_router(tournaments_router)

from backend.app.api.onboarding import router as onboarding_router
app.include_router(onboarding_router)
