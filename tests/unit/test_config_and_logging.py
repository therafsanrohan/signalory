"""Unit tests for application configuration and privacy-aware logging."""

import logging
from pathlib import Path

import pytest

from isp_diagnostic.app.config import AppSettings
from isp_diagnostic.app.logging import RedactingFilter, redact_public_ips


def test_app_settings_defaults() -> None:
    settings = AppSettings()
    assert settings.language == "en"
    assert len(settings.latency_targets) >= 2
    assert settings.ping_count == 10


@pytest.mark.parametrize(
    "kwargs",
    [
        {"language": "fr"},
        {"latency_targets": ("1.1.1.1",)},
        {"ping_count": 0},
        {"ping_timeout_seconds": 0.1},
        {"traceroute_max_hops": 100},
        {"history_retention_days": 0},
    ],
)
def test_app_settings_validation(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        AppSettings(**kwargs)  # type: ignore[arg-type]


def test_redact_public_ips_preserves_private_and_masks_public() -> None:
    sample = (
        "Gateway 192.168.1.1, loopback 127.0.0.1, "
        "RFC1918 10.0.0.5 and 172.16.5.4, public 203.0.113.42"
    )
    redacted = redact_public_ips(sample)
    assert "192.168.1.1" in redacted
    assert "127.0.0.1" in redacted
    assert "10.0.0.5" in redacted
    assert "172.16.5.4" in redacted
    assert "203.0.113.42" not in redacted
    assert "203.0.x.x" in redacted


def test_redacting_filter_masks_log_record() -> None:
    record = logging.LogRecord(
        name="isp_diagnostic",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="External IP observed: %s",
        args=("198.51.100.77",),
        exc_info=None,
    )
    assert RedactingFilter().filter(record) is True
    assert record.args == ("198.51.x.x",)


def test_configure_logging_falls_back_when_log_dir_is_regular_file(tmp_path: Path) -> None:
    import logging

    from isp_diagnostic.app.logging import configure_logging

    blocking_file = tmp_path / "logs"
    blocking_file.write_text("existing-file", encoding="utf-8")

    logger = logging.getLogger("isp_diagnostic")
    old_handlers = list(logger.handlers)
    logger.handlers.clear()
    try:
        configured = configure_logging(log_dir=blocking_file)
        configured.info("hello fallback")
        assert blocking_file.is_file()
        assert blocking_file.read_text(encoding="utf-8") == "existing-file"
        assert (tmp_path / "logs_dir" / "isp_diagnostic.log").is_file()
    finally:
        for h in list(logger.handlers):
            h.close()
        logger.handlers = old_handlers
