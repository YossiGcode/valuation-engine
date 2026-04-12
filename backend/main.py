import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from api.routes import router
from data.ingestion import fetch_as_reported
from core.config import settings

logger = logging.getLogger(__name__)

# Rate limiter: 100 requests per minute per IP
limiter = Limiter(key_func=get_remote_address, default_limits=["100/minute"])


class APIKeyMiddleware(BaseHTTPMiddleware):
    """Middleware to enforce API key if configured."""

    async def dispatch(self, request: Request, call_next):
        # Allow health check without API key
        if request.url.path == "/health":
            return await call_next(request)

        # If API_KEY_HEADER is configured, enforce it
        if settings.API_KEY_HEADER:
            api_key = request.headers.get("X-API-Key")
            if not api_key or api_key != settings.API_KEY_HEADER:
                return JSONResponse(status_code=403, content={"detail": "Invalid or missing API key"})

        return await call_next(request)

# Tickers to pre-warm in EDGAR cache on startup
WARMUP_TICKERS = ["AAPL", "MSFT", "GOOGL", "NVDA", "AMZN", "TSLA", "META", "PG", "JNJ", "JPM", "XOM"]


async def _warmup_cache() -> None:
    """
    Pre-warm EDGAR cache for all tickers in the test roster.

    Fetches XBRL data in background, silently swallows all failures.
    Does not block application startup.
    """
    for ticker in WARMUP_TICKERS:
        try:
            await fetch_as_reported(ticker)
        except Exception:
            # Silently swallow all failures — never crash or slow startup
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager.

    On startup: Fire and forget cache warmup using asyncio.create_task()
    — never await directly, which would block startup.
    """
    # Fire and forget — never blocks startup
    asyncio.create_task(_warmup_cache())
    yield


app = FastAPI(
    title="Valuation Engine API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None if settings.ENVIRONMENT == "production" else "/docs",
    redoc_url=None if settings.ENVIRONMENT == "production" else "/redoc",
    openapi_url=None if settings.ENVIRONMENT == "production" else "/openapi.json"
)

# Parse CORS origins from config
allow_origins = [o.strip() for o in settings.CORS_ALLOWED_ORIGINS.split(",") if o.strip()]

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# API key middleware (applied before rate limiting)
app.add_middleware(APIKeyMiddleware)

# Rate limiter
app.state.limiter = limiter


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={"detail": "Too many requests. Please try again later."}
    )

# Include API routes with v1 prefix
app.include_router(router, prefix="/api/v1")


@app.get("/health")
def health_check():
    """
    Health check endpoint.

    Returns:
        JSON with status and version information
    """
    return {"status": "ok", "version": "0.1.0"}
