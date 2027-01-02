from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from compat_registry.config import settings
from compat_registry.schemas.submission import SubmissionIn, SubmissionRecord
from tests.conftest import SAMPLE_SUBMISSION


@pytest.mark.asyncio
async def test_submit_creates_record(client):
    async with client as c:
        resp = await c.post("/submissions", json=SAMPLE_SUBMISSION)
    assert resp.status_code == 201
    body = resp.json()
    assert body["model_name"] == "qwen2.5-coder:7b"
    assert "id" in body


@pytest.mark.asyncio
async def test_submit_rejects_missing_required_field(client):
    bad = dict(SAMPLE_SUBMISSION)
    del bad["ollama_version"]
    async with client as c:
        resp = await c.post("/submissions", json=bad)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_submitted_record_appears_in_model_list(client):
    async with client as c:
        await c.post("/submissions", json=SAMPLE_SUBMISSION)
        resp = await c.get("/models")
    assert resp.status_code == 200
    names = [m["model_name"] for m in resp.json()]
    assert "qwen2.5-coder:7b" in names


@pytest.mark.asyncio
async def test_unknown_model_returns_404(client):
    async with client as c:
        resp = await c.get("/models/does-not-exist")
    assert resp.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("versions", "expected"),
    [
        (["1.0.0", "999.0.0"], "1.0.0"),
        (["2.0.0", "999.0.0"], "999.0.0"),
    ],
)
async def test_model_list_uses_the_default_summary_version(client, monkeypatch, versions, expected):
    monkeypatch.setattr(settings, "current_suite_version", "1.1.0")
    async with client as c:
        for version in versions:
            await c.post("/submissions", json={**SAMPLE_SUBMISSION, "suite_version": version})
        models = await c.get("/models")
        summary = await c.get(f"/models/{SAMPLE_SUBMISSION['model_name']}")
    [entry] = models.json()
    assert entry["latest_suite_version"] == summary.json()["suite_version"] == expected
    assert entry["total_reports"] == len(versions)


@pytest.mark.asyncio
async def test_model_summary_can_select_a_suite_version(client, monkeypatch):
    monkeypatch.setattr(settings, "current_suite_version", "2.0.0")
    path = f"/models/{SAMPLE_SUBMISSION['model_name']}"
    async with client as c:
        for version in ("1.0.0", "2.0.0", "2.0.0", "999.0.0"):
            await c.post("/submissions", json={**SAMPLE_SUBMISSION, "suite_version": version})
        default = await c.get(path)
        older = await c.get(path, params={"suite_version": "1.0.0"})
        newer = await c.get(path, params={"suite_version": "999.0.0"})
        unknown = await c.get(path, params={"suite_version": "3.0.0"})
    assert (default.json()["suite_version"], default.json()["total_reports"]) == ("2.0.0", 2)
    assert (older.json()["suite_version"], older.json()["total_reports"]) == ("1.0.0", 1)
    assert (newer.json()["suite_version"], newer.json()["total_reports"]) == ("999.0.0", 1)
    assert unknown.status_code == 404
    assert "3.0.0" in unknown.json()["detail"]


@pytest.mark.asyncio
async def test_model_summary_counts_outcomes_per_case(client):
    reports = [
        ("1.0.0", {"multi_tool_5x": "rejected"}),
        ("1.1.0", {"multi_tool_5x": "json_fallback", "single_tool_basic": "no_tool_call"}),
        ("1.1.0", {"multi_tool_5x": "json_fallback"}),
        ("1.1.0", {"multi_tool_5x": "structured_pass"}),
    ]
    async with client as c:
        for version, results in reports:
            body = {**SAMPLE_SUBMISSION, "suite_version": version, "case_results": results}
            assert (await c.post("/submissions", json=body)).status_code == 201
        path = f"/models/{SAMPLE_SUBMISSION['model_name']}"
        resp = await c.get(path, params={"suite_version": "1.1.0"})

    assert resp.json()["pass_rate_by_case"] == [
        {
            "case_id": "multi_tool_5x",
            "pass_rate": 0.3333,
            "total_reports": 3,
            "outcomes": {"structured_pass": 1, "json_fallback": 2},
        },
        {
            "case_id": "single_tool_basic",
            "pass_rate": 0.0,
            "total_reports": 1,
            "outcomes": {"no_tool_call": 1},
        },
    ]


@pytest.mark.asyncio
async def test_health_and_version(client):
    async with client as c:
        health = await c.get("/health")
        version = await c.get("/version")
    assert health.status_code == 200
    assert version.status_code == 200
    assert "current_suite_version" in version.json()


@pytest.mark.asyncio
async def test_timestamps_with_and_without_timezone_can_be_mixed(client):
    async with client as c:
        for timestamp in ("2026-08-01T10:00:00", "2026-08-01T09:00:00Z"):
            resp = await c.post("/submissions", json={**SAMPLE_SUBMISSION, "timestamp": timestamp})
            assert resp.status_code == 201
        resp = await c.get(f"/models/{SAMPLE_SUBMISSION['model_name']}")
    assert resp.status_code == 200
    assert resp.json()["last_seen"] == "2026-08-01T10:00:00Z"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case_results",
    [{}, {f"case_{i}": "error" for i in range(51)}, {"x" * 101: "error"}],
)
async def test_invalid_case_results_are_rejected_but_stay_readable(
    client: AsyncClient, case_results: dict[str, str]
) -> None:
    body = {**SAMPLE_SUBMISSION, "case_results": case_results}
    async with client as c:
        resp = await c.post("/submissions", json=body)
    assert resp.status_code == 422
    assert SubmissionRecord(id="stored-before-limit", **body).case_results == case_results


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("timestamp", "status"),
    [
        ("2027-01-02T14:00:00+02:00", 201),
        ("2027-01-02T12:00:01", 422),
        ("2999-01-01T00:00:00Z", 422),
    ],
)
async def test_submit_allows_one_day_of_clock_skew(
    client: AsyncClient, timestamp: str, status: int
) -> None:
    body = {**SAMPLE_SUBMISSION, "timestamp": timestamp}
    with patch("compat_registry.schemas.submission.datetime") as clock:
        clock.now.return_value = datetime(2027, 1, 1, 12, tzinfo=UTC)
        async with client as c:
            resp = await c.post("/submissions", json=body)
    assert resp.status_code == status


def test_stored_future_timestamp_stays_readable() -> None:
    body = {**SAMPLE_SUBMISSION, "timestamp": "2999-01-01T00:00:00"}
    record = SubmissionRecord(id="stored-before-limit", **body)
    assert record.timestamp == datetime(2999, 1, 1, tzinfo=UTC)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("trusted", "header", "expected"),
    [
        (False, "10.0.0.{i}", 429),  # header ignored: changing it doesn't help
        (True, "10.0.0.{i}, 1.2.3.4", 429),  # only the proxy's own entry counts
        (True, "10.0.0.{i}", 201),  # different real clients are limited separately
    ],
)
async def test_rate_limit_client_ip(client, monkeypatch, trusted, header, expected):
    monkeypatch.setattr(settings, "trust_forwarded_for", trusted)
    async with client as c:
        for i in range(settings.rate_limit_per_minute + 1):
            resp = await c.post(
                "/submissions",
                json=SAMPLE_SUBMISSION,
                headers={"X-Forwarded-For": header.format(i=i)},
            )
    assert resp.status_code == expected
    if expected == 429:
        assert 1 <= int(resp.headers["Retry-After"]) <= 60
    else:
        assert "Retry-After" not in resp.headers


@pytest.mark.asyncio
@pytest.mark.parametrize("os_name", ["linux", "macos", "windows", "other"])
async def test_submit_accepts_documented_os_values(client, os_name):
    async with client as c:
        resp = await c.post("/submissions", json={**SAMPLE_SUBMISSION, "os": os_name})
    assert resp.status_code == 201
    assert resp.json()["os"] == os_name


@pytest.mark.asyncio
@pytest.mark.parametrize("os_name", ["Banana", "darwin", "", "linux\n", "x" * 21])
async def test_submit_rejects_unknown_os_values(client, os_name):
    async with client as c:
        resp = await c.post("/submissions", json={**SAMPLE_SUBMISSION, "os": os_name})
    assert resp.status_code == 422


def test_submission_in_validates_os():
    assert SubmissionIn(**{**SAMPLE_SUBMISSION, "os": "other"}).os.value == "other"
    with pytest.raises(ValidationError):
        SubmissionIn(**{**SAMPLE_SUBMISSION, "os": "FreeBSD"})


@pytest.mark.parametrize("os_name", ["FreeBSD", "Banana"])
def test_stored_records_with_unknown_os_stay_readable(os_name):
    record = SubmissionRecord(id="stored-before-validation", **{**SAMPLE_SUBMISSION, "os": os_name})
    assert record.os == os_name
