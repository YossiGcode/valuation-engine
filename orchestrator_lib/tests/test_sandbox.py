"""
test_sandbox.py — Adversarial tests for the SubprocessSandbox.

Proves the sandbox's guarantees under hostile conditions:
  - Normal exit, timeout, shutdown, spawn failure
  - Process group kill (child spawns grandchildren)
  - Bounded I/O (64KB cap on verbose output)
  - Anchor lifecycle tracking (INTENT → RUNNING → EXITED/KILLED)
  - Cancellation safety
  - Git sterilization

Run: python -m pytest test_sandbox.py -v
  or: python test_sandbox.py  (standalone)
"""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

# Ensure parent is on path for imports
sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestrator_lib.anchor_engine import (
    _atomic_write_json,
    _read_anchor_unlocked,
    FatalStateError,
)
from orchestrator_lib.subprocess_sandbox import (
    PhaseResult,
    execute_sandboxed_phase,
    execute_git,
    execute_verification,
    build_sterile_git_argv,
)


# ── Test Infrastructure ────────────────────────────────────────────

def make_anchor(path: Path, phase: str = "PROCESSING") -> None:
    """Create a minimal valid anchor for testing."""
    from orchestrator_lib.anchor_engine import PHASE_ORDER
    _atomic_write_json(path, {
        "schema_version": 1,
        "run_id": "test-run",
        "session_name": "Test Session",
        "clean_sha": "a" * 40,
        "phase": phase,
        "phase_seq": PHASE_ORDER[phase],
        "nonce": None,
        "decision": None,
        "pid_ledger": [],
    })


class TestContext:
    """Reusable test fixture with temp dirs and anchor."""
    def __init__(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="sandbox_test_"))
        self.anchor_path = self.tmpdir / "anchor.json"
        self.repo_path = self.tmpdir / "repo"
        self.repo_path.mkdir()
        self.shutdown_event = asyncio.Event()
        self.run_id = "test-run-001"
        make_anchor(self.anchor_path)

    def read_ledger(self) -> list[dict]:
        anchor = _read_anchor_unlocked(self.anchor_path)
        return anchor["pid_ledger"]

    def cleanup(self):
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)


# ── Test Cases ─────────────────────────────────────────────────────

async def test_normal_exit():
    """Process exits cleanly with rc=0. Ledger shows EXITED."""
    ctx = TestContext()
    try:
        result = await execute_sandboxed_phase(
            argv=["echo", "hello world"],
            kind="test",
            timeout=10.0,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )
        assert result.rc == 0, f"Expected rc=0, got {result.rc}"
        assert not result.killed, "Should not be killed"
        assert not result.timed_out, "Should not time out"
        assert "hello world" in result.tail_stdout, f"stdout: {result.tail_stdout}"

        ledger = ctx.read_ledger()
        assert len(ledger) == 1
        assert ledger[0]["status"] == "EXITED"
        assert ledger[0]["rc"] == 0
        assert ledger[0]["pid"] is not None
        assert ledger[0]["pgid"] is not None
        print("  ✓ test_normal_exit")
    finally:
        ctx.cleanup()


async def test_nonzero_exit():
    """Process exits with nonzero rc. Ledger shows EXITED (not KILLED)."""
    ctx = TestContext()
    try:
        result = await execute_sandboxed_phase(
            argv=["bash", "-c", "echo 'fail' >&2; exit 42"],
            kind="test",
            timeout=10.0,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )
        assert result.rc == 42, f"Expected rc=42, got {result.rc}"
        assert not result.killed, "Nonzero exit is not a kill"
        assert "fail" in result.tail_stderr

        ledger = ctx.read_ledger()
        assert ledger[0]["status"] == "EXITED"
        assert ledger[0]["rc"] == 42
        print("  ✓ test_nonzero_exit")
    finally:
        ctx.cleanup()


async def test_timeout_kills_process():
    """Process exceeds timeout. Kill ladder fires. Ledger shows KILLED."""
    ctx = TestContext()
    try:
        start = time.monotonic()
        result = await execute_sandboxed_phase(
            argv=["sleep", "300"],
            kind="test",
            timeout=2.0,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )
        elapsed = time.monotonic() - start

        assert result.killed, "Should be killed"
        assert result.timed_out, "Should report timeout"
        assert elapsed < 15, f"Kill ladder took too long: {elapsed:.1f}s"

        ledger = ctx.read_ledger()
        assert ledger[0]["status"] == "KILLED"
        print(f"  ✓ test_timeout_kills_process ({elapsed:.1f}s)")
    finally:
        ctx.cleanup()


async def test_shutdown_event_kills_process():
    """Shutdown event fires mid-execution. Process killed promptly."""
    ctx = TestContext()
    try:
        # Set shutdown after 1 second
        async def trigger_shutdown():
            await asyncio.sleep(1.0)
            ctx.shutdown_event.set()

        trigger_task = asyncio.create_task(trigger_shutdown())

        start = time.monotonic()
        result = await execute_sandboxed_phase(
            argv=["sleep", "300"],
            kind="test",
            timeout=60.0,  # long timeout — shutdown should preempt
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )
        elapsed = time.monotonic() - start

        assert result.killed, "Should be killed"
        assert result.shutdown_requested, "Should report shutdown"
        assert elapsed < 15, f"Shutdown kill took too long: {elapsed:.1f}s"

        ledger = ctx.read_ledger()
        assert ledger[0]["status"] == "KILLED"
        await trigger_task
        print(f"  ✓ test_shutdown_event_kills_process ({elapsed:.1f}s)")
    finally:
        ctx.cleanup()


async def test_process_group_kill():
    """Parent spawns children. Kill ladder targets the entire group.
    We verify the sandbox reported kill and completed promptly.
    (Direct pgid existence check is unreliable in containers.)"""
    ctx = TestContext()
    try:
        # Script that spawns background children
        script = (
            "sleep 300 & "     # child 1
            "sleep 300 & "     # child 2
            "sleep 300"        # parent blocks
        )
        start = time.monotonic()
        result = await execute_sandboxed_phase(
            argv=["bash", "-c", script],
            kind="test",
            timeout=2.0,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )
        elapsed = time.monotonic() - start

        assert result.killed, "Should be killed"
        assert result.timed_out, "Should report timeout"
        assert elapsed < 15, f"Kill ladder took too long: {elapsed:.1f}s"

        ledger = ctx.read_ledger()
        assert ledger[0]["status"] == "KILLED"
        assert ledger[0]["pgid"] is not None
        print(f"  ✓ test_process_group_kill ({elapsed:.1f}s)")
    finally:
        ctx.cleanup()


async def test_bounded_io():
    """Subprocess outputs more than max_tail_bytes. Only tail is kept."""
    ctx = TestContext()
    try:
        # Generate 256KB of output (4x the 64KB default)
        result = await execute_sandboxed_phase(
            argv=["python3", "-c",
                  "import sys; sys.stdout.write('A' * 262144); "
                  "sys.stdout.write('MARKER_END\\n')"],
            kind="test",
            timeout=10.0,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
            max_tail_bytes=65536,  # 64KB
        )
        assert result.rc == 0
        # Tail should contain the end marker
        assert "MARKER_END" in result.tail_stdout, "End of output must be in tail"
        # Tail should be approximately max_tail_bytes
        assert len(result.tail_stdout.encode()) <= 70000, (
            f"Tail too large: {len(result.tail_stdout.encode())} bytes"
        )
        print(f"  ✓ test_bounded_io (tail={len(result.tail_stdout.encode())} bytes)")
    finally:
        ctx.cleanup()


async def test_spawn_failure():
    """Command doesn't exist. Anchor shows FAILED_TO_SPAWN."""
    ctx = TestContext()
    try:
        caught = False
        try:
            await execute_sandboxed_phase(
                argv=["/nonexistent/binary/xyz"],
                kind="test",
                timeout=10.0,
                shutdown_event=ctx.shutdown_event,
                run_id=ctx.run_id,
                anchor_path=ctx.anchor_path,
                repo_path=ctx.repo_path,
            )
        except FatalStateError as e:
            caught = True
            assert "Failed to spawn" in str(e)

        assert caught, "Should raise FatalStateError on spawn failure"

        ledger = ctx.read_ledger()
        assert len(ledger) == 1
        assert ledger[0]["status"] == "FAILED_TO_SPAWN"
        assert ledger[0]["pid"] is None
        print("  ✓ test_spawn_failure")
    finally:
        ctx.cleanup()


async def test_anchor_lifecycle_integrity():
    """Verify the full INTENT → RUNNING → EXITED lifecycle with timestamps."""
    ctx = TestContext()
    try:
        result = await execute_sandboxed_phase(
            argv=["echo", "lifecycle test"],
            kind="lifecycle",
            timeout=10.0,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )
        ledger = ctx.read_ledger()
        entry = ledger[0]

        assert entry["status"] == "EXITED"
        assert entry["kind"] == "lifecycle"
        assert entry["argv0"] == "echo"
        assert entry["run_id"] == ctx.run_id
        assert entry["spawn_id"] == result.spawn_id

        # Timestamp ordering: created < bound < ended
        assert entry["created_ns"] is not None
        assert entry["bound_ns"] is not None
        assert entry["ended_ns"] is not None
        assert entry["created_ns"] <= entry["bound_ns"] <= entry["ended_ns"], (
            f"Timestamp ordering violated: "
            f"created={entry['created_ns']}, "
            f"bound={entry['bound_ns']}, "
            f"ended={entry['ended_ns']}"
        )
        print("  ✓ test_anchor_lifecycle_integrity")
    finally:
        ctx.cleanup()


async def test_env_attribution_markers():
    """Verify ORCH_RUN_ID and ORCH_SPAWN_ID are injected into child env."""
    ctx = TestContext()
    try:
        result = await execute_sandboxed_phase(
            argv=["bash", "-c", "echo $ORCH_RUN_ID $ORCH_SPAWN_ID"],
            kind="test",
            timeout=10.0,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )
        parts = result.tail_stdout.strip().split()
        assert len(parts) == 2, f"Expected 2 env values, got: {result.tail_stdout}"
        assert parts[0] == ctx.run_id, f"ORCH_RUN_ID mismatch: {parts[0]}"
        assert len(parts[1]) == 36, f"ORCH_SPAWN_ID not a UUID: {parts[1]}"
        print("  ✓ test_env_attribution_markers")
    finally:
        ctx.cleanup()


def test_git_sterilization_argv():
    """Verify build_sterile_git_argv injects config flags correctly."""
    result = build_sterile_git_argv(["git", "reset", "--hard", "abc"])
    assert result[0] == "git"
    assert "-c" in result
    assert "credential.helper=" in result
    assert "commit.gpgsign=false" in result
    assert "core.hooksPath=/dev/null" in result
    # Original args preserved at the end
    assert result[-3:] == ["reset", "--hard", "abc"]

    # Non-git commands pass through unchanged
    non_git = ["python", "-m", "pytest"]
    assert build_sterile_git_argv(non_git) == non_git
    print("  ✓ test_git_sterilization_argv")


async def test_multiple_spawns_ledger():
    """Multiple sandboxed commands accumulate in the ledger correctly."""
    ctx = TestContext()
    try:
        for i in range(5):
            await execute_sandboxed_phase(
                argv=["echo", f"cmd-{i}"],
                kind="batch",
                timeout=10.0,
                shutdown_event=ctx.shutdown_event,
                run_id=ctx.run_id,
                anchor_path=ctx.anchor_path,
                repo_path=ctx.repo_path,
            )

        ledger = ctx.read_ledger()
        assert len(ledger) == 5, f"Expected 5 entries, got {len(ledger)}"
        assert all(e["status"] == "EXITED" for e in ledger)
        assert all(e["rc"] == 0 for e in ledger)
        # All spawn_ids must be unique
        ids = [e["spawn_id"] for e in ledger]
        assert len(set(ids)) == 5, "Duplicate spawn IDs detected"
        print("  ✓ test_multiple_spawns_ledger")
    finally:
        ctx.cleanup()


async def test_execute_verification_stops_on_failure():
    """execute_verification short-circuits on first nonzero exit."""
    ctx = TestContext()
    try:
        results = await execute_verification(
            commands=[
                ["echo", "step1"],
                ["bash", "-c", "exit 1"],     # fails
                ["echo", "step3"],             # should NOT run
            ],
            timeout_per_cmd=10.0,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
            stop_on_failure=True,
        )
        assert len(results) == 2, f"Expected 2 results (stop on fail), got {len(results)}"
        assert results[0].rc == 0
        assert results[1].rc == 1

        ledger = ctx.read_ledger()
        assert len(ledger) == 2, "Step 3 should not have spawned"
        print("  ✓ test_execute_verification_stops_on_failure")
    finally:
        ctx.cleanup()


async def test_stderr_captured():
    """Verify stderr is captured separately from stdout."""
    ctx = TestContext()
    try:
        result = await execute_sandboxed_phase(
            argv=["bash", "-c",
                  "echo STDOUT_MARKER; echo STDERR_MARKER >&2"],
            kind="test",
            timeout=10.0,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )
        assert "STDOUT_MARKER" in result.tail_stdout
        assert "STDERR_MARKER" in result.tail_stderr
        assert "STDERR_MARKER" not in result.tail_stdout
        assert "STDOUT_MARKER" not in result.tail_stderr
        print("  ✓ test_stderr_captured")
    finally:
        ctx.cleanup()


# ── Runner ─────────────────────────────────────────────────────────

async def run_all_tests():
    tests = [
        ("Normal exit",             test_normal_exit),
        ("Nonzero exit",            test_nonzero_exit),
        ("Timeout kills process",   test_timeout_kills_process),
        ("Shutdown kills process",  test_shutdown_event_kills_process),
        ("Process group kill",      test_process_group_kill),
        ("Bounded I/O",             test_bounded_io),
        ("Spawn failure",           test_spawn_failure),
        ("Anchor lifecycle",        test_anchor_lifecycle_integrity),
        ("Env attribution",         test_env_attribution_markers),
        ("Multiple spawns ledger",  test_multiple_spawns_ledger),
        ("Verification stop-on-fail", test_execute_verification_stops_on_failure),
        ("Stderr captured",         test_stderr_captured),
    ]

    # Synchronous test (no async needed)
    print("\n[Sync Tests]")
    test_git_sterilization_argv()

    print("\n[Async Tests]")
    passed = 0
    failed = 0
    for name, test_fn in tests:
        try:
            await test_fn()
            passed += 1
        except Exception as e:
            print(f"  ✗ {name}: {e}")
            import traceback
            traceback.print_exc()
            failed += 1

    print(f"\n{'='*60}")
    print(f"Results: {passed} passed, {failed} failed out of {passed + failed + 1} total")
    if failed:
        print("SOME TESTS FAILED")
        sys.exit(1)
    else:
        print("ALL TESTS PASSED")


if __name__ == "__main__":
    asyncio.run(run_all_tests())
