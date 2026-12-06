"""SQLite persistence layer for resumable jobs, deduplication, quotas, and logs."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional


DEFAULT_SCHEDULE_CONFIG: Dict[str, Any] = {
    "automation_enabled": False,
    "publish_time_ist": "19:00",
    "weekly_target": 8,
    "min_duration_sec": 35,
    "max_duration_sec": 58,
    "weekly_slots": [
        {"day": "Monday", "category": "mythology", "time_ist": "19:00"},
        {"day": "Tuesday", "category": "mystery", "time_ist": "19:00"},
        {"day": "Wednesday", "category": "comedy", "time_ist": "19:00"},
        {"day": "Thursday", "category": "science", "time_ist": "19:00"},
        {"day": "Friday", "category": "mythology", "time_ist": "19:00"},
        {"day": "Saturday", "category": "mystery", "time_ist": "19:00"},
        {"day": "Sunday", "category": "comedy", "time_ist": "19:00"},
        {"day": "Sunday", "category": "science", "time_ist": "21:00"},
    ],
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Thread-safe SQLite wrapper using WAL mode for crash resilience."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS stories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    topic_seed TEXT NOT NULL,
                    title TEXT NOT NULL,
                    hook TEXT NOT NULL,
                    content_hash TEXT NOT NULL UNIQUE,
                    script_json TEXT NOT NULL,
                    provider_used TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_uid TEXT NOT NULL UNIQUE,
                    category TEXT NOT NULL,
                    scheduled_publish_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    current_stage TEXT NOT NULL,
                    story_id INTEGER REFERENCES stories(id),
                    voice_path TEXT,
                    subtitle_path TEXT,
                    visual_manifest_json TEXT,
                    video_path TEXT,
                    qc_report_json TEXT,
                    youtube_video_id TEXT,
                    youtube_url TEXT,
                    upload_hash TEXT,
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS usage_counters (
                    provider TEXT NOT NULL,
                    usage_date TEXT NOT NULL,
                    request_count INTEGER NOT NULL DEFAULT 0,
                    daily_limit INTEGER NOT NULL,
                    PRIMARY KEY (provider, usage_date)
                );

                CREATE TABLE IF NOT EXISTS event_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    level TEXT NOT NULL,
                    component TEXT NOT NULL,
                    message TEXT NOT NULL,
                    details_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS analytics_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    youtube_video_id TEXT NOT NULL,
                    views INTEGER NOT NULL DEFAULT 0,
                    likes INTEGER NOT NULL DEFAULT 0,
                    comments INTEGER NOT NULL DEFAULT 0,
                    captured_at TEXT NOT NULL
                );
                """
            )
            row = conn.execute(
                "SELECT value_json FROM settings WHERE key = ?", ("schedule_config",)
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                    ("schedule_config", json.dumps(DEFAULT_SCHEDULE_CONFIG), utc_now_iso()),
                )

    def log_event(
        self, level: str, component: str, message: str, details: Optional[Dict[str, Any]] = None
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO event_logs (level, component, message, details_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (level.upper(), component, message, json.dumps(details or {}), utc_now_iso()),
            )

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.connect() as conn:
            row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
            return json.loads(row["value_json"]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
                """,
                (key, json.dumps(value), utc_now_iso()),
            )

    def check_and_increment_quota(self, provider: str, daily_limit: int) -> bool:
        """Enforce zero-budget free-tier daily caps atomically."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self.connect() as conn:
            row = conn.execute(
                "SELECT request_count FROM usage_counters WHERE provider = ? AND usage_date = ?",
                (provider, today),
            ).fetchone()
            current = int(row["request_count"]) if row else 0
            if current >= daily_limit:
                return False
            if row is None:
                conn.execute(
                    "INSERT INTO usage_counters (provider, usage_date, request_count, daily_limit) VALUES (?, ?, 1, ?)",
                    (provider, today, daily_limit),
                )
            else:
                conn.execute(
                    "UPDATE usage_counters SET request_count = request_count + 1, daily_limit = ? WHERE provider = ? AND usage_date = ?",
                    (daily_limit, provider, today),
                )
            return True

    def get_today_usage(self) -> List[Dict[str, Any]]:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT provider, usage_date, request_count, daily_limit FROM usage_counters WHERE usage_date = ?",
                (today,),
            ).fetchall()
            return [dict(r) for r in rows]

    def story_hash_exists(self, content_hash: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM stories WHERE content_hash = ?", (content_hash,)
            ).fetchone()
            return row is not None

    def list_recent_stories(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, category, topic_seed, title, hook, content_hash, script_json, provider_used, created_at FROM stories ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def save_story(
        self,
        category: str,
        topic_seed: str,
        title: str,
        hook: str,
        content_hash: str,
        script_data: Dict[str, Any],
        provider_used: str,
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO stories (category, topic_seed, title, hook, content_hash, script_json, provider_used, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    category,
                    topic_seed,
                    title,
                    hook,
                    content_hash,
                    json.dumps(script_data, ensure_ascii=False),
                    provider_used,
                    utc_now_iso(),
                ),
            )
            return int(cur.lastrowid)

    def create_job(self, job_uid: str, category: str, scheduled_publish_at: str) -> int:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO jobs (job_uid, category, scheduled_publish_at, status, current_stage, created_at, updated_at)
                VALUES (?, ?, ?, 'queued', 'queued', ?, ?)
                """,
                (job_uid, category, scheduled_publish_at, now, now),
            )
            return int(cur.lastrowid)

    def get_job(self, job_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return dict(row) if row else None

    def update_job(self, job_id: int, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_at"] = utc_now_iso()
        assignments = ", ".join(f"{k} = ?" for k in fields.keys())
        values = list(fields.values()) + [job_id]
        with self.connect() as conn:
            conn.execute(f"UPDATE jobs SET {assignments} WHERE id = ?", values)

    def list_jobs(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def list_resumable_jobs(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM jobs
                WHERE status IN ('queued', 'in_progress')
                ORDER BY id ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def upload_hash_exists(self, upload_hash: str) -> bool:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM jobs WHERE upload_hash = ? AND youtube_video_id IS NOT NULL",
                (upload_hash,),
            ).fetchone()
            return row is not None

    def list_logs(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM event_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def save_analytics_snapshot(
        self, youtube_video_id: str, views: int, likes: int, comments: int
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO analytics_snapshots (youtube_video_id, views, likes, comments, captured_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (youtube_video_id, views, likes, comments, utc_now_iso()),
            )

    def get_latest_analytics(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT a.*
                FROM analytics_snapshots a
                INNER JOIN (
                    SELECT youtube_video_id, MAX(id) AS max_id
                    FROM analytics_snapshots
                    GROUP BY youtube_video_id
                ) latest ON a.id = latest.max_id
                ORDER BY a.id DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]
