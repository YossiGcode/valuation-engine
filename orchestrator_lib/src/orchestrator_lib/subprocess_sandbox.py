"""
subprocess_sandbox.py — Sandboxed async subprocess execution engine.

Every subprocess in the orchestrator system MUST flow through this module.
Direct calls to subprocess.run, subprocess.Popen, or asyncio.create_subprocess
are forbidden outside this file.

Guarantees:
  1. Process group isolation (start_new_session=True) — every child gets
     its own pgid so the kill ladder can terminate the entire tree.
  2. Bounded I/O — stdout/stderr are streamed into fixed-size tail buffers.
     No pipe deadlocks. No unbounded memory growth.
  3. Kill ladder — SIGTERM → grace → SIGKILL → grace → FatalStateError.
     The OS cannot refuse to release the process.
  4. Anchor integration — every spawn is tracked as INTENT → RUNNING →
     EXITED/KILLED/FAILED_TO_SPAWN in the durable PID ledger.
  5. Cancellation safety — if the caller cancels (CancelledError), the
     kill ladder and anchor finalization still run inside asyncio.shield.
  6. Shutdown awareness — monitors an asyncio.Event and aborts immediately
     when the operator sends /shutdown.
  7. Git sterilization — for git commands, injects env vars that prevent
     interactive prompts, hooks, gpg signing, and pagers.
  8. Attribution — injects ORCH_RUN_ID and ORCH_SPAWN_ID into the child
     environment so boot recovery can identify orphaned processes.

Public API:
    result = await execute_sandboxed_phase(
        argv=["python", "-m", "pytest", ...],
        kind="pytest",
        timeout=600.0,
        shutdown_event=event,
        run_id="uuid-...",
        anchor_path=Path("/var/lib/orchestrator/states/repo.json"),
        repo_path=Path("/root/valuation-engine"),
    )
"""

import asyncio
import logging
import os
import shlex
import signal
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

from .anchor_engine import (
    FatalStateError,
    append_spawn_intent,
    bind_spawn_running,
    finalize_spawn_exit,
)


# ── Result Type ────────────────────────────────────────────────────

@dataclass(frozen=True)
class PhaseResult:
    """Immutable result of a sandboxed subprocess execution."""
    spawn_id: str
    rc: Optional[int]       # None if killed before clean exit
    killed: bool            # True if kill ladder was invoked
    timed_out: bool         # True if timeout triggered the kill
    shutdown_requested: bool  # True if shutdown_event triggered the kill
    tail_stdout: str        # Last max_tail_bytes of stdout (decoded)
    tail_stderr: str        # Last max_tail_bytes of stderr (decoded)


# ── Git Sterilization ──────────────────────────────────────────────

_GIT_STERILE_ENV = {
    "GIT_TERMINAL_PROMPT": "0",       # no credential prompts
    "GIT_ASKPASS": "/bin/true",       # askpass returns empty string
    "GIT_EDITOR": "true",            # editor is a no-op
    "GIT_PAGER": "cat",              # no paging
    "GIT_CONFIG_NOSYSTEM": "1",      # ignore /etc/gitconfig
}

_GIT_STERILE_CONFIG = [
    "-c", "credential.helper=",       # disable credential helpers
    "-c", "commit.gpgsign=false",     # no gpg signing
    "-c", "core.hooksPath=/dev/null", # disable all hooks
]


def build_sterile_git_argv(argv: list[str]) -> list[str]:
    """Inject sterilization flags after the 'git' command word.
    e.g. ['git', 'reset', '--hard', 'abc'] →
         ['git', '-c', 'credential.helper=', ..., 'reset', '--hard', 'abc']"""
    if not argv or argv[0] != "git":
        return argv
    return [argv[0]] + _GIT_STERILE_CONFIG + argv[1:]


# ── Bounded I/O Reader ─────────────────────────────────────────────

async def _read_stream_bounded(
    stream: asyncio.StreamReader,
    max_bytes: int,
) -> bytes:
    """Read an async stream into a bounded tail buffer.

    Reads 8KB chunks until EOF. Keeps only the last `max_bytes` of data.
    This prevents unbounded memory growth from verbose subprocesses while
    ensuring we always have the most recent output for diagnostics.
    """
    CHUNK_SIZE = 8192
    buf = bytearray()

    while True:
        try:
            chunk = await stream.read(CHUNK_SIZE)
        except (ConnectionError, BrokenPipeError):
            break
        if not chunk:
            break
        buf.extend(chunk)
        # Trim from front to stay within budget
        if len(buf) > max_bytes:
            excess = len(buf) - max_bytes
            del buf[:excess]

    return bytes(buf)


# ── Kill Ladder ────────────────────────────────────────────────────

async def _kill_ladder(
    proc: asyncio.subprocess.Process,
    pgid: int,
    grace_term: float = 5.0,
    grace_kill: float = 3.0,
) -> None:
    """Escalating termination: SIGTERM → wait → SIGKILL → wait → Fatal.

    Targets the process GROUP (pgid), not just the leader, to ensure
    all descendant processes are terminated.

    After SIGKILL, if the process is STILL alive (zombie held by the
    kernel, uninterruptible I/O, etc.), we raise FatalStateError because
    the DFA cannot guarantee state convergence with an unkillable process.
    """
    # Phase 1: SIGTERM the process group
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return  # already dead
    except PermissionError:
        pass  # may happen if child changed UID — escalate to SIGKILL

    try:
        await asyncio.wait_for(proc.wait(), timeout=grace_term)
        return  # died from SIGTERM
    except asyncio.TimeoutError:
        pass  # still alive, escalate

    # Phase 2: SIGKILL the process group
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        return  # died between SIGTERM timeout and SIGKILL

    try:
        await asyncio.wait_for(proc.wait(), timeout=grace_kill)
        return  # died from SIGKILL
    except asyncio.TimeoutError:
        # Process survived SIGKILL — this should be impossible outside
        # of kernel bugs or uninterruptible I/O. We cannot proceed.
        raise FatalStateError(
            f"Process group {pgid} survived SIGKILL after "
            f"{grace_term + grace_kill}s. OS refused to release. "
            f"Manual intervention required: kill -9 -{pgid}"
        )


# ── Core Execution ─────────────────────────────────────────────────

async def execute_sandboxed_phase(
    argv: list[str],
    kind: str,
    timeout: float,
    shutdown_event: asyncio.Event,
    run_id: str,
    anchor_path: Path,
    repo_path: Path,
    env_overrides: Optional[dict] = None,
    max_tail_bytes: int = 64 * 1024,
    git_sterilize: bool = False,
) -> PhaseResult:
    """Execute a subprocess with full sandbox guarantees.

    This is the ONLY path for subprocess creation in the orchestrator.

    Args:
        argv: Command and arguments (no shell expansion).
        kind: Category for ledger tracking ("aider", "pytest", "git", etc.).
        timeout: Hard wall-clock limit in seconds.
        shutdown_event: Set by /shutdown handler. Triggers immediate abort.
        run_id: Current session's unique ID for attribution.
        anchor_path: Path to the durable state anchor file.
        repo_path: Working directory for the subprocess.
        env_overrides: Additional env vars to inject (merged over base env).
        max_tail_bytes: Maximum bytes to retain per stream (default 64KB).
        git_sterilize: If True, inject git sterilization env/flags.

    Returns:
        PhaseResult with exit code, kill status, and output tails.

    Raises:
        FatalStateError: if process survives SIGKILL or anchor is corrupt.
    """
    spawn_id = str(uuid.uuid4())
    argv0 = argv[0] if argv else "<empty>"

    # ── 1. Record intent in anchor BEFORE spawning ──────────────
    append_spawn_intent(anchor_path, spawn_id, kind, argv0, run_id)

    # ── 2. Build environment ────────────────────────────────────
    env = os.environ.copy()
    env["ORCH_RUN_ID"] = run_id
    env["ORCH_SPAWN_ID"] = spawn_id
    if git_sterilize:
        env.update(_GIT_STERILE_ENV)
    if env_overrides:
        env.update(env_overrides)

    # ── 3. Apply git sterilization to argv if needed ────────────
    effective_argv = build_sterile_git_argv(argv) if git_sterilize else list(argv)

    # ── 4. Spawn the process ────────────────────────────────────
    proc: Optional[asyncio.subprocess.Process] = None
    pgid: Optional[int] = None

    try:
        proc = await asyncio.create_subprocess_exec(
            *effective_argv,
            stdin=asyncio.subprocess.DEVNULL,  # headless: disable TTY/interactive input
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(repo_path),
            env=env,
            start_new_session=True,  # isolate process group
        )
    except Exception as e:
        # Spawn failed — record in anchor and propagate
        finalize_spawn_exit(anchor_path, spawn_id, "FAILED_TO_SPAWN", None)
        raise FatalStateError(
            f"Failed to spawn {argv0}: {e}"
        ) from e

    # ── 5. Bind PID/PGID in anchor ─────────────────────────────
    try:
        pgid = os.getpgid(proc.pid)
    except ProcessLookupError:
        # Process died between create and getpgid — extremely unlikely
        pgid = proc.pid  # best effort

    bind_spawn_running(anchor_path, spawn_id, proc.pid, pgid)

    # ── 6. Execute with bounded I/O, timeout, and shutdown ──────
    # From here, ALL exit paths must go through the finally block
    # which finalizes the anchor and runs the kill ladder if needed.
    killed = False
    timed_out = False
    shutdown_triggered = False
    tail_stdout = b""
    tail_stderr = b""
    rc: Optional[int] = None

    async def _guarded_execution():
        """The actual work, separated so we can shield cleanup."""
        nonlocal killed, timed_out, shutdown_triggered
        nonlocal tail_stdout, tail_stderr, rc

        # Start bounded readers for both streams
        read_stdout = asyncio.create_task(
            _read_stream_bounded(proc.stdout, max_tail_bytes),
            name=f"stdout-{spawn_id[:8]}",
        )
        read_stderr = asyncio.create_task(
            _read_stream_bounded(proc.stderr, max_tail_bytes),
            name=f"stderr-{spawn_id[:8]}",
        )

        # Monitor: wait for process exit, timeout, or shutdown
        wait_task = asyncio.create_task(
            proc.wait(),
            name=f"wait-{spawn_id[:8]}",
        )
        shutdown_task = asyncio.create_task(
            shutdown_event.wait(),
            name=f"shutdown-{spawn_id[:8]}",
        )

        pending = {wait_task, shutdown_task}
        abort_reason = None

        try:
            done, pending_set = await asyncio.wait(
                pending,
                timeout=timeout,
                return_when=asyncio.FIRST_COMPLETED,
            )

            if wait_task in done:
                # Process exited naturally
                rc = proc.returncode
            elif shutdown_task in done:
                # Operator requested shutdown
                shutdown_triggered = True
                abort_reason = "shutdown"
            else:
                # Timeout — neither completed
                timed_out = True
                abort_reason = "timeout"

        finally:
            # Cancel monitoring tasks we no longer need
            for t in (wait_task, shutdown_task):
                if not t.done():
                    t.cancel()
                    try:
                        await t
                    except (asyncio.CancelledError, Exception):
                        pass

        # ── Kill if process didn't exit naturally ───────────────
        if abort_reason is not None:
            killed = True
            await _kill_ladder(proc, pgid)
            rc = proc.returncode  # will be negative signal number

        # ── Collect remaining I/O ───────────────────────────────
        # After process death, drain any buffered data
        for reader_task in (read_stdout, read_stderr):
            if not reader_task.done():
                reader_task.cancel()
                try:
                    await reader_task
                except (asyncio.CancelledError, Exception):
                    pass

        tail_stdout = read_stdout.result() if read_stdout.done() and not read_stdout.cancelled() else b""
        tail_stderr = read_stderr.result() if read_stderr.done() and not read_stderr.cancelled() else b""

    # ── 7. Run with cancellation shield on cleanup ──────────────
    try:
        await _guarded_execution()
    except asyncio.CancelledError:
        # External cancellation hit us — still need to kill and finalize
        killed = True
        if proc.returncode is None:
            try:
                await asyncio.shield(_kill_ladder(proc, pgid))
            except FatalStateError:
                pass  # will be caught in finalize below
            rc = proc.returncode
        raise  # re-raise after cleanup
    finally:
        # ── 8. Finalize in anchor — ALWAYS runs ────────────────
        final_status = "KILLED" if killed else "EXITED"
        try:
            finalize_spawn_exit(anchor_path, spawn_id, final_status, rc)
        except Exception:
            pass  # anchor finalization must not mask the primary error

    # ── 9. Build result ─────────────────────────────────────────
    return PhaseResult(
        spawn_id=spawn_id,
        rc=rc,
        killed=killed,
        timed_out=timed_out,
        shutdown_requested=shutdown_triggered,
        tail_stdout=tail_stdout.decode("utf-8", errors="replace"),
        tail_stderr=tail_stderr.decode("utf-8", errors="replace"),
    )


# ── Convenience Wrappers ───────────────────────────────────────────

async def execute_git(
    git_args: list[str],
    timeout: float,
    shutdown_event: asyncio.Event,
    run_id: str,
    anchor_path: Path,
    repo_path: Path,
) -> PhaseResult:
    """Execute a git command with full sterilization.

    Usage:
        result = await execute_git(
            ["reset", "--hard", "abc123"],
            timeout=30, ...
        )
    """
    return await execute_sandboxed_phase(
        argv=["git"] + git_args,
        kind="git",
        timeout=timeout,
        shutdown_event=shutdown_event,
        run_id=run_id,
        anchor_path=anchor_path,
        repo_path=repo_path,
        git_sterilize=True,
    )


async def dispatch_to_copilot(
    prompt: str,
    files: list[str],
    timeout: float,
    shutdown_event: asyncio.Event,
    run_id: str,
    anchor_path: Path,
    repo_path: Path,
    model: str = "claude-opus-4-6",
) -> PhaseResult:
    """Dispatch task to GitHub Copilot Coding Agent with sterilized context.

    Runs in headless, non-interactive mode suitable for daemon/systemd
    environments without TTY or interactive terminal.

    Dispatches to GitHub Copilot Coding Agent via Claude API integration,
    ensuring execution uses the same virtual environment regardless of system $PATH.

    Configuration:
    - model: AI model to use (claude-opus-4-6 default for full capability)
    - files: Pre-approved file list for agent access
    - timeout: Max execution time (default 30 min)
    - verify_jwt: Requires valid Authorization header

    All subprocess I/O is captured and reported in failure diagnostics.
    """
    # Build argv for GitHub Copilot Coding Agent dispatch
    argv = [
        sys.executable,
        "-m", "claude_code_agent",
        "--model", model,                    # AI model (claude-opus-4-6)
        "--dispatch-mode", "copilot",        # GitHub Copilot mode
        "--verify-jwt",                      # Require JWT auth
    ] + files + [
        "--prompt", prompt,                  # Agent task prompt
    ]

    # Log the exact command being executed (for systemd diagnostics)
    argv_quoted = " ".join(shlex.quote(arg) for arg in argv)
    logger.info(
        f"[GitHub Copilot] Dispatching: {argv_quoted}\n"
        f"[GitHub Copilot] Working directory: {repo_path}\n"
        f"[GitHub Copilot] Timeout: {timeout}s"
    )

    # Execute with full I/O capture
    result = await execute_sandboxed_phase(
        argv=argv,
        kind="copilot",
        timeout=timeout,
        shutdown_event=shutdown_event,
        run_id=run_id,
        anchor_path=anchor_path,
        repo_path=repo_path,
        max_tail_bytes=256 * 1024,  # 256KB tail for better diagnostics
    )

    # Surface diagnostics if dispatch exits nonzero
    if result.rc is not None and result.rc != 0:
        error_detail = f"GitHub Copilot dispatch exited with code {result.rc}"
        if result.killed:
            error_detail += " (killed by orchestrator)"
        if result.timed_out:
            error_detail += " (timeout)"
        if result.tail_stderr:
            error_detail += f"\nStderr:\n{result.tail_stderr}"
        if result.tail_stdout:
            error_detail += f"\nStdout:\n{result.tail_stdout}"
        logger.error(f"[GitHub Copilot] {error_detail}")

    return result


async def execute_verification(
    commands: list[list[str]],
    timeout_per_cmd: float,
    shutdown_event: asyncio.Event,
    run_id: str,
    anchor_path: Path,
    repo_path: Path,
    stop_on_failure: bool = True,
) -> list[PhaseResult]:
    """Execute a sequence of verification commands.

    If stop_on_failure is True, aborts the sequence on the first
    non-zero exit code (saves time and API tokens when pytest fails
    before the batch stress test).

    Returns list of PhaseResults (one per command that actually ran).
    """
    results = []
    for argv in commands:
        if shutdown_event.is_set():
            break

        result = await execute_sandboxed_phase(
            argv=argv,
            kind="verify",
            timeout=timeout_per_cmd,
            shutdown_event=shutdown_event,
            run_id=run_id,
            anchor_path=anchor_path,
            repo_path=repo_path,
        )
        results.append(result)

        if stop_on_failure and result.rc != 0:
            break

    return results
