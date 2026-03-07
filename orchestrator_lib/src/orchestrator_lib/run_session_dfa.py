"""
run_session_dfa.py — Deterministic Finite Automaton session runner.

Single-return convergence funnel:
  S_PRISTINE → PROCESSING → PENDING → COMMITTING → S_SUCCESS
                                                  ↘ S_WARNING (push fail)
  Any failure → S_RECOVERED (rollback succeeded)
  Unrecoverable → S_FATAL (anchor preserved for forensics)

Every code path flows through converge_state() in a finally block.
No scattered returns. No undefined intermediate states.
"""

import asyncio
import enum
import os
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Callable, Awaitable

from .anchor_engine import (
    FatalStateError,
    RaceConditionSuppressed,
    AnchorInvariant,
    create_anchor,
    remove_anchor,
    read_anchor,
    advance_anchor_phase,
)
from .subprocess_sandbox import (
    PhaseResult,
    execute_sandboxed_phase,
    execute_git,
    execute_aider,
    execute_verification,
)
from .boot_recovery import (
    execute_strict_rollback_sync,
    _remove_attributed_locks,
)


# ── DFA States ─────────────────────────────────────────────────────

class DFAState(enum.Enum):
    S_PRISTINE  = "PRISTINE"
    S_PROCESSING = "PROCESSING"
    S_PENDING   = "PENDING"
    S_COMMITTING = "COMMITTING"
    S_SUCCESS   = "SUCCESS"
    S_WARNING   = "WARNING"      # commit ok, push failed
    S_RECOVERED = "RECOVERED"    # rollback succeeded
    S_FATAL     = "FATAL"        # unrecoverable, anchor preserved


# ── Abort Reasons ──────────────────────────────────────────────────

class SessionAbortReason(enum.Enum):
    REJECTED   = "REJECTED"
    TIMEOUT    = "TIMEOUT"
    SHUTDOWN   = "SHUTDOWN"
    STEP_FAIL  = "STEP_FAIL"


class SessionAbort(Exception):
    """Structured abort — drives convergence to S_RECOVERED."""
    def __init__(self, reason: SessionAbortReason, detail: str = ""):
        self.reason = reason
        self.detail = detail
        super().__init__(f"{reason.value}: {detail}")


# ── Session Context ────────────────────────────────────────────────

@dataclass
class SessionContext:
    name: str
    prompt: str
    files: list[str]
    run_id: str
    anchor_path: Path
    repo_path: Path
    shutdown_event: asyncio.Event
    notify_fn: Callable[[str], Awaitable[None]]
    await_decision_fn: Callable[[str, asyncio.Event], Awaitable[str]]
    aider_timeout: float = 1800.0
    verify_timeout: float = 600.0
    approval_timeout: float = 3600.0
    git_timeout: float = 30.0
    push_timeout: float = 60.0


# ── Convergence ────────────────────────────────────────────────────

async def converge_state(
    state: DFAState,
    clean_sha: Optional[str],
    exc_context: Optional[Exception],
    ctx: SessionContext,
) -> DFAState:
    """THE single convergence point. All paths end here.

    - S_SUCCESS/S_WARNING: remove anchor, best-effort push.
    - S_RECOVERED: rollback to clean_sha, remove anchor.
    - S_FATAL: preserve anchor for forensics.
    """
    if state in (DFAState.S_SUCCESS, DFAState.S_WARNING):
        # Commit succeeded — try push, then clean up
        try:
            push_result = await execute_git(
                ["push", "origin", "HEAD"],
                timeout=ctx.push_timeout,
                shutdown_event=ctx.shutdown_event,
                run_id=ctx.run_id,
                anchor_path=ctx.anchor_path,
                repo_path=ctx.repo_path,
            )
            if push_result.rc != 0:
                state = DFAState.S_WARNING
                await ctx.notify_fn(
                    f"⚠️ Committed but push failed.\n"
                    f"```{push_result.tail_stderr[-300:]}```\n"
                    f"Run `git push` manually."
                )
            else:
                await ctx.notify_fn("📤 Pushed to GitHub.")
        except Exception:
            state = DFAState.S_WARNING

        remove_anchor(ctx.anchor_path)
        return state

    elif state == DFAState.S_RECOVERED:
        if clean_sha is None:
            await ctx.notify_fn(
                f"🚨 S_RECOVERED but no clean_sha. Escalating to S_FATAL."
            )
            return DFAState.S_FATAL

        # Remove any stale git locks
        _remove_attributed_locks(ctx.repo_path, ctx.anchor_path)

        # Strict rollback (preserves .env, venv/)
        success = await asyncio.to_thread(
            execute_strict_rollback_sync, ctx.repo_path, clean_sha
        )
        if success:
            remove_anchor(ctx.anchor_path)
            reason = ""
            if exc_context and isinstance(exc_context, SessionAbort):
                reason = f"\nReason: {exc_context.reason.value}"
                if exc_context.detail:
                    reason += f" — {exc_context.detail}"
            await ctx.notify_fn(
                f"🔄 Rolled back to `{clean_sha[:8]}`.{reason}"
            )
            return DFAState.S_RECOVERED
        else:
            await ctx.notify_fn(
                f"🚨 ROLLBACK FAILED. Manual intervention required.\n"
                f"SHA: `{clean_sha}`. Anchor preserved at {ctx.anchor_path}"
            )
            return DFAState.S_FATAL

    elif state == DFAState.S_FATAL:
        detail = str(exc_context) if exc_context else "Unknown"
        await ctx.notify_fn(
            f"💀 FATAL: {detail}\n"
            f"Anchor preserved at {ctx.anchor_path} for forensic analysis."
        )
        return DFAState.S_FATAL

    return state


# ── Core DFA ───────────────────────────────────────────────────────

async def run_session_dfa(ctx: SessionContext) -> DFAState:
    """The absolute single-return convergence funnel.

    Every code path flows through finally → converge_state().
    No early returns. No scattered rollback calls.
    """
    state = DFAState.S_PRISTINE
    clean_sha: Optional[str] = None
    exc_context: Optional[Exception] = None

    try:
        # ── S_PRISTINE: capture SHA, create anchor ──────────────
        sha_result = await execute_git(
            ["rev-parse", "HEAD"],
            timeout=ctx.git_timeout,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )
        if sha_result.rc != 0 or len(sha_result.tail_stdout.strip()) != 40:
            raise FatalStateError(
                f"Failed to capture SHA: {sha_result.tail_stderr}"
            )
        clean_sha = sha_result.tail_stdout.strip()

        await ctx.notify_fn(
            f"🚀 *{ctx.name}* starting...\nBase SHA: `{clean_sha[:8]}`"
        )

        # ── PROCESSING: Aider + verification ────────────────────
        advance_anchor_phase(ctx.anchor_path, "PROCESSING", "PRISTINE")
        state = DFAState.S_PROCESSING

        if ctx.shutdown_event.is_set():
            raise SessionAbort(SessionAbortReason.SHUTDOWN, "Before Aider")

        aider_result = await execute_aider(
            prompt=ctx.prompt,
            files=ctx.files,
            timeout=ctx.aider_timeout,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )

        if aider_result.shutdown_requested:
            raise SessionAbort(SessionAbortReason.SHUTDOWN, "During Aider")
        if aider_result.timed_out:
            raise SessionAbort(SessionAbortReason.TIMEOUT, "Aider timed out")
        if aider_result.rc != 0:
            raise SessionAbort(
                SessionAbortReason.STEP_FAIL,
                f"Aider exit {aider_result.rc}"
            )

        # Verification suite — stop on first failure
        verify_results = await execute_verification(
            commands=[
                ["mkdir", "-p", "logs"],
                [sys.executable, "-m", "pytest",
                 "tests/test_ucoa_coverage.py", "--integration", "-q"],
                ["bash", "-c", "echo '' > logs/pipeline_flags.jsonl"],
                [sys.executable, "batch_stress_test.py"],
                [sys.executable, "data/stress_test/triage_flags.py"],
            ],
            timeout_per_cmd=ctx.verify_timeout,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
            stop_on_failure=True,
        )

        # Check if any verification step was killed or failed
        for vr in verify_results:
            if vr.shutdown_requested:
                raise SessionAbort(
                    SessionAbortReason.SHUTDOWN, "During verification"
                )

        # ── PENDING: await human decision ───────────────────────
        nonce = os.urandom(4).hex()
        advance_anchor_phase(
            ctx.anchor_path, "PENDING", "PROCESSING", nonce=nonce
        )
        state = DFAState.S_PENDING

        # Build summary for notification
        verify_summary = "\n".join(
            f"{'✅' if r.rc == 0 else '❌'} {' '.join(r.tail_stdout.split()[:5])}"
            for r in verify_results
        )
        await ctx.notify_fn(
            f"*{ctx.name}*\n\n"
            f"Tests:\n{verify_summary}\n\n"
            f"/approve or /reject [notes]"
        )

        decision = await ctx.await_decision_fn(nonce, ctx.shutdown_event)

        advance_anchor_phase(
            ctx.anchor_path, "DECIDED", "PENDING", decision=decision
        )

        if not decision.startswith("APPROVED"):
            notes = decision.replace("REJECTED: ", "")
            raise SessionAbort(SessionAbortReason.REJECTED, notes)

        # ── COMMITTING ──────────────────────────────────────────
        advance_anchor_phase(ctx.anchor_path, "COMMITTING", "DECIDED")
        state = DFAState.S_COMMITTING

        # git add -A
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

        # git commit
        commit_result = await execute_git(
            ["commit", "-m", f"Session: {ctx.name} [approved]"],
            timeout=ctx.git_timeout,
            shutdown_event=ctx.shutdown_event,
            run_id=ctx.run_id,
            anchor_path=ctx.anchor_path,
            repo_path=ctx.repo_path,
        )

        if commit_result.rc != 0:
            if "nothing to commit" in commit_result.tail_stdout:
                await ctx.notify_fn(
                    f"✅ *{ctx.name}* approved (no changes needed)."
                )
                state = DFAState.S_SUCCESS
            else:
                raise SessionAbort(
                    SessionAbortReason.STEP_FAIL,
                    f"git commit failed: {commit_result.tail_stderr}"
                )
        else:
            await ctx.notify_fn(f"✅ *{ctx.name}* committed.")
            state = DFAState.S_SUCCESS

    except SessionAbort as e:
        exc_context = e
        state = DFAState.S_RECOVERED

    except FatalStateError as e:
        exc_context = e
        state = DFAState.S_FATAL

    except asyncio.CancelledError:
        exc_context = SessionAbort(SessionAbortReason.SHUTDOWN, "Cancelled")
        state = DFAState.S_RECOVERED
        # Don't re-raise until after convergence

    except Exception as e:
        exc_context = e
        state = DFAState.S_FATAL

    finally:
        # THE CONVERGENCE POINT — shielded from interruption
        try:
            state = await asyncio.shield(
                converge_state(state, clean_sha, exc_context, ctx)
            )
        except BaseException:
            # Even shield failed — absolute last resort
            if state not in (DFAState.S_SUCCESS, DFAState.S_WARNING):
                state = DFAState.S_FATAL

    return state
