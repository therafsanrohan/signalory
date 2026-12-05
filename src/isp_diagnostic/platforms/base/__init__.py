"""Base platform utilities and detection."""

from isp_diagnostic.platforms.base.capabilities import probe_command_capability, validate_target
from isp_diagnostic.platforms.base.detector import (
    collect_environment_info,
    detect_platform,
    get_platform_adapter,
)

__all__ = [
    "collect_environment_info",
    "detect_platform",
    "get_platform_adapter",
    "probe_command_capability",
    "validate_target",
]
