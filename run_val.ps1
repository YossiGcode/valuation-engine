$py = "C:\Claude-Apps\valuation-engine\.venv\Scripts\python.exe"
$script = "C:\Claude-Apps\valuation-engine\val_debug.py"
$out = "C:\Claude-Apps\valuation-engine\val_debug_out.txt"

$result = & $py $script 2>&1
$result | Out-File $out -Encoding UTF8
Write-Host "Done. Exit: $LASTEXITCODE"
