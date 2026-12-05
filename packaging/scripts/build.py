"""Reproducible cross-platform build, checksum, and manifest script."""

from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys


def _run(cmd: list[str], *, env: dict[str, str] | None = None) -> None:
    print(f"+ {' '.join(cmd)}")
    subprocess.run(cmd, check=True, env=env)  # noqa: S603


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65_536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    if sys.version_info < (3, 12):
        print("Error: Python 3.12+ is required.", file=sys.stderr)
        return 1

    repo_root = Path(__file__).resolve().parents[2]
    py = sys.executable

    _run([py, "-m", "ruff", "check", "src", "tests"])
    _run([py, "-m", "mypy", "src"])
    _run([py, "-m", "pytest", "-v"])
    build_env = os.environ.copy()
    pyi_cache = repo_root / "build" / ".pyinstaller_cache"
    pyi_cache.mkdir(parents=True, exist_ok=True)
    build_env["PYINSTALLER_CONFIG_DIR"] = str(pyi_cache)
    _run(
        [py, "-m", "PyInstaller", "--clean", "--noconfirm", str(repo_root / "signalory.spec")],
        env=build_env,
    )

    dist_dir = repo_root / "dist"
    if sys.platform == "darwin":
        artifact = dist_dir / "Signalory.app" / "Contents" / "MacOS" / "Signalory"
    elif sys.platform == "win32":
        artifact = dist_dir / "Signalory" / "Signalory.exe"
    else:
        artifact = dist_dir / "Signalory" / "Signalory"

    if not artifact.exists():
        print(f"Error: Expected artifact not found: {artifact}", file=sys.stderr)
        return 1

    checksum = _sha256_file(artifact)
    git_commit = "unknown"
    try:
        git_commit = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], text=True
        ).strip()
    except (OSError, subprocess.SubprocessError):
        pass

    manifest = {
        "app_name": "Signalory",
        "app_version": "0.1.0",
        "build_timestamp": datetime.now(UTC).isoformat(),
        "git_commit": git_commit,
        "platform": platform.system().lower(),
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
        "artifact": str(artifact.relative_to(dist_dir)),
        "sha256": checksum,
    }
    (dist_dir / "build-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (dist_dir / "SHA256SUMS.txt").write_text(
        f"{checksum}  {artifact.relative_to(dist_dir)}\n", encoding="utf-8"
    )
    print(f"Build succeeded: {artifact} (SHA-256: {checksum})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
