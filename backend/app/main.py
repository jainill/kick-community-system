from backend.app.api.users import router as users_router
from fastapi import FastAPI

app = FastAPI(
    title="Kick Community Management System",
    description="Central backend for Discord, Kick and community management.",
    version="1.0.0"
)

app.include_router(users_router)


@app.get("/")
async def root():
    return {
        "message": "Kick Community Management System is running!",
        "status": "online"
    }


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "backend": "online"
    }
