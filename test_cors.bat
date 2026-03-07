@echo off
echo === Testing CORS Preflight ===
echo.
echo Test 1: Health endpoint
curl -s http://localhost:8000/health
echo.
echo.
echo Test 2: CORS preflight (OPTIONS /api/v1/dcf/AAPL with Origin header)
curl -v -X OPTIONS http://localhost:8000/api/v1/dcf/AAPL ^
  -H "Origin: http://localhost:3000" ^
  -H "Access-Control-Request-Method: POST" ^
  2>&1 | findstr /I "access-control"
echo.
