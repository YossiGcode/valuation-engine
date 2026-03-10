#!/usr/bin/env python3
"""
worker_loop.py — Persistent Redis task listener for orchestrator bot.

This script runs in the bot container and provides the long-running event loop
that keeps the container alive. It blocks on Redis BRPOP waiting for task messages
from the FastAPI backend.

When a task arrives on the 'agent_tasks' queue, it:
1. Parses the task JSON
2. Writes the task manifest to /tmp/recovery-task.json
3. Spawns orchestrator_dfa to execute the session
4. Waits for completion
5. Returns to blocking on the queue
"""

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import redis
from dotenv import load_dotenv

# ── Configuration ──────────────────────────────────────────────────

# Load environment variables from .env
load_dotenv()

# Redis connection
REDIS_HOST = os.environ.get("REDIS_HOST", "redis")
REDIS_PORT = int(os.environ.get("REDIS_PORT", 6379))
REDIS_QUEUE = "agent_tasks"

# Orchestrator paths (same as docker-compose.yml environment)
ORCHESTRATOR_REPO_PATH = os.environ.get("ORCHESTRATOR_REPO_PATH", "/repo")
ORCHESTRATOR_ANCHOR_PATH = os.environ.get("ORCHESTRATOR_ANCHOR_PATH", "/tmp/anchor.json")
ORCHESTRATOR_LOCK_PATH = os.environ.get("ORCHESTRATOR_LOCK_PATH", "/tmp/orchestrator.lock")
ORCHESTRATOR_RUN_ID = os.environ.get("ORCHESTRATOR_RUN_ID", "prod-live")
ORCHESTRATOR_TASK_FILE = os.environ.get("ORCHESTRATOR_TASK_FILE", "/tmp/recovery-task.json")

# GitHub configuration
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN")
GITHUB_REPO = os.environ.get("GITHUB_REPO", "YossiGcode/valuation-engine")

# ── Helpers ────────────────────────────────────────────────────────

def connect_redis() -> redis.Redis:
    """Establish Redis connection with exponential backoff."""
    max_retries = 5
    retry_delay = 1
    
    for attempt in range(max_retries):
        try:
            r = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_keepalive=True,
            )
            r.ping()
            print(f"[WORKER] Connected to Redis at {REDIS_HOST}:{REDIS_PORT}", file=sys.stderr, flush=True)
            return r
        except redis.ConnectionError as e:
            if attempt < max_retries - 1:
                print(
                    f"[WORKER] Redis connection failed (attempt {attempt + 1}/{max_retries}). "
                    f"Retrying in {retry_delay}s...",
                    file=sys.stderr,
                    flush=True
                )
                time.sleep(retry_delay)
                retry_delay *= 2
            else:
                print(f"[WORKER] Failed to connect to Redis after {max_retries} attempts.", file=sys.stderr, flush=True)
                raise


def dispatch_task(task_data: dict) -> int:
    """
    Dispatch a task to orchestrator_dfa.
    
    Writes the task manifest to ORCHESTRATOR_TASK_FILE and spawns
    the orchestrator_dfa process.
    
    Args:
        task_data: Dictionary with keys: prompt, files (optional)
    
    Returns:
        Exit code from orchestrator_dfa process
    """
    task_file = Path(ORCHESTRATOR_TASK_FILE)
    run_id = task_data.get("run_id", ORCHESTRATOR_RUN_ID)
    prompt = task_data.get("prompt", "")
    files = task_data.get("files", [])
    
    # Write task manifest
    manifest = {
        "prompt": prompt,
        "files": files,
        "run_id": run_id,
    }
    
    try:
        task_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"[WORKER] Task manifest written to {task_file}", file=sys.stderr, flush=True)
    except Exception as e:
        print(f"[WORKER] Failed to write task manifest: {e}", file=sys.stderr, flush=True)
        return 1
    
    # Build orchestrator_dfa command
    cmd = [
        "python", "-m", "orchestrator_lib.orchestrator_dfa",
        "--repo-path", ORCHESTRATOR_REPO_PATH,
        "--anchor-path", ORCHESTRATOR_ANCHOR_PATH,
        "--lock-path", ORCHESTRATOR_LOCK_PATH,
        "--task-file", ORCHESTRATOR_TASK_FILE,
        "--run-id", run_id,
    ]
    
    print(f"[WORKER] Spawning orchestrator_dfa with run_id={run_id}", file=sys.stderr, flush=True)
    
    try:
        result = subprocess.run(
            cmd,
            cwd=ORCHESTRATOR_REPO_PATH,
            capture_output=False,
            text=True,
        )
        print(
            f"[WORKER] orchestrator_dfa exited with code {result.returncode}",
            file=sys.stderr,
            flush=True
        )
        return result.returncode
    except Exception as e:
        print(f"[WORKER] Failed to spawn orchestrator_dfa: {e}", file=sys.stderr, flush=True)
        return 1


def main() -> None:
    """
    Main event loop: connect to Redis and block on queue.
    
    Listens for tasks on 'agent_tasks' queue and dispatches them
    to orchestrator_dfa for execution.
    """
    print("[WORKER] Starting persistent task listener...", file=sys.stderr, flush=True)
    
    # Connect to Redis
    try:
        r = connect_redis()
    except redis.ConnectionError:
        print("[WORKER] Cannot connect to Redis. Exiting.", file=sys.stderr, flush=True)
        sys.exit(1)
    
    print(f"[WORKER] Listening on queue '{REDIS_QUEUE}'. Awaiting tasks...", file=sys.stderr, flush=True)
    
    while True:
        try:
            # Block indefinitely on BRPOP (timeout=0)
            # Returns [queue_name, message] or None if timeout
            result = r.brpop(REDIS_QUEUE, timeout=0)
            
            if result is None:
                # Timeout (shouldn't happen with timeout=0, but handle gracefully)
                continue
            
            queue_name, message = result
            
            print(f"[WORKER] Task received from queue '{queue_name}'", file=sys.stderr, flush=True)
            
            try:
                task_data = json.loads(message)
                print(f"[WORKER] Task prompt: {task_data.get('prompt', 'N/A')[:80]}", file=sys.stderr, flush=True)
                
                # Dispatch the task
                exit_code = dispatch_task(task_data)
                
                print(f"[WORKER] Task completed with exit code {exit_code}", file=sys.stderr, flush=True)
                
            except json.JSONDecodeError as e:
                print(f"[WORKER] Invalid task JSON: {e}", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"[WORKER] Task dispatch error: {e}", file=sys.stderr, flush=True)
            
            # Return to waiting for next task
            print(f"[WORKER] Returning to queue. Awaiting next task...", file=sys.stderr, flush=True)
            
        except redis.ConnectionError:
            print(f"[WORKER] Redis connection lost. Attempting to reconnect...", file=sys.stderr, flush=True)
            try:
                r = connect_redis()
            except redis.ConnectionError:
                print(f"[WORKER] Reconnection failed. Exiting.", file=sys.stderr, flush=True)
                sys.exit(1)
        except KeyboardInterrupt:
            print(f"\n[WORKER] Received interrupt. Gracefully shutting down.", file=sys.stderr, flush=True)
            break
        except Exception as e:
            print(f"[WORKER] Unexpected error: {e}", file=sys.stderr, flush=True)
            time.sleep(1)  # Brief backoff before retrying


if __name__ == "__main__":
    main()
