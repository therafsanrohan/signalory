"""Application entry point for ISP Diagnostic."""

import argparse
import json
import sys
from dataclasses import asdict

from isp_diagnostic import __app_name__, __version__
from isp_diagnostic.app.config import AppSettings
from isp_diagnostic.app.logging import configure_logging
from isp_diagnostic.platforms.base.detector import collect_environment_info


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="isp-diagnostic",
        description=f"{__app_name__} v{__version__}",
    )
    parser.add_argument(
        "--check-capabilities",
        action="store_true",
        help="Print detected platform and command capabilities as JSON and exit.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the ISP Diagnostic application."""
    args = _build_parser().parse_args(argv)
    settings = AppSettings()
    logger = configure_logging(settings.data_dir / "logs")
    env_info = collect_environment_info()

    logger.info(
        "Starting %s v%s on %s (%s)",
        __app_name__,
        __version__,
        env_info.platform.value,
        env_info.architecture,
    )

    if args.check_capabilities:
        payload = asdict(env_info)
        payload["platform"] = env_info.platform.value
        print(json.dumps(payload, indent=2))
        return 0

    try:
        from isp_diagnostic.ui.app import run_desktop_app
    except ImportError as exc:
        logger.error("PySide6 is unavailable: %s", exc)
        print(f"Error: PySide6 GUI runtime is unavailable ({exc}).", file=sys.stderr)
        return 1

    return run_desktop_app(settings=settings, environment=env_info, argv=argv)


if __name__ == "__main__":
    raise SystemExit(main())
