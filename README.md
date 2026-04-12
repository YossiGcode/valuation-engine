# Valuation Engine

Institutional-grade DCF valuation platform for US equities. Pulls directly from 
SEC EDGAR (no paid data vendors required), normalizes raw XBRL filings against a 
47-key Unified Chart of Accounts, and delivers multi-stage DCF with sensitivity 
analysis and trading comps through a React dashboard.

**503-ticker S&P 500 stress test: 486/503 clean (96.6% coverage)**

---

## What it does

- **SEC EDGAR ingestion** — pulls raw XBRL companyfacts JSON directly from the 
  SEC API. No Bloomberg, no FMP subscription required for core functionality.
- **XBRL normalization** — maps 46 UCOA keys across income statement, balance 
  sheet, and cash flow statement. Frame-based fiscal year matching (not the 
  unreliable `fy` field). Amendment-safe (most recent filing wins per frame).
- **Multi-stage DCF** — 5-year UFCF projection, Gordon Growth terminal value, 
  equity bridge, WACC × TGR sensitivity grid (async, concurrent cell execution).
- **Trading comps** — trailing EV/EBITDA, P/E, EV/Revenue vs. DCF-implied 
  multiples side by side.
- **Full auditability** — every projected metric carries a `formula_string` and 
  `type: calculated` tag. Every reported metric traces back to its XBRL source 
  tags. Nothing is a black box.
- **React dashboard** — ticker search, live DCF with debounced assumption sliders, 
  sensitivity heatmap, comps panel, and a full transparency table of all 46 UCOA 
  metrics.

---

## Architecture

```
SEC EDGAR API
     ↓
XBRL Ingestion (httpx + in-memory cache, TTL=24h)
     ↓
XBRL Normalization (46 UCOA keys, frame-based fiscal year matching)
     ↓
FastAPI Backend (/api/v1)
  ├── GET  /financials/{ticker}     → normalized FinancialStatement
  ├── POST /dcf/{ticker}            → 5-year DCF + terminal value
  ├── GET  /seed-assumptions/{ticker} → historical margin + live price
  ├── POST /sensitivity/{ticker}    → WACC × TGR grid (asyncio.gather)
  └── GET  /comps/{ticker}          → trailing + DCF-implied multiples
     ↓
React Frontend (Vite + TypeScript + Tailwind)
  ├── TickerSearch
  ├── AssumptionsPanel (debounced sliders)
  ├── ValuationSummary
  ├── ProjectionChart (Chart.js)
  ├── SensitivityTable (heatmap)
  ├── CompsPanel
  └── TransparencyTable (all 46 metrics, source tags, formulas)
```

---

## Quick Start

### Requirements
- Python 3.11+
- Node.js 18+

### Backend

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Windows
# or
.venv/bin/pip install -r requirements.txt        # macOS/Linux

cp ../.env.example ../.env
# Edit .env — no FMP_API_KEY required; the batch stress test uses SEC EDGAR only

python -m pytest tests/ -v                       # Unit tests (no network)
uvicorn main:app --reload                        # Runs on :8000
```

### Frontend

```bash
cd frontend
npm install --legacy-peer-deps
npm run dev                                      # Runs on :3000, proxies /api to :8000
```

Open `http://localhost:3000`. Type any S&P 500 ticker (e.g. AAPL, NVDA, JPM). 
First load pulls live from SEC EDGAR (~10s). Subsequent loads hit the in-memory 
cache instantly.

---

## UCOA Coverage

The normalization layer maps 47 keys across all three financial statements:

| Statement | Keys | Notes |
|-----------|------|-------|
| Income Statement | 15 | Revenue through EPS |
| Balance Sheet | 21 | Cash through TemporaryEquity |
| Cash Flow Statement | 11 | NetIncome_CFS (read-through alias of IS NetIncome) through CFF |

**S&P 500 stress test results (503 tickers, FY2024):**

| Result | Count |
|--------|-------|
| Clean (≥31 keys populated) | 486 |
| Errors (balance sheet imbalance or EDGAR failure) | 17 |
| Coverage rate | 96.6% |

Known permanent gaps: XOM CostOfRevenue (integrated refiner, no COGS disclosure), 
JNJ OperatingIncome_EBIT (Kenvue spin-off restructured XBRL after FY2014). 
Both are documented in `backend/data/normalization/ucoa_map.py` (see the CRITICAL NOTES section).

---

## Testing

```bash
# Unit tests (no network required)
cd backend
python -m pytest tests/test_normalization.py -v

# Integration tests (requires SEC EDGAR network access, ~5 min)
python -m pytest tests/test_ucoa_coverage.py -v --integration

# Full S&P 500 batch stress test (~35 min, requires SEC EDGAR network access)
python batch_stress_test.py
```

---

## API Reference

All endpoints under `/api/v1`.

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/financials/{ticker}` | Normalized 46-key UCOA financial statement |
| `POST` | `/dcf/{ticker}` | 5-year UFCF DCF with full projected statements |
| `GET` | `/seed-assumptions/{ticker}` | Historical EBIT margin + live Yahoo price |
| `POST` | `/sensitivity/{ticker}` | WACC × TGR grid, N×M cells concurrent |
| `GET` | `/comps/{ticker}` | Trailing and DCF-implied EV multiples |
| `POST` | `/dcf/scenarios` | Bull / base / bear scenario comparison |
| `GET` | `/health` | Health check |

Full Pydantic schemas in `backend/schemas/financials.py`. 
FastAPI auto-docs at `http://localhost:8000/docs`.

---

## Known Limitations

- **Market price**: sourced from Yahoo Finance (no API key). Degrades gracefully 
  to `null` if unavailable.
- **Sectors with non-standard XBRL**: banks (JPM threshold: 22/46), energy 
  integrateds (XOM: 31/46). These sectors use different taxonomy structures.
- **In-memory cache only**: restarts clear the cache. Redis swap-in is documented 
  in `backend/cache/cache.py`.
- **FY2022–2024 only**: frame-based extraction is validated for these years.

---

## Project Status

| Component | Status |
|-----------|--------|
| XBRL normalization (46 keys) | ✅ Production-stable |
| DCF engine + sensitivity | ✅ Production-stable |
| Trading comps | ✅ Production-stable |
| Multi-scenario DCF (bull/base/bear) | ✅ Complete |
| S&P 500 stress test | ✅ 486/503 clean |
| React dashboard | ✅ Functional |
| Redis cache | 📋 Planned |
| Reverse DCF | 📋 Planned |
| SOTP valuation | 📋 Planned |
| Fiscal year flexibility (2020–2024) | 📋 Planned |

---

## License

MIT
