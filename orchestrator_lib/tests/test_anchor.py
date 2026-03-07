"""
test_anchor.py — Adversarial tests for the Anchor Engine.

Proves:
  - Phase monotonicity enforcement
  - Race condition resolution (exactly one winner)
  - Heavy contention ledger integrity (zero lost updates)
  - Write-once guards (nonce, decision)
  - Schema validation (fail-closed)
"""

import concurrent.futures
import sys
import threading
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestrator_lib.anchor_engine import (
    _atomic_write_json,
    _read_anchor_unlocked,
    advance_anchor_phase,
    append_spawn_intent,
    bind_spawn_running,
    finalize_spawn_exit,
    create_anchor,
    remove_anchor,
    AnchorInvariant,
    RaceConditionSuppressed,
    FatalStateError,
    PHASE_ORDER,
)


def setup_pristine_anchor(path: Path, phase: str = "PENDING"):
    path.parent.mkdir(parents=True, exist_ok=True)
    initial = {
        "schema_version": 1,
        "run_id": "test_run",
        "session_name": "Test",
        "clean_sha": "a" * 40,
        "phase": phase,
        "phase_seq": PHASE_ORDER[phase],
        "nonce": "123",
        "decision": None,
        "pid_ledger": [],
    }
    _atomic_write_json(path, initial)


def test_race_condition_resolution(anchor_path: Path):
    """Proves exactly one thread wins the timeout vs approval race."""
    setup_pristine_anchor(anchor_path)
    barrier = threading.Barrier(2)
    results = {}

    def run_approval():
        barrier.wait()
        try:
            advance_anchor_phase(
                anchor_path, "DECIDED", "PENDING", decision="APPROVED"
            )
            results["approval"] = "WON"
        except RaceConditionSuppressed:
            results["approval"] = "SUPPRESSED"

    def run_timeout():
        barrier.wait()
        try:
            advance_anchor_phase(anchor_path, "ROLLBACK", "PENDING")
            results["timeout"] = "WON"
        except RaceConditionSuppressed:
            results["timeout"] = "SUPPRESSED"

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        executor.submit(run_approval)
        executor.submit(run_timeout)

    final = _read_anchor_unlocked(anchor_path)
    won = [k for k, v in results.items() if v == "WON"]
    suppressed = [k for k, v in results.items() if v == "SUPPRESSED"]

    assert len(won) == 1, f"Expected exactly one winner, got: {results}"
    assert len(suppressed) == 1, f"Expected exactly one suppressed, got: {results}"
    print(f"  ✓ test_race_condition_resolution (winner: {won[0]})")


def test_heavy_contention_ledger(anchor_path: Path):
    """Proves no lost updates during heavy concurrent spawn lifecycles."""
    setup_pristine_anchor(anchor_path, "PROCESSING")
    SPAWNS = 50

    def simulate_lifecycle(spawn_id: str):
        append_spawn_intent(anchor_path, spawn_id, "test", "cmd", "run_1")
        bind_spawn_running(anchor_path, spawn_id, 1000, 1000)
        finalize_spawn_exit(anchor_path, spawn_id, "EXITED", 0)

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        futures = [
            executor.submit(simulate_lifecycle, str(uuid.uuid4()))
            for _ in range(SPAWNS)
        ]
        concurrent.futures.wait(futures)
        # Check for exceptions
        for f in futures:
            f.result()  # raises if thread threw

    final = _read_anchor_unlocked(anchor_path)
    assert len(final["pid_ledger"]) == SPAWNS, (
        f"Lost updates: expected {SPAWNS}, got {len(final['pid_ledger'])}"
    )
    assert all(e["status"] == "EXITED" for e in final["pid_ledger"]), (
        "Found non-EXITED entries"
    )
    print(f"  ✓ test_heavy_contention_ledger ({SPAWNS} spawns, zero lost)")


def test_phase_monotonicity(anchor_path: Path):
    """Phase regression is rejected."""
    setup_pristine_anchor(anchor_path, "PROCESSING")
    caught = False
    try:
        advance_anchor_phase(anchor_path, "PRISTINE", "PROCESSING")
    except AnchorInvariant:
        caught = True
    assert caught, "Should reject phase regression"
    print("  ✓ test_phase_monotonicity")


def test_write_once_decision(anchor_path: Path):
    """Decision can only be set once."""
    setup_pristine_anchor(anchor_path, "PENDING")
    advance_anchor_phase(anchor_path, "DECIDED", "PENDING", decision="APPROVED")

    # Try to set decision again via a new phase (would need to be > DECIDED)
    # Actually, the decision guard fires independently — test via direct mutation
    caught = False
    try:
        # This should fail because decision is already set
        # We can't advance to DECIDED again (monotonicity), so test the guard
        # by trying to set decision on a phase that allows it
        # In practice, this is prevented by phase monotonicity too
        setup_pristine_anchor(anchor_path, "PENDING")
        # Set decision once
        advance_anchor_phase(anchor_path, "DECIDED", "PENDING", decision="APPROVED")
        # Now try again from a fresh PENDING (re-setup)
        setup_pristine_anchor(anchor_path, "PENDING")
        # First decision
        _atomic_write_json(anchor_path, {
            "schema_version": 1, "run_id": "test", "session_name": "T",
            "clean_sha": "a" * 40, "phase": "PENDING",
            "phase_seq": 30, "nonce": "x",
            "decision": "ALREADY_SET", "pid_ledger": [],
        })
        advance_anchor_phase(anchor_path, "DECIDED", "PENDING", decision="SECOND")
    except AnchorInvariant as e:
        if "immutable" in str(e):
            caught = True
    assert caught, "Should reject second decision write"
    print("  ✓ test_write_once_decision")


def test_schema_validation(anchor_path: Path):
    """Corrupt or incomplete anchors are rejected."""
    # Missing keys
    _atomic_write_json(anchor_path, {"schema_version": 1})
    caught = False
    try:
        _read_anchor_unlocked(anchor_path)
    except FatalStateError:
        caught = True
    assert caught, "Should reject missing keys"

    # Wrong schema version
    _atomic_write_json(anchor_path, {
        "schema_version": 99, "run_id": "x", "session_name": "x",
        "clean_sha": "x", "phase": "PRISTINE", "phase_seq": 10,
        "nonce": None, "decision": None, "pid_ledger": [],
    })
    caught = False
    try:
        _read_anchor_unlocked(anchor_path)
    except FatalStateError:
        caught = True
    assert caught, "Should reject wrong schema version"

    print("  ✓ test_schema_validation")


def test_create_and_remove_anchor(anchor_path: Path):
    """Factory creates, remove cleans up."""
    anchor_path.unlink(missing_ok=True)
    anchor_path.with_suffix(".json.lock").unlink(missing_ok=True)

    anchor = create_anchor(anchor_path, "run-1", "Session 1", "b" * 40)
    assert anchor["phase"] == "PRISTINE"
    assert anchor["clean_sha"] == "b" * 40
    assert anchor_path.exists()

    # Double create should fail
    caught = False
    try:
        create_anchor(anchor_path, "run-2", "Session 2", "c" * 40)
    except AnchorInvariant:
        caught = True
    assert caught, "Should reject double create"

    remove_anchor(anchor_path)
    assert not anchor_path.exists()
    print("  ✓ test_create_and_remove_anchor")


if __name__ == "__main__":
    import tempfile
    tmpdir = Path(tempfile.mkdtemp(prefix="anchor_test_"))
    test_path = tmpdir / "anchor.json"

    print("\n[Anchor Engine Tests]")
    test_race_condition_resolution(test_path)
    test_heavy_contention_ledger(test_path)
    test_phase_monotonicity(test_path)
    test_write_once_decision(test_path)
    test_schema_validation(test_path)
    test_create_and_remove_anchor(test_path)

    import shutil
    shutil.rmtree(tmpdir, ignore_errors=True)
    print(f"\n{'='*60}")
    print("ALL ANCHOR ENGINE TESTS PASSED")
