# Orchestrator Deployment Guide

**Status:** Production-ready for Linux/VPS
**Last Updated:** 2026-03-06
**Target:** Automation against copied valuation-engine repository

## Quick Start

### Development (Local Testing)

```bash
# Install orchestrator in editable mode (from repo root)
pip install -e ./orchestrator_lib

# Run with test mode (auto-approve, for crash testing)
python -m orchestrator_lib.orchestrator_dfa \
  --repo-path /tmp/test_repo \
  --anchor-path /tmp/anchor.json \
  --lock-path /tmp/lock \
  --run-id test-001 \
  --test-mode

# Run help
python -m orchestrator_lib.orchestrator_dfa --help
```

### VPS Deployment (Linux)

#### 1. Prerequisites

- Linux host with Python 3.10+
- Git installed
- `psutil` as only external dependency
- Copied valuation-engine repository at `/root/valuation-engine-copy`

#### 2. Installation

```bash
# Clone/pull the orchestrator repo onto VPS
cd /path/to/orchestrator_lib

# Create virtual environment
python3 -m venv /root/orchestrator-venv

# Activate and install
source /root/orchestrator-venv/bin/activate
pip install -e ./orchestrator_lib

# Verify command works
/root/orchestrator-venv/bin/orchestrator --help
```

#### 3. Setup Directories

```bash
# Create state directory (for anchor files)
sudo mkdir -p /var/lib/orchestrator/states
sudo chown orchestrator-user:orchestrator-user /var/lib/orchestrator

# Create temp lock directory
mkdir -p /tmp/orchestrator
sudo chown orchestrator-user:orchestrator-user /tmp/orchestrator
```

#### 4. Deploy Systemd Service

Copy the template `orchestrator.service` to `/etc/systemd/system/`:

```bash
sudo cp orchestrator.service /etc/systemd/system/orchestrator.service
sudo systemctl daemon-reload
sudo systemctl enable orchestrator.service
```

Edit `/etc/systemd/system/orchestrator.service` to match your environment:
- Change `User=root` to your service user if needed
- Update `WorkingDirectory` to point to your copied valuation-engine path
- Update `ExecStart` paths to match your venv location
- Adjust `--anchor-path` and `--lock-path` as needed

#### 5. Start the Service

```bash
sudo systemctl start orchestrator
sudo systemctl status orchestrator

# View logs
journalctl -u orchestrator -f
```

#### 6. Manual One-Off Run

```bash
/root/orchestrator-venv/bin/orchestrator \
  --repo-path /root/valuation-engine-copy \
  --anchor-path /var/lib/orchestrator/states/valuation_prod.json \
  --lock-path /tmp/orchestrator_singleton.lock \
  --run-id "prod-$(date +%s)"
```

## Configuration

### Environment Variables

The orchestrator reads from the `.env` file specified in the systemd service:

```bash
# Example .env
ORCH_TIMEOUT=3600
ORCH_AIDER_TIMEOUT=1800
```

(Currently only required for test mode; production Telegram integration will use more)

### Arguments

- `--repo-path` (required): Path to the copied valuation-engine repository
- `--anchor-path` (required): Path to the durable state anchor JSON file
- `--lock-path` (required): Path to the singleton lock file (prevents concurrent runs)
- `--run-id` (required): Unique identifier for this run (for process attribution)
- `--test-mode` (optional): Auto-approve and skip Aider (for testing/crash recovery)
- `--recovery-only` (optional): Run boot recovery only, then exit

### Test Mode

For testing and crash recovery verification:

```bash
orchestrator \
  --repo-path /tmp/test_repo \
  --anchor-path /tmp/anchor.json \
  --lock-path /tmp/lock \
  --run-id test-crash-001 \
  --test-mode
```

This mode:
- Creates a test marker file
- Automatically approves phases (no Telegram interaction)
- Completes git commit to test the COMMITTING phase
- Proves recovery works if process is killed during git operations

## Exit Codes

- **0**: Session succeeded (or warning: commit OK, push failed)
- **1**: Session recovered from failure (rolled back to clean SHA)
- **2**: Fatal error (requires manual intervention)

## Safety Guarantees

✓ Every session → success OR rollback to clean SHA (no undefined middle states)
✓ Anchor file survives SIGKILL (flock + fsync)
✓ Boot recovery finds orphaned PIDs via /proc environ markers
✓ Process group isolation prevents zombie children
✓ Kill ladder (SIGTERM → grace → SIGKILL → grace → error) guarantees process death
✓ Phase monotonicity (PRISTINE ≤ PROCESSING ≤ ... ≤ COMMITTING)

## Design Contracts (Do Not Break)

These are immutable guarantees that the orchestrator depends on:

1. **Atomic State**: Every phase transition is atomic (flock + fsync)
2. **Crash Resilience**: Anchor survives power loss / SIGKILL
3. **Process Attribution**: All spawned processes marked with ORCH_RUN_ID in environment
4. **Orphan Detection**: Boot recovery identifies stranded children via /proc markers
5. **Clean Recovery**: Interrupted sessions always roll back to captured clean SHA
6. **No Partial States**: The DFA has only 8 well-defined states, no in-between limbo

## Future Work (Not in Scope Yet)

- Telegram/HITL wiring for production human approval loop
- PID ledger rotation (currently bounded but not evicted)
- Async rollback (currently synchronous during shutdown)
- Distributed lock service (currently singleton file-based)

## Troubleshooting

### Orchestrator command not found

**Windows/Local dev:** Use `python -m orchestrator_lib.orchestrator_dfa`
**Linux/VPS:** Ensure venv is activated: `source /root/orchestrator-venv/bin/activate`

### Import errors: No module named orchestrator_lib

On VPS: Make sure you installed with `pip install -e ./orchestrator_lib` from the repo root.

### Lock already held (singleton.lock)

Another orchestrator instance is running. Check:
```bash
ls -la /tmp/orchestrator_singleton.lock
ps aux | grep orchestrator
```

If stale lock remains, remove it (after verifying no process is using it):
```bash
rm /tmp/orchestrator_singleton.lock
```

### Anchor file corrupted

The anchor is protected by flock and fsync. If it becomes corrupted (very rare):
```bash
rm /var/lib/orchestrator/states/valuation_prod.json
# Restart orchestrator
```

It will recreate on next run.

## Testing the Crash Recovery

The `test_commit_crash_e2e.py` test proves that killing the orchestrator during git commit doesn't corrupt the repo:

```bash
cd orchestrator_lib
python -m pytest tests/test_commit_crash_e2e.py -vv
```

This test only runs on Linux (it uses `/proc`, `flock`, `killpg`).

---

**Next Phase:** Telegram/HITL integration for production human-in-the-loop approval flow.
