import asyncio
import tempfile

from app.ingest import extract_info, guess_kind
from app.search import format_results
from app.retrieval import build_context
from app.db import (
    init_db,
    insert_item,
    search_items,
    insert_source,
    insert_chunks,
    search_chunks,
    get_chunks_by_ids,
)


def run(coro):
    return asyncio.run(coro)


def test_extract_info_and_kind():
    text = "Сделать задачу и посмотреть https://example.com #Tag"
    urls, tags = extract_info(text)
    assert "https://example.com" in urls
    assert "tag" in tags
    assert guess_kind("task buy milk") == "task"
    assert guess_kind("обычная заметка") == "note"


def test_format_results():
    rows = [
        {
            "created_at": "2024-01-01T10:00:00+00:00",
            "kind": "note",
            "text": "hello",
            "tags": "work,urgent",
        }
    ]
    out = format_results(rows)
    assert "note" in out
    assert "hello" in out


def test_build_context():
    ctx, used = build_context([
        {"source_name": "Doc", "chunk_index": 1, "text": "aaa"},
        {"source_name": "Doc", "chunk_index": 2, "text": "bbb"},
    ])
    assert "[S1]" in ctx
    assert "chunk 1" in ctx
    assert len(used) == 2


def test_db_roundtrip():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = f"{tmp}/test.db"
        run(init_db(db_path))

        item_id = run(
            insert_item(
                db_path,
                user_id=1,
                chat_id=1,
                msg_id=1,
                kind="note",
                text="hello world",
                tags=["a"],
                urls=["https://example.com"],
                file_meta={},
                raw_json={},
            )
        )
        assert item_id > 0

        rows = run(search_items(db_path, "hello", limit=5))
        assert rows

        source_id, _ = run(
            insert_source(
                db_path,
                user_id=1,
                chat_id=1,
                name="Doc",
                source_type="txt",
                text="chunk one\nchunk two",
                meta={"a": 1},
            )
        )
        chunk_ids = run(
            insert_chunks(
                db_path,
                source_id=source_id,
                chunks=["chunk one", "chunk two"],
                meta={},
            )
        )
        assert len(chunk_ids) == 2

        found = run(search_chunks(db_path, "chunk", limit=5))
        assert found

        by_ids = run(get_chunks_by_ids(db_path, chunk_ids))
        assert len(by_ids) == 2
