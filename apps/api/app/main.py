from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import admin, auth, client, owner, payments, public
from app.config import get_settings
from app.db import SessionLocal

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.sentry_dsn:
        import sentry_sdk

        sentry_sdk.init(
            dsn=settings.sentry_dsn, environment=settings.app_env, traces_sample_rate=0.1
        )
    yield


app = FastAPI(
    title="StadionGo API",
    version="0.1.0",
    description="Booking API for football pitches in Nukus and Karakalpakstan.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(public.router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(client.router, prefix="/api/v1")
app.include_router(owner.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(payments.router, prefix="/api/v1")


@app.get("/health/live", tags=["health"])
def live() -> dict:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
def ready() -> dict:
    checks: dict[str, str] = {}
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    redis.Redis.from_url(settings.redis_url).ping()
    checks["redis"] = "ok"
    return {"status": "ok", "checks": checks}
