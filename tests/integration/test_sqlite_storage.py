"""Integration tests for SQLite local history persistence and serialization."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from isp_diagnostic.application.findings import FindingRecord
from isp_diagnostic.application.history import SessionRepositoryProtocol
from isp_diagnostic.application.orchestrator import DiagnosticSessionResult
from isp_diagnostic.domain.models.diagnostic import Measurement, TestResult
from isp_diagnostic.domain.models.enums import (
    Confidence,
    DiagnosticMode,
    PlatformType,
    RunStatus,
    Severity,
    TestStatus,
)
from isp_diagnostic.domain.models.environment import (
    EnvironmentInfo,
    NetworkDiscoveryResult,
    NetworkInterfaceInfo,
)
from isp_diagnostic.infrastructure.storage import (
    CURRENT_SCHEMA_VERSION,
    SqliteSessionRepository,
)
from isp_diagnostic.infrastructure.storage.database import open_connection
from isp_diagnostic.infrastructure.storage.serialization import (
    deserialize_test_result,
    serialize_json,
)


def _sample_session(
    session_id: str = "sess-001",
    *,
    mode: DiagnosticMode = DiagnosticMode.QUICK,
    status: RunStatus = RunStatus.COMPLETED,
    started_at: datetime | None = None,
) -> DiagnosticSessionResult:
    t0 = started_at or datetime(2026, 12, 6, 10, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(seconds=5)
    env = EnvironmentInfo(
        platform=PlatformType.MACOS,
        os_version="macOS-15.0",
        architecture="arm64",
        app_version="0.1.0",
        active_interfaces=(
            NetworkInterfaceInfo(
                interface_id="en0",
                name="Wi-Fi (en0)",
                ipv4_addresses=("192.168.1.10",),
                is_up=True,
                is_default=True,
                connection_type="wifi",
                connection_state="connected",
                gateway_ipv4="192.168.1.1",
            ),
        ),
    )
    discovery = NetworkDiscoveryResult(
        status=TestStatus.SUCCESS,
        interfaces=env.active_interfaces,
        default_interface_id="en0",
        default_gateway_ipv4="192.168.1.1",
    )
    res = TestResult(
        test_id=f"gw-{session_id}",
        run_id=session_id,
        test_type="gateway_reachability",
        status=TestStatus.SUCCESS,
        started_at=t0,
        finished_at=t1,
        duration_ms=120.5,
        target="192.168.1.1",
        measurements=[
            Measurement(
                name="gateway_ipv4_rtt",
                value=2.125,
                unit="ms",
                sample_count=5,
                min_val=1.5,
                median_val=2.125,
                p95_val=3.0,
                max_val=3.2,
                method="icmp_echo",
                timestamp=t0,
            )
        ],
        normalized_data={"gateways": {"ipv4": {"median_ms": 2.125}}},
    )
    finding = FindingRecord(
        finding_id="gateway_ok",
        title="Gateway reachable",
        explanation="Local gateway responded to all probes.",
        severity=Severity.INFO,
        confidence=Confidence.HIGH,
        supporting_evidence=(f"test:{res.test_id}:ok",),
        contradictory_evidence=(),
        recommended_action="None",
        limitations=("ICMP only.",),
        related_diagnostics=("gateway_reachability",),
    )
    return DiagnosticSessionResult(
        session_id=session_id,
        mode=mode,
        started_at=t0,
        finished_at=t1,
        duration_ms=5000.0,
        overall_status=status,
        environment=env,
        discovery=discovery,
        results={"gateway_reachability": res},
        findings=(finding,),
        warnings=(),
        skipped={},
        cancelled=False,
    )


def test_repository_implements_protocol(tmp_path: Path) -> None:
    repo = SqliteSessionRepository(db_path=tmp_path / "history.sqlite3")
    assert isinstance(repo, SessionRepositoryProtocol)
    assert repo.get_schema_version() == 0
    assert repo.initialize() == CURRENT_SCHEMA_VERSION
    assert repo.get_schema_version() == CURRENT_SCHEMA_VERSION


def test_save_and_retrieve_complete_session(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "history.sqlite3"
    repo = SqliteSessionRepository(db_path=db_path)
    session = _sample_session("sess-100")
    repo.save_session(session)

    loaded = repo.get_session("sess-100")
    assert loaded is not None
    assert loaded.session_id == "sess-100"
    assert loaded.started_at == session.started_at
    assert loaded.overall_status == RunStatus.COMPLETED
    assert loaded.results["gateway_reachability"].measurements[0].value == 2.125
    assert loaded.findings[0].finding_id == "gateway_ok"
    assert loaded.discovery is not None
    assert loaded.discovery.default_gateway_ipv4 == "192.168.1.1"


def test_foreign_key_enforcement_and_atomic_rollback(tmp_path: Path) -> None:
    db_path = tmp_path / "history.sqlite3"
    repo = SqliteSessionRepository(db_path=db_path)
    repo.initialize()

    # Verify foreign keys are enforced on direct connection
    with open_connection(db_path) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO diagnostic_results "
                "(result_id, session_id, diagnostic_id, test_type, "
                "status, started_at, payload_json) "
                "VALUES ('r1', 'missing-session', 'gw', 'gw', 'success', "
                "'2026-01-01T00:00:00+00:00', '{}');"
            )

    # Atomic rollback: duplicate result_id across two results in same session
    bad_session = _sample_session("sess-bad")
    dup = bad_session.results["gateway_reachability"]
    bad_session.results["duplicate"] = dup
    with pytest.raises(sqlite3.IntegrityError):
        repo.save_session(bad_session)

    assert repo.get_session("sess-bad") is None


def test_filtering_pagination_and_stable_ordering(tmp_path: Path) -> None:
    repo = SqliteSessionRepository(db_path=tmp_path / "history.sqlite3")
    base = datetime(2026, 12, 6, 10, 0, 0, tzinfo=UTC)
    repo.save_session(
        _sample_session(
            "s1", mode=DiagnosticMode.QUICK, status=RunStatus.COMPLETED, started_at=base
        )
    )
    repo.save_session(
        _sample_session(
            "s2",
            mode=DiagnosticMode.FULL,
            status=RunStatus.PARTIAL,
            started_at=base + timedelta(minutes=1),
        )
    )
    repo.save_session(
        _sample_session(
            "s3",
            mode=DiagnosticMode.FULL,
            status=RunStatus.COMPLETED,
            started_at=base + timedelta(minutes=2),
        )
    )

    all_desc = repo.list_sessions(limit=10, offset=0)
    assert [s.session_id for s in all_desc] == ["s3", "s2", "s1"]

    page2 = repo.list_sessions(limit=1, offset=1)
    assert [s.session_id for s in page2] == ["s2"]

    full_only = repo.list_sessions(mode=DiagnosticMode.FULL)
    assert [s.session_id for s in full_only] == ["s3", "s2"]

    partial_only = repo.list_sessions(status=RunStatus.PARTIAL)
    assert [s.session_id for s in partial_only] == ["s2"]


def test_delete_session_and_delete_all_history(tmp_path: Path) -> None:
    repo = SqliteSessionRepository(db_path=tmp_path / "history.sqlite3")
    repo.save_session(_sample_session("s1"))
    repo.save_session(_sample_session("s2"))

    assert repo.delete_session("s1") is True
    assert repo.delete_session("s1") is False
    assert repo.get_session("s1") is None
    assert repo.get_results_for_session("s1") == {}
    assert repo.get_findings_for_session("s1") == ()

    deleted_count = repo.delete_all_history()
    assert deleted_count == 1
    assert repo.list_sessions() == ()


def test_serialization_rejects_unsupported_and_malformed_data() -> None:
    with pytest.raises(TypeError):
        serialize_json(b"raw-bytes")
    with pytest.raises(ValueError):
        deserialize_test_result("not-valid-json")
    with pytest.raises(ValueError):
        deserialize_test_result('["not", "an", "object"]')


def test_concurrent_saves_from_multiple_threads(tmp_path: Path) -> None:
    repo = SqliteSessionRepository(db_path=tmp_path / "history.sqlite3")
    repo.initialize()

    def _save(idx: int) -> None:
        repo.save_session(_sample_session(f"concurrent-{idx:02d}"))

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(_save, range(12)))

    listed = repo.list_sessions(limit=50)
    assert len(listed) == 12
