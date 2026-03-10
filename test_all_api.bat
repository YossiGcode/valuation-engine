@echo off
set PYTHONPATH=C:\Claude-Apps\valuation-engine\backend

"C:\Claude-Apps\valuation-engine\.venv\Scripts\python.exe" -c "
import urllib.request, json, sys

BASE = 'http://127.0.0.1:8000'

def req(method, url, data=None):
    headers = {'Content-Type': 'application/json'} if data else {}
    body = json.dumps(data).encode() if data else None
    r = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())

# Test 1
print('TEST 1: GET /health')
status, body = req('GET', BASE + '/health')
print(f'  Status: {status}')
print(f'  Body: {body}')
assert status == 200 and body.get(chr(115) + chr(116) + chr(97) + chr(116) + chr(117) + chr(115)) == 'ok', 'FAIL'
print('  PASS')
sys.stdout.flush()

# Test 2
print('TEST 2: GET /api/v1/financials/AAPL')
status, body = req('GET', BASE + '/api/v1/financials/AAPL?fiscal_year=2024')
print(f'  Status: {status}')
if status == 200:
    print(f'  Period: {body.get(chr(112)+chr(101)+chr(114)+chr(105)+chr(111)+chr(100))}')
    metrics = body.get(chr(109)+chr(101)+chr(116)+chr(114)+chr(105)+chr(99)+chr(115), {})
    print(f'  Metrics count: {len(metrics)}')
    rev = metrics.get(chr(82)+chr(101)+chr(118)+chr(101)+chr(110)+chr(117)+chr(101))
    if rev: print(f'  Revenue: {rev[chr(118)+chr(97)+chr(108)+chr(117)+chr(101)]:,.0f}')
    print('  PASS')
else:
    print(f'  FAIL: {body}')
sys.stdout.flush()

# Test 3
print('TEST 3: POST /api/v1/dcf/AAPL')
assumptions = {
    'revenue_growth_rate': 0.10,
    'revenue_growth_terminal': 0.025,
    'ebit_margin_base': None,
    'ebit_margin_terminal': 0.35,
    'tax_rate': 0.15,
    'wacc': 0.075,
    'dna_percent_revenue': 0.023,
    'capex_percent_revenue': 0.05,
    'nwc_percent_revenue': 0.05,
    'shares_outstanding': 15204137000
}
status, body = req('POST', BASE + '/api/v1/dcf/AAPL?fiscal_year=2024', assumptions)
print(f'  Status: {status}')
if status == 200:
    print(f'  Enterprise Value: {body.get(chr(101)+chr(110)+chr(116)+chr(101)+chr(114)+chr(112)+chr(114)+chr(105)+chr(115)+chr(101)+chr(95)+chr(118)+chr(97)+chr(108)+chr(117)+chr(101), 0):,.0f}')
    print(f'  Equity Value: {body.get(chr(101)+chr(113)+chr(117)+chr(105)+chr(116)+chr(121)+chr(95)+chr(118)+chr(97)+chr(108)+chr(117)+chr(101), 0):,.0f}')
    print(f'  Implied Share Price: {body.get(chr(105)+chr(109)+chr(112)+chr(108)+chr(105)+chr(101)+chr(100)+chr(95)+chr(115)+chr(104)+chr(97)+chr(114)+chr(101)+chr(95)+chr(112)+chr(114)+chr(105)+chr(99)+chr(101), 0):.2f}')
    proj = body.get(chr(112)+chr(114)+chr(111)+chr(106)+chr(101)+chr(99)+chr(116)+chr(101)+chr(100)+chr(95)+chr(115)+chr(116)+chr(97)+chr(116)+chr(101)+chr(109)+chr(101)+chr(110)+chr(116)+chr(115), [])
    print(f'  Projected Statements: {len(proj)} years')
    print('  PASS')
else:
    print(f'  FAIL: {body}')
sys.stdout.flush()

print('ALL TESTS DONE')
" > "C:\Claude-Apps\valuation-engine\api_test_out2.txt" 2>&1
echo Exit: %ERRORLEVEL% >> "C:\Claude-Apps\valuation-engine\api_test_out2.txt"
