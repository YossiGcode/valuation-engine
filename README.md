# Valuation Engine

Institutional-grade financial modeling platform. See /backend for API and normalization layer.

## Quick Start

### Backend
1. Create venv: `C:\Python314\python.exe -m venv .venv`
2. Install deps: `.venv\Scripts\pip install -r backend\requirements.txt`
3. Verify setup: `cd backend && ..\.venv\Scripts\python -m pytest tests/ -v`
4. Start API server: `.venv\Scripts\uvicorn main:app --reload` (from backend/; runs on http://localhost:8000)

### Frontend
1. Install deps: `cd frontend && npm install --legacy-peer-deps`
2. Start dev server: `npm run dev` (runs on http://localhost:5173)
3. Build for production: `npm run build`

### Environment & Configuration
1. Copy `.env.example` to `.env`
2. Fill in `FMP_API_KEY` (required for batch tests) and `ANTHROPIC_API_KEY` (optional, used by LLM tag classifier when available)
3. Run batch stress test: `cd backend && ..\.venv\Scripts\python batch_stress_test.py` (35 minutes, processes 503 S&P tickers)

## Development setup

- **Pre-commit (recommended):** `pip install -r requirements-dev.txt && pre-commit install` — enforces secret scanning and blocks staging `.env`. See [SECURITY.md](SECURITY.md).
