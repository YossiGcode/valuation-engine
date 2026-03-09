"""
orchestrator_dfa.py — DFA-based orchestrator entrypoint.

Usage:
    python -m orchestrator_lib.orchestrator_dfa \
        --repo-path /path/to/repo \
        --anchor-path /path/to/anchor.json \
        --lock-path /path/to/singleton.lock \
        --run-id "run-001"

    # For testing (auto-approves, makes a trivial change):
    python -m orchestrator_lib.orchestrator_dfa \
        --test-mode \
        --repo-path /tmp/test_repo \
        --anchor-path /tmp/test_anchor.json \
        --lock-path /tmp/test.lock \
        --run-id test-crash-001
"""

import argparse
import json
import asyncio
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

from orchestrator_lib.anchor_engine import (
    create_anchor,
    FatalStateError,
)
from orchestrator_lib.boot_recovery import (
    verify_pristine_and_lock,
    SingletonLock,
)
from orchestrator_lib.run_session_dfa import (
    run_session_dfa,
    SessionContext,
    SessionAbort,
    SessionAbortReason,
    DFAState,
)


# ── Environment initialization ─────────────────────────────────────

def _load_environment() -> None:
    """Load environment variables from absolute path.

    Tries production path first: /home/orchestrator/orchestrator-work/orchestrator_lib/.env
    Falls back to development path: orchestrator_lib/.env
    """
    env_path = Path("/home/orchestrator/orchestrator-work/orchestrator_lib/.env")
    if not env_path.exists():
        # Fallback for development: try relative path from module directory
        dev_env_path = Path(__file__).parent.parent.parent / ".env"
        if dev_env_path.exists():
            env_path = dev_env_path

    if env_path.exists():
        load_dotenv(dotenv_path=env_path, override=False)


# ── Notification stub (test mode prints to stderr) ─────────────────

async def _test_notify(message: str) -> None:
    """Print notifications to stderr so test harness can observe them."""
    clean = message.replace("*", "").replace("`", "")
    print(f"[NOTIFY] {clean}", file=sys.stderr, flush=True)


# ── Decision functions ─────────────────────────────────────────────

async def _test_auto_approve(nonce: str, shutdown_event: asyncio.Event) -> str:
    """Auto-approve immediately for testing."""
    return "APPROVED"


async def _test_auto_approve_delayed(
    nonce: str, shutdown_event: asyncio.Event
) -> str:
    """Auto-approve after a small delay (more realistic timing)."""
    await asyncio.sleep(0.1)
    return "APPROVED"


# ── Main ───────────────────────────────────────────────────────────

async def main(args: argparse.Namespace) -> int:
    """DFA orchestrator main loop.

    Returns exit code: 0=success, 1=recovered, 2=fatal.
    """
    # Load environment variables from configured absolute path
    _load_environment()

    repo_path = Path(args.repo_path)
    anchor_path = Path(args.anchor_path)
    lock_path = Path(args.lock_path)
    run_id = args.run_id
    shutdown_event = asyncio.Event()

    # ── Boot gate ───────────────────────────────────────────────
    print(f"[BOOT] verify_pristine_and_lock starting", file=sys.stderr, flush=True)

    try:
        clean_sha, singleton_lock, recovery_report = verify_pristine_and_lock(
            repo_path, lock_path, anchor_path, run_id, recovery_only=args.recovery_only
        )
    except FatalStateError as e:
        print(f"[BOOT] FATAL: {e}", file=sys.stderr, flush=True)
        return 2

    print(f"[BOOT] Clean SHA: {clean_sha[:8]}", file=sys.stderr, flush=True)

    if args.recovery_only:
        print(f"\n[RECOVERY VERIFICATION REPORT]", file=sys.stderr, flush=True)
        print(f"  Anchor existed: {recovery_report.get('anchor_existed', False)}", file=sys.stderr, flush=True)

        if recovery_report.get('anchor_existed'):
            print(f"  Phase found: {recovery_report.get('phase_found', 'UNKNOWN')}", file=sys.stderr, flush=True)
            print(f"  Clean SHA: {recovery_report.get('clean_sha', 'N/A')}", file=sys.stderr, flush=True)
            print(f"  Ledger entries: {recovery_report.get('ledger_entries', 0)}", file=sys.stderr, flush=True)
            print(f"  Killed RUNNING processes: {recovery_report.get('killed_running', 0)}", file=sys.stderr, flush=True)
            print(f"  Killed orphaned processes: {recovery_report.get('killed_orphaned', 0)}", file=sys.stderr, flush=True)
            print(f"  Failed to spawn: {recovery_report.get('failed_to_spawn', 0)}", file=sys.stderr, flush=True)

            if recovery_report.get('rollback_executed'):
                success = recovery_report.get('rollback_success', False)
                status = "SUCCESS" if success else "FAILED"
                print(f"  Rollback executed: {status}", file=sys.stderr, flush=True)
        else:
            print(f"  No recovery needed (clean start)", file=sys.stderr, flush=True)

        print(f"\n[BOOT] Recovery verification complete. Exiting.", file=sys.stderr, flush=True)
        singleton_lock.release()
        return 0

    # ── Lazy task file loading (dormancy mode) ──────────────────
    task_file_path = Path(args.task_file)
    if not task_file_path.exists():
        print(f"[DORMANCY] No task file found at {args.task_file}", file=sys.stderr, flush=True)
        print(f"[DORMANCY] Environment is healthy. Awaiting task injection.", file=sys.stderr, flush=True)
        singleton_lock.release()
        return 0

    try:
        with open(args.task_file, "r", encoding="utf-8") as f:
            task_data = json.load(f)
    except json.JSONDecodeError as e:
        print(f"[ERROR] Task file JSON invalid: {e}", file=sys.stderr, flush=True)
        print(f"[ERROR] Entering dormancy until task file is fixed.", file=sys.stderr, flush=True)
        singleton_lock.release()
        return 0

    session_prompt = task_data.get("prompt")
    if not session_prompt:
        print(f"[ERROR] Task manifest missing 'prompt' key.", file=sys.stderr, flush=True)
        print(f"[ERROR] Entering dormancy until task file is fixed.", file=sys.stderr, flush=True)
        singleton_lock.release()
        return 0

    try:
        # ── Create anchor for this session ──────────────────────
        create_anchor(anchor_path, run_id, "Test Session", clean_sha)

        # ── Send base SHA notification ──────────────────────────
        if args.test_mode:
            await _test_notify(f"Base SHA: `{clean_sha[:8]}`")
        else:
            from orchestrator_lib.telegram_bridge import TelegramHITL
            telegram_hitl = TelegramHITL()
            telegram_hitl.send_notification(f"Base SHA: `{clean_sha[:8]}`")

        # ── Build session context ───────────────────────────────
        if args.test_mode:
            # Test mode: make a trivial file change so there's something
            # to commit and push through the COMMITTING phase
            test_file = repo_path / "test_session_marker.txt"
            test_file.write_text(f"Session marker: {run_id}\n")

            ctx = SessionContext(
                name="E2E Crash Test Session",
                prompt="Add a test marker file (already done externally)",
                files=[],
                run_id=run_id,
                anchor_path=anchor_path,
                repo_path=repo_path,
                shutdown_event=shutdown_event,
                notify_fn=_test_notify,
                await_decision_fn=_test_auto_approve_delayed,
                aider_timeout=10.0,     # short for test
                verify_timeout=10.0,
                approval_timeout=10.0,
                git_timeout=30.0,
                push_timeout=30.0,
            )
        else:
            # Production mode: use Telegram HITL for approval workflow
            # (already instantiated above for initial notification)
            from orchestrator_lib.telegram_bridge import TelegramHITL
            telegram_hitl = TelegramHITL()

            # Async wrapper for Telegram notifications (SessionContext expects Awaitable)
            async def _telegram_notify(message: str) -> None:
                """Async wrapper for sync Telegram notifications."""
                telegram_hitl.send_notification(message)

            # Async wrapper for Telegram approval polling (SessionContext expects Awaitable)
            async def _telegram_decide(
                nonce: str, shutdown_event: asyncio.Event
            ) -> str:
                """Async wrapper for sync Telegram approval polling."""
                approval = telegram_hitl.wait_for_approval(
                    f"Approve session {run_id}?\nNonce: {nonce}\n"
                    f"Reply: yes/approve (or no/reject)"
                )
                return "APPROVED" if approval else "REJECTED"

            ctx = SessionContext(
                name="Production Session",
                prompt=session_prompt,
                files=task_data.get("files", []),
                run_id=run_id,
                anchor_path=anchor_path,
                repo_path=repo_path,
                shutdown_event=shutdown_event,
                notify_fn=_telegram_notify,
                await_decision_fn=_telegram_decide,
                aider_timeout=1800.0,
                verify_timeout=600.0,
                approval_timeout=3600.0,
                git_timeout=30.0,
                push_timeout=60.0,
            )

        # ── Run the DFA ─────────────────────────────────────────
        print(f"[DFA] Starting session", file=sys.stderr, flush=True)

        if args.test_mode:
            # In test mode, skip Aider entirely — just go through
            # the git stages so we hit COMMITTING
            state = await _run_test_session(ctx, clean_sha)
        else:
            state = await run_session_dfa(ctx)

        print(
            f"[DFA] Terminal state: {state.value}",
            file=sys.stderr, flush=True
        )

        if state == DFAState.S_SUCCESS:
            await ctx.notify_fn(f"✅ Session {run_id} complete. Commit pushed to GitHub.")

            # Clean up task file to prevent re-triggering on restart
            task_file_path = Path(args.task_file)
            if task_file_path.exists():
                try:
                    task_file_path.unlink()
                    print(f"[CLEANUP] Deleted task file: {args.task_file}", file=sys.stderr, flush=True)
                except Exception as e:
                    print(f"[CLEANUP] Warning: Could not delete task file: {e}", file=sys.stderr, flush=True)

            return 0
        elif state == DFAState.S_WARNING:
            # Also clean up on warning (partial success: commit succeeded, push failed)
            task_file_path = Path(args.task_file)
            if task_file_path.exists():
                try:
                    task_file_path.unlink()
                    print(f"[CLEANUP] Deleted task file: {args.task_file}", file=sys.stderr, flush=True)
                except Exception as e:
                    print(f"[CLEANUP] Warning: Could not delete task file: {e}", file=sys.stderr, flush=True)
            return 0  # commit succeeded, push failed — still "success"
        elif state == DFAState.S_RECOVERED:
            return 1
        else:
            return 2

    finally:
        singleton_lock.release()


async def _run_test_session(ctx: SessionContext, clean_sha: str) -> DFAState:
    """Simplified session for crash testing.

    Skips Aider and verification (those are already tested).
    Goes directly: PRISTINE → PROCESSING → PENDING → COMMITTING.
    This lets the crash test kill us during the git commit.
    """
    from orchestrator_lib.anchor_engine import advance_anchor_phase
    from orchestrator_lib.subprocess_sandbox import execute_git

    state = DFAState.S_PRISTINE
    exc_context = None

    try:
        # PROCESSING
        advance_anchor_phase(ctx.anchor_path, "PROCESSING", "PRISTINE")
        state = DFAState.S_PROCESSING
        await ctx.notify_fn(f"Phase: PROCESSING")

        # Skip Aider — the test file was already created externally

        # PENDING → auto-approve
        nonce = os.urandom(4).hex()
        advance_anchor_phase(
            ctx.anchor_path, "PENDING", "PROCESSING", nonce=nonce
        )
        state = DFAState.S_PENDING
        await ctx.notify_fn(f"Phase: PENDING")

        decision = await ctx.await_decision_fn(nonce, ctx.shutdown_event)
        advance_anchor_phase(
            ctx.anchor_path, "DECIDED", "PENDING", decision=decision
        )

        # COMMITTING
        advance_anchor_phase(ctx.anchor_path, "COMMITTING", "DECIDED")
        state = DFAState.S_COMMITTING
        await ctx.notify_fn(f"Phase: COMMITTING")

        # Small sleep so the test has time to read the anchor and kill us
        await asyncio.sleep(0.3)

        # git add
        add_result = await execute_git(
            ["add", "-A"],
            timeout=ctx.git_timeout,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )
        if add_result.rc != 0:
            raise SessionAbort(
                SessionAbortReason.STEP_FAIL,
                f"git add failed: {add_result.tail_stderr}"
            )

        # git commit — this is where the crash test kills us
        commit_result = await execute_git(
            ["commit", "-m", f"Session: {ctx.name} [test]"],
            timeout=ctx.git_timeout,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )

        if commit_result.rc != 0:
            if "nothing to commit" in commit_result.tail_stdout:
                state = DFAState.S_SUCCESS
            else:
                raise SessionAbort(
                    SessionAbortReason.STEP_FAIL,
                    f"git commit failed"
                )
        else:
            state = DFAState.S_SUCCESS
            await ctx.notify_fn(f"Phase: S_SUCCESS — committed")

    except SessionAbort as e:
        exc_context = e
        state = DFAState.S_RECOVERED
    except FatalStateError as e:
        exc_context = e
        state = DFAState.S_FATAL
    except Exception as e:
        exc_context = e
        state = DFAState.S_FATAL
    finally:
        from orchestrator_lib.run_session_dfa import converge_state
        try:
            state = await asyncio.shield(
                converge_state(state, clean_sha, exc_context, ctx)
            )
        except BaseException:
            if state not in (DFAState.S_SUCCESS, DFAState.S_WARNING):
                state = DFAState.S_FATAL

    return state


# ── CLI ────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="HITL CI/CD Orchestrator (DFA)"
    )
    parser.add_argument(
        "--repo-path", required=True,
        help="Path to the git repository"
    )
    parser.add_argument(
        "--anchor-path", required=True,
        help="Path to the durable state anchor JSON"
    )
    parser.add_argument(
        "--lock-path", required=True,
        help="Path to the singleton lock file"
    )
    parser.add_argument(
        "--run-id", required=True,
        help="Unique run identifier for process attribution"
    )
    parser.add_argument(
        "--test-mode", action="store_true",
        help="Auto-approve and skip Aider (for crash testing)"
    )
    parser.add_argument(
        "--recovery-only", action="store_true",
        help="Run boot recovery only, then exit (for crash test verification)"
    )
    parser.add_argument(
        "--task-file", required=True,
        help="Path to the JSON task manifest"
    )

    return parser.parse_args()


def cli() -> None:
    """Entry point for console script (orchestrator command)."""
    args = parse_args()
    exit_code = asyncio.run(main(args))
    raise SystemExit(exit_code)


if __name__ == "__main__":
    cli()
