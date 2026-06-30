import hashlib
import json
import os
import time

import aiosqlite

from core.models import FinalReport, ResearchRequest

_SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, chat_id INTEGER, query TEXT, level TEXT,
    report TEXT, created_at REAL
);
CREATE TABLE IF NOT EXISTS cache (
    query_hash TEXT PRIMARY KEY, report TEXT, created_at REAL
);
"""


def normalize_query(q: str) -> str:
    return " ".join(q.lower().split())


def query_hash(q: str) -> str:
    return hashlib.sha256(normalize_query(q).encode("utf-8")).hexdigest()


class Repository:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    async def init(self) -> None:
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(_SCHEMA)
            await db.commit()

    async def get_cached(self, query: str, ttl: int, now: float | None = None) -> FinalReport | None:
        now = time.time() if now is None else now
        h = query_hash(query)
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT report, created_at FROM cache WHERE query_hash = ?", (h,)
            ) as cur:
                row = await cur.fetchone()
        if row is None:
            return None
        report_json, created_at = row
        if now - created_at > ttl:
            return None
        return FinalReport.model_validate_json(report_json)

    async def save(self, req: ResearchRequest, report: FinalReport, now: float | None = None) -> None:
        now = time.time() if now is None else now
        report_json = report.model_dump_json()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO requests (user_id, chat_id, query, level, report, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (req.user_id, req.chat_id, req.query, req.level, report_json, now),
            )
            await db.execute(
                "INSERT OR REPLACE INTO cache (query_hash, report, created_at) VALUES (?, ?, ?)",
                (query_hash(req.query), report_json, now),
            )
            await db.commit()

    async def cache_get_json(self, key: str, ttl: int, now: float | None = None) -> dict | None:
        now = time.time() if now is None else now
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT report, created_at FROM cache WHERE query_hash = ?", (key,)
            ) as cur:
                row = await cur.fetchone()
        if row is None:
            return None
        value_json, created_at = row
        if now - created_at > ttl:
            return None
        return json.loads(value_json)

    async def cache_put_json(self, key: str, value: dict, now: float | None = None) -> None:
        now = time.time() if now is None else now
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO cache (query_hash, report, created_at) VALUES (?, ?, ?)",
                (key, json.dumps(value), now),
            )
            await db.commit()
