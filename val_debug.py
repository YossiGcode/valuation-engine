import sys
sys.path.insert(0, r"C:\Claude-Apps\valuation-engine\backend")

print("Step 1: importing fastapi...")
from fastapi import APIRouter, HTTPException
print("Step 1 OK")

print("Step 2: importing schemas...")
from schemas.financials import FinancialStatement, DCFAssumptions, DCFOutput
print("Step 2 OK")

print("Step 3: importing ingestion...")
from data.ingestion import fetch_as_reported
print("Step 3 OK")

print("Step 4: importing normalization...")
from data.normalization import normalize_raw_filing
print("Step 4 OK")

print("Step 5: importing engine...")
from models.engine import calculate_dcf
print("Step 5 OK")

print("Step 6: importing routes...")
from api.routes import router
print("Step 6 OK")

paths = [r.path for r in router.routes]
print(f"Router paths: {paths}")
