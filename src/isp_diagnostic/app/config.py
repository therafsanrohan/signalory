"""Validated application settings with safe defaults."""

import os
import platform
from dataclasses import dataclass, field
from pathlib import Path


def default_data_dir() -> Path:
    """Return the OS-appropriate application data directory."""
    system = platform.system().lower()
    if system == "darwin":
        return Path.home() / "Library" / "Application Support" / "ISPDiagnostic"
    if system == "windows":
        appdata = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "ISPDiagnostic"
        return Path.home() / "AppData" / "Local" / "ISPDiagnostic"
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        return Path(xdg_data) / "isp-diagnostic"
    return Path.home() / ".local" / "share" / "isp-diagnostic"


@dataclass(frozen=True)
class AppSettings:
    """Immutable application settings with validated bounds."""

    language: str = "en"
    latency_targets: tuple[str, ...] = ("1.1.1.1", "8.8.8.8")
    dns_test_domains: tuple[str, ...] = ("example.com", "google.com")
    dns_comparison_resolvers: tuple[str, ...] = ("1.1.1.1", "8.8.8.8")
    ping_count: int = 10
    ping_timeout_seconds: float = 2.0
    traceroute_max_hops: int = 20
    traceroute_probes_per_hop: int = 3
    traceroute_timeout_seconds: float = 3.0
    http_timeout_seconds: float = 5.0
    history_retention_days: int = 30
    data_dir: Path = field(default_factory=default_data_dir)

    def __post_init__(self) -> None:
        if self.language not in {"en", "bn"}:
            raise ValueError(f"Unsupported language: {self.language!r}")
        if len(self.latency_targets) < 2:
            raise ValueError("At least two independent latency targets are required.")
        if not 1 <= self.ping_count <= 100:
            raise ValueError("ping_count must be between 1 and 100.")
        if not 0.5 <= self.ping_timeout_seconds <= 30.0:
            raise ValueError("ping_timeout_seconds must be between 0.5 and 30.0.")
        if not 1 <= self.traceroute_max_hops <= 64:
            raise ValueError("traceroute_max_hops must be between 1 and 64.")
        if not 1 <= self.traceroute_probes_per_hop <= 5:
            raise ValueError("traceroute_probes_per_hop must be between 1 and 5.")
        if not 1 <= self.history_retention_days <= 3650:
            raise ValueError("history_retention_days must be between 1 and 3650.")
