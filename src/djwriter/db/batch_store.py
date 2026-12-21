# -*- coding: utf-8 -*-
"""批量生成持久化（M3）：batches + batch_items（batch.db）"""
import sqlite3
from typing import Any, Dict, List, Optional

from src.djwriter.utils.path_manager import PathManager


def _db() -> sqlite3.Connection:
    db_path = PathManager.get_article_dir() / "batch.db"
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
            CREATE TABLE IF NOT EXISTS batches(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT,
                platform TEXT DEFAULT '',
                total INTEGER,
                status TEXT DEFAULT 'running',
                created_at TEXT,
                finished_at TEXT
            );
            CREATE TABLE IF NOT EXISTS batch_items(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id INTEGER,
                idx INTEGER,
                status TEXT DEFAULT 'running',
                style TEXT DEFAULT '',
                picked INTEGER DEFAULT 0,
                article_path TEXT DEFAULT '',
                title TEXT DEFAULT '',
                error TEXT DEFAULT '',
                started_at REAL,
                finished_at TEXT
            );
            """
        )
        # 幂等迁移：老库 batch_items 可能缺 style 列。
        # 2026-11-11 修复：原写法 for col_sql in ("ALTER ...") 少逗号=逐字符执行且异常被吞，
        # ALTER 从未生效 → 老库 create_item 报 no such column: style → 批量线程静默死亡卡死 running
        cols = [r[1] for r in conn.execute("PRAGMA table_info(batch_items)").fetchall()]
        if cols and "style" not in cols:
            conn.execute("ALTER TABLE batch_items ADD COLUMN style TEXT DEFAULT ''")
        conn.commit()
    finally:
        conn.close()


def create_batch(topic: str, platform: str, total: int) -> int:
    conn = _db()
    try:
        cur = conn.execute(
            "INSERT INTO batches(topic, platform, total, status, created_at) "
            "VALUES(?,?,?,'running',datetime('now','localtime'))",
            (topic, platform, total),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def create_item(batch_id: int, idx: int, started_at: float, style: str = "") -> int:
    conn = _db()
    try:
        cur = conn.execute(
            "INSERT INTO batch_items(batch_id, idx, status, started_at, style) VALUES(?,?, 'running', ?, ?)",
            (batch_id, idx, started_at, style),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def set_item(iid: int, **fields) -> None:
    if not fields:
        return
    keys = ", ".join(f"{k}=?" for k in fields)
    conn = _db()
    try:
        conn.execute(f"UPDATE batch_items SET {keys} WHERE id=?", (*fields.values(), iid))
        conn.commit()
    finally:
        conn.close()


def mark_picked(iid: int) -> None:
    conn = _db()
    try:
        conn.execute("UPDATE batch_items SET picked=1 WHERE id=?", (iid,))
        conn.commit()
    finally:
        conn.close()


def set_batch_finished(bid: int, status: str = "finished") -> None:
    conn = _db()
    try:
        conn.execute(
            "UPDATE batches SET status=?, finished_at=datetime('now','localtime') WHERE id=?",
            (status, bid),
        )
        conn.commit()
    finally:
        conn.close()


def list_batches() -> List[Dict[str, Any]]:
    conn = _db()
    try:
        batches = [dict(r) for r in conn.execute("SELECT * FROM batches ORDER BY id DESC")]
        for b in batches:
            b["items"] = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM batch_items WHERE batch_id=? ORDER BY idx", (b["id"],)
                )
            ]
        return batches
    finally:
        conn.close()


def get_batch(bid: int) -> Optional[Dict[str, Any]]:
    conn = _db()
    try:
        b = conn.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
        if not b:
            return None
        out = dict(b)
        out["items"] = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM batch_items WHERE batch_id=? ORDER BY idx", (bid,)
            )
        ]
        return out
    finally:
        conn.close()


def claimed_paths(batch_id: int) -> set:
    conn = _db()
    try:
        rows = conn.execute(
            "SELECT article_path FROM batch_items WHERE batch_id=? AND article_path!=''",
            (batch_id,),
        ).fetchall()
        return {r["article_path"] for r in rows}
    finally:
        conn.close()


def delete_batch(bid: int) -> None:
    conn = _db()
    try:
        conn.execute("DELETE FROM batch_items WHERE batch_id=?", (bid,))
        conn.execute("DELETE FROM batches WHERE id=?", (bid,))
        conn.commit()
    finally:
        conn.close()
