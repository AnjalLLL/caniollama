import os
import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from compat_registry.aggregation import group_reports
from compat_registry.api.deps import get_storage
from compat_registry.config import settings
from compat_registry.main import app
from compat_registry.schemas.submission import SubmissionIn, SubmissionRecord
from compat_registry.storage.db_backend import PostgresStorageBackend, SQLiteStorageBackend
from compat_registry.storage.file_backend import FileStorageBackend

SAMPLE = SubmissionIn(
    model_name="qwen2.5-coder:7b",
    model_quantization="q4_K_M",
    ollama_version="0.6.2",
    suite_version="1.0.0",
    os="linux",
    case_results={"single_tool_basic": "structured_pass"},
    timestamp=datetime(2026, 8, 1, tzinfo=UTC),
)


@pytest.fixture(params=["file", "db", "postgres"])
def backend(request, tmp_path: Path):
    if request.param == "file":
        return FileStorageBackend(tmp_path)
    if request.param == "postgres":
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            pytest.skip("TEST_DATABASE_URL not set")
        b = PostgresStorageBackend(url)
        with b._connect() as conn:
            conn.execute("TRUNCATE submissions")
        return b
    return SQLiteStorageBackend(tmp_path / "registry.sqlite3")


@pytest.mark.asyncio
async def test_put_then_all_roundtrips(backend):
    record = await backend.put(SAMPLE)
    assert record.model_name == "qwen2.5-coder:7b"

    all_records = await backend.all()
    assert len(all_records) == 1
    assert all_records[0].id == record.id


@pytest.mark.asyncio
async def test_for_model_filters_correctly(backend):
    await backend.put(SAMPLE)
    other = SAMPLE.model_copy(update={"model_name": "llama3:8b"})
    await backend.put(other)

    matches = await backend.for_model("qwen2.5-coder:7b")
    assert len(matches) == 1
    assert matches[0].model_name == "qwen2.5-coder:7b"

    empty = await backend.for_model("nonexistent:1b")
    assert empty == []


REPORTS = [
    # model, quantization, suite version, number of reports
    ("llama3:8b", None, "1.0.0", 1),
    ("qwen2.5-coder:7b", "q4_K_M", "1.9.0", 2),
    ("qwen2.5-coder:7b", "fp16", "1.10.0", 1),
    ("qwen2.5-coder:7b", None, "dev", 1),
    ("llama3:8b", "", "1.0.0", 1),
    ("Llama3:8b", "q8_0", "dev", 1),
]


async def _put_reports(backend):
    for model, quantization, suite_version, count in REPORTS:
        update = {
            "model_name": model,
            "model_quantization": quantization,
            "suite_version": suite_version,
        }
        for _ in range(count):
            await backend.put(SAMPLE.model_copy(update=update))


@pytest.mark.asyncio
async def test_models_and_stats_are_the_same_on_every_backend(backend, monkeypatch):
    await _put_reports(backend)
    monkeypatch.setattr(settings, "current_suite_version", "1.10.0")
    monkeypatch.setitem(app.dependency_overrides, get_storage, lambda: backend)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        models = await c.get("/models")
        stats = await c.get("/stats")

    assert models.json() == [
        {
            "model_name": "qwen2.5-coder:7b",
            "quantizations": ["fp16", "q4_K_M"],
            "total_reports": 4,
            "latest_suite_version": "1.10.0",
        },
        {
            "model_name": "llama3:8b",
            "quantizations": [],
            "total_reports": 2,
            "latest_suite_version": "1.0.0",
        },
        {
            "model_name": "Llama3:8b",
            "quantizations": ["q8_0"],
            "total_reports": 1,
            "latest_suite_version": "dev",
        },
    ]
    assert stats.json() == {
        "total_submissions": 7,
        "total_models": 3,
        "most_tested_models": ["qwen2.5-coder:7b", "llama3:8b", "Llama3:8b"],
        "current_suite_version": settings.current_suite_version,
    }


@pytest.mark.asyncio
async def test_report_groups_match_the_python_grouping(backend):
    assert await backend.report_groups() == []

    await _put_reports(backend)
    # Same number of reports as "Llama3:8b", so the order matters too.
    for name in ("b:1b", "a:1b"):
        await backend.put(SAMPLE.model_copy(update={"model_name": name}))
    assert await backend.report_groups() == group_reports(await backend.all())


@pytest.mark.asyncio
async def test_database_calls_stay_off_the_event_loop(backend, monkeypatch):
    if isinstance(backend, FileStorageBackend):
        pytest.skip("no database")
    threads = []
    connect = backend._connect

    def recording_connect():
        threads.append(threading.get_ident())
        return connect()

    monkeypatch.setattr(backend, "_connect", recording_connect)
    await backend.put(SAMPLE)
    await backend.all()
    await backend.for_model(SAMPLE.model_name)
    await backend.report_groups()
    assert len(threads) == 4
    assert threading.get_ident() not in threads


@pytest.mark.asyncio
async def test_file_backend_filters_colliding_directory_names(tmp_path: Path):
    backend = FileStorageBackend(tmp_path)
    first = await backend.put(SAMPLE.model_copy(update={"model_name": "a/b:c"}))
    second = await backend.put(SAMPLE.model_copy(update={"model_name": "a:b/c"}))
    assert await backend.for_model("a/b:c") == [first]
    assert await backend.for_model("a:b/c") == [second]


@pytest.mark.asyncio
async def test_file_backend_reads_pull_request_submission(tmp_path: Path):
    backend = FileStorageBackend(tmp_path)
    model_dir = backend.results_dir / "qwen2.5-coder_7b"
    model_dir.mkdir()
    path = model_dir / "report.json"
    # data/schema.json accepts the submission payload and forbids an id.
    payload = SAMPLE.model_dump_json()
    path.write_text(payload, encoding="utf-8")

    expected = SubmissionRecord(id="qwen2.5-coder_7b/report.json", **SAMPLE.model_dump())
    assert await backend.all() == [expected]
    assert await backend.for_model(SAMPLE.model_name) == [expected]
    assert path.read_text(encoding="utf-8") == payload


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", ["{", "[]", '{"model_name": "partial"}'])
async def test_file_backend_warns_and_keeps_valid_records(tmp_path: Path, caplog, invalid):
    backend = FileStorageBackend(tmp_path)
    stored = await backend.put(SAMPLE)
    path = backend.results_dir / "qwen2.5-coder_7b" / "bad.json"
    path.write_text(invalid, encoding="utf-8")

    assert await backend.for_model(SAMPLE.model_name) == [stored]
    assert "bad.json" in caplog.text
    caplog.clear()
    assert await backend.all() == [stored]
    assert "bad.json" in caplog.text


@pytest.mark.parametrize(
    ("backend", "database_url", "expected"),
    [
        ("file", None, "file"),
        ("db", None, "sqlite"),
        ("file", "postgresql://fixture.invalid/registry", "postgres"),
        ("db", "postgresql://fixture.invalid/registry", "postgres"),
    ],
)
def test_get_storage_selects_backend(monkeypatch, tmp_path, backend, database_url, expected):
    from compat_registry.api import deps
    from compat_registry.storage import db_backend

    monkeypatch.setattr(deps.settings, "data_dir", tmp_path)
    monkeypatch.setattr(deps.settings, "storage_backend", backend)
    monkeypatch.setattr(deps.settings, "database_url", database_url)

    def postgres(url):
        assert url == database_url
        return expected

    monkeypatch.setattr(db_backend, "PostgresStorageBackend", postgres)
    deps.get_storage.cache_clear()
    try:
        storage = deps.get_storage()
        if expected == "file":
            assert isinstance(storage, FileStorageBackend)
        elif expected == "sqlite":
            assert isinstance(storage, SQLiteStorageBackend)
            assert (tmp_path / "registry.sqlite3").is_file()
        else:
            assert storage == expected
    finally:
        deps.get_storage.cache_clear()
