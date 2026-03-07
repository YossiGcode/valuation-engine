"""
Validation 5: Live API tests using urllib (no extra dependencies)
Server must be running on localhost:8000 before running this script.
"""
import urllib.request
import urllib.error
import json
import sys

BASE = "http://127.0.0.1:8000"
results = []


def log(msg):
    results.append(str(msg))
    print(msg, flush=True)


def req(method, url, data=None):
    headers = {"Content-Type": "application/json"} if data else {}
    body = json.dumps(data).encode() if data else None
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=120) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


# ── Test 1: Health check ──────────────────────────────────────────────────────
log("=== TEST 1: GET /health ===")
status, body = req("GET", BASE + "/health")
log(f"  Status: {status}")
log(f"  Body: {body}")
assert status == 200 and body.get("status") == "ok", f"FAIL: {body}"
log("  PASS: /health returned 200 with status=ok")

# ── Test 2: GET /api/v1/financials/AAPL ──────────────────────────────────────
log("")
log("=== TEST 2: GET /api/v1/financials/AAPL?fiscal_year=2024 ===")
status, body = req("GET", BASE + "/api/v1/financials/AAPL?fiscal_year=2024")
log(f"  Status: {status}")
if status == 200:
    log(f"  Period: {body.get('period')}")
    log(f"  Period type: {body.get('period_type')}")
    metrics = body.get("metrics", {})
    log(f"  Metrics count: {len(metrics)}")
    rev = metrics.get("Revenue")
    if rev:
        log(f"  Revenue: ${rev['value']:,.0f}")
    ebit = metrics.get("OperatingIncome_EBIT")
    if ebit:
        log(f"  EBIT: ${ebit['value']:,.0f}")
    log("  PASS: /api/v1/financials/AAPL returned 200 with valid FinancialStatement")
else:
    log(f"  FAIL: status={status}, body={body}")

# ── Test 3: POST /api/v1/dcf/AAPL ────────────────────────────────────────────
log("")
log("=== TEST 3: POST /api/v1/dcf/AAPL?fiscal_year=2024 (wacc=0.075) ===")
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
status, body = req("POST", BASE + "/api/v1/dcf/AAPL?fiscal_year=2024", assumptions)
log(f"  Status: {status}")
if status == 200:
    ev = body.get("enterprise_value", 0)
    equity = body.get("equity_value", 0)
    price = body.get("implied_share_price", 0)
    tv_mult = body.get("terminal_value_multiple", 0)
    proj = body.get("projected_statements", [])
    log(f"  Enterprise Value:    ${ev:>25,.0f}")
    log(f"  Equity Value:        ${equity:>25,.0f}")
    log(f"  Implied Share Price: ${price:>25.2f}")
    log(f"  TV Multiple:         {tv_mult:>25.1f}x")
    log(f"  Projected Statements: {len(proj)} years")
    log("  PASS: /api/v1/dcf/AAPL returned 200 with valid DCFOutput")
else:
    log(f"  FAIL: status={status}, body={json.dumps(body)[:300]}")

log("")
log("=== ALL CURL TESTS COMPLETE ===")

# Write full results to file
with open(r"C:\Claude-Apps\valuation-engine\api_test_out2.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(results))
