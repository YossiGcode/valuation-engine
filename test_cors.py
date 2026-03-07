import urllib.request
import sys

print("=== CORS Validation ===\n")

# Test 1: Health endpoint
print("Test 1: Health endpoint")
try:
    with urllib.request.urlopen("http://localhost:8000/health", timeout=5) as r:
        print(f"  Status: {r.status}")
        print(f"  Body: {r.read().decode()}")
except Exception as e:
    print(f"  ERROR: {e}")

# Test 2: CORS OPTIONS preflight
print("\nTest 2: CORS OPTIONS preflight")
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
        print(f"  Status: {r.status}")
        headers = dict(r.headers)
        cors_header = headers.get("Access-Control-Allow-Origin")
        if cors_header:
            print(f"  ✓ Access-Control-Allow-Origin: {cors_header}")
        else:
            print(f"  ✗ No Access-Control-Allow-Origin header found")
            print(f"  Available headers: {list(headers.keys())}")
except Exception as e:
    print(f"  ERROR: {e}")

print("\n=== CORS test complete ===")
