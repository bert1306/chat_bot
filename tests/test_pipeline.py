import os
import tempfile
import pytest

from app.db import (
    init_db,
    insert_source,
    insert_chunks,
    search_chunks,
    get_chunks_by_ids,
)
from app.retrieval import build_context, format_citations
from app.vector_store import VectorStore


def run(coro):
    import asyncio
    return asyncio.run(coro)


def _setup_source(db_path: str):
    source_id, _ = run(
        insert_source(
            db_path,
            user_id=1,
            chat_id=1,
            name="Doc",
            source_type="txt",
            text="alpha beta\nunique keyword omega",
            meta={"path": "inline"},
        )
    )
    chunk_ids = run(
        insert_chunks(
            db_path,
            source_id=source_id,
            chunks=["alpha beta", "unique keyword omega"],
            meta={},
        )
    )
    return source_id, chunk_ids


def test_pipeline_source_to_ask_fts_only():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = f"{tmp}/test.db"
        run(init_db(db_path))
        _setup_source(db_path)

        chunks = run(search_chunks(db_path, "keyword", limit=4))
        assert chunks, "FTS should find relevant chunk"

        context, used = build_context(chunks)
        citations = format_citations(used)

        assert "keyword" in context
        assert "S1=Doc#C" in citations


@pytest.mark.skipif(os.getenv("RUN_EMBEDDINGS_TESTS") != "1", reason="Set RUN_EMBEDDINGS_TESTS=1")
def test_pipeline_source_to_ask_hybrid():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = f"{tmp}/test.db"
        run(init_db(db_path))
        _, chunk_ids = _setup_source(db_path)

        store = VectorStore(tmp, os.getenv("EMBEDDINGS_MODEL", "all-MiniLM-L6-v2"))
        store.add_chunks(
            ids=[str(i) for i in chunk_ids],
            texts=["alpha beta", "unique keyword omega"],
            metadatas=[{"source_id": 1}, {"source_id": 1}],
        )
        vec_ids = store.query(text="keyword", k=2)
        chunks = run(get_chunks_by_ids(db_path, [int(i) for i in vec_ids if str(i).isdigit()]))

        assert chunks, "Vector store should return relevant chunk"
        context, used = build_context(chunks)
        citations = format_citations(used)
        assert "keyword" in context
        assert citations
