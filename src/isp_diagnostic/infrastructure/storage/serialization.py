"""Safe, deterministic JSON serialization and validated deserialization."""

import json
from dataclasses import fields, is_dataclass
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from isp_diagnostic.application.findings import FindingRecord
from isp_diagnostic.domain.models.diagnostic import Measurement, TestResult
from isp_diagnostic.domain.models.enums import (
    Confidence,
    PlatformType,
    Severity,
    TestStatus,
)
from isp_diagnostic.domain.models.environment import (
    CapabilityStatus,
    EnvironmentInfo,
    NetworkDiscoveryResult,
    NetworkInterfaceInfo,
)


def to_json_data(obj: Any) -> Any:
    """Convert supported domain/application objects into JSON-serializable primitives."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, datetime):
        if obj.tzinfo is None:
            return obj.replace(tzinfo=UTC).isoformat()
        return obj.isoformat()
    if isinstance(obj, Path):
        return str(obj)
    if is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_json_data(getattr(obj, f.name)) for f in fields(obj)}
    if isinstance(obj, (list, tuple)):
        return [to_json_data(item) for item in obj]
    if isinstance(obj, dict):
        result: dict[str, Any] = {}
        for k, v in obj.items():
            if not isinstance(k, str):
                raise TypeError(f"Dictionary keys must be str, got {type(k).__name__}")
            result[k] = to_json_data(v)
        return result
    raise TypeError(f"Unsupported type for JSON serialization: {type(obj).__name__}")


def serialize_json(obj: Any) -> str:
    """Serialize `obj` to deterministic JSON."""
    return json.dumps(to_json_data(obj), sort_keys=True, separators=(",", ":"))


def deserialize_json(raw: str) -> Any:
    """Parse JSON string, raising ValueError on malformed input."""
    return json.loads(raw)


def parse_datetime(raw: str) -> datetime:
    """Parse an ISO-8601 datetime string, ensuring timezone awareness."""
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def deserialize_test_result(raw: str) -> TestResult:
    """Deserialize and validate a TestResult from JSON."""
    data = deserialize_json(raw)
    if not isinstance(data, dict):
        raise ValueError("Serialized TestResult must be a JSON object.")

    measurements: list[Measurement] = []
    for m in data.get("measurements", []):
        measurements.append(
            Measurement(
                name=str(m["name"]),
                value=m.get("value"),
                unit=str(m["unit"]),
                sample_count=int(m.get("sample_count", 1)),
                min_val=m.get("min_val"),
                median_val=m.get("median_val"),
                p95_val=m.get("p95_val"),
                max_val=m.get("max_val"),
                method=str(m.get("method", "")),
                timestamp=parse_datetime(m["timestamp"]),
            )
        )

    return TestResult(
        test_id=str(data["test_id"]),
        run_id=str(data["run_id"]),
        test_type=str(data["test_type"]),
        status=TestStatus(data["status"]),
        started_at=parse_datetime(data["started_at"]),
        finished_at=parse_datetime(data["finished_at"]) if data.get("finished_at") else None,
        duration_ms=data.get("duration_ms"),
        target=data.get("target"),
        parameters=dict(data.get("parameters", {})),
        measurements=measurements,
        normalized_data=dict(data.get("normalized_data", {})),
        raw_output=data.get("raw_output"),
        raw_output_reference=data.get("raw_output_reference"),
        error_code=data.get("error_code"),
        error_message=data.get("error_message"),
        tool_name=data.get("tool_name"),
        tool_version=data.get("tool_version"),
        limitations=list(data.get("limitations", [])),
    )


def deserialize_finding(raw: str) -> FindingRecord:
    """Deserialize and validate a FindingRecord from JSON."""
    data = deserialize_json(raw)
    if not isinstance(data, dict):
        raise ValueError("Serialized FindingRecord must be a JSON object.")
    return FindingRecord(
        finding_id=str(data["finding_id"]),
        title=str(data["title"]),
        explanation=str(data["explanation"]),
        severity=Severity(data["severity"]),
        confidence=Confidence(data["confidence"]),
        supporting_evidence=tuple(str(x) for x in data.get("supporting_evidence", ())),
        contradictory_evidence=tuple(str(x) for x in data.get("contradictory_evidence", ())),
        recommended_action=str(data.get("recommended_action", "")),
        limitations=tuple(str(x) for x in data.get("limitations", ())),
        related_diagnostics=tuple(str(x) for x in data.get("related_diagnostics", ())),
    )


def _deserialize_interface(item: dict[str, Any]) -> NetworkInterfaceInfo:
    return NetworkInterfaceInfo(
        interface_id=str(item["interface_id"]),
        name=str(item["name"]),
        ip_addresses=tuple(str(x) for x in item.get("ip_addresses", ())),
        ipv4_addresses=tuple(str(x) for x in item.get("ipv4_addresses", ())),
        ipv6_addresses=tuple(str(x) for x in item.get("ipv6_addresses", ())),
        subnets=tuple(str(x) for x in item.get("subnets", ())),
        is_up=bool(item.get("is_up", False)),
        is_default=bool(item.get("is_default", False)),
        connection_type=str(item.get("connection_type", "unknown")),
        connection_state=str(item.get("connection_state", "unknown")),
        gateway_ip=item.get("gateway_ip"),
        gateway_ipv4=item.get("gateway_ipv4"),
        gateway_ipv6=item.get("gateway_ipv6"),
        discovery_method=str(item.get("discovery_method", "unknown")),
    )


def deserialize_environment(raw: str) -> EnvironmentInfo:
    """Deserialize EnvironmentInfo from JSON."""
    data = deserialize_json(raw)
    if not isinstance(data, dict):
        raise ValueError("Serialized EnvironmentInfo must be a JSON object.")
    caps = {
        k: CapabilityStatus(
            name=str(v["name"]),
            available=bool(v["available"]),
            command_name=str(v["command_name"]),
            executable_path=v.get("executable_path"),
            version=v.get("version"),
            reason=v.get("reason"),
        )
        for k, v in data.get("capabilities", {}).items()
    }
    ifaces = tuple(_deserialize_interface(i) for i in data.get("active_interfaces", ()))
    return EnvironmentInfo(
        platform=PlatformType(data["platform"]),
        os_version=str(data["os_version"]),
        architecture=str(data["architecture"]),
        app_version=str(data["app_version"]),
        capabilities=caps,
        active_interfaces=ifaces,
        vpn_detected=bool(data.get("vpn_detected", False)),
        proxy_detected=bool(data.get("proxy_detected", False)),
    )


def deserialize_discovery(raw: str | None) -> NetworkDiscoveryResult | None:
    """Deserialize optional NetworkDiscoveryResult from JSON."""
    if raw is None:
        return None
    data = deserialize_json(raw)
    if not isinstance(data, dict):
        raise ValueError("Serialized NetworkDiscoveryResult must be a JSON object.")
    return NetworkDiscoveryResult(
        status=TestStatus(data["status"]),
        interfaces=tuple(_deserialize_interface(i) for i in data.get("interfaces", ())),
        default_interface_id=data.get("default_interface_id"),
        default_gateway_ipv4=data.get("default_gateway_ipv4"),
        default_gateway_ipv6=data.get("default_gateway_ipv6"),
        multiple_default_routes=bool(data.get("multiple_default_routes", False)),
        vpn_detected=bool(data.get("vpn_detected", False)),
        discovery_method=str(data.get("discovery_method", "unknown")),
        warnings=tuple(str(w) for w in data.get("warnings", ())),
        raw_outputs=dict(data.get("raw_outputs", {})),
    )
