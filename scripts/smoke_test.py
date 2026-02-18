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


def assert_true(cond, msg):
    if not cond:
        raise AssertionError(msg)


def main():
    urls, tags = extract_info("Сделать задачу и https://example.com #Tag")
    assert_true("https://example.com" in urls, "URL extraction failed")
    assert_true("tag" in tags, "Tag extraction failed")
    assert_true(guess_kind("task buy milk") == "task", "guess_kind task failed")
    assert_true(guess_kind("обычная заметка") == "note", "guess_kind note failed")

    out = format_results([
        {
            "created_at": "2024-01-01T10:00:00+00:00",
            "kind": "note",
            "text": "hello",
            "tags": "work,urgent",
        }
    ])
    assert_true("note" in out and "hello" in out, "format_results failed")

    ctx, used = build_context([
        {"source_name": "Doc", "chunk_index": 1, "text": "aaa"},
        {"source_name": "Doc", "chunk_index": 2, "text": "bbb"},
    ])
    assert_true("[S1]" in ctx and "chunk 1" in ctx, "build_context failed")
    assert_true(len(used) == 2, "build_context used failed")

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
        assert_true(item_id > 0, "insert_item failed")

        rows = run(search_items(db_path, "hello", limit=5))
        assert_true(rows, "search_items failed")

        source_id = run(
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
        assert_true(len(chunk_ids) == 2, "insert_chunks failed")

        found = run(search_chunks(db_path, "chunk", limit=5))
        assert_true(found, "search_chunks failed")

        by_ids = run(get_chunks_by_ids(db_path, chunk_ids))
        assert_true(len(by_ids) == 2, "get_chunks_by_ids failed")

    print("OK: smoke tests passed")


if __name__ == "__main__":
    main()
