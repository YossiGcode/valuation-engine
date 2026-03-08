# Local Reproducibility Audit Report
**Date:** 2026-03-08  
**Audit Scope:** Fresh clone reproducibility verification  
**Status:** MOSTLY REPRODUCIBLE (with one critical tracking issue to fix)

---

## SECTION A — Safe & Committed

### Git Integrity
- Branch: master, up to date with origin/master
- Session 18/19 changes verified in last 5 commits
- No uncommitted critical code changes

### Backend Python Environment — FULLY REPRODUCIBLE
- Python version: 3.14.0
- .venv exists and verified operational
  - Location: C:\Claude-Apps\valuation-engine\.venv
  - fastapi 0.115.0, pydantic 2.12.5 confirmed present
  - Tests: 5/5 passing
  - Gitignored correctly (lines 11, 14 in .gitignore)

### Backend Requirements — COMPLETE & PINNED
File: backend/requirements.txt
- All core packages pinned to exact versions
- pandas INTENTIONALLY EXCLUDED (no Python 3.14 wheel; never imported)
- All 29 packages installed and verified

### Frontend Configuration — REPRODUCIBLE
- package.json: Complete with all dependencies pinned
  - react 19.2.0, vite 5.4.10, lucide-react 0.344.0
- package-lock.json: Committed and ready for npm install
- Config files: vite.config.ts, tsconfig.json, tailwind.config.js present

### Configuration & Bootstrap — COMPLETE
- .env.example: Present with all required keys
- pydantic-settings fix (S18): extra="ignore" added to config.py
- MEMORY.md: Updated with S18 results (110 lines)
- PROJECT_SNAPSHOT.md: Updated through Session 18

### Security Tooling — COMPLETE
- .pre-commit-config.yaml: Installed with detect-secrets hook
- scripts/block-staged-env.sh: Present and executable
- .secrets.baseline: Present with baseline
- SECURITY.md: Documentation complete

### Documentation — IN PLACE
- README.md: Overview with setup instructions
- SECURITY.md: Complete security setup docs
- MEMORY.md: Project memory updated
- PROJECT_SNAPSHOT.md: Architecture through S18

---

## SECTION B — CRITICAL ISSUE: Measurement Outputs Tracked

BLOCKER: backend/logs/*.jsonl and *.csv are tracked but should be gitignored

Files in violation:
- backend/logs/pipeline_flags.jsonl (S18 measurement output, tracked)
- backend/logs/triage_report.csv (S18 measurement output, tracked)

Problem:
1. Files ARE in .gitignore at line 19: backend/logs/
2. BUT they were committed in initial import (commit 09eb73b)
3. When files are already tracked, adding to .gitignore does NOT un-track them
4. Fresh clone would pull these stale S18 outputs
5. Breaks "fresh clone reproducibility" assumption

Current state:
- git status shows both as modified (M)
- git log shows committed in "baseline import"
- Both files CAN be untracked with: git rm --cached <file>

Impact:
- Fresh clone WILL include these files
- Fresh clone WILL include stale S18 outputs
- Developers will see unstaged changes after each batch run
- Violates "measurement outputs are local-only state" principle

---

## SECTION C — Local-Only State (Expected)

Intentionally Local:
1. .venv/ — Virtual environment
   - Gitignored: YES (lines 11, 14)
   - Recreatable: YES (python -m venv .venv && pip install requirements.txt)

2. frontend/node_modules/ — Frontend dependencies
   - Gitignored: YES (line 9)
   - Recreatable: YES (npm install in frontend/)

3. backend/logs/pipeline_flags.jsonl, triage_report.csv — S18 outputs
   - Gitignored: YES (line 19)
   - ALSO TRACKED: YES (Section B issue)
   - Recreatable: YES (run batch_stress_test.py)

4. .pytest_cache/, __pycache__, .DS_Store — Standard exclusions
   - Gitignored: YES

5. .claude/, .aider*, *.log — IDE/tooling artifacts
   - Gitignored: YES

---

## SECTION D — Documentation Updates Needed

1. MEMORY.md — Add canonical environment recreation commands

Add after "Local Python:" line:
```
Environment recreation (fresh clone):
1. Backend venv:
   C:\Python314\python.exe -m venv .venv
   .venv\Scripts\pip install -r backend\requirements.txt

2. Frontend dependencies:
   cd frontend
   npm install --legacy-peer-deps
   cd ..

3. Verify backend:
   cd backend && ..\.venv\Scripts\python -m pytest tests/ -v

4. Run batch stress test (35 min):
   cd backend && ..\.venv\Scripts\python batch_stress_test.py
```

2. README.md — Expand setup instructions

Add Quick Start section with:
- Backend: venv creation, install, tests, run API
- Frontend: install deps, dev server, build
- Environment: copy .env.example, fill in FMP_API_KEY

3. PROJECT_SNAPSHOT.md — Add note about .venv and node_modules

Add header comment:
```
Not included in repo (recreate from lock files):
- .venv/ — recreate with: python -m venv .venv && pip install -r backend/requirements.txt
- frontend/node_modules/ — recreate with: npm install --legacy-peer-deps (in frontend/)
```

4. SECURITY.md — Already complete

---

## SECTION E — Exact Files to Commit Next

Immediate (Session 19 Completions):
1. PROJECT_SNAPSHOT.md — Session 18 architecture updates
2. backend/requirements.txt — Pandas exclusion explanation
3. backend/core/config.py — pydantic-settings extra="ignore"
4. README.md — Add canonical environment setup commands
5. MEMORY.md — Add venv recreation instructions

Post-Audit (Critical Fix):
6. Untrack measurement outputs:
   git rm --cached backend/logs/pipeline_flags.jsonl backend/logs/triage_report.csv

Commit message:
```
Session 19: Documentation updates + untrack measurement outputs

- PROJECT_SNAPSHOT.md: updated architecture through Session 18
- backend/requirements.txt: documented pandas exclusion for Python 3.14
- backend/core/config.py: added extra="ignore" for pydantic-settings v2
- backend/logs: untrack outputs (should be local-only, not tracked)
- README.md: add canonical environment setup commands
- MEMORY.md: add venv recreation instructions

Fresh clone now fully reproducible.
```

---

## SECTION F — Final Verdict

FRESH CLONE IS REPRODUCIBLE with documented prerequisites:

Fresh clone checklist:
1. Clone repo
2. Create Python venv: C:\Python314\python.exe -m venv .venv
3. Install backend: .venv\Scripts\pip install -r backend\requirements.txt
4. Install frontend: cd frontend && npm install --legacy-peer-deps
5. Copy .env: cp .env.example .env && edit FMP_API_KEY
6. Run tests: cd backend && ..\.venv\Scripts\python -m pytest tests/
7. Run batch: cd backend && ..\.venv\Scripts\python batch_stress_test.py
8. Start API: .venv\Scripts\uvicorn main:app --reload (from backend/)
9. Start frontend: cd frontend && npm run dev

Prerequisites (not in repo):
- Python 3.14.0 must be pre-installed
- Node.js required for frontend
- FMP API Key required for .env

Critical fix before ready (Section B):
- Untrack backend/logs measurement outputs

Status: READY FOR FRESH CLONE after Section E files committed

---
