import sys
sys.path.insert(0, r"C:\Claude-Apps\valuation-engine\backend")

print("=== Validation 2: Router import test ===")
from api.routes import router
paths = [r.path for r in router.routes]
print(f"Router paths: {paths}")
assert "/financials/{ticker}" in paths, "MISSING: /financials/{ticker}"
assert "/dcf/{ticker}" in paths, "MISSING: /dcf/{ticker}"
print("PASS: Both /financials/{ticker} and /dcf/{ticker} registered")

print()
print("=== Validation 3: App startup test ===")
from main import app
app_paths = [r.path for r in app.routes]
print(f"App paths: {app_paths}")
assert "/api/v1/financials/{ticker}" in app_paths, "MISSING: /api/v1/financials/{ticker}"
assert "/api/v1/dcf/{ticker}" in app_paths, "MISSING: /api/v1/dcf/{ticker}"
assert "/health" in app_paths, "MISSING: /health"
print("PASS: All routes registered with /api/v1 prefix")
