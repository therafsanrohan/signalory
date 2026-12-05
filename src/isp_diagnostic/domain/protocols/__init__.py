"""Domain protocols defining boundaries between core logic and adapters."""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from isp_diagnostic.domain.models.diagnostic import TestResult
from isp_diagnostic.domain.models.environment import (
    CapabilityStatus,
    EnvironmentInfo,
    NetworkDiscoveryResult,
    NetworkInterfaceInfo,
)


@dataclass(frozen=True)
class ProcessExecutionResult:
    """Result of a bounded, safe subprocess execution."""

    command: tuple[str, ...]
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False
    cancelled: bool = False
    truncated: bool = False
    duration_ms: float = 0.0
    error_message: str | None = None


@runtime_checkable
class CancellationToken(Protocol):
    """Cooperative cancellation signal passed to long-running operations."""

    def is_cancelled(self) -> bool:
        """Return True if cancellation has been requested."""
        ...


@runtime_checkable
class ProcessRunnerProtocol(Protocol):
    """Protocol for safe subprocess execution without shell interpolation."""

    def run(
        self,
        args: list[str],
        *,
        timeout_seconds: float,
        max_output_bytes: int = 1_048_576,
        cancel_token: CancellationToken | None = None,
    ) -> ProcessExecutionResult:
        """Execute a command using an argument array and return bounded output."""
        ...


@runtime_checkable
class PlatformAdapter(Protocol):
    """OS-specific adapter for capability detection and native network commands."""

    def detect_capabilities(self) -> dict[str, CapabilityStatus]:
        """Detect available native diagnostic utilities on this host."""
        ...

    def discover_interfaces(self) -> tuple[NetworkInterfaceInfo, ...]:
        """Discover active network interfaces and default route/gateway."""
        ...

    def discover_network(
        self,
        cancel_token: CancellationToken | None = None,
    ) -> NetworkDiscoveryResult:
        """Discover network interfaces, default routes, and gateways with status."""
        ...

    def build_ping_command(
        self,
        target: str,
        *,
        count: int,
        timeout_seconds: float,
    ) -> list[str]:
        """Build a safe argument list for the native ping command."""
        ...

    def build_traceroute_command(
        self,
        target: str,
        *,
        max_hops: int,
        timeout_seconds: float,
        probes_per_hop: int = 3,
    ) -> list[str]:
        """Build a safe argument list for the native traceroute command."""
        ...


@runtime_checkable
class DiagnosticTest(Protocol):
    """Protocol implemented by each independent diagnostic test module."""

    @property
    def test_type(self) -> str:
        """Stable identifier for this diagnostic test."""
        ...

    def execute(
        self,
        *,
        run_id: str,
        environment: EnvironmentInfo,
        cancel_token: CancellationToken | None = None,
    ) -> TestResult:
        """Execute the diagnostic test and return a normalized TestResult."""
        ...
