import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List

import aiosqlite


CREATE_ITEMS = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    msg_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    text TEXT,
    tags TEXT,
    urls TEXT,
    file_meta TEXT,
    raw_json TEXT,
    created_at TEXT NOT NULL
);
"""

CREATE_FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
    text,
    item_id UNINDEXED
);
"""

CREATE_SOURCES = """
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    text TEXT,
    meta TEXT,
    created_at TEXT NOT NULL
);
"""

CREATE_CHUNKS = """
CREATE TABLE IF NOT EXISTS source_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL,
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    meta TEXT,
    FOREIGN KEY(source_id) REFERENCES sources(id)
);
"""

CREATE_CHUNKS_FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS source_chunks_fts USING fts5(
    text,
    chunk_id UNINDEXED
);
"""

CREATE_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_items_created ON items(created_at);",
    "CREATE INDEX IF NOT EXISTS idx_items_user_chat ON items(user_id, chat_id);",
    "CREATE INDEX IF NOT EXISTS idx_sources_user_chat ON sources(user_id, chat_id);",
    "CREATE INDEX IF NOT EXISTS idx_chunks_source ON source_chunks(source_id);",
]


async def init_db(db_path: str) -> None:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute(CREATE_ITEMS)
        await db.execute(CREATE_FTS)
        await db.execute(CREATE_SOURCES)
        await db.execute(CREATE_CHUNKS)
        await db.execute(CREATE_CHUNKS_FTS)
        for stmt in CREATE_INDEXES:
            await db.execute(stmt)
        await db.commit()


async def insert_item(
    db_path: str,
    *,
    user_id: int,
    chat_id: int,
    msg_id: int,
    kind: str,
    text: str,
    tags: List[str],
    urls: List[str],
    file_meta: Dict[str, Any],
    raw_json: Dict[str, Any],
) -> int:
    created_at = datetime.now(timezone.utc).isoformat()
    tags_str = ",".join(tags) if tags else ""
    urls_str = ",".join(urls) if urls else ""
    file_meta_str = json.dumps(file_meta, ensure_ascii=False) if file_meta else ""
    raw_json_str = json.dumps(raw_json, ensure_ascii=False) if raw_json else ""

    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO items (user_id, chat_id, msg_id, kind, text, tags, urls, file_meta, raw_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, chat_id, msg_id, kind, text, tags_str, urls_str, file_meta_str, raw_json_str, created_at),
        )
        item_id = cursor.lastrowid
        await db.execute(
            "INSERT INTO items_fts (text, item_id) VALUES (?, ?)",
            (text or "", item_id),
        )
        await db.commit()
        return item_id


async def search_items(db_path: str, query: str, limit: int = 10) -> List[Dict[str, Any]]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        if not query:
            rows = await db.execute_fetchall(
                "SELECT * FROM items ORDER BY id DESC LIMIT ?", (limit,)
            )
        else:
            rows = await db.execute_fetchall(
                """
                SELECT items.*
                FROM items
                JOIN items_fts ON items_fts.item_id = items.id
                WHERE items_fts MATCH ?
                ORDER BY bm25(items_fts)
                LIMIT ?
                """,
                (query, limit),
            )
        return [dict(r) for r in rows]


async def insert_source(
    db_path: str,
    *,
    user_id: int,
    chat_id: int,
    name: str,
    source_type: str,
    text: str,
    meta: Dict[str, Any],
) -> int:
    created_at = datetime.now(timezone.utc).isoformat()
    meta_str = json.dumps(meta, ensure_ascii=False) if meta else ""

    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO sources (user_id, chat_id, name, source_type, text, meta, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, chat_id, name, source_type, text, meta_str, created_at),
        )
        await db.commit()
        return cursor.lastrowid


async def insert_chunks(
    db_path: str,
    *,
    source_id: int,
    chunks: List[str],
    meta: Dict[str, Any],
) -> List[int]:
    meta_str = json.dumps(meta, ensure_ascii=False) if meta else ""
    chunk_ids: List[int] = []
    async with aiosqlite.connect(db_path) as db:
        for idx, text in enumerate(chunks, start=1):
            cursor = await db.execute(
                """
                INSERT INTO source_chunks (source_id, chunk_index, text, meta)
                VALUES (?, ?, ?, ?)
                """,
                (source_id, idx, text, meta_str),
            )
            chunk_id = cursor.lastrowid
            chunk_ids.append(chunk_id)
            await db.execute(
                "INSERT INTO source_chunks_fts (text, chunk_id) VALUES (?, ?)",
                (text, chunk_id),
            )
        await db.commit()
    return chunk_ids


async def list_sources(db_path: str, chat_id: int, limit: int = 10) -> List[Dict[str, Any]]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall(
            "SELECT id, name, source_type, created_at FROM sources WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
            (chat_id, limit),
        )
        return [dict(r) for r in rows]


async def get_source(db_path: str, source_id: int) -> Dict[str, Any]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        row = await db.execute_fetchone(
            "SELECT * FROM sources WHERE id = ?",
            (source_id,),
        )
        return dict(row) if row else {}


async def get_latest_source(db_path: str, chat_id: int) -> Dict[str, Any]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        row = await db.execute_fetchone(
            "SELECT * FROM sources WHERE chat_id = ? ORDER BY id DESC LIMIT 1",
            (chat_id,),
        )
        return dict(row) if row else {}


async def search_chunks(db_path: str, query: str, limit: int = 6) -> List[Dict[str, Any]]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall(
            """
            SELECT source_chunks.*, sources.name AS source_name
            FROM source_chunks
            JOIN source_chunks_fts ON source_chunks_fts.chunk_id = source_chunks.id
            JOIN sources ON sources.id = source_chunks.source_id
            WHERE source_chunks_fts MATCH ?
            ORDER BY bm25(source_chunks_fts)
            LIMIT ?
            """,
            (query, limit),
        )
        return [dict(r) for r in rows]


async def get_chunks_by_ids(db_path: str, ids: List[int]) -> List[Dict[str, Any]]:
    if not ids:
        return []
    placeholders = ",".join(["?"] * len(ids))
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall(
            f"""
            SELECT source_chunks.*, sources.name AS source_name
            FROM source_chunks
            JOIN sources ON sources.id = source_chunks.source_id
            WHERE source_chunks.id IN ({placeholders})
            """,
            ids,
        )
        return [dict(r) for r in rows]


async def load_chunks_for_source(db_path: str, source_id: int, limit: int = 12) -> List[Dict[str, Any]]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall(
            """
            SELECT source_chunks.*, sources.name AS source_name
            FROM source_chunks
            JOIN sources ON sources.id = source_chunks.source_id
            WHERE source_chunks.source_id = ?
            ORDER BY source_chunks.chunk_index ASC
            LIMIT ?
            """,
            (source_id, limit),
        )
        return [dict(r) for r in rows]
