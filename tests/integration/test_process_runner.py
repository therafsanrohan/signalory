"""Integration tests for SafeProcessRunner."""

import sys
import threading
import time
from pathlib import Path

import psutil
import pytest

from isp_diagnostic.application.cancellation import ThreadSafeCancellationToken
from isp_diagnostic.domain.protocols import ProcessRunnerProtocol
from isp_diagnostic.infrastructure.process import SafeProcessRunner


def test_runner_implements_protocol() -> None:
    runner = SafeProcessRunner()
    assert isinstance(runner, ProcessRunnerProtocol)


def test_successful_execution_with_cwd_and_env(tmp_path: Path) -> None:
    runner = SafeProcessRunner()
    script = (
        "import os, pathlib, sys; "
        "print(pathlib.Path.cwd().resolve()); "
        "print(os.environ.get('TEST_VAR', ''))"
    )
    result = runner.execute(
        sys.executable,
        ["-c", script],
        timeout_seconds=5.0,
        cwd=tmp_path,
        env={"TEST_VAR": "signalory_ok", "PATH": ""},
    )
    assert result.exit_code == 0
    assert result.timed_out is False
    assert result.cancelled is False
    assert result.truncated is False
    assert result.error_message is None
    assert str(tmp_path.resolve()) in result.stdout
    assert "signalory_ok" in result.stdout
    assert result.duration_ms > 0


def test_nonzero_exit_code() -> None:
    runner = SafeProcessRunner()
    result = runner.run(
        [sys.executable, "-c", "import sys; sys.stderr.write('boom\\n'); sys.exit(42)"],
        timeout_seconds=5.0,
    )
    assert result.exit_code == 42
    assert result.timed_out is False
    assert result.cancelled is False
    assert "boom" in result.stderr


def test_timeout_termination() -> None:
    runner = SafeProcessRunner()
    result = runner.run(
        [sys.executable, "-c", "import time; time.sleep(10)"],
        timeout_seconds=0.25,
    )
    assert result.timed_out is True
    assert result.cancelled is False
    assert result.exit_code is None
    assert result.duration_ms < 3000.0


def test_output_truncation() -> None:
    runner = SafeProcessRunner()
    result = runner.run(
        [sys.executable, "-c", "print('A' * 5000)"],
        timeout_seconds=5.0,
        max_output_bytes=256,
    )
    assert result.exit_code == 0
    assert result.truncated is True
    assert len(result.stdout.encode("utf-8")) <= 256


def test_simultaneous_stdout_and_stderr_no_deadlock() -> None:
    runner = SafeProcessRunner()
    script = (
        "import sys; "
        "chunk = 'X' * 1024 + '\\n'; "
        "[ (sys.stdout.write(chunk), sys.stderr.write(chunk)) for _ in range(100) ]; "
        "sys.stdout.flush(); sys.stderr.flush()"
    )
    result = runner.run(
        [sys.executable, "-c", script],
        timeout_seconds=5.0,
        max_output_bytes=512_000,
    )
    assert result.exit_code == 0
    assert result.timed_out is False
    assert result.truncated is False
    assert len(result.stdout) >= 100 * 1024
    assert len(result.stderr) >= 100 * 1024


def test_pre_cancelled_token_does_not_spawn() -> None:
    runner = SafeProcessRunner()
    token = ThreadSafeCancellationToken()
    token.cancel()

    result = runner.run(
        [sys.executable, "-c", "print('should not run')"],
        timeout_seconds=5.0,
        cancel_token=token,
    )
    assert result.cancelled is True
    assert result.timed_out is False
    assert result.exit_code is None
    assert result.stdout == ""
    assert result.duration_ms == 0.0


def test_mid_execution_cancellation() -> None:
    runner = SafeProcessRunner()
    token = ThreadSafeCancellationToken()

    timer = threading.Timer(0.2, token.cancel)
    timer.start()
    try:
        result = runner.run(
            [sys.executable, "-c", "import time; time.sleep(10)"],
            timeout_seconds=10.0,
            cancel_token=token,
        )
    finally:
        timer.cancel()

    assert result.cancelled is True
    assert result.timed_out is False
    assert result.exit_code is None
    assert result.duration_ms < 3000.0


def test_child_process_tree_terminated_on_timeout(tmp_path: Path) -> None:
    runner = SafeProcessRunner()
    pid_file = tmp_path / "child.pid"
    script = (
        "import pathlib, subprocess, sys, time; "
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
        f"pathlib.Path({str(pid_file)!r}).write_text(str(p.pid), encoding='utf-8'); "
        "time.sleep(30)"
    )

    result = runner.run(
        [sys.executable, "-c", script],
        timeout_seconds=0.4,
    )
    assert result.timed_out is True
    assert pid_file.exists()
    child_pid = int(pid_file.read_text(encoding="utf-8").strip())

    # Allow brief OS reaping window, then assert the grandchild is gone.
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and psutil.pid_exists(child_pid):
        try:
            proc = psutil.Process(child_pid)
            if proc.status() == psutil.STATUS_ZOMBIE:
                break
        except psutil.NoSuchProcess:
            break
        time.sleep(0.05)

    alive = psutil.pid_exists(child_pid)
    if alive:
        try:
            alive = psutil.Process(child_pid).status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            alive = False
    assert alive is False


def test_nonexistent_executable_returns_structured_error() -> None:
    runner = SafeProcessRunner()
    result = runner.run(
        ["definitely_nonexistent_binary_xyz_987654"],
        timeout_seconds=2.0,
    )
    assert result.exit_code is None
    assert result.timed_out is False
    assert result.cancelled is False
    assert result.error_message is not None
    assert "definitely_nonexistent_binary_xyz_987654" in result.error_message


@pytest.mark.parametrize(
    ("args", "kwargs"),
    [
        ([], {"timeout_seconds": 1.0}),
        (["   "], {"timeout_seconds": 1.0}),
        (["echo", "bad\x00arg"], {"timeout_seconds": 1.0}),
        (["echo", "ok"], {"timeout_seconds": 0.0}),
        (["echo", "ok"], {"timeout_seconds": -1.0}),
        (["echo", "ok"], {"timeout_seconds": float("nan")}),
        (["echo", "ok"], {"timeout_seconds": 1.0, "max_output_bytes": -5}),
    ],
)
def test_invalid_inputs_raise_value_error(
    args: list[str],
    kwargs: dict[str, object],
) -> None:
    runner = SafeProcessRunner()
    with pytest.raises(ValueError):
        runner.run(args, **kwargs)  # type: ignore[arg-type]


def test_invalid_cwd_raises_value_error(tmp_path: Path) -> None:
    runner = SafeProcessRunner()
    missing_dir = tmp_path / "does_not_exist"
    with pytest.raises(ValueError):
        runner.run([sys.executable, "--version"], timeout_seconds=2.0, cwd=missing_dir)
