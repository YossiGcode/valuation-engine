@echo off
"C:\Claude-Apps\valuation-engine\.venv\Scripts\python.exe" "C:\Claude-Apps\valuation-engine\test_api_urllib.py" > "C:\Claude-Apps\valuation-engine\api_urllib_out.txt" 2>&1
echo Exit: %ERRORLEVEL% >> "C:\Claude-Apps\valuation-engine\api_urllib_out.txt"
