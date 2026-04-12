import asyncio
import re
import logging
from typing import Optional, List
from fastapi import APIRouter, HTTPException, Depends, Header
import httpx

from schemas.financials import (
    FinancialStatement, DCFAssumptions, DCFOutput, SeedAssumptionsResponse,
    SensitivityRequest, SensitivityCell, SensitivityResponse, CompsResponse
)
from data.ingestion import fetch_as_reported, get_cik_from_ticker
from data.normalization import normalize_raw_filing
from models.engine import calculate_dcf
from models import DCFPayload, ScenarioAssumptions
from core.config import settings

logger = logging.getLogger(__name__)
router = APIRouter()

# ── Validation & Security ─────────────────────────────────────────────────────
# Ticker validation: uppercase alphanumeric + dot/hyphen, max 10 chars
TICKER_PATTERN = re.compile(r'^[A-Z0-9.\-]{1,10}$')

def validate_ticker(ticker: str) -> str:
    """Validate and normalize ticker symbol."""
    ticker = ticker.upper().strip()
    if not TICKER_PATTERN.match(ticker):
        raise HTTPException(
            status_code=400,
            detail="Invalid ticker format. Must be 1-10 characters (A-Z, 0-9, ., -)."
        )
    return ticker

async def verify_api_key(x_api_key: Optional[str] = Header(None)) -> None:
    """Verify API key if configured. If API_KEY_HEADER is set, requests must include matching X-API-Key."""
    if settings.API_KEY_HEADER:
        if not x_api_key or x_api_key != settings.API_KEY_HEADER:
            raise HTTPException(status_code=403, detail="Invalid or missing API key.")


# ── Multi-Scenario DCF defaults ───────────────────────────────────────────────
# These cost-structure assumptions are held constant across all scenarios so
# that scenario variance is driven exclusively by the four analyst levers in
# ScenarioAssumptions: revenue_growth_rate, wacc, terminal_growth_rate,
# and target_ebit_margin.
_DEFAULT_TAX_RATE = 0.21              # US statutory corporate rate
_DEFAULT_DNA_PCT_REVENUE = 0.030      # D&A as % of revenue (non-cash add-back)
_DEFAULT_CAPEX_PCT_REVENUE = 0.030    # Maintenance + growth CapEx as % of revenue
_DEFAULT_NWC_PCT_REVENUE = 0.010      # Change in NWC as % of revenue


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
    ticker = validate_ticker(ticker)

    try:
        raw_xbrl = await fetch_as_reported(ticker)
        cik = await get_cik_from_ticker(ticker)
    except Exception as e:
        # Sanitize error — don't leak internal details to client
        logger.error(f"EDGAR fetch failed for {ticker}: {e}")
        raise HTTPException(
            status_code=400,
            detail=f"Unable to fetch financial data for {ticker}. Please verify the ticker and try again."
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
            ticker=ticker
        )
        return FinancialStatement(**normalized_dict)
    except ValueError as ve:
        # Balance sheet imbalance or other validation errors
        if "ERR_MODEL_INVALID" in str(ve):
            raise HTTPException(status_code=422, detail=str(ve))
        # Sanitize error — don't leak stack traces
        logger.error(f"Normalization failed for {ticker} FY{fiscal_year}: {ve}")
        raise HTTPException(
            status_code=500,
            detail=f"Unable to normalize financial data for {ticker}. The company may have unusual accounting structures."
        )
    except Exception as e:
        # Sanitize error — don't leak stack traces
        logger.error(f"Normalization error for {ticker} FY{fiscal_year}: {e}")
        raise HTTPException(
            status_code=500,
            detail="An error occurred while processing financial data. Please try again."
        )


@router.get("/financials/{ticker}", response_model=FinancialStatement)
async def get_financials(
    ticker: str,
    fiscal_year: int = 2024,
    _: None = Depends(verify_api_key)
):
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
        HTTPException 403: Invalid or missing API key (if configured)
    """
    return await get_normalized_financials(ticker, fiscal_year)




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


# ── Multi-Scenario DCF (exact path BEFORE parametric /{ticker}) ────────────────

@router.post("/dcf/scenarios")
async def run_multi_scenario_dcf(payload: DCFPayload):
    """
    Run base / bull / bear DCF scenarios for a single ticker.

    Each scenario independently controls four levers:
      - revenue_growth_rate  : near-term annual top-line growth
      - wacc                 : discount rate
      - terminal_growth_rate : Gordon Growth perpetuity rate
      - target_ebit_margin   : Year-5 margin target (linearly interpolated from history)

    All other cost-structure parameters (tax rate, D&A, CapEx, NWC) are held
    constant at engine defaults so cross-scenario variance is cleanly isolated.

    Terminal value formula (Gordon Growth):
        TV  = FCF_5 * (1 + g) / (WACC - g)
        PV(TV) = TV / (1 + WACC)^5

    Args:
        payload: DCFPayload — ticker + base_case, bull_case, bear_case

    Returns:
        {"ticker": str, "base": dict, "bull": dict, "bear": dict}

    Raises:
        HTTPException 400: EDGAR fetch failure
        HTTPException 422: Fatal gap or WACC <= terminal_growth_rate
        HTTPException 500: Unexpected engine failure
    """
    ticker = payload.ticker.upper()

    # Normalize once — I/O is expensive; all three scenarios share the same base year
    historical_data = await get_normalized_financials(ticker)

    scenarios = {
        "base": payload.base_case,
        "bull": payload.bull_case,
        "bear": payload.bear_case,
    }

    results = {}
    for label, scenario in scenarios.items():
        try:
            results[label] = await asyncio.to_thread(
                _run_scenario, historical_data, scenario, label
            )
        except ValueError as ve:
            raise HTTPException(status_code=422, detail=str(ve))
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Scenario engine failed for {ticker} [{label}]: {e}"
            )

    return {"ticker": ticker, **results}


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
async def run_sensitivity(
    ticker: str,
    body: SensitivityRequest,
    fiscal_year: int = 2024,
    _: None = Depends(verify_api_key)
):
    """
    Run sensitivity analysis on WACC × Terminal Growth Rate grid.

    Args:
        ticker: Stock ticker symbol (e.g., 'AAPL')
        body: SensitivityRequest with base_assumptions and optional wacc_range/tgr_range
        fiscal_year: Base fiscal year for historical data (default: 2024)

    Returns:
        SensitivityResponse with grid of implied prices at each point

    Raises:
        HTTPException 400: Grid size exceeds maximum (max 20×20 = 400 cells)
        HTTPException 403: Invalid or missing API key (if configured)
    """
    # Normalize ONCE — expensive I/O, not repeated per cell
    ticker = validate_ticker(ticker)
    historical_data = await get_normalized_financials(ticker, fiscal_year)
    market_price = await _fetch_market_price(ticker)

    wacc_values = _arange(*body.wacc_range)
    tgr_values = _arange(*body.tgr_range)

    # Cap grid size: max 20×20 = 400 cells to prevent DoS via concurrent task explosion
    max_grid_size = 400  # 20×20
    grid_size = len(wacc_values) * len(tgr_values)
    if grid_size > max_grid_size:
        raise HTTPException(
            status_code=400,
            detail=f"Sensitivity grid too large: {len(wacc_values)}×{len(tgr_values)} = {grid_size} cells. "
                   f"Maximum is 20×20 = 400 cells. Reduce wacc_range or tgr_range."
        )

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


# ── Multi-Scenario DCF ────────────────────────────────────────────────────────

def _run_scenario(historical_data, scenario: ScenarioAssumptions, label: str) -> dict:
    """
    Execute a single 5-year UFCF DCF for one scenario assumption set.

    EBIT margin is linearly interpolated from the historical base-year margin
    to scenario.target_ebit_margin over the 5 projected years, so each
    scenario can encode a distinct expansion or compression path.

    Terminal value uses the Gordon Growth Model:
        TV = FCF_5 * (1 + g) / (WACC - g)

    All intermediate values are returned for full auditability.

    Args:
        historical_data : Normalized FinancialStatement (base year)
        scenario        : ScenarioAssumptions (4 levers)
        label           : Scenario label used in error messages ("base" / "bull" / "bear")

    Returns:
        dict with projected_fcfs, pv_fcfs, terminal_value, discounted_tv,
        enterprise_value, equity_value, implied_share_price, tv_pct_of_ev,
        and a full assumptions_used echo.

    Raises:
        ValueError: Revenue or EBIT missing, or WACC <= terminal_growth_rate.
    """
    metrics = historical_data.metrics

    # ── Guard: fatal gaps ────────────────────────────────────────────────────
    if "Revenue" not in metrics:
        raise ValueError(f"[{label}] Fatal: 'Revenue' missing — cannot project without top-line.")
    if "OperatingIncome_EBIT" not in metrics:
        raise ValueError(f"[{label}] Fatal: 'OperatingIncome_EBIT' missing — cannot seed EBIT margin.")

    # ── Base-year anchors ────────────────────────────────────────────────────
    base_revenue = metrics["Revenue"].value
    base_ebit = metrics["OperatingIncome_EBIT"].value
    base_ebit_margin = base_ebit / base_revenue   # historical seed; Year 0 anchor

    # Optional equity bridge inputs (zero-safe defaults)
    def _mv(key: str) -> float:
        m = metrics.get(key)
        return m.value if m else 0.0

    cash = _mv("Cash") + _mv("ShortTermInvestments")
    total_debt = _mv("ShortTermDebt") + _mv("LongTermDebt")
    shares = _mv("SharesOutstanding")   # 0 means not available

    # ── 5-Year UFCF Projection ───────────────────────────────────────────────
    projected_fcfs = []   # nominal FCF per year
    pv_fcfs = []          # present value of each FCF
    prev_revenue = base_revenue

    for t in range(1, 6):
        # Revenue compounds from the PRIOR year — correct sequential compounding
        projected_revenue = prev_revenue * (1 + scenario.revenue_growth_rate)
        prev_revenue = projected_revenue

        # EBIT margin: linear interpolation from historical base to target over 5 years.
        # At t=1 the margin has moved 1/5 of the way; at t=5 it equals target exactly.
        #   margin_t = base + (target - base) * (t / 5)
        year_ebit_margin = (
            base_ebit_margin
            + (scenario.target_ebit_margin - base_ebit_margin) * (t / 5)
        )

        projected_ebit = projected_revenue * year_ebit_margin
        nopat = projected_ebit * (1 - _DEFAULT_TAX_RATE)

        # UFCF = NOPAT + D&A - CapEx - ΔNWC
        dna = projected_revenue * _DEFAULT_DNA_PCT_REVENUE
        capex = projected_revenue * _DEFAULT_CAPEX_PCT_REVENUE
        delta_nwc = projected_revenue * _DEFAULT_NWC_PCT_REVENUE
        fcf = nopat + dna - capex - delta_nwc

        # Discount each FCF to present value
        pv_fcf = fcf / (1 + scenario.wacc) ** t

        projected_fcfs.append(round(fcf, 2))
        pv_fcfs.append(round(pv_fcf, 2))

    # ── Gordon Growth Terminal Value — step-by-step ──────────────────────────
    #
    # The Gordon Growth Model values a business as a growing perpetuity
    # beginning the year AFTER the explicit projection period ends.
    #
    # Step 1 — Identify the final-year FCF as the perpetuity base.
    #           Year 5 FCF represents the business at steady-state after
    #           the high-growth and margin-transition phases have resolved.
    fcf_year5 = projected_fcfs[-1]
    #
    # Step 2 — Grow Year 5 FCF by the terminal growth rate (g) to derive
    #           Year 6 FCF — the first cash flow of the perpetuity.
    #           FCF_6 = FCF_5 * (1 + g)
    fcf_year6 = fcf_year5 * (1 + scenario.terminal_growth_rate)
    #
    # Step 3 — Apply the Gordon Growth formula:
    #           TV = FCF_6 / (WACC - g)
    #
    #           A perpetuity growing at 'g' forever, discounted at 'WACC',
    #           collapses to this single fraction. WACC must strictly
    #           exceed g — otherwise the denominator is zero or negative.
    tv_denominator = scenario.wacc - scenario.terminal_growth_rate
    if tv_denominator <= 0:
        raise ValueError(
            f"[{label}] WACC ({scenario.wacc:.3f}) must exceed terminal_growth_rate "
            f"({scenario.terminal_growth_rate:.3f}). Cannot compute terminal value."
        )
    terminal_value = fcf_year6 / tv_denominator
    #
    # Step 4 — Discount the terminal value back to the present.
    #           TV sits at the END of Year 5, so we apply a (1+WACC)^5 factor.
    #           PV(TV) = TV / (1 + WACC)^5
    discounted_tv = terminal_value / (1 + scenario.wacc) ** 5

    # ── Enterprise & Equity Value ────────────────────────────────────────────
    # EV = Σ PV(FCF_t) + PV(TV)
    enterprise_value = sum(pv_fcfs) + discounted_tv

    # Equity Value = EV - Net Debt   (Net Debt = Total Debt - Cash)
    net_debt = total_debt - cash
    equity_value = enterprise_value - net_debt

    # Graceful degradation: implied_share_price is null when shares unavailable
    implied_share_price = (equity_value / shares) if shares > 0 else None

    tv_pct_of_ev = round(discounted_tv / enterprise_value * 100, 1) if enterprise_value else None

    return {
        "projected_fcfs": projected_fcfs,
        "pv_fcfs": pv_fcfs,
        "sum_pv_fcfs": round(sum(pv_fcfs), 2),
        "terminal_value": round(terminal_value, 2),
        "discounted_tv": round(discounted_tv, 2),
        "tv_pct_of_ev": tv_pct_of_ev,
        "enterprise_value": round(enterprise_value, 2),
        "net_debt": round(net_debt, 2),
        "equity_value": round(equity_value, 2),
        "implied_share_price": round(implied_share_price, 2) if implied_share_price else None,
        "assumptions_used": {
            "revenue_growth_rate": scenario.revenue_growth_rate,
            "wacc": scenario.wacc,
            "terminal_growth_rate": scenario.terminal_growth_rate,
            "target_ebit_margin": scenario.target_ebit_margin,
            "base_ebit_margin_seeded": round(base_ebit_margin, 4),
            "tax_rate": _DEFAULT_TAX_RATE,
            "dna_pct_revenue": _DEFAULT_DNA_PCT_REVENUE,
            "capex_pct_revenue": _DEFAULT_CAPEX_PCT_REVENUE,
            "nwc_pct_revenue": _DEFAULT_NWC_PCT_REVENUE,
        }
    }
