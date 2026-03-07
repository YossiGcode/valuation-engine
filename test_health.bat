@echo off
"C:\Claude-Apps\valuation-engine\.venv\Scripts\python.exe" -c "import urllib.request,sys; r=urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=5); print(r.read().decode()); sys.stdout.flush()" > "C:\Claude-Apps\valuation-engine\health_out.txt" 2> "C:\Claude-Apps\valuation-engine\health_err.txt"
echo Exit: %ERRORLEVEL% >> "C:\Claude-Apps\valuation-engine\health_out.txt"
