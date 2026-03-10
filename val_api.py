"""
Validation 5: Live API tests against running uvicorn server at localhost:8000
Tests: GET /health, GET /api/v1/financials/AAPL, POST /api/v1/dcf/AAPL
"""
import httpx
import json

BASE = "http://localhost:8000"

results = []

def log(msg):
    results.append(msg)
    print(msg, flush=True)

# ── Test 1: Health check ──────────────────────────────────────────────────────
log("=== TEST 1: GET /health ===")
try:
    r = httpx.get(f"{BASE}/health", timeout=5.0)
    log(f"Status: {r.status_code}")
    log(f"Body: {r.json()}")
    assert r.status_code == 200, f"Expected 200, got {r.status_code}"
    body = r.json()
    assert body.get("status") == "ok", f"Expected status=ok, got {body}"
    log("PASS: /health returned 200 with status=ok")
except Exception as e:
    log(f"FAIL: {e}")

# ── Test 2: GET /api/v1/financials/AAPL ──────────────────────────────────────
log("")
log("=== TEST 2: GET /api/v1/financials/AAPL?fiscal_year=2024 ===")
try:
    r = httpx.get(f"{BASE}/api/v1/financials/AAPL", params={"fiscal_year": 2024}, timeout=120.0)
    log(f"Status: {r.status_code}")
    assert r.status_code == 200, f"Expected 200, got {r.status_code} — {r.text[:300]}"
    body = r.json()
    log(f"Period: {body.get('period')}")
    log(f"Period type: {body.get('period_type')}")
    metrics = body.get("metrics", {})
    log(f"Metrics count: {len(metrics)}")
    if "Revenue" in metrics:
        rev = metrics["Revenue"]["value"]
        log(f"Revenue: ${rev:,.0f}")
    log("PASS: /api/v1/financials/AAPL returned 200 with valid FinancialStatement")
except Exception as e:
    log(f"FAIL: {e}")

# ── Test 3: POST /api/v1/dcf/AAPL ────────────────────────────────────────────
log("")
log("=== TEST 3: POST /api/v1/dcf/AAPL?fiscal_year=2024 ===")
assumptions = {
    "revenue_growth_rate": 0.10,
    "revenue_growth_terminal": 0.025,
    "ebit_margin_base": None,
    "ebit_margin_terminal": 0.35,
    "tax_rate": 0.15,
    "wacc": 0.075,
    "dna_percent_revenue": 0.023,
    "capex_percent_revenue": 0.05,
    "nwc_percent_revenue": 0.05,
    "shares_outstanding": 15204137000
}
try:
    r = httpx.post(
        f"{BASE}/api/v1/dcf/AAPL",
        params={"fiscal_year": 2024},
        json=assumptions,
        timeout=120.0
    )
    log(f"Status: {r.status_code}")
    assert r.status_code == 200, f"Expected 200, got {r.status_code} — {r.text[:300]}"
    body = r.json()
    log(f"Enterprise Value:    ${body.get('enterprise_value', 0):>20,.0f}")
    log(f"Equity Value:        ${body.get('equity_value', 0):>20,.0f}")
    log(f"Implied Share Price: ${body.get('implied_share_price', 0):>20.2f}")
    log(f"TV Multiple:         {body.get('terminal_value_multiple', 0):>20.1f}x")
    proj = body.get("projected_statements", [])
    log(f"Projected Statements: {len(proj)} years")
    log("PASS: /api/v1/dcf/AAPL returned 200 with valid DCFOutput")
except Exception as e:
    log(f"FAIL: {e}")

log("")
log("=== ALL CURL TESTS COMPLETE ===")

# Write to file
with open(r"C:\Claude-Apps\valuation-engine\val_api_out.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(results))
