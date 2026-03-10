# GitHub Copilot Coding Agent Integration

This repository uses **GitHub Copilot Coding Agent** to automate multi-step engineering tasks.

## Architecture Overview

```
User Request → GitHub Copilot Agent Dispatch
                ↓
                Python Process (backend/)
                ├─ DCF valuation engine
                ├─ Financial data pipeline
                └─ Test suite (pytest)
```

## How It Works

1. **Agent Dispatch**: Prompts are dispatched to GitHub Copilot Coding Agent via `dispatch_to_copilot()`
2. **Execution**: The agent processes files in `backend/` with full visibility of:
   - Financial models and calculations
   - Test suite in `backend/tests/`
   - UCOA mappings and data transformations
3. **Verification**: Tests in `backend/tests/test_dcf_scenarios.py` validate all changes
4. **Integration**: Changes are committed with proper git state management

## Key Files

- `backend/models/` — Pydantic schemas (DCFPayload, ScenarioAssumptions)
- `backend/api/routes.py` — FastAPI endpoints (order matters!)
- `backend/core/` — Configuration and core engine logic
- `orchestrator_lib/` — Orchestration library with agent dispatch

## Agent Constraints

- **Scope**: Backend Python code only (no frontend React changes)
- **Files**: Pre-approved list passed to `dispatch_to_copilot()`
- **Timeout**: Default 30 minutes (1800s) for complex tasks
- **Verification**: All changes require passing pytest before merge

## Usage Example

```python
from orchestrator_lib.src.orchestrator_lib.subprocess_sandbox import dispatch_to_copilot

result = await dispatch_to_copilot(
    prompt="Add validation for negative WACC values",
    files=["backend/models/__init__.py", "backend/tests/test_dcf_scenarios.py"],
    timeout=1800.0,
    shutdown_event=asyncio.Event(),
    run_id="run-001",
    anchor_path=Path("/tmp/anchor"),
    repo_path=Path.cwd(),
    model="claude-opus-4-6"
)
```

## Configuration

GitHub Copilot agent behavior is configured via:
- `model` parameter: `claude-opus-4-6` (latest) or `claude-sonnet-4-6` (faster)
- Environment: `.env` file with `ANTHROPIC_API_KEY`
- Timeout: Adjust `copilot_timeout` in session context

## Safety & Rollback

- All changes are staged in git before agent execution
- Failed operations trigger automatic rollback via `execute_strict_rollback_sync()`
- Anchor state (filesystem markers) ensures crash recovery
- No force-push; only fast-forward or new branches

## Debugging

Check orchestrator logs:
```bash
grep -n "dispatch_to_copilot" backend/logs/*.jsonl
```

View test output:
```bash
cd backend && pytest tests/test_dcf_scenarios.py -v --tb=short
```
