import asyncio
from typing import Optional, List
from fastapi import APIRouter, HTTPException
import httpx

from schemas.financials import (
    FinancialStatement, DCFAssumptions, DCFOutput, SeedAssumptionsResponse,
    SensitivityRequest, SensitivityCell, SensitivityResponse, CompsResponse
)
from data.ingestion import fetch_as_reported, get_cik_from_ticker
from data.normalization import normalize_raw_filing
from models.engine import calculate_dcf


router = APIRouter()


async def get_normalized_financials(ticker: str, fiscal_year: int = 2024) -> FinancialStatement:
    """
    Internal helper — not exposed as a route.
    Fetches raw XBRL from SEC EDGAR and runs normalization pipeline.

    Args:
        ticker: Stock ticker symbol (e.g., 'AAPL')
        fiscal_year: Fiscal year to retrieve (e.g., 2024)

    Returns:
        FinancialStatement with normalized metrics

    Raises:
        HTTPException 400: EDGAR fetch failure
        HTTPException 500: Normalization failure
    """
    try:
        raw_xbrl = await fetch_as_reported(ticker.upper())
        cik = await get_cik_from_ticker(ticker.upper())
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Failed to fetch EDGAR data for {ticker}: {e}"
        )

    try:
        normalized_dict = normalize_raw_filing(
            raw_xbrl_json=raw_xbrl,
            period=f"FY{fiscal_year}",
            period_type="annual",
            filing_metadata={
                "cik": cik,
                "accession_number": "latest",
                "filed_date": f"{fiscal_year}-12-31"
            },
            ticker=ticker.upper()
        )
        return FinancialStatement(**normalized_dict)
    except ValueError as ve:
        # Balance sheet imbalance or other validation errors
        if "ERR_MODEL_INVALID" in str(ve):
            raise HTTPException(status_code=422, detail=str(ve))
        raise HTTPException(status_code=500, detail=f"Normalization failed for {ticker} FY{fiscal_year}: {ve}")
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Normalization failed for {ticker} FY{fiscal_year}: {e}"
        )


@router.get("/financials/{ticker}", response_model=FinancialStatement)
async def get_financials(ticker: str, fiscal_year: int = 2024):
    """
    Retrieve normalized financial statements for a ticker.

    Args:
        ticker: Stock ticker symbol (e.g., 'AAPL')
        fiscal_year: Fiscal year to retrieve (default: 2024)

    Returns:
        FinancialStatement with all available UCOA-normalized metrics

    Raises:
        HTTPException 400: EDGAR fetch failure
        HTTPException 500: Normalization failure
    """
    return await get_normalized_financials(ticker, fiscal_year)


@router.post("/dcf/{ticker}", response_model=DCFOutput)
async def run_dcf(ticker: str, assumptions: DCFAssumptions, fiscal_year: int = 2024):
    """
    Run a 5-year UFCF DCF valuation for a ticker.

    Args:
        ticker: Stock ticker symbol (e.g., 'AAPL')
        assumptions: DCFAssumptions with growth, margin, WACC, and capital structure inputs
        fiscal_year: Base fiscal year for historical data (default: 2024)

    Returns:
        DCFOutput with projected statements, enterprise value, equity value, implied share price

    Raises:
        HTTPException 400: EDGAR fetch failure
        HTTPException 422: Fatal gap — Revenue or OperatingIncome_EBIT missing from normalized data
        HTTPException 500: Unexpected DCF engine failure
    """
    historical_data = await get_normalized_financials(ticker, fiscal_year)

    try:
        # asyncio.to_thread offloads synchronous CPU-bound DCF math to thread pool
        # Prevents blocking the FastAPI event loop during projection calculations
        output = await asyncio.to_thread(calculate_dcf, historical_data, assumptions)
        return output
    except ValueError as ve:
        raise HTTPException(status_code=422, detail=str(ve))
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"DCF engine failed for {ticker}: {e}"
        )


async def _fetch_market_price(ticker: str) -> Optional[float]:
    """
    Fetch current market price from Yahoo Finance v8 chart endpoint.
    No auth required. Falls back to None on any failure.

    Args:
        ticker: Stock ticker symbol (uppercase)

    Returns:
        Current price as float, or None if fetch fails
    """
    url = f"https://query2.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1d&range=1d"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/json"
            })
            data = r.json()
            return float(data["chart"]["result"][0]["meta"]["regularMarketPrice"])
    except Exception:
        return None


@router.get("/seed-assumptions/{ticker}", response_model=SeedAssumptionsResponse)
async def seed_assumptions(ticker: str, fiscal_year: int = 2024):
    """
    Fetch pre-populated DCF assumptions for a ticker from SEC EDGAR and Yahoo Finance.

    Args:
        ticker: Stock ticker symbol (e.g., 'AAPL')
        fiscal_year: Fiscal year to retrieve (default: 2024)

    Returns:
        SeedAssumptionsResponse with shares_outstanding, ebit_margin_base, and market_price

    Raises:
        HTTPException 400: EDGAR fetch failure
        HTTPException 500: Normalization failure
    """
    data = await get_normalized_financials(ticker, fiscal_year)
    market_price = await _fetch_market_price(ticker.upper())

    metrics = data.metrics

    shares = metrics.get("SharesOutstanding")
    shares_outstanding = shares.value if shares else 0.0

    op = metrics.get("OperatingIncome_EBIT")
    rev = metrics.get("Revenue")
    ebit_margin_base = (
        op.value / rev.value
        if op and rev and rev.value != 0
        else None
    )

    return SeedAssumptionsResponse(
        shares_outstanding=shares_outstanding,
        ebit_margin_base=ebit_margin_base,
        market_price=market_price,
    )


def _arange(start: float, stop: float, step: float) -> List[float]:
    """Index-based float range — no accumulation drift."""
    n = round((stop - start) / step)
    return [round(start + i * step, 6) for i in range(n + 1)]


def _safe_divide(a: Optional[float], b: Optional[float]) -> Optional[float]:
    """Safe division — returns None if either operand is None/zero."""
    if a is None or b is None or b == 0:
        return None
    return a / b


@router.post("/sensitivity/{ticker}", response_model=SensitivityResponse)
async def run_sensitivity(ticker: str, body: SensitivityRequest, fiscal_year: int = 2024):
    """
    Run sensitivity analysis on WACC × Terminal Growth Rate grid.

    Args:
        ticker: Stock ticker symbol (e.g., 'AAPL')
        body: SensitivityRequest with base_assumptions and optional wacc_range/tgr_range
        fiscal_year: Base fiscal year for historical data (default: 2024)

    Returns:
        SensitivityResponse with grid of implied prices at each point
    """
    # Normalize ONCE — expensive I/O, not repeated per cell
    historical_data = await get_normalized_financials(ticker, fiscal_year)
    market_price = await _fetch_market_price(ticker.upper())

    wacc_values = _arange(*body.wacc_range)
    tgr_values = _arange(*body.tgr_range)

    base = body.base_assumptions

    async def _run_cell(w: float, g: float) -> SensitivityCell:
        cell_assumptions = base.model_copy(update={
            "wacc": w,
            "revenue_growth_terminal": g
        })  # model_copy without validate=True bypasses le=0.03 constraint intentionally
        try:
            output = await asyncio.to_thread(calculate_dcf, historical_data, cell_assumptions)
            return SensitivityCell(wacc=w, tgr=g, implied_price=output.implied_share_price)
        except Exception:
            return SensitivityCell(wacc=w, tgr=g, implied_price=0.0)

    # All cells concurrently — not row-by-row
    all_tasks = [_run_cell(w, g) for w in wacc_values for g in tgr_values]
    flat = list(await asyncio.gather(*all_tasks))
    n_cols = len(tgr_values)
    grid = [flat[i*n_cols:(i+1)*n_cols] for i in range(len(wacc_values))]

    return SensitivityResponse(
        grid=grid,
        current_wacc=base.wacc,
        current_tgr=base.revenue_growth_terminal,
        market_price=market_price,
    )


@router.get("/comps/{ticker}", response_model=CompsResponse)
async def get_comps(ticker: str, fiscal_year: int = 2024):
    """
    Retrieve trading multiples and DCF-implied multiples for a ticker.

    Args:
        ticker: Stock ticker symbol (e.g., 'AAPL')
        fiscal_year: Fiscal year to retrieve (default: 2024)

    Returns:
        CompsResponse with trailing and DCF-implied multiples
    """
    # 1. Get normalized data (reuses existing cache — no I/O if cached)
    historical_data = await get_normalized_financials(ticker, fiscal_year)
    metrics = historical_data.metrics

    # 2. Get live market price (may be None if Yahoo Finance unavailable)
    live_price = await _fetch_market_price(ticker.upper())

    # 3. Extract UCOA metrics (None if key missing or value is zero)
    def _metric(key: str) -> Optional[float]:
        m = metrics.get(key)
        return m.value if m and m.value != 0 else None

    revenue       = _metric("Revenue")
    ebit          = _metric("OperatingIncome_EBIT")
    dna           = _metric("DnA")
    eps           = _metric("EPS_Diluted")
    shares        = _metric("SharesOutstanding")
    cash          = (metrics.get("Cash").value if metrics.get("Cash") else 0.0) + \
                    (metrics.get("ShortTermInvestments").value if metrics.get("ShortTermInvestments") else 0.0)
    total_debt    = (metrics.get("LongTermDebt").value if metrics.get("LongTermDebt") else 0.0) + \
                    (metrics.get("ShortTermDebt").value if metrics.get("ShortTermDebt") else 0.0)

    # 4. EV bridge (None if no live price or shares)
    market_cap = (live_price * shares) if live_price and shares else None
    ev = (market_cap + total_debt - cash) if market_cap is not None else None

    # 5. Trailing multiples
    ebitda    = (ebit + dna) if ebit is not None and dna is not None else None
    ev_ebitda = _safe_divide(ev, ebitda)
    ev_revenue = _safe_divide(ev, revenue)
    pe         = _safe_divide(live_price, eps) if live_price else None

    # 6. DCF-implied multiples (non-fatal — failures return None for all dcf_implied_* fields)
    dcf_implied_ev_ebitda  = None
    dcf_implied_ev_revenue = None
    dcf_implied_pe         = None

    try:
        if shares:
            dcf_assumptions = DCFAssumptions(
                revenue_growth_rate=0.06,
                revenue_growth_terminal=0.025,
                ebit_margin_base=_safe_divide(ebit, revenue),
                ebit_margin_terminal=0.28,
                tax_rate=0.16,
                wacc=0.09,
                dna_percent_revenue=0.023,
                capex_percent_revenue=0.024,
                nwc_percent_revenue=0.010,
                shares_outstanding=shares,
                market_price=live_price,
            )
            dcf = await asyncio.to_thread(calculate_dcf, historical_data, dcf_assumptions)
            dcf_ev = dcf.enterprise_value
            dcf_implied_ev_ebitda  = _safe_divide(dcf_ev, ebitda)
            dcf_implied_ev_revenue = _safe_divide(dcf_ev, revenue)
            dcf_implied_pe         = _safe_divide(dcf.implied_share_price, eps)
    except Exception:
        # Must be bare Exception (not ValueError) — calculate_dcf may raise
        # Pydantic ValidationError or other errors; all are non-fatal here
        pass  # Non-fatal — trailing multiples still returned

    return CompsResponse(
        ticker=ticker.upper(),
        fiscal_year=fiscal_year,
        market_cap=market_cap,
        enterprise_value=ev,
        ev_ebitda=ev_ebitda,
        ev_revenue=ev_revenue,
        pe=pe,
        dcf_implied_ev_ebitda=dcf_implied_ev_ebitda,
        dcf_implied_ev_revenue=dcf_implied_ev_revenue,
        dcf_implied_pe=dcf_implied_pe,
    )
