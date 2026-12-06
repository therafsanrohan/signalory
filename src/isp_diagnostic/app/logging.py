"""Structured application logging with privacy-aware IP redaction."""

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_PRIVATE_PREFIXES = ("10.", "127.", "192.168.", "169.254.")


def _is_private_or_loopback_ipv4(ip: str) -> bool:
    if ip.startswith(_PRIVATE_PREFIXES):
        return True
    parts = ip.split(".")
    if len(parts) == 4 and parts[0] == "172":
        try:
            second = int(parts[1])
            return 16 <= second <= 31
        except ValueError:
            return False
    return False


def redact_public_ips(text: str) -> str:
    """Mask non-private IPv4 addresses in log messages."""

    def _replace(match: re.Match[str]) -> str:
        ip = match.group(0)
        if _is_private_or_loopback_ipv4(ip):
            return ip
        octets = ip.split(".")
        return f"{octets[0]}.{octets[1]}.x.x"

    return _IPV4_RE.sub(_replace, text)


class RedactingFilter(logging.Filter):
    """Logging filter that masks public IPv4 addresses in log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_public_ips(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_public_ips(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_public_ips(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def configure_logging(
    log_dir: Path | None = None,
    *,
    level: int = logging.INFO,
) -> logging.Logger:
    """Configure application logger with optional rotating file handler."""
    logger = logging.getLogger("isp_diagnostic")
    logger.setLevel(level)
    logger.propagate = False

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )
    redactor = RedactingFilter()

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(redactor)
    logger.addHandler(stream_handler)

    if log_dir is not None:
        target_dir = log_dir
        try:
            if target_dir.exists() and not target_dir.is_dir():
                fallback_dir = target_dir.parent / f"{target_dir.name}_dir"
                logger.warning(
                    "Log path %s exists as a regular file; using %s instead.",
                    target_dir,
                    fallback_dir,
                )
                target_dir = fallback_dir
            target_dir.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                target_dir / "isp_diagnostic.log",
                maxBytes=1_048_576,
                backupCount=3,
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            file_handler.addFilter(redactor)
            logger.addHandler(file_handler)
        except OSError as exc:
            logger.warning("File logging unavailable (%s); using console logging only.", exc)

    return logger
