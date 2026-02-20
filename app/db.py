import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import hashlib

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

CREATE_REMINDERS = """
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    due_at TEXT NOT NULL,
    sent INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
"""
CREATE_INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_items_created ON items(created_at);",
    "CREATE INDEX IF NOT EXISTS idx_items_user_chat ON items(user_id, chat_id);",
    "CREATE INDEX IF NOT EXISTS idx_items_hash ON items(chat_id, hash);",
    "CREATE INDEX IF NOT EXISTS idx_sources_user_chat ON sources(user_id, chat_id);",
    "CREATE INDEX IF NOT EXISTS idx_sources_hash ON sources(chat_id, hash);",
    "CREATE INDEX IF NOT EXISTS idx_chunks_source ON source_chunks(source_id);",
    "CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(due_at, sent);",
]


async def _ensure_column(db: aiosqlite.Connection, table: str, column: str, col_type: str) -> None:
    rows = await db.execute_fetchall(f"PRAGMA table_info({table})")
    cols = {r[1] for r in rows}
    if column not in cols:
        await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")


def _hash_payload(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def init_db(db_path: str) -> None:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute(CREATE_ITEMS)
        await db.execute(CREATE_FTS)
        await db.execute(CREATE_SOURCES)
        await db.execute(CREATE_CHUNKS)
        await db.execute(CREATE_CHUNKS_FTS)
        await db.execute(CREATE_REMINDERS)
        await _ensure_column(db, "items", "hash", "TEXT")
        await _ensure_column(db, "sources", "hash", "TEXT")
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
    file_uid = (file_meta or {}).get("file_unique_id") or (file_meta or {}).get("file_id")
    payload = {
        "kind": kind,
        "text": text or "",
        "tags": tags,
        "urls": urls,
        "file_uid": file_uid or "",
    }
    item_hash = _hash_payload(payload)

    async with aiosqlite.connect(db_path) as db:
        existing = await db.execute_fetchall(
            "SELECT id FROM items WHERE chat_id = ? AND hash = ? LIMIT 1",
            (chat_id, item_hash),
        )
        if existing:
            return int(existing[0][0])
        cursor = await db.execute(
            """
            INSERT INTO items (user_id, chat_id, msg_id, kind, text, tags, urls, file_meta, raw_json, created_at, hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, chat_id, msg_id, kind, text, tags_str, urls_str, file_meta_str, raw_json_str, created_at, item_hash),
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
) -> tuple[int, bool]:
    created_at = datetime.now(timezone.utc).isoformat()
    meta_str = json.dumps(meta, ensure_ascii=False) if meta else ""
    source_hash = _hash_payload({"text": text or "", "name": name or ""})

    async with aiosqlite.connect(db_path) as db:
        existing = await db.execute_fetchall(
            "SELECT id FROM sources WHERE chat_id = ? AND hash = ? LIMIT 1",
            (chat_id, source_hash),
        )
        if existing:
            return int(existing[0][0]), False
        cursor = await db.execute(
            """
            INSERT INTO sources (user_id, chat_id, name, source_type, text, meta, created_at, hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, chat_id, name, source_type, text, meta_str, created_at, source_hash),
        )
        await db.commit()
        return cursor.lastrowid, True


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
        rows = await db.execute_fetchall(
            "SELECT * FROM sources WHERE id = ?",
            (source_id,),
        )
        return dict(rows[0]) if rows else {}


async def get_latest_source(db_path: str, chat_id: int) -> Dict[str, Any]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall(
            "SELECT * FROM sources WHERE chat_id = ? ORDER BY id DESC LIMIT 1",
            (chat_id,),
        )
        return dict(rows[0]) if rows else {}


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
            (_escape_fts_query(query), limit),
        )
        return [dict(r) for r in rows]


def _escape_fts_query(query: str) -> str:
    if not query:
        return ""
    # Replace characters that break FTS5 query syntax
    bad = [",", ":", ";", "!", "?", "(", ")", "[", "]", "{", "}", "\"", "'"]
    for ch in bad:
        query = query.replace(ch, " ")
    return " ".join(query.split())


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


async def count_files(db_path: str, chat_id: int) -> int:
    async with aiosqlite.connect(db_path) as db:
        rows = await db.execute_fetchall(
            "SELECT COUNT(*) FROM items WHERE chat_id = ? AND file_meta != ''",
            (chat_id,),
        )
        return int(rows[0][0]) if rows else 0


async def count_sources(db_path: str, chat_id: int) -> int:
    async with aiosqlite.connect(db_path) as db:
        rows = await db.execute_fetchall(
            "SELECT COUNT(*) FROM sources WHERE chat_id = ?",
            (chat_id,),
        )
        return int(rows[0][0]) if rows else 0


async def count_forwarded(db_path: str, chat_id: int) -> int:
    async with aiosqlite.connect(db_path) as db:
        rows = await db.execute_fetchall(
            "SELECT COUNT(*) FROM items WHERE chat_id = ? AND raw_json LIKE '%\"forward_date\"%'",  # simple marker
            (chat_id,),
        )
        return int(rows[0][0]) if rows else 0


async def count_items(db_path: str, chat_id: int) -> int:
    async with aiosqlite.connect(db_path) as db:
        rows = await db.execute_fetchall(
            "SELECT COUNT(*) FROM items WHERE chat_id = ?",
            (chat_id,),
        )
        return int(rows[0][0]) if rows else 0


async def insert_reminder(db_path: str, *, user_id: int, chat_id: int, text: str, due_at: str) -> int:
    created_at = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(
            "INSERT INTO reminders (user_id, chat_id, text, due_at, sent, created_at) VALUES (?, ?, ?, ?, 0, ?)",
            (user_id, chat_id, text, due_at, created_at),
        )
        await db.commit()
        return cursor.lastrowid


async def fetch_due_reminders(db_path: str, now_iso: str, limit: int = 20) -> List[Dict[str, Any]]:
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute_fetchall(
            "SELECT * FROM reminders WHERE sent = 0 AND due_at <= ? ORDER BY due_at ASC LIMIT ?",
            (now_iso, limit),
        )
        return [dict(r) for r in rows]


async def mark_reminder_sent(db_path: str, reminder_id: int) -> None:
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "UPDATE reminders SET sent = 1 WHERE id = ?",
            (reminder_id,),
        )
        await db.commit()
