# Linux Validation — Crash Recovery Proof

**Required Before VPS Acceptance**

The orchestrator's crash-recovery guarantees are **Linux-only** and depend on:
- Real `/proc/<pid>/environ` scanning for process ownership
- `fcntl.flock()` for atomic state protection
- Process group killing with `killpg()`
- Real system signals (SIGTERM, SIGKILL)

The adversarial crash test (`test_commit_crash_e2e.py`) is the authoritative proof that recovery works. It must pass on actual Linux before deploying to VPS.

## Prerequisites

- Linux machine (Ubuntu 20.04+, or equivalent)
- Python 3.10+
- Git
- psutil (will be installed by pip)

## Setup & Execution

### 1. Clone Orchestrator Repo

```bash
git clone <orchestrator-repo> /tmp/orchestrator
cd /tmp/orchestrator
```

### 2. Create Virtual Environment & Install

```bash
python3 -m venv /tmp/orch_venv
source /tmp/orch_venv/bin/activate
pip install -e ./orchestrator_lib
```

### 3. Verify Basic Commands Work

```bash
# Test help
orchestrator --help

# Should output usage with --repo-path, --anchor-path, --lock-path, --run-id, etc.
```

### 4. Run the Crash Recovery Test

```bash
cd orchestrator_lib
python -m pytest tests/test_commit_crash_e2e.py -vv
```

### 5. Expected Output

The test will:
1. Create a shadow git repo with one initial commit
2. Launch orchestrator in `--test-mode`
3. Poll the anchor file until phase == COMMITTING (git commit in progress)
4. **Send SIGKILL to the orchestrator process** (forceful kill, no cleanup)
5. Restart orchestrator
6. Verify:
   - Repo is clean (no corrupted state)
   - HEAD == original SHA (rolled back cleanly)
   - Anchor file is removed (session is forgotten)
   - No orphaned processes remain

**Success looks like:**

```
test_commit_crash_e2e.py::test_crash_during_committing PASSED
```

**Failure modes:**

| Symptom | Meaning |
|---------|---------|
| Timeout (POLL_TIMEOUT exceeded) | Orchestrator never reached COMMITTING phase |
| `git status` shows dirty index | Rollback failed — repo corrupted |
| Orphaned processes | Boot recovery didn't clean up spawned children |
| Anchor file still exists | Session state wasn't cleaned up |
| Exit code != 0 | Recovery had an exception |

## What This Proves

✓ Killing the orchestrator during git commit doesn't corrupt the repo
✓ Anchor file survives SIGKILL (protected by flock + fsync)
✓ Boot recovery identifies and kills orphaned processes
✓ Interrupted sessions roll back to the captured clean SHA
✓ The DFA never gets stuck in a partial/undefined state

## Acceptance Criteria

- [ ] Test runs without timeout
- [ ] Test reports PASSED
- [ ] No orphaned processes remain (`ps aux | grep orchestrator`)
- [ ] Shadow repo is clean after restart (`git status` clean)
- [ ] Anchor file is removed after restart

Once all criteria pass: ✅ **Safe to deploy to VPS**

## If Test Fails

1. **Check `/proc` availability:**
   ```bash
   ls /proc/self/environ
   # Should work on Linux; failing suggests containerization issues
   ```

2. **Check for stray processes:**
   ```bash
   ps aux | grep orchestrator
   # Kill any that survived
   pkill -f orchestrator
   ```

3. **Run with verbose logging:**
   ```bash
   PYTHONUNBUFFERED=1 python -m pytest tests/test_commit_crash_e2e.py -vv -s
   # Shows real-time output
   ```

4. **Check system logs:**
   ```bash
   journalctl -xe
   dmesg | tail -20
   ```

## Cleanup After Testing

```bash
# Deactivate venv
deactivate

# Remove temp directories
rm -rf /tmp/orchestrator
rm -rf /tmp/orch_venv

# Clean up any test repos
rm -rf /tmp/e2e_crash_*
```

## Critical Note: Non-Test Mode Is Still Blocked

The `test_commit_crash_e2e.py` test uses `--test-mode`, which auto-approves all phases and skips Aider.

**Non-test mode is blocked by NotImplementedError:**
```python
# orchestrator_dfa.py line 126
else:
    raise NotImplementedError(
        "Non-test mode requires Telegram wiring (use orchestrator_v6.py)"
    )
```

This is intentional. After this test passes, the team must implement the Telegram/HITL callback to unblock real session execution. The systemd service and packaging are ready; the approval wiring is the next phase.

## Next Phase (After Linux Proof)

1. Implement Telegram/HITL callback (replace NotImplementedError at line 126)
2. Deploy to actual VPS with real valuation-engine-copy target
3. Run full end-to-end integration test with human approval loop

---

**Run this on Linux before declaring the orchestrator production-ready for VPS.**
