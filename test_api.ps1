# Test 1: Health check
Write-Host "=== TEST 1: GET /health ===" -ForegroundColor Cyan
try {
    $r = Invoke-WebRequest -Uri "http://localhost:8000/health" -Method GET -TimeoutSec 10 -UseBasicParsing
    Write-Host "Status: $($r.StatusCode)"
    Write-Host "Body: $($r.Content)"
    Write-Host "PASS: /health returned $($r.StatusCode)" -ForegroundColor Green
} catch {
    Write-Host "FAIL: $_" -ForegroundColor Red
}

Write-Host ""

# Test 2: GET /api/v1/financials/AAPL
Write-Host "=== TEST 2: GET /api/v1/financials/AAPL ===" -ForegroundColor Cyan
try {
    $r = Invoke-WebRequest -Uri "http://localhost:8000/api/v1/financials/AAPL?fiscal_year=2024" -Method GET -TimeoutSec 120 -UseBasicParsing
    Write-Host "Status: $($r.StatusCode)"
    $body = $r.Content | ConvertFrom-Json
    Write-Host "Period: $($body.period)"
    Write-Host "Period type: $($body.period_type)"
    $metricCount = ($body.metrics | Get-Member -MemberType NoteProperty).Count
    Write-Host "Metrics count: $metricCount"
    if ($body.metrics.Revenue) {
        Write-Host "Revenue: $($body.metrics.Revenue.value)"
    }
    Write-Host "PASS: /api/v1/financials/AAPL returned $($r.StatusCode)" -ForegroundColor Green
} catch {
    Write-Host "FAIL: $_" -ForegroundColor Red
}

Write-Host ""

# Test 3: POST /api/v1/dcf/AAPL
Write-Host "=== TEST 3: POST /api/v1/dcf/AAPL ===" -ForegroundColor Cyan
$assumptions = @{
    revenue_growth_rate = 0.10
    revenue_growth_terminal = 0.025
    ebit_margin_base = $null
    ebit_margin_terminal = 0.35
    tax_rate = 0.15
    wacc = 0.075
    dna_percent_revenue = 0.023
    capex_percent_revenue = 0.05
    nwc_percent_revenue = 0.05
    shares_outstanding = 15204137000
} | ConvertTo-Json
try {
    $r = Invoke-WebRequest -Uri "http://localhost:8000/api/v1/dcf/AAPL?fiscal_year=2024" -Method POST -Body $assumptions -ContentType "application/json" -TimeoutSec 120 -UseBasicParsing
    Write-Host "Status: $($r.StatusCode)"
    $body = $r.Content | ConvertFrom-Json
    Write-Host "Enterprise Value:    $($body.enterprise_value)"
    Write-Host "Equity Value:        $($body.equity_value)"
    Write-Host "Implied Share Price: $($body.implied_share_price)"
    Write-Host "TV Multiple:         $($body.terminal_value_multiple)"
    Write-Host "Projected Statements: $($body.projected_statements.Count) years"
    Write-Host "PASS: /api/v1/dcf/AAPL returned $($r.StatusCode)" -ForegroundColor Green
} catch {
    Write-Host "FAIL: $_" -ForegroundColor Red
}

Write-Host ""
Write-Host "=== ALL TESTS COMPLETE ===" -ForegroundColor Cyan
