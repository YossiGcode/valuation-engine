@echo off
setlocal enabledelayedexpansion

echo === CORS Test Results === > C:\Claude-Apps\valuation-engine\cors_test_results.txt
echo. >> C:\Claude-Apps\valuation-engine\cors_test_results.txt

echo Test 1: Health endpoint >> C:\Claude-Apps\valuation-engine\cors_test_results.txt
curl -s http://localhost:8000/health >> C:\Claude-Apps\valuation-engine\cors_test_results.txt 2>&1
echo. >> C:\Claude-Apps\valuation-engine\cors_test_results.txt

echo Test 2: CORS preflight >> C:\Claude-Apps\valuation-engine\cors_test_results.txt
curl -v -X OPTIONS http://localhost:8000/api/v1/dcf/AAPL -H "Origin: http://localhost:3000" -H "Access-Control-Request-Method: POST" >> C:\Claude-Apps\valuation-engine\cors_test_results.txt 2>&1
echo. >> C:\Claude-Apps\valuation-engine\cors_test_results.txt

type C:\Claude-Apps\valuation-engine\cors_test_results.txt
