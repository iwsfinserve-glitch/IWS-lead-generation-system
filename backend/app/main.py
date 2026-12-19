"""
FastAPI Application Entrypoint.

This module initializes the FastAPI app, configures CORS, and
includes all the routers defined in the API layer.
# Triggering uvicorn reload to pick up new env vars.

"""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

import sentry_sdk

from app.ai.client import AINotConfiguredError
from app.core.config import settings
from app.core.scheduler import scheduler, setup_scheduler, _reconcile_appointments_job, _reconcile_tasks_job, _end_due_covers_job, _client_calls_job
from app.api.v1 import auth, sources, leads, appointments, tasks, reports
from app.api.v1 import due_date_requests, notifications, lead_transfers, ai_insights
from app.api.v1 import lead_update_requests, emails
from app.api.v1 import team
from app.api.v1 import covers
from app.api.v1 import client_calls
from app.api.v1 import client_notes
from app.api.v1 import timeline_time
from app.api.v1 import ai_catch_up
from app.api.v1 import client_emails

from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.db.session import engine
from app.db.base import Base

logger = logging.getLogger(__name__)

# Initialize Sentry monitoring if DSN is configured
if settings.SENTRY_DSN:
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment="production" if settings.PRODUCTION else settings.ENVIRONMENT,
        traces_sample_rate=0.2 if settings.PRODUCTION else 1.0,
        send_default_pii=False,
    )
    logger.info("Sentry monitoring initialized for environment: %s", "production" if settings.PRODUCTION else settings.ENVIRONMENT)

limiter = Limiter(key_func=get_remote_address, default_limits=["200/minute"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Ensure DB schema exists on boot, start background scheduler, shut it down on exit."""
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables verified/created successfully.")
    except Exception as e:
        logger.error("Failed to initialize database tables on startup: %s", e)

    setup_scheduler()
    scheduler.start()
    # Fire reconcile immediately on startup to catch thresholds crossed while offline
    asyncio.ensure_future(_reconcile_appointments_job())
    asyncio.ensure_future(_reconcile_tasks_job())
    asyncio.ensure_future(_client_calls_job())
    asyncio.ensure_future(_end_due_covers_job())   # clients due back while the server was off
    yield
    scheduler.shutdown()


app = FastAPI(
    title="Lead Management CRM API",
    description="Asynchronous backend for the Lead Management System",
    version="1.0.0",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# ── CORS Configuration ─────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Global Exception Handlers ─────────────────────────────────────────

@app.exception_handler(SQLAlchemyError)
async def sqlalchemy_exception_handler(request: Request, exc: SQLAlchemyError):
    """Catch database errors and return a clean 503 response."""
    logger.error("Database error on %s %s: %s", request.method, request.url.path, exc, exc_info=True)
    if settings.SENTRY_DSN:
        sentry_sdk.capture_exception(exc)
    return JSONResponse(
        status_code=503,
        content={"error": "A database error occurred. Please try again later.", "code": "DB_ERROR"},
    )


@app.exception_handler(AINotConfiguredError)
async def ai_not_configured_handler(request: Request, exc: AINotConfiguredError):
    """No Gemini key: say so plainly instead of "Internal server error"."""
    return JSONResponse(status_code=503, content={
        "detail": "AI features are not set up yet. An admin needs to add the Gemini key (GEMINI_API_KEY) on the server.",
        "code": "AI_NOT_CONFIGURED",
    })


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    """Catch-all for unexpected server errors — prevents stack trace leakage."""
    logger.error("Unhandled error on %s %s: %s", request.method, request.url.path, exc, exc_info=True)
    if settings.SENTRY_DSN:
        sentry_sdk.capture_exception(exc)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "code": "INTERNAL_ERROR"},
    )


# ── Include API Routers ────────────────────────────────────────────────
app.include_router(auth.router, prefix="/api/v1")
app.include_router(sources.router, prefix="/api/v1")
app.include_router(leads.router, prefix="/api/v1")
app.include_router(appointments.router, prefix="/api/v1")
app.include_router(tasks.router, prefix="/api/v1")
app.include_router(reports.router, prefix="/api/v1")
app.include_router(due_date_requests.router, prefix="/api/v1")
app.include_router(notifications.router, prefix="/api/v1")
app.include_router(lead_transfers.router, prefix="/api/v1")
app.include_router(ai_insights.router, prefix="/api/v1")
app.include_router(lead_update_requests.router, prefix="/api/v1")
app.include_router(emails.router, prefix="/api/v1")
app.include_router(team.router, prefix="/api/v1")
app.include_router(covers.router, prefix="/api/v1")
app.include_router(client_calls.router, prefix="/api/v1")
app.include_router(client_notes.router, prefix="/api/v1")
app.include_router(timeline_time.router, prefix="/api/v1")
app.include_router(ai_catch_up.router, prefix="/api/v1")
app.include_router(client_emails.router, prefix="/api/v1")

@app.get("/health", tags=["Health"])
async def health_check():
    """Simple health check endpoint."""
    return {"status": "ok"}

