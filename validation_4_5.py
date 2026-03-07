#!/usr/bin/env python3
"""
Phase 5 Validation Checks 3-4:
- Check 3: Proxy test (frontend → backend through Vite proxy)
- Check 4: CORS preflight test
"""
import urllib.request
import sys

results = []

print("=" * 70)
print("PHASE 5 VALIDATION: PROXY & CORS TESTS")
print("=" * 70)

# Test 3: Proxy test
print("\n[Check 3] Proxy Test: curl http://localhost:3000/api/health")
print("-" * 70)
try:
    # Frontend dev server on :3000 proxies /api to backend :8000
    with urllib.request.urlopen("http://localhost:3000/api/health", timeout=5) as r:
        body = r.read().decode()
        print(f"Status: {r.status}")
        print(f"Body: {body}")
        if "ok" in body:
            print("✓ PASS: Proxy working, backend reachable through frontend")
            results.append("proxy: PASS")
        else:
            print("✗ FAIL: Proxy returned unexpected response")
            results.append("proxy: FAIL")
except Exception as e:
    print(f"✗ FAIL: {e}")
    results.append("proxy: FAIL")

# Test 4: CORS Preflight
print("\n[Check 4] CORS Preflight Test: OPTIONS /api/v1/dcf/AAPL with Origin header")
print("-" * 70)
try:
    req = urllib.request.Request(
        "http://localhost:8000/api/v1/dcf/AAPL",
        method="OPTIONS",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
        }
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        print(f"Status: {r.status}")
        cors_origin = r.headers.get("Access-Control-Allow-Origin")
        cors_methods = r.headers.get("Access-Control-Allow-Methods")
        cors_headers = r.headers.get("Access-Control-Allow-Headers")

        print(f"Access-Control-Allow-Origin: {cors_origin}")
        print(f"Access-Control-Allow-Methods: {cors_methods}")
        print(f"Access-Control-Allow-Headers: {cors_headers}")

        if cors_origin == "http://localhost:3000":
            print("✓ PASS: CORS preflight returning correct origin header")
            results.append("cors: PASS")
        else:
            print(f"✗ FAIL: CORS origin header is '{cors_origin}', expected 'http://localhost:3000'")
            results.append("cors: FAIL")
except Exception as e:
    print(f"✗ FAIL: {e}")
    results.append("cors: FAIL")

print("\n" + "=" * 70)
print("VALIDATION SUMMARY")
print("=" * 70)
for result in results:
    print(f"  {result}")

# Exit with failure if any test failed
if "FAIL" in " ".join(results):
    sys.exit(1)
print("\n✓ All validations passed!")
sys.exit(0)
