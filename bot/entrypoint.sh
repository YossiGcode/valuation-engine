#!/bin/bash
# Orchestrator bot entrypoint
# Passes through to orchestrator_dfa module with optional env var overrides

set -e

# If --help is passed, show usage
if [[ "$1" == "--help" ]] || [[ $# -eq 0 ]]; then
    cat << 'HELP'
Orchestrator Bot - Crash-resilient DFA orchestrator with Telegram approval

Usage:
  docker run orchestrator \
    --repo-path /path/to/repo \
    --anchor-path /path/to/anchor.json \
    --lock-path /path/to/singleton.lock \
    --task-file /path/to/task.json \
    --run-id "prod-20260309-1200"

Or set environment variables:
  ORCHESTRATOR_REPO_PATH
  ORCHESTRATOR_ANCHOR_PATH
  ORCHESTRATOR_LOCK_PATH
  ORCHESTRATOR_TASK_FILE
  ORCHESTRATOR_RUN_ID

Optional flags:
  --test-mode           Auto-approve changes (testing only)
  --recovery-only       Boot verification only, no session run

Required env vars for Telegram approval:
  TELEGRAM_BOT_TOKEN    Telegram bot API token
  TELEGRAM_CHAT_ID      Chat ID for approval messages
HELP
    exit 0
fi

# Extract from environment if not provided as CLI args
REPO_PATH="${ORCHESTRATOR_REPO_PATH:-.}"
ANCHOR_PATH="${ORCHESTRATOR_ANCHOR_PATH:-$(pwd)/anchor.json}"
LOCK_PATH="${ORCHESTRATOR_LOCK_PATH:-/tmp/orchestrator.lock}"
TASK_FILE="${ORCHESTRATOR_TASK_FILE:-$(pwd)/task.json}"
RUN_ID="${ORCHESTRATOR_RUN_ID:-run-$(date +%Y%m%d-%H%M%S)}"

# Build command
cmd="python -m orchestrator_lib.orchestrator_dfa"
cmd="$cmd --repo-path $REPO_PATH"
cmd="$cmd --anchor-path $ANCHOR_PATH"
cmd="$cmd --lock-path $LOCK_PATH"
cmd="$cmd --task-file $TASK_FILE"
cmd="$cmd --run-id $RUN_ID"

# Pass through additional args (--test-mode, --recovery-only, etc.)
# These args come from docker-compose.yml CMD or docker run
for arg in "$@"; do
    cmd="$cmd $arg"
done

# Run orchestrator
exec $cmd
