"""Deterministic unit tests for throughput and bufferbloat diagnostics."""

import time

import httpx
import pytest

from isp_diagnostic.application.cancellation import ThreadSafeCancellationToken
from isp_diagnostic.diagnostics.bufferbloat import (
    BufferbloatClassification,
    BufferbloatTest,
)
from isp_diagnostic.diagnostics.throughput import (
    CloudflareThroughputProvider,
    ThroughputLimits,
    ThroughputTest,
    TransferDirection,
    TransferMeasurement,
    calculate_mbps,
)
from isp_diagnostic.domain.models.diagnostic import ConsentFlags, utc_now
from isp_diagnostic.domain.models.enums import PlatformType, TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo
from isp_diagnostic.domain.protocols import CancellationToken, ProcessExecutionResult
from isp_diagnostic.platforms.macos.adapter import MacOSPlatformAdapter


def _dummy_env() -> EnvironmentInfo:
    return EnvironmentInfo(
        platform=PlatformType.MACOS,
        os_version="macOS-15.0",
        architecture="arm64",
        app_version="0.1.0",
    )


def test_calculate_mbps_formula() -> None:
    # 1,250,000 bytes in 1.0 second = 10.0 Mbps
    assert calculate_mbps(1_250_000, 1.0) == pytest.approx(10.0)
    with pytest.raises(ValueError):
        calculate_mbps(-1, 1.0)
    with pytest.raises(ValueError):
        calculate_mbps(100, 0.0)


def test_throughput_consent_denied_skips_without_network() -> None:
    called = False

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, content=b"x")

    provider = CloudflareThroughputProvider(transport=httpx.MockTransport(_handler))
    res = ThroughputTest(
        consent_flags=ConsentFlags(throughput_test=False),
        provider=provider,
    ).execute(run_id="r1", environment=_dummy_env())
    assert res.status == TestStatus.SKIPPED
    assert res.error_code == "consent_not_granted"
    assert called is False


def test_throughput_success_and_max_data_limit() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(
                200,
                content=b"A" * 2048,
                headers={"cf-ray": "test-ray-1"},
            )
        return httpx.Response(200, headers={"cf-ray": "test-ray-2"})

    limits = ThroughputLimits(
        max_duration_seconds=5.0,
        max_download_bytes=1024,
        max_upload_bytes=512,
    )
    provider = CloudflareThroughputProvider(transport=httpx.MockTransport(_handler))
    res = ThroughputTest(
        consent_flags=ConsentFlags(throughput_test=True),
        limits=limits,
        provider=provider,
    ).execute(run_id="r1", environment=_dummy_env())
    assert res.status == TestStatus.SUCCESS
    assert res.normalized_data["download"]["bytes_transferred"] == 1024
    assert res.normalized_data["upload"]["bytes_transferred"] == 512
    assert res.normalized_data["download"]["server_identity"] == "test-ray-1"


def test_throughput_empty_http_error_and_timeout() -> None:
    empty_provider = CloudflareThroughputProvider(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=b""))
    )
    dl_empty = empty_provider.measure_download(limits=ThroughputLimits(max_download_bytes=100))
    assert dl_empty.status == TestStatus.FAILED

    err_provider = CloudflareThroughputProvider(
        transport=httpx.MockTransport(lambda _r: httpx.Response(503, content=b"err"))
    )
    res_err = ThroughputTest(
        consent_flags=ConsentFlags(throughput_test=True),
        provider=err_provider,
    ).execute(run_id="r1", environment=_dummy_env())
    assert res_err.status == TestStatus.FAILED

    def _timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    to_provider = CloudflareThroughputProvider(transport=httpx.MockTransport(_timeout))
    dl_to = to_provider.measure_download(limits=ThroughputLimits(max_download_bytes=100))
    assert dl_to.status == TestStatus.FAILED
    assert "timed out" in (dl_to.error_message or "").lower()


def test_throughput_cancellation() -> None:
    token = ThreadSafeCancellationToken()
    token.cancel()
    res = ThroughputTest(consent_flags=ConsentFlags(throughput_test=True)).execute(
        run_id="r1", environment=_dummy_env(), cancel_token=token
    )
    assert res.status == TestStatus.CANCELLED


class _FakeLoadProvider:
    provider_name = "fake_load"

    def __init__(self) -> None:
        self.active_loads = 0
        self.max_concurrent_loads = 0
        self.events: list[str] = []

    def measure_download(
        self,
        *,
        limits: ThroughputLimits,
        cancel_token: CancellationToken | None = None,
    ) -> TransferMeasurement:
        del limits, cancel_token
        self.active_loads += 1
        self.max_concurrent_loads = max(self.max_concurrent_loads, self.active_loads)
        self.events.append("download_start")
        time.sleep(0.02)
        self.events.append("download_end")
        self.active_loads -= 1
        return TransferMeasurement(
            direction=TransferDirection.DOWNLOAD,
            status=TestStatus.SUCCESS,
            mbps=50.0,
            bytes_transferred=100_000,
            elapsed_seconds=0.02,
            provider_name=self.provider_name,
            server_identity="fake-1",
            timestamp=utc_now(),
        )

    def measure_upload(
        self,
        *,
        limits: ThroughputLimits,
        cancel_token: CancellationToken | None = None,
    ) -> TransferMeasurement:
        del limits, cancel_token
        self.active_loads += 1
        self.max_concurrent_loads = max(self.max_concurrent_loads, self.active_loads)
        self.events.append("upload_start")
        time.sleep(0.02)
        self.events.append("upload_end")
        self.active_loads -= 1
        return TransferMeasurement(
            direction=TransferDirection.UPLOAD,
            status=TestStatus.SUCCESS,
            mbps=20.0,
            bytes_transferred=50_000,
            elapsed_seconds=0.02,
            provider_name=self.provider_name,
            server_identity="fake-1",
            timestamp=utc_now(),
        )


class _DummyRunner:
    def run(
        self,
        args: object,
        *,
        timeout_seconds: float,
        max_output_bytes: int = 1_048_576,
        cancel_token: CancellationToken | None = None,
    ) -> ProcessExecutionResult:
        del args, timeout_seconds, max_output_bytes, cancel_token
        return ProcessExecutionResult(command=("ping",), exit_code=0, stdout="", stderr="")


def test_bufferbloat_sequential_phases_and_calculations() -> None:
    provider = _FakeLoadProvider()
    phase_samples = [
        (10.0, 10.0, 10.0, 10.0),  # idle median = 10.0
        (40.0, 40.0, 40.0, 40.0),  # download median = 40.0 -> +30.0 ms (moderate)
        (80.0, 80.0, 80.0, 80.0),  # upload median = 80.0 -> +70.0 ms (high)
    ]
    call_idx = 0

    def _sampler(**_kw: object) -> tuple[float, ...]:
        nonlocal call_idx
        samples = phase_samples[call_idx]
        call_idx += 1
        return samples

    test = BufferbloatTest(
        consent_flags=ConsentFlags(throughput_test=True),
        adapter=MacOSPlatformAdapter(runner=_DummyRunner()),
        runner=_DummyRunner(),
        provider=provider,
        recovery_interval_seconds=0.01,
        latency_sampler=_sampler,
    )
    res = test.execute(run_id="r1", environment=_dummy_env())
    assert res.status == TestStatus.WARNING
    assert provider.max_concurrent_loads == 1
    assert provider.events == ["download_start", "download_end", "upload_start", "upload_end"]
    assert res.normalized_data["download_increase_ms"] == pytest.approx(30.0)
    assert res.normalized_data["upload_increase_ms"] == pytest.approx(70.0)
    assert res.normalized_data["classification"] == BufferbloatClassification.HIGH.value


def test_bufferbloat_insufficient_samples_returns_inconclusive() -> None:
    provider = _FakeLoadProvider()
    test = BufferbloatTest(
        consent_flags=ConsentFlags(throughput_test=True),
        adapter=MacOSPlatformAdapter(runner=_DummyRunner()),
        runner=_DummyRunner(),
        provider=provider,
        recovery_interval_seconds=0.0,
        min_samples_per_phase=3,
        latency_sampler=lambda **_kw: (10.0,),  # only 1 sample
    )
    res = test.execute(run_id="r1", environment=_dummy_env())
    assert res.status == TestStatus.INCONCLUSIVE
    assert res.normalized_data["classification"] == BufferbloatClassification.INCONCLUSIVE.value
    assert res.normalized_data["reliable"] is False


def test_bufferbloat_cancellation_during_phases() -> None:
    token = ThreadSafeCancellationToken()
    provider = _FakeLoadProvider()

    def _cancel_on_idle(**_kw: object) -> tuple[float, ...]:
        token.cancel()
        return (10.0, 11.0, 12.0)

    res = BufferbloatTest(
        consent_flags=ConsentFlags(throughput_test=True),
        adapter=MacOSPlatformAdapter(runner=_DummyRunner()),
        runner=_DummyRunner(),
        provider=provider,
        recovery_interval_seconds=0.0,
        latency_sampler=_cancel_on_idle,
    ).execute(run_id="r1", environment=_dummy_env(), cancel_token=token)
    assert res.status == TestStatus.CANCELLED
    assert provider.events == []
