@echo off
cd /d "C:\Claude-Apps\valuation-engine\backend"
"C:\Claude-Apps\valuation-engine\.venv\Scripts\python.exe" -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
