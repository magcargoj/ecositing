"""Polite local SQLite cache for HTTP/GIS API responses."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Any


class ResponseCache:
    """Persistent SQLite cache to avoid redundant API calls and wasted compute."""

    def __init__(self, db_path: str | Path, ttl_days: int = 7) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.ttl_seconds = max(0, ttl_days) * 86400
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS api_cache (
                    cache_key TEXT PRIMARY KEY,
                    namespace TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    payload TEXT NOT NULL
                )
                """
            )
            conn.commit()

    @staticmethod
    def make_key(namespace: str, identifier: str, params: dict[str, Any] | None = None) -> str:
        canonical = json.dumps(
            {"ns": namespace, "id": identifier, "params": params or {}},
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def get(
        self,
        namespace: str,
        identifier: str,
        params: dict[str, Any] | None = None,
    ) -> Any | None:
        if self.ttl_seconds <= 0:
            return None
        key = self.make_key(namespace, identifier, params)
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT created_at, payload FROM api_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        created_at, payload = row
        if now - created_at > self.ttl_seconds:
            return None
        return json.loads(payload)

    def set(
        self,
        namespace: str,
        identifier: str,
        payload: Any,
        params: dict[str, Any] | None = None,
    ) -> None:
        key = self.make_key(namespace, identifier, params)
        serialized = json.dumps(payload, default=str)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO api_cache (cache_key, namespace, created_at, payload)
                VALUES (?, ?, ?, ?)
                """,
                (key, namespace, time.time(), serialized),
            )
            conn.commit()
