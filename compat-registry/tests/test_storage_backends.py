import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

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
