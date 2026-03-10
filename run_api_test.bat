@echo off
powershell.exe -NonInteractive -ExecutionPolicy Bypass -File "C:\Claude-Apps\valuation-engine\test_api.ps1" > "C:\Claude-Apps\valuation-engine\api_test_out.txt" 2>&1
echo Done, exit: %ERRORLEVEL% >> "C:\Claude-Apps\valuation-engine\api_test_out.txt"
