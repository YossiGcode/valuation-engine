import sys
import traceback
sys.path.insert(0, r"C:\Claude-Apps\valuation-engine\backend")

# Change working directory to backend so relative .env path resolves
import os
os.chdir(r"C:\Claude-Apps\valuation-engine")

out_lines = []

def log(msg):
    out_lines.append(msg)
    print(msg, flush=True)

log("Step 1: importing fastapi...")
try:
    from fastapi import APIRouter, HTTPException
    log("Step 1 OK")
except Exception as e:
    log(f"Step 1 FAILED: {e}")
    log(traceback.format_exc())

log("Step 2: importing schemas...")
try:
    from schemas.financials import FinancialStatement, DCFAssumptions, DCFOutput
    log("Step 2 OK")
except Exception as e:
    log(f"Step 2 FAILED: {e}")
    log(traceback.format_exc())

log("Step 3: importing core.config...")
try:
    from core.config import settings
    log(f"Step 3 OK - ENVIRONMENT={settings.ENVIRONMENT}")
except Exception as e:
    log(f"Step 3 FAILED: {e}")
    log(traceback.format_exc())

log("Step 4: importing ingestion...")
try:
    from data.ingestion import fetch_as_reported
    log("Step 4 OK")
except Exception as e:
    log(f"Step 4 FAILED: {e}")
    log(traceback.format_exc())

log("Step 5: importing normalization...")
try:
    from data.normalization import normalize_raw_filing
    log("Step 5 OK")
except Exception as e:
    log(f"Step 5 FAILED: {e}")
    log(traceback.format_exc())

log("Step 6: importing engine...")
try:
    from models.engine import calculate_dcf
    log("Step 6 OK")
except Exception as e:
    log(f"Step 6 FAILED: {e}")
    log(traceback.format_exc())

log("Step 7: importing routes...")
try:
    from api.routes import router
    paths = [r.path for r in router.routes]
    log(f"Step 7 OK - paths: {paths}")
except Exception as e:
    log(f"Step 7 FAILED: {e}")
    log(traceback.format_exc())

log("Step 8: importing main app...")
try:
    from main import app
    app_paths = [r.path for r in app.routes]
    log(f"Step 8 OK - app paths: {app_paths}")
except Exception as e:
    log(f"Step 8 FAILED: {e}")
    log(traceback.format_exc())

# Write all output to file
with open(r"C:\Claude-Apps\valuation-engine\val_debug2_out.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(out_lines))

log("=== DONE ===")
