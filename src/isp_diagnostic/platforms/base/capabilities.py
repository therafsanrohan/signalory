"""Shared platform utilities, capability detection, and target validation."""

import ipaddress
import re
import shutil

from isp_diagnostic.domain.models.environment import CapabilityStatus

_HOSTNAME_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_ZONE_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")


def is_ipv6_target(target: str) -> bool:
    """Return True if the validated target is an IPv6 literal (with optional zone ID)."""
    addr_part = target.split("%", 1)[0]
    try:
        return ipaddress.ip_address(addr_part).version == 6
    except ValueError:
        return False


def validate_target(target: str) -> str:
    """Validate and normalize a hostname or IP address for safe command arguments."""
    cleaned = target.strip()
    if not cleaned or len(cleaned) > 253:
        raise ValueError(f"Invalid network target: {target!r}")
    if cleaned.startswith("-"):
        raise ValueError(f"Target cannot start with '-': {target!r}")

    if "%" in cleaned:
        addr_part, zone_id = cleaned.split("%", 1)
        if not _ZONE_ID_RE.match(zone_id):
            raise ValueError(f"Invalid IPv6 zone ID in target: {target!r}")
        try:
            addr = ipaddress.ip_address(addr_part)
            if addr.version == 6:
                return cleaned
        except ValueError:
            pass
        raise ValueError(f"Invalid IPv6 target with zone ID: {target!r}")

    try:
        ipaddress.ip_address(cleaned)
        return cleaned
    except ValueError:
        pass

    labels = cleaned.rstrip(".").split(".")
    if not labels or any(not _HOSTNAME_LABEL_RE.match(label) for label in labels):
        raise ValueError(f"Invalid hostname or IP target: {target!r}")
    return cleaned


def probe_command_capability(name: str, command_name: str) -> CapabilityStatus:
    """Check whether a native command executable is available on PATH."""
    executable_path = shutil.which(command_name)
    if executable_path:
        return CapabilityStatus(
            name=name,
            available=True,
            command_name=command_name,
            executable_path=executable_path,
        )
    return CapabilityStatus(
        name=name,
        available=False,
        command_name=command_name,
        reason=f"Command '{command_name}' was not found on PATH.",
    )
