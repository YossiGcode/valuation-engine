@echo off
set PYTHONPATH=C:\Claude-Apps\valuation-engine\backend
"C:\Claude-Apps\valuation-engine\.venv\Scripts\python.exe" "C:\Claude-Apps\valuation-engine\backend\scripts\validate_dcf.py" > "C:\Claude-Apps\valuation-engine\dcf_val_out.txt" 2>&1
echo Exit code: %ERRORLEVEL% >> "C:\Claude-Apps\valuation-engine\dcf_val_out.txt"
