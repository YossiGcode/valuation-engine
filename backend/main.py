import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter
from slowapi.util import get_remote_address
from api.routes import router
from data.ingestion import fetch_as_reported
from core.config import settings

# Rate limiter: 100 requests per minute per IP
limiter = Limiter(key_func=get_remote_address, default_limits=["100/minute"])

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


# Production mode: disable auto-generated docs (Swagger/ReDoc)
# Development mode: keep /docs and /redoc for testing
docs_url = None if settings.ENVIRONMENT == "production" else "/docs"
redoc_url = None if settings.ENVIRONMENT == "production" else "/redoc"

app = FastAPI(
    title="Valuation Engine API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=docs_url,
    redoc_url=redoc_url,
    openapi_url=None if settings.ENVIRONMENT == "production" else "/openapi.json"
)

# CORS middleware — allow configured origins
# Development: localhost:3000 and localhost:8000
# Production: use CORS_ALLOWED_ORIGINS env var (comma-separated list)
if settings.ENVIRONMENT == "production":
    # Production: explicit allowlist from env var (e.g., "https://yourdomain.com,https://www.yourdomain.com")
    allowed_origins = [
        origin.strip() for origin in settings.CORS_ALLOWED_ORIGINS.split(",")
    ] if settings.CORS_ALLOWED_ORIGINS else []
else:
    # Development: localhost
    allowed_origins = ["http://localhost:3000", "http://127.0.0.1:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],   # Explicit — only what frontend needs
    allow_headers=["Content-Type"],  # Explicit — not wildcard
)

# Add rate limiter
app.state.limiter = limiter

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
