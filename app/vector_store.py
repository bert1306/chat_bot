from typing import Any, Dict, List

import chromadb
from chromadb.utils import embedding_functions


class VectorStore:
    def __init__(self, path: str, model_name: str) -> None:
        self._client = chromadb.PersistentClient(path=path)
        self._embedder = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=model_name
        )
        self._collection = self._client.get_or_create_collection(
            name="source_chunks",
            embedding_function=self._embedder,
        )

    def add_chunks(
        self,
        *,
        ids: List[str],
        texts: List[str],
        metadatas: List[Dict[str, Any]],
    ) -> None:
        if not ids:
            return
        self._collection.add(ids=ids, documents=texts, metadatas=metadatas)

    def query(self, *, text: str, k: int = 6) -> List[str]:
        if not text:
            return []
        res = self._collection.query(query_texts=[text], n_results=k)
        ids = res.get("ids", [[]])[0]
        return [str(i) for i in ids]
