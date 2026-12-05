"""Cross-platform, bounded, cancellable subprocess runner."""

import math
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import IO

from isp_diagnostic.domain.protocols import (
    CancellationToken,
    ProcessExecutionResult,
)

_POLL_INTERVAL_SECONDS = 0.02
_TERM_GRACE_SECONDS = 0.5
_READ_CHUNK_BYTES = 4096


class _BoundedOutputBuffer:
    """Thread-safe shared byte budget for stdout and stderr capture."""

    def __init__(self, max_bytes: int) -> None:
        self._max_bytes = max_bytes
        self._remaining = max_bytes
        self._lock = threading.Lock()
        self.truncated = False

    def append(self, target: bytearray, chunk: bytes) -> None:
        """Append up to the remaining byte budget; mark truncated if exceeded."""
        if not chunk:
            return
        with self._lock:
            if self._remaining <= 0:
                self.truncated = True
                return
            if len(chunk) > self._remaining:
                target.extend(chunk[: self._remaining])
                self._remaining = 0
                self.truncated = True
            else:
                target.extend(chunk)
                self._remaining -= len(chunk)


def _drain_stream(
    stream: IO[bytes] | None,
    target: bytearray,
    budget: _BoundedOutputBuffer,
) -> None:
    """Read a binary pipe until EOF, storing up to the shared byte budget."""
    if stream is None:
        return
    try:
        while True:
            chunk = stream.read(_READ_CHUNK_BYTES)
            if not chunk:
                break
            budget.append(target, chunk)
    except (OSError, ValueError):
        # Pipe closed during teardown/termination.
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


def _validate_args(args: Sequence[str]) -> list[str]:
    """Validate command argument list for safe `shell=False` execution."""
    if not args:
        raise ValueError("Command argument list must not be empty.")
    validated: list[str] = []
    for index, item in enumerate(args):
        if not isinstance(item, str):
            raise ValueError(f"Command argument at index {index} must be a str.")
        if "\x00" in item:
            raise ValueError(f"Command argument at index {index} contains a null byte.")
        if index == 0 and not item.strip():
            raise ValueError("Executable name must not be empty or whitespace.")
        validated.append(item)
    return validated


def _validate_cwd(cwd: Path | str | None) -> str | None:
    """Validate optional working directory."""
    if cwd is None:
        return None
    path = Path(cwd)
    if not path.exists() or not path.is_dir():
        raise ValueError(f"Working directory does not exist or is not a directory: {path}")
    return str(path)


def _terminate_process_tree(proc: subprocess.Popen[bytes]) -> None:
    """Terminate a process and its descendants cross-platform without elevation."""
    if proc.poll() is not None:
        return

    if sys.platform == "win32":
        taskkill = shutil.which("taskkill")
        if taskkill is not None:
            try:
                subprocess.run(  # noqa: S603
                    [taskkill, "/F", "/T", "/PID", str(proc.pid)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5.0,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                pass
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            pass
        return

    # POSIX (macOS / Linux): process was started in its own session/process group.
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.terminate()
        except OSError:
            pass

    try:
        proc.wait(timeout=_TERM_GRACE_SECONDS)
        return
    except subprocess.TimeoutExpired:
        pass

    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except OSError:
            pass

    try:
        proc.wait(timeout=1.0)
    except subprocess.TimeoutExpired:
        pass


class SafeProcessRunner:
    """Cross-platform subprocess runner with timeouts, bounded output, and cancellation."""

    def execute(
        self,
        executable: str,
        args: Sequence[str] = (),
        *,
        timeout_seconds: float,
        max_output_bytes: int = 1_048_576,
        cancel_token: CancellationToken | None = None,
        cwd: Path | str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> ProcessExecutionResult:
        """Execute `executable` with separate `args` using `shell=False`."""
        return self.run(
            [executable, *args],
            timeout_seconds=timeout_seconds,
            max_output_bytes=max_output_bytes,
            cancel_token=cancel_token,
            cwd=cwd,
            env=env,
        )

    def run(
        self,
        args: Sequence[str],
        *,
        timeout_seconds: float,
        max_output_bytes: int = 1_048_576,
        cancel_token: CancellationToken | None = None,
        cwd: Path | str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> ProcessExecutionResult:
        """Execute a command argument array safely and return bounded output."""
        validated_args = _validate_args(args)
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a finite positive number.")
        if max_output_bytes < 0:
            raise ValueError("max_output_bytes must be non-negative.")

        validated_cwd = _validate_cwd(cwd)
        resolved_env = dict(env) if env is not None else os.environ.copy()
        command_tuple = tuple(validated_args)

        if cancel_token is not None and cancel_token.is_cancelled():
            return ProcessExecutionResult(
                command=command_tuple,
                exit_code=None,
                stdout="",
                stderr="",
                cancelled=True,
                duration_ms=0.0,
            )

        creationflags: int = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if sys.platform == "win32" else 0
        )
        start_new_session = sys.platform != "win32"

        start_time = time.monotonic()
        try:
            proc: subprocess.Popen[bytes] = subprocess.Popen(  # noqa: S603
                validated_args,
                shell=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=validated_cwd,
                env=resolved_env,
                creationflags=creationflags,
                start_new_session=start_new_session,
            )
        except OSError as exc:
            duration_ms = (time.monotonic() - start_time) * 1000.0
            return ProcessExecutionResult(
                command=command_tuple,
                exit_code=None,
                stdout="",
                stderr="",
                duration_ms=duration_ms,
                error_message=f"Failed to launch '{validated_args[0]}': {exc}",
            )

        stdout_buf = bytearray()
        stderr_buf = bytearray()
        budget = _BoundedOutputBuffer(max_output_bytes)

        stdout_thread = threading.Thread(
            target=_drain_stream,
            args=(proc.stdout, stdout_buf, budget),
            daemon=True,
        )
        stderr_thread = threading.Thread(
            target=_drain_stream,
            args=(proc.stderr, stderr_buf, budget),
            daemon=True,
        )
        stdout_thread.start()
        stderr_thread.start()

        timed_out = False
        cancelled = False
        deadline = start_time + timeout_seconds

        try:
            while proc.poll() is None:
                if cancel_token is not None and cancel_token.is_cancelled():
                    cancelled = True
                    _terminate_process_tree(proc)
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    _terminate_process_tree(proc)
                    break
                time.sleep(_POLL_INTERVAL_SECONDS)
        finally:
            if proc.poll() is None:
                _terminate_process_tree(proc)
            stdout_thread.join(timeout=1.0)
            stderr_thread.join(timeout=1.0)

        duration_ms = (time.monotonic() - start_time) * 1000.0
        exit_code = None if (timed_out or cancelled) else proc.returncode

        return ProcessExecutionResult(
            command=command_tuple,
            exit_code=exit_code,
            stdout=stdout_buf.decode("utf-8", errors="replace"),
            stderr=stderr_buf.decode("utf-8", errors="replace"),
            timed_out=timed_out,
            cancelled=cancelled,
            truncated=budget.truncated,
            duration_ms=duration_ms,
        )
