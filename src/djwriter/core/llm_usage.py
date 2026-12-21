# -*- coding: utf-8 -*-
"""LLM 消耗记录：token 用量与费用（crew 子进程 / llm_client 双路写入同一库）"""
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from src.djwriter.utils.path_manager import PathManager


def _db():
    d = PathManager.get_article_dir()
    d.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(d / "llm_usage.db"), timeout=15)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = _db()
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS usage(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT,
                model TEXT,
                kind TEXT DEFAULT '',
                prompt_tokens INTEGER DEFAULT 0,
                completion_tokens INTEGER DEFAULT 0,
                cost_usd REAL DEFAULT 0
            )"""
        )
        conn.commit()
    finally:
        conn.close()


def record(model: str, prompt_tokens: int, completion_tokens: int, cost_usd: float = 0.0, kind: str = ""):
    try:
        init_db()
        conn = _db()
        conn.execute(
            "INSERT INTO usage(ts,model,kind,prompt_tokens,completion_tokens,cost_usd) "
            "VALUES(datetime('now','localtime'),?,?,?,?,?)",
            (str(model or "")[:60], str(kind)[:20], int(prompt_tokens or 0), int(completion_tokens or 0), float(cost_usd or 0)),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass


def stats() -> dict:
    """今日 / 近7天 / 近30天 的 token 与费用"""
    try:
        init_db()
        conn = _db()
        now = datetime.now()
        out = {}
        for label, days in (("today", 0), ("week", 7), ("month", 30)):
            if days == 0:
                since = now.strftime("%Y-%m-%d 00:00:00")
            else:
                since = (now - timedelta(days=days)).strftime("%Y-%m-%d 00:00:00")
            row = conn.execute(
                "SELECT COALESCE(SUM(prompt_tokens),0), COALESCE(SUM(completion_tokens),0), COALESCE(SUM(cost_usd),0) "
                "FROM usage WHERE ts >= ?",
                (since,),
            ).fetchone()
            out[label] = {"prompt_tokens": row[0], "completion_tokens": row[1], "cost_usd": round(row[2], 4)}
        conn.close()
        out["today"]["total_tokens"] = out["today"]["prompt_tokens"] + out["today"]["completion_tokens"]
        return out
    except Exception:
        return {
            "today": {"prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0, "total_tokens": 0},
            "week": {"prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0},
            "month": {"prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0},
        }


class CrewUsageHandler:
    """crewai/litellm 全局回调（在 crew 子进程中注册）"""

    def __init__(self):
        self.model = ""
        self.kind = "crew"

    def log_success_event(self, kwargs, response_obj, start_time, end_time):
        try:
            usage = getattr(response_obj, "usage", None)
            pt = getattr(usage, "prompt_tokens", 0) or 0
            ct = getattr(usage, "completion_tokens", 0) or 0
            model = getattr(response_obj, "model", "") or self.model
            cost = 0.0
            try:
                import litellm

                cost = litellm.completion_cost(completion_response=response_obj) or 0.0
            except Exception:
                cost = 0.0
            record(model, pt, ct, cost, self.kind)
        except Exception:
            pass

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        self.log_success_event(kwargs, response_obj, start_time, end_time)
