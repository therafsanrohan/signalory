"""Unit tests for platform detection, capability probing, and command builders."""

import pytest

from isp_diagnostic.domain.models.enums import PlatformType
from isp_diagnostic.platforms.base.capabilities import (
    probe_command_capability,
    validate_target,
)
from isp_diagnostic.platforms.base.detector import detect_platform, get_platform_adapter
from isp_diagnostic.platforms.macos.adapter import MacOSPlatformAdapter
from isp_diagnostic.platforms.windows.adapter import WindowsPlatformAdapter


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Darwin", PlatformType.MACOS),
        ("Windows", PlatformType.WINDOWS),
        ("Linux", PlatformType.LINUX),
        ("FreeBSD", PlatformType.UNKNOWN),
    ],
)
def test_detect_platform(raw: str, expected: PlatformType) -> None:
    assert detect_platform(raw) == expected


def test_get_platform_adapter() -> None:
    assert isinstance(get_platform_adapter(PlatformType.MACOS), MacOSPlatformAdapter)
    assert isinstance(get_platform_adapter(PlatformType.WINDOWS), WindowsPlatformAdapter)
    with pytest.raises(NotImplementedError):
        get_platform_adapter(PlatformType.LINUX)


@pytest.mark.parametrize(
    "valid",
    ["1.1.1.1", "2606:4700:4700::1111", "example.com", "dns.google"],
)
def test_validate_target_accepts_valid(valid: str) -> None:
    assert validate_target(valid) == valid


@pytest.mark.parametrize(
    "invalid",
    [
        "",
        "   ",
        "-c",
        "1.1.1.1; rm -rf /",
        "example.com && whoami",
        "bad host",
        "a" * 260,
    ],
)
def test_validate_target_rejects_unsafe(invalid: str) -> None:
    with pytest.raises(ValueError):
        validate_target(invalid)


def test_macos_command_builders() -> None:
    adapter = MacOSPlatformAdapter()
    assert adapter.build_ping_command("1.1.1.1", count=5, timeout_seconds=2.0) == [
        "ping",
        "-n",
        "-c",
        "5",
        "-W",
        "2000",
        "1.1.1.1",
    ]
    assert adapter.build_traceroute_command("example.com", max_hops=15, timeout_seconds=3.0) == [
        "traceroute",
        "-n",
        "-m",
        "15",
        "-q",
        "3",
        "-w",
        "3",
        "example.com",
    ]


def test_windows_command_builders() -> None:
    adapter = WindowsPlatformAdapter()
    assert adapter.build_ping_command("8.8.8.8", count=4, timeout_seconds=1.5) == [
        "ping",
        "-n",
        "4",
        "-w",
        "1500",
        "8.8.8.8",
    ]
    assert adapter.build_traceroute_command("example.com", max_hops=20, timeout_seconds=2.0) == [
        "tracert",
        "-d",
        "-h",
        "20",
        "-w",
        "2000",
        "example.com",
    ]


def test_probe_command_capability_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda _cmd: None)
    cap = probe_command_capability("ping", "ping")
    assert cap.available is False
    assert cap.executable_path is None
    assert cap.reason is not None
