import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api.routes import router
from data.ingestion import fetch_as_reported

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
    lifespan=lifespan
)

# CORS middleware — allow localhost:3000 (Vite dev server) and localhost:8000 (same-origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],   # Explicit — only what frontend needs
    allow_headers=["Content-Type"],  # Explicit — not wildcard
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
