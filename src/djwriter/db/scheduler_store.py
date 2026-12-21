# -*- coding: utf-8 -*-
"""定时任务持久化（M2）：sched_tasks 表（scheduler.db）"""
import sqlite3
from typing import Any, Dict, List, Optional

from src.djwriter.utils.path_manager import PathManager


def _db() -> sqlite3.Connection:
    db_path = PathManager.get_article_dir() / "scheduler.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    conn = _db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sched_tasks(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                task_type TEXT DEFAULT 'generate',
                topic TEXT,
                platform TEXT DEFAULT '',
                schedule_type TEXT,
                schedule_value TEXT,
                enabled INTEGER DEFAULT 1,
                last_status TEXT DEFAULT '从未执行',
                last_run TEXT DEFAULT '',
                created_at TEXT
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


def list_all() -> List[Dict[str, Any]]:
    conn = _db()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM sched_tasks ORDER BY id DESC")]
    finally:
        conn.close()


def get(tid: int) -> Optional[Dict[str, Any]]:
    conn = _db()
    try:
        row = conn.execute("SELECT * FROM sched_tasks WHERE id=?", (tid,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def create(name: str, topic: str, schedule_type: str, schedule_value: str, platform: str = "") -> int:
    conn = _db()
    try:
        cur = conn.execute(
            "INSERT INTO sched_tasks(name, task_type, topic, platform, schedule_type, schedule_value, created_at) "
            "VALUES(?,?,?,?,?,?,datetime('now','localtime'))",
            (name, "generate", topic, platform, schedule_type, schedule_value),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def delete(tid: int) -> None:
    conn = _db()
    try:
        conn.execute("DELETE FROM sched_tasks WHERE id=?", (tid,))
        conn.commit()
    finally:
        conn.close()


def set_enabled(tid: int, enabled: bool) -> None:
    conn = _db()
    try:
        conn.execute("UPDATE sched_tasks SET enabled=? WHERE id=?", (1 if enabled else 0, tid))
        conn.commit()
    finally:
        conn.close()


def set_result(tid: int, last_status: str, last_run: str) -> None:
    conn = _db()
    try:
        conn.execute(
            "UPDATE sched_tasks SET last_status=?, last_run=? WHERE id=?",
            (last_status, last_run, tid),
        )
        conn.commit()
    finally:
        conn.close()
