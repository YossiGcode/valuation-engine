# Security and secret handling

## Local commit protection

- **Never use `git add -f .env`.** The repo uses a pre-commit hook that rejects commits when any `.env` (root or subdir) is staged; forcing add bypasses only the index check, not the hook.
- **Prefer selective staging** (e.g. `git add path/to/file`) over `git add .` when working near secret files. Reduces the risk of accidentally staging `.env` or other sensitive paths.
- **Protected branches and PR review** are recommended for main/release branches so sensitive changes get a human checkpoint before they reach shared history.

## Pre-commit and secret scanning

1. **Install hooks (one-time):**
   ```bash
   pip install -r requirements-dev.txt
   pre-commit install
   ```
2. **What runs on commit:** (all defined in `.pre-commit-config.yaml`; no separate hand-maintained hook)
   - **.env block:** If any `.env` (root or subdir) is staged, the commit is aborted with an error.
   - **detect-secrets:** Scans staged files for high-entropy strings and known secret patterns; blocks the commit if new secrets are found.
3. **Baseline:** `.secrets.baseline` records known/accepted findings. To refresh after intentional changes:  
   `detect-secrets scan --update .secrets.baseline`
