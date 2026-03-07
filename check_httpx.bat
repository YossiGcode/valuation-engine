@echo off
"C:\Claude-Apps\valuation-engine\.venv\Scripts\pip.exe" show httpx > "C:\Claude-Apps\valuation-engine\httpx_check.txt" 2>&1
"C:\Claude-Apps\valuation-engine\.venv\Scripts\python.exe" -c "import urllib.request; r=urllib.request.urlopen('http://localhost:8000/health', timeout=5); print(r.read().decode())" >> "C:\Claude-Apps\valuation-engine\httpx_check.txt" 2>&1
