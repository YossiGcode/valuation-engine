# Orchestrator Bot

Crash-resilient DFA (Deterministic Finite Automaton) orchestrator with Telegram approval workflow.

## Overview

The orchestrator bot automates multi-step workflows with crash recovery, human-in-the-loop (HITL) approval via Telegram, and Git-based state management. It wraps the `orchestrator_lib` package and handles:

- **Crash recovery**: Singleton lock + anchor-based state recovery
- **Telegram approval**: Send notifications and wait for approval (yes/no/approve/reject)
- **Git operations**: Commit, push, and pull with verification
- **Subprocess sandboxing**: Run aider/Claude CLI with timeouts and isolation

## Quick Start

### Prerequisites

1. Create a `.env` file in the repo root:
   ```bash
   TELEGRAM_BOT_TOKEN=your_bot_token_here
   TELEGRAM_CHAT_ID=your_chat_id_here
   GITHUB_TOKEN=your_github_token
   GITHUB_REPO=owner/repo
   GITHUB_WORKFLOW=workflow_filename.yml
   FMP_API_KEY=your_fmp_key
   ```

2. Ensure `orchestrator_lib/.env` exists (or relies on fallback `.env`).

### Using Docker Compose

**Run the bot once:**
```bash
docker-compose run --rm bot
```

**Run with test mode (auto-approves):**
```bash
docker-compose run --rm bot --test-mode
```

**Run with custom task file:**
```bash
docker-compose run --rm \
  -e ORCHESTRATOR_TASK_FILE=/repo/path/to/task.json \
  -e ORCHESTRATOR_RUN_ID="manual-run-$(date +%Y%m%d-%H%M%S)" \
  bot
```

### Using Docker Directly

**Build:**
```bash
docker build -t orchestrator-bot ./bot
```

**Run:**
```bash
docker run --rm \
  -e TELEGRAM_BOT_TOKEN=xxx \
  -e TELEGRAM_CHAT_ID=yyy \
  -v $(pwd):/repo \
  -v /tmp:/tmp \
  orchestrator-bot
```

## Environment Variables

### Required (Telegram)
- `TELEGRAM_BOT_TOKEN`: Telegram bot API token
- `TELEGRAM_CHAT_ID`: Chat ID for approval messages

### Optional (Orchestrator)
- `ORCHESTRATOR_REPO_PATH`: Repository root (default: `.`)
- `ORCHESTRATOR_ANCHOR_PATH`: State anchor JSON (default: `./anchor.json`)
- `ORCHESTRATOR_LOCK_PATH`: Singleton lock (default: `/tmp/orchestrator.lock`)
- `ORCHESTRATOR_TASK_FILE`: Task manifest JSON (default: `./task.json`)
- `ORCHESTRATOR_RUN_ID`: Run identifier (default: `run-YYYYMMDD-HHMMSS`)

## Command-Line Flags

- `--test-mode`: Auto-approve changes (testing only)
- `--recovery-only`: Boot verification only, skip session run
- `--help`: Show usage

## Task Manifest Format

The `task.json` file describes the session:
```json
{
  "prompt": "Your task description here",
  "files": [
    "optional/list/of/files/to/modify"
  ]
}
```

## Deployment

### Systemd Service (VPS)

The `orchestrator_lib/orchestrator.service` file can be installed on the VPS:
```bash
sudo cp orchestrator_lib/orchestrator.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable orchestrator.service
```

Then trigger via cron or on-demand:
```bash
sudo systemctl start orchestrator.service
```

### Docker-Compose Service

The `bot` service in `docker-compose.yml` can be triggered:
```bash
docker-compose run --rm bot
```

Or set up a cron job to run it periodically.

## Troubleshooting

### "TELEGRAM_BOT_TOKEN not set"
Ensure `.env` file exists and contains `TELEGRAM_BOT_TOKEN=...`

### "Task manifest invalid"
The task.json file must be valid JSON and include a `"prompt"` key.

### "Clean SHA verification failed"
Git repository is dirty or not pristine. Either commit changes or use `--recovery-only`.

## Architecture

The orchestrator runs a deterministic finite state machine with the following phases:

1. **BOOT**: Verify pristine repo state, acquire singleton lock
2. **DECISION**: Poll Telegram for approval (HITL)
3. **SESSION**: Run Claude CLI (aider) on task
4. **COMMITTING**: Commit changes to git
5. **PUSHING**: Push to remote repository

Each phase can recover if the process crashes partway through.

## See Also

- `orchestrator_lib/` — Python package with core logic
- `orchestrator_lib/src/orchestrator_lib/orchestrator_dfa.py` — DFA entrypoint
- `orchestrator_lib/src/orchestrator_lib/telegram_bridge.py` — Telegram integration
