@echo off
set PYTHONPATH=C:\Claude-Apps\valuation-engine\backend
"C:\Claude-Apps\valuation-engine\.venv\Scripts\python.exe" "C:\Claude-Apps\valuation-engine\val_api.py" > "C:\Claude-Apps\valuation-engine\val_api_out.txt" 2>&1
echo Exit code: %ERRORLEVEL% >> "C:\Claude-Apps\valuation-engine\val_api_out.txt"
