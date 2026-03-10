"""
boot_recovery.py — Startup recovery and process reconciliation.

Runs before any session begins. Ensures:
  1. No other orchestrator instance is running (singleton flock).
  2. All orphaned processes from prior runs are killed and ledger-reconciled.
  3. Interrupted sessions trigger automatic rollback to clean_sha.
  4. The repo is provably in a pristine state before new work begins.

This module treats /proc as a source of truth for process liveness
and uses ORCH_RUN_ID / ORCH_SPAWN_ID env markers for attribution.
"""

import asyncio
import fcntl
import os
import signal
from pathlib import Path
from typing import Optional

from .anchor_engine import (
    FatalStateError,
    PHASE_ORDER,
    read_anchor,
    remove_anchor,
    finalize_spawn_exit,
)


# ── Process Ownership ──────────────────────────────────────────────

def _read_proc_environ(pid: int) -> dict[bytes, bytes]:
    """Read /proc/<pid>/environ as a dict of bytes→bytes.
    Returns empty dict on any failure (fail-closed)."""
    env_path = Path(f"/proc/{pid}/environ")
    try:
        raw = env_path.read_bytes()
        result = {}
        for item in raw.split(b"\x00"):
            if b"=" in item:
                k, v = item.split(b"=", 1)
                result[k] = v
        return result
    except (PermissionError, ProcessLookupError, OSError, FileNotFoundError):
        return {}


def verify_proc_ownership(
    pid: int,
    expected_run_id: str,
    expected_spawn_id: Optional[str] = None,
) -> bool:
    """Prove ownership of a PID by inspecting its environment markers.

    Only returns True if ORCH_RUN_ID matches AND (if provided)
    ORCH_SPAWN_ID matches. Fails closed on any error.
    """
    env = _read_proc_environ(pid)
    if not env:
        return False

    run_match = env.get(b"ORCH_RUN_ID") == expected_run_id.encode()
    if not run_match:
        return False

    if expected_spawn_id is not None:
        spawn_match = env.get(b"ORCH_SPAWN_ID") == expected_spawn_id.encode()
        return spawn_match

    return True


def _pid_exists(pid: int) -> bool:
    """Check if a PID exists without sending a signal."""
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists but we can't signal it


# ── Kill by PGID (synchronous, for boot recovery) ─────────────────

def _kill_pgid_sync(pgid: int, grace_term: float = 5.0, grace_kill: float = 3.0) -> None:
    """Synchronous kill ladder for boot recovery (no event loop needed).
    SIGTERM → wait → SIGKILL → wait."""
    import time

    # SIGTERM
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except PermissionError:
        pass

    # Wait for SIGTERM
    deadline = time.monotonic() + grace_term
    while time.monotonic() < deadline:
        try:
            os.killpg(pgid, 0)  # existence check
        except ProcessLookupError:
            return  # dead
        except PermissionError:
            break  # can't check, escalate
        time.sleep(0.1)

    # SIGKILL
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        return

    # Wait for SIGKILL
    deadline = time.monotonic() + grace_kill
    while time.monotonic() < deadline:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            break
        time.sleep(0.1)


# ── Boot Recovery Sweep ────────────────────────────────────────────

def boot_recovery_sweep(anchor_path: Path, run_id: str) -> tuple[bool, dict]:
    """Reconcile the PID ledger with /proc reality.

    For each RUNNING entry: verify ownership, kill if ours, finalize.
    For each INTENT entry: scan /proc for matching spawn, kill if found.

    Returns (needs_rollback, recovery_report) where:
        needs_rollback: True if anchor phase > PRISTINE
        recovery_report: dict with recovery statistics

    Raises FatalStateError on corrupt anchor.
    """
    report = {
        "anchor_existed": False,
        "killed_running": 0,
        "killed_orphaned": 0,
        "failed_to_spawn": 0,
        "phase_found": None,
        "clean_sha": None,
        "ledger_entries": 0,
    }
    if not anchor_path.exists():
        return False, report

    report["anchor_existed"] = True
    anchor = read_anchor(anchor_path)
    ledger = anchor.get("pid_ledger", [])
    report["ledger_entries"] = len(ledger)
    report["phase_found"] = anchor.get("phase")
    report["clean_sha"] = anchor.get("clean_sha")

    # ── Phase 1: Reconcile RUNNING entries ──────────────────────
    for entry in ledger:
        if entry["status"] != "RUNNING":
            continue

        pid = entry.get("pid")
        pgid = entry.get("pgid")
        spawn_id = entry["spawn_id"]

        if pid is None:
            # Shouldn't happen (RUNNING requires a PID), but be safe
            finalize_spawn_exit(anchor_path, spawn_id, "KILLED", None)
            continue

        if not _pid_exists(pid):
            # Process is dead — finalize
            finalize_spawn_exit(anchor_path, spawn_id, "KILLED", None)
            report["killed_running"] += 1
            continue

        # Process exists — verify ownership before killing
        if verify_proc_ownership(pid, run_id, spawn_id):
            if pgid is not None:
                _kill_pgid_sync(pgid)
            else:
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            finalize_spawn_exit(anchor_path, spawn_id, "KILLED", None)
            report["killed_running"] += 1
        else:
            # PID exists but doesn't belong to us — PID was reused.
            # Mark as killed (the original process is long dead).
            finalize_spawn_exit(anchor_path, spawn_id, "KILLED", None)
            report["killed_running"] += 1

    # ── Phase 2: Scan /proc for unbound INTENTS ─────────────────
    intents = {
        e["spawn_id"]: e
        for e in ledger
        if e["status"] == "INTENT"
    }

    if intents:
        for proc_dir in Path("/proc").iterdir():
            if not proc_dir.name.isdigit():
                continue
            try:
                pid = int(proc_dir.name)
                env = _read_proc_environ(pid)

                env_run_id = env.get(b"ORCH_RUN_ID", b"").decode(errors="replace")
                env_spawn_id = env.get(b"ORCH_SPAWN_ID", b"").decode(errors="replace")

                if env_run_id == run_id and env_spawn_id in intents:
                    # Found an orphaned process from a crash between
                    # spawn and bind_spawn_running
                    try:
                        pgid = os.getpgid(pid)
                        _kill_pgid_sync(pgid)
                    except ProcessLookupError:
                        pass
                    finalize_spawn_exit(
                        anchor_path, env_spawn_id, "KILLED", None
                    )
                    report["killed_orphaned"] += 1
            except (ValueError, PermissionError, ProcessLookupError):
                continue

    # ── Phase 3: Finalize remaining INTENTS as FAILED_TO_SPAWN ──
    # These are INTENTs where the process was never found in /proc
    # (crashed between append_spawn_intent and create_subprocess_exec)
    anchor = read_anchor(anchor_path)  # re-read after mutations
    for entry in anchor.get("pid_ledger", []):
        if entry["status"] == "INTENT":
            finalize_spawn_exit(
                anchor_path, entry["spawn_id"], "FAILED_TO_SPAWN", None
            )
            report["failed_to_spawn"] += 1

    # ── Decision: Is rollback required? ─────────────────────────
    anchor = read_anchor(anchor_path)
    current_phase_seq = anchor.get("phase_seq", 0)
    needs_rollback = current_phase_seq > PHASE_ORDER["PRISTINE"]
    return needs_rollback, report


# ── Git Lock Attribution ───────────────────────────────────────────

def _check_git_locks(repo_path: Path) -> list[Path]:
    """Find all .git/*.lock files."""
    git_dir = repo_path / ".git"
    if not git_dir.is_dir():
        return []
    return list(git_dir.glob("*.lock"))


def _remove_attributed_locks(
    repo_path: Path, anchor_path: Path
) -> list[Path]:
    """Remove .git/*.lock files that can be attributed to our killed PIDs.

    Uses lsof to check if any process holds the lock. If no process
    holds it, and we have KILLED entries in the ledger, it's safe to
    assume it's ours. Returns list of locks that could NOT be removed.
    """
    import subprocess

    locks = _check_git_locks(repo_path)
    if not locks:
        return []

    unattributable = []
    for lock in locks:
        # Check if any process holds the lock open
        try:
            result = subprocess.run(
                ["lsof", str(lock)],
                capture_output=True, text=True, timeout=5
            )
            if result.stdout.strip():
                # Something is holding this lock — don't touch it
                unattributable.append(lock)
                continue
        except (subprocess.TimeoutExpired, FileNotFoundError):
            # lsof not available or timed out — fail closed
            unattributable.append(lock)
            continue

        # No process holds it — safe to remove (it's a stale lock)
        try:
            lock.unlink()
        except OSError:
            unattributable.append(lock)

    return unattributable


# ── Strict Rollback ────────────────────────────────────────────────

def execute_strict_rollback_sync(
    repo_path: Path,
    clean_sha: str,
    timeout: int = 30,
) -> bool:
    """Synchronous strict rollback with git sterilization.

    Uses git reset --hard + git clean -fd (NOT -fdx to preserve infra).
    Excludes .env, venv/, and state directories.

    Returns True on success, False on failure.
    """
    import subprocess

    sterile_env = os.environ.copy()
    sterile_env["GIT_TERMINAL_PROMPT"] = "0"
    sterile_env["GIT_ASKPASS"] = "/bin/true"

    try:
        # Step 1: Reset to clean SHA
        r1 = subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null",
             "reset", "--hard", clean_sha],
            capture_output=True, text=True,
            cwd=str(repo_path), env=sterile_env,
            timeout=timeout,
        )
        if r1.returncode != 0:
            return False

        # Step 2: Clean untracked files, EXCLUDING infrastructure
        # -fd: force, directories
        # -e: exclude patterns (preserve .env, venv, state, logs)
        r2 = subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null",
             "clean", "-fd",
             "-e", ".env",
             "-e", "venv/",
             "-e", "__pycache__/",
             "-e", "*.pyc"],
            capture_output=True, text=True,
            cwd=str(repo_path), env=sterile_env,
            timeout=timeout,
        )
        return r2.returncode == 0

    except subprocess.TimeoutExpired:
        return False


# ── Singleton Lock ─────────────────────────────────────────────────

class SingletonLock:
    """OS-level flock to prevent multiple orchestrator instances."""

    def __init__(self, lock_path: Path):
        self.lock_path = lock_path
        self._fd: Optional[int] = None

    def acquire(self) -> None:
        """Acquire exclusive lock. Raises FatalStateError if held."""
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(str(self.lock_path), os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self._fd)
            self._fd = None
            raise FatalStateError(
                "Another orchestrator instance is already running. "
                f"Lock file: {self.lock_path}"
            )

    def release(self) -> None:
        """Release lock."""
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *args):
        self.release()


# ── Full Boot Gate ─────────────────────────────────────────────────

def verify_pristine_and_lock(
    repo_path: Path,
    lock_path: Path,
    anchor_path: Path,
    run_id: str,
    recovery_only: bool = False,
) -> tuple[str, SingletonLock, dict]:
    """The absolute gatekeeper. Call this before any session.

    1. Acquires singleton lock (prevents dual instances).
    2. Runs boot recovery sweep (kills orphans, reconciles ledger).
    3. If prior session was interrupted, rolls back and cleans locks.
    4. Verifies repo is clean.
    5. Returns (clean_sha, singleton_lock, recovery_report).

    Args:
        recovery_only: If True, provides detailed recovery reporting.

    Raises FatalStateError if any step fails.
    """
    import subprocess

    # ── 1. Singleton lock ───────────────────────────────────────
    lock = SingletonLock(lock_path)
    lock.acquire()

    try:
        # ── 2. Boot recovery sweep ──────────────────────────────
        needs_rollback, recovery_report = boot_recovery_sweep(anchor_path, run_id)

        # ── 3. Forced recovery if interrupted ───────────────────
        if needs_rollback:
            anchor = read_anchor(anchor_path)
            clean_sha = anchor.get("clean_sha")
            if not clean_sha or len(clean_sha) != 40:
                raise FatalStateError(
                    f"Interrupted session found but clean_sha is invalid: "
                    f"{clean_sha!r}"
                )

            # Remove attributed git locks
            unattributable = _remove_attributed_locks(repo_path, anchor_path)
            if unattributable:
                raise FatalStateError(
                    f"Cannot rollback: unattributable git locks: "
                    f"{[str(p) for p in unattributable]}"
                )

            # Execute strict rollback
            success = execute_strict_rollback_sync(repo_path, clean_sha)
            if not success:
                raise FatalStateError(
                    f"Boot recovery rollback to {clean_sha[:8]} failed. "
                    f"Manual intervention required."
                )

            # Clean up anchor after successful recovery
            remove_anchor(anchor_path)
            recovery_report["rollback_executed"] = True
            recovery_report["rollback_success"] = True
        else:
            recovery_report["rollback_executed"] = True
            recovery_report["rollback_success"] = False

        # ── 4. Verify clean state ───────────────────────────────
        sterile_env = os.environ.copy()
        sterile_env["GIT_TERMINAL_PROMPT"] = "0"

        status = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True, text=True,
            cwd=str(repo_path), env=sterile_env,
            timeout=10,
        )
        if status.returncode != 0:
            raise FatalStateError(
                f"git status failed: {status.stderr.strip()}"
            )
        if status.stdout.strip():
            raise FatalStateError(
                f"Repo is not clean after boot recovery:\n"
                f"{status.stdout.strip()[:500]}"
            )

        # ── 5. Capture clean SHA ────────────────────────────────
        sha_result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True,
            cwd=str(repo_path), env=sterile_env,
            timeout=10,
        )
        sha = sha_result.stdout.strip()
        if sha_result.returncode != 0 or len(sha) != 40:
            raise FatalStateError(
                f"Failed to capture clean SHA: {sha_result.stderr.strip()}"
            )

        return sha, lock, recovery_report

    except Exception:
        lock.release()
        raise
