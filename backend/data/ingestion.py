import httpx
import json
from typing import Optional
from core.config import settings
from cache.cache import SimpleCache

# Global cache instance
_cache = SimpleCache()

# SEC EDGAR API headers — mandatory for SEC compliance
# SEC requires a real contact email in User-Agent to avoid IP bans
_headers = {"User-Agent": settings.SEC_USER_AGENT}


async def get_cik_from_ticker(ticker: str) -> str:
    """
    Calls https://www.sec.gov/files/company_tickers.json
    Returns zero-padded 10-digit CIK string for the given ticker symbol.

    Raises ValueError if ticker not found.
    Cache the full tickers map with key="company_tickers", TTL=86400 seconds.
    User-Agent header: "valuation-engine research@example.com" — SEC requires this.

    Args:
        ticker: Stock ticker symbol (e.g., 'AAPL')

    Returns:
        Zero-padded 10-digit CIK string (e.g., '0000320193')

    Raises:
        ValueError: If ticker not found in SEC company tickers
        httpx.HTTPStatusError: On network errors
    """
    # Check cache first
    cached_tickers = _cache.get("company_tickers")
    if cached_tickers is None:
        # Fetch from SEC
        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://www.sec.gov/files/company_tickers.json",
                headers=_headers,
                timeout=30.0
            )
            response.raise_for_status()
            tickers_dict = response.json()
            # Cache with 1-day TTL
            _cache.set("company_tickers", tickers_dict, 86400)
            cached_tickers = tickers_dict

    # Search for ticker in the cached data
    ticker_upper = ticker.upper()
    for entry in cached_tickers.values():
        if entry.get("ticker", "").upper() == ticker_upper:
            cik = entry.get("cik_str", None)
            if cik is not None:
                return str(cik).zfill(10)

    raise ValueError(f"Ticker {ticker} not found in SEC company tickers")


async def fetch_as_reported(ticker: str) -> dict:
    """
    1. Calls get_cik_from_ticker(ticker) to resolve CIK.
    2. Calls GET https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json
    3. Returns the full companyfacts JSON dict.
    4. Cache with key=f"companyfacts_{cik}", TTL=settings.CACHE_TTL_SECONDS.
    5. User-Agent header: "valuation-engine research@example.com" — mandatory.

    Raises httpx.HTTPStatusError on non-200 responses.

    Args:
        ticker: Stock ticker symbol (e.g., 'AAPL')

    Returns:
        Raw XBRL-tagged financial data dict from SEC EDGAR

    Raises:
        httpx.HTTPStatusError: On non-200 responses
        ValueError: If ticker not found in SEC company tickers
    """
    cik = await get_cik_from_ticker(ticker)

    # Check cache first
    cache_key = f"companyfacts_{cik}"
    cached_facts = _cache.get(cache_key)
    if cached_facts is not None:
        return cached_facts

    # Fetch from SEC EDGAR
    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
            headers=_headers,
            timeout=30.0
        )
        response.raise_for_status()
        company_facts = response.json()

        # Cache with configured TTL
        _cache.set(cache_key, company_facts, settings.CACHE_TTL_SECONDS)

        return company_facts


async def fetch_standardized(ticker: str) -> dict:
    """
    Calls FMP endpoint: GET /api/v3/income-statement/{ticker}?apikey={FMP_API_KEY}
    using settings.FMP_BASE_URL and settings.FMP_API_KEY.
    Returns pre-standardized financial statements for happy-path ingestion.

    Keep as stub — raise NotImplementedError.
    Implemented in Session 3 after normalization is proven.

    Args:
        ticker: Stock ticker symbol (e.g., 'AAPL')

    Returns:
        Pre-standardized financial statements dict

    Raises:
        NotImplementedError: Deferred to Phase 3
    """
    raise NotImplementedError("fetch_standardized deferred to Phase 3")
