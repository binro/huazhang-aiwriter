# -*- coding: utf-8 -*-
"""数据看板（M9）：聚合 素材库/批量/定时/发布 四域指标"""
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from src.djwriter.core import publisher
from src.djwriter.db import batch_store, library
from src.djwriter.utils.path_manager import PathManager


def _unattended_stats() -> dict:
    db = PathManager.get_article_dir() / "unattended.db"
    if not db.exists():
        return {"total": 0, "enabled": 0, "ok": 0, "fail": 0, "recent": []}
    import sqlite3
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM unattended ORDER BY id DESC")]
    except Exception:
        rows = []
    finally:
        conn.close()
    ok = sum(1 for r in rows if (r.get("last_status") or "").startswith(("生成完成", "发布完成")))
    fail = sum(1 for r in rows if "失败" in (r.get("last_status") or ""))
    return {
        "total": len(rows),
        "enabled": sum(1 for r in rows if r.get("enabled")),
        "ok": ok,
        "fail": fail,
        "recent": [
            {"name": r.get("name"), "gen_time": r.get("gen_time"), "publish": r.get("publish"),
             "status": (r.get("last_status") or "")[:40], "last_run": (r.get("last_run") or "")[:16]}
            for r in rows[:5]
        ],
    }


def _sched_stats() -> dict:
    db = PathManager.get_article_dir() / "scheduler.db"
    if not db.exists():
        return {"total": 0, "enabled": 0, "last_ok": 0, "last_fail": 0, "recent": []}
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM sched_tasks ORDER BY id DESC")]
    finally:
        conn.close()
    return {
        "total": len(rows),
        "enabled": sum(1 for r in rows if r.get("enabled")),
        "last_ok": sum(1 for r in rows if (r.get("last_status") or "").lower() in ("success", "ok", "completed")),
        "last_fail": sum(1 for r in rows if (r.get("last_status") or "").lower() in ("failed", "error", "fail")),
        "recent": rows[:5],
    }


def _to_dt(v):
    try:
        return datetime.fromtimestamp(float(v))
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(str(v))
        except ValueError:
            return None


def _library_stats() -> dict:
    library.init_db()
    meta = list(library.all_meta().values())
    now = datetime.now()
    by_day = []
    days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
    mtimes = [_to_dt(m.get("mtime")) for m in meta]
    for day in days:
        n = sum(1 for d in mtimes if d and d.strftime("%Y-%m-%d") == day)
        by_day.append({"day": day[5:], "count": n})
    words = sum(int(m.get("word_count") or 0) for m in meta)
    return {
        "articles": len(meta),
        "favorites": sum(1 for m in meta if m.get("favorite")),
        "words": words,
        "by_day": by_day,
    }


def _batch_stats() -> dict:
    batches = batch_store.list_batches()
    items = [it for b in batches for it in b["items"]]
    done = [it for it in items if it["status"] in ("completed", "failed")]
    ok = sum(1 for it in items if it["status"] == "completed")
    return {
        "batches": len(batches),
        "items": len(items),
        "completed": ok,
        "success_rate": round(ok * 100 / len(done)) if done else 0,
        "recent": [
            {"topic": b["topic"], "status": b["status"], "created_at": b["created_at"], "items": len(b["items"])}
            for b in batches[:3]
        ],
    }


def _publish_stats() -> dict:
    runs = publisher.recent_runs(100)
    return {
        "total": len(runs),
        "ok": sum(1 for r in runs if r.get("ok")),
        "recent": [
            {"platform": r.get("platform"), "ok": r.get("ok"), "detail": (r.get("detail") or "")[:60], "title": (r.get("title") or "")[:24], "at": r.get("at")}
            for r in runs[-5:]
        ],
    }


def dashboard() -> dict:
        try:
            from src.djwriter.core import llm_usage

            llm = llm_usage.stats()
        except Exception:
            llm = {"today": {"prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0, "total_tokens": 0},
                   "week": {"prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0},
                   "month": {"prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0}}
        return {
        "library": _library_stats(),
        "batch": _batch_stats(),
        "scheduler": _sched_stats(),
        "unattended": _unattended_stats(),
        "publish": _publish_stats(),
        "llm": llm,
        "generated_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
    }
