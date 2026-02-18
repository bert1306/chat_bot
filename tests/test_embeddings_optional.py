import os
import tempfile
import pytest

from app.vector_store import VectorStore


@pytest.mark.skipif(os.getenv("RUN_EMBEDDINGS_TESTS") != "1", reason="Set RUN_EMBEDDINGS_TESTS=1")
def test_vector_store_roundtrip():
    with tempfile.TemporaryDirectory() as tmp:
        store = VectorStore(tmp, os.getenv("EMBEDDINGS_MODEL", "all-MiniLM-L6-v2"))
        store.add_chunks(
            ids=["1", "2"],
            texts=["hello world", "buy milk"],
            metadatas=[{"source_id": 1}, {"source_id": 1}],
        )
        ids = store.query(text="hello", k=1)
        assert ids
