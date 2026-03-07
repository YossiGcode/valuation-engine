"""
anchor_engine.py — Durable atomic state management for the orchestrator.

Provides crash-resilient, race-safe state transitions backed by:
  - fcntl.flock for mutual exclusion
  - tempfile + fsync + os.replace for atomic writes
  - Strict schema validation (fail-closed on any anomaly)
  - Phase monotonicity enforcement
  - Write-once guards on nonce and decision fields
  - Bounded PID ledger for subprocess lifecycle tracking

All mutations go through _update_anchor which acquires an exclusive
file lock, reads the current state, applies a mutator function,
writes atomically, then releases the lock. No partial states can
be observed by any reader.
"""

import json
import os
import tempfile
import time
import fcntl
from pathlib import Path
from typing import Callable


# ── Exceptions ─────────────────────────────────────────────────────

class AnchorInvariant(Exception):
    """A state machine invariant was violated. This is a programming error."""
    pass


class RaceConditionSuppressed(Exception):
    """A concurrent actor already advanced the phase past our expected state.
    The caller should back off — the other actor won the race."""
    pass


class FatalStateError(Exception):
    """Unrecoverable state corruption. Requires manual intervention."""
    pass


# ── Phase Ordering ─────────────────────────────────────────────────

PHASE_ORDER = {
    "PRISTINE":   10,
    "PROCESSING": 20,
    "PENDING":    30,
    "DECIDED":    40,
    "COMMITTING": 50,
    "ROLLBACK":   60,
}

REQUIRED_KEYS = {
    "schema_version", "run_id", "session_name", "clean_sha",
    "phase", "phase_seq", "nonce", "decision", "pid_ledger",
}


# ── Anchor Factory ─────────────────────────────────────────────────

def create_anchor(
    anchor_path: Path,
    run_id: str,
    session_name: str,
    clean_sha: str,
) -> dict:
    """Create a fresh anchor file in PRISTINE phase. Fails if already exists."""
    if anchor_path.exists():
        raise AnchorInvariant(
            f"Anchor already exists at {anchor_path}. "
            f"Delete it manually or recover the prior session."
        )
    initial = {
        "schema_version": 1,
        "run_id": run_id,
        "session_name": session_name,
        "clean_sha": clean_sha,
        "phase": "PRISTINE",
        "phase_seq": PHASE_ORDER["PRISTINE"],
        "nonce": None,
        "decision": None,
        "pid_ledger": [],
    }
    _atomic_write_json(anchor_path, initial)
    return initial


def remove_anchor(anchor_path: Path) -> None:
    """Remove anchor file and its lock file. Only call after S_SUCCESS."""
    anchor_path.unlink(missing_ok=True)
    anchor_path.with_suffix(anchor_path.suffix + ".lock").unlink(missing_ok=True)


# ── Core I/O & Locking ─────────────────────────────────────────────

def _fsync_dir(dir_path: Path) -> None:
    """Flush directory entry to disk for durability of renames."""
    fd = os.open(str(dir_path), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write_json(path: Path, obj: dict) -> None:
    """Write to temp file → fsync → atomic rename → fsync dir.
    Guarantees readers never see partial JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")

    fd, tmp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp_path), str(path))
        _fsync_dir(path.parent)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _read_anchor_unlocked(path: Path) -> dict:
    """Strict schema validation. Fails closed on any anomaly."""
    if not path.exists():
        raise FatalStateError(f"Anchor missing at {path}")

    try:
        raw = path.read_bytes()
        obj = json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise FatalStateError(f"Anchor JSON corrupt: {e}") from e

    missing = REQUIRED_KEYS - set(obj.keys())
    if missing:
        raise FatalStateError(f"Anchor missing keys: {sorted(missing)}")
    if obj.get("schema_version") != 1:
        raise FatalStateError(
            f"Unsupported schema_version: {obj.get('schema_version')}"
        )
    if not isinstance(obj.get("pid_ledger"), list):
        raise FatalStateError("pid_ledger must be a list")

    return obj


def read_anchor(path: Path) -> dict:
    """Public read-only accessor. Takes shared lock for consistency."""
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    f = open(lock_path, "a+b")
    try:
        fcntl.flock(f.fileno(), fcntl.LOCK_SH)
        return _read_anchor_unlocked(path)
    finally:
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        finally:
            f.close()


def _update_anchor(
    path: Path, mutate_fn: Callable[[dict], dict]
) -> dict:
    """Locked read-modify-write. Prevents lost updates under concurrency.
    Acquires exclusive flock, reads anchor, applies mutator, writes atomically."""
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    f = open(lock_path, "a+b")
    try:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        anchor = _read_anchor_unlocked(path)
        new_anchor = mutate_fn(anchor)
        _atomic_write_json(path, new_anchor)
        return new_anchor
    finally:
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        finally:
            f.close()


# ── Phase Advancement ──────────────────────────────────────────────

def advance_anchor_phase(
    anchor_path: Path,
    target_phase: str,
    expected_phase: str,
    **fields,
) -> dict:
    """Advance the anchor's phase with strict monotonicity and race detection.

    Raises:
        AnchorInvariant: if the current phase doesn't match expected_phase
            and isn't ahead of it (programming error or stale read).
        RaceConditionSuppressed: if another actor already advanced past
            expected_phase (concurrent timeout vs. approval).
    """
    if target_phase not in PHASE_ORDER or expected_phase not in PHASE_ORDER:
        raise AnchorInvariant(f"Invalid phase: target={target_phase}, expected={expected_phase}")

    def mutator(a: dict) -> dict:
        current_phase = a["phase"]

        # Race detection
        if current_phase != expected_phase:
            cur_seq = PHASE_ORDER.get(current_phase, 0)
            exp_seq = PHASE_ORDER[expected_phase]
            if cur_seq > exp_seq:
                raise RaceConditionSuppressed(
                    f"Target {target_phase} aborted. Already at {current_phase}."
                )
            else:
                raise AnchorInvariant(
                    f"Expected {expected_phase}, but anchor is {current_phase}."
                )

        # Monotonicity
        target_seq = PHASE_ORDER[target_phase]
        if target_seq <= PHASE_ORDER.get(current_phase, 0):
            raise AnchorInvariant(
                f"Phase regression: {current_phase} -> {target_phase}"
            )

        # Write-once guards
        if "nonce" in fields:
            if a.get("nonce") is not None:
                raise AnchorInvariant("nonce is immutable once set.")
        if "decision" in fields:
            if a.get("decision") is not None:
                raise AnchorInvariant("decision is immutable once set.")
            if current_phase != "PENDING":
                raise AnchorInvariant("decision requires phase == PENDING.")

        a["phase"] = target_phase
        a["phase_seq"] = target_seq
        for k, v in fields.items():
            a[k] = v
        return a

    return _update_anchor(anchor_path, mutator)


# ── PID Ledger Operations ──────────────────────────────────────────

MAX_LEDGER_ENTRIES = 256


def append_spawn_intent(
    anchor_path: Path,
    spawn_id: str,
    kind: str,
    argv0: str,
    run_id: str,
) -> dict:
    """Record intent to spawn a subprocess. Must precede actual spawn."""
    def mutator(a: dict) -> dict:
        if any(e.get("spawn_id") == spawn_id for e in a["pid_ledger"]):
            raise AnchorInvariant(f"Duplicate spawn_id: {spawn_id}")

        a["pid_ledger"].append({
            "spawn_id": spawn_id,
            "run_id": run_id,
            "kind": kind,
            "argv0": argv0,
            "status": "INTENT",
            "pid": None,
            "pgid": None,
            "created_ns": time.time_ns(),
            "bound_ns": None,
            "ended_ns": None,
            "rc": None,
        })
        # Bounded: keep only the most recent entries
        if len(a["pid_ledger"]) > MAX_LEDGER_ENTRIES:
            a["pid_ledger"] = a["pid_ledger"][-MAX_LEDGER_ENTRIES:]
        return a

    return _update_anchor(anchor_path, mutator)


def bind_spawn_running(
    anchor_path: Path,
    spawn_id: str,
    pid: int,
    pgid: int,
) -> dict:
    """Transition INTENT → RUNNING after successful process creation."""
    def mutator(a: dict) -> dict:
        for entry in reversed(a["pid_ledger"]):
            if entry["spawn_id"] == spawn_id:
                if entry["status"] != "INTENT":
                    raise AnchorInvariant(
                        f"Cannot bind {spawn_id}: status is {entry['status']}, expected INTENT"
                    )
                entry.update({
                    "pid": pid,
                    "pgid": pgid,
                    "status": "RUNNING",
                    "bound_ns": time.time_ns(),
                })
                return a
        raise AnchorInvariant(f"Spawn intent {spawn_id} not found in ledger.")

    return _update_anchor(anchor_path, mutator)


def finalize_spawn_exit(
    anchor_path: Path,
    spawn_id: str,
    final_status: str,
    rc: int | None,
) -> dict:
    """Record subprocess termination. Enforces valid transitions:
    INTENT → FAILED_TO_SPAWN, RUNNING → EXITED or KILLED."""
    if final_status not in ("EXITED", "KILLED", "FAILED_TO_SPAWN"):
        raise AnchorInvariant(f"Invalid final_status: {final_status}")

    def mutator(a: dict) -> dict:
        for entry in reversed(a["pid_ledger"]):
            if entry["spawn_id"] == spawn_id:
                curr = entry["status"]
                if final_status == "FAILED_TO_SPAWN" and curr != "INTENT":
                    raise AnchorInvariant(
                        f"FAILED_TO_SPAWN requires INTENT. Found {curr}"
                    )
                if final_status in ("EXITED", "KILLED") and curr != "RUNNING":
                    raise AnchorInvariant(
                        f"{final_status} requires RUNNING. Found {curr}"
                    )
                entry.update({
                    "status": final_status,
                    "rc": rc,
                    "ended_ns": time.time_ns(),
                })
                return a
        raise AnchorInvariant(f"Spawn record {spawn_id} not found in ledger.")

    return _update_anchor(anchor_path, mutator)
