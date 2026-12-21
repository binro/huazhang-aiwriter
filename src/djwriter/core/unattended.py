# -*- coding: utf-8 -*-
"""无人值守任务中心（原定时任务升级）：一条龙流水线

任务字段：每天 gen_time 生成（选题模式：指定话题/热点抽样/智能选题）→ 可选自动去AI味
→ 到 publish_time 自动发布到勾选平台 → 回写状态与发布结果 → 数据看板汇总。

实现：守护线程每 20s 扫描 unattended.db；
- stage='': 未生成。当天到达 gen_time 且今天未生成 → 调 /api/generate（内部 HTTP，复用整条链路+锁）
- stage='wait_publish': 已生成。到达 publish_time → POST /api/publish/run → 回写结果
"""
import json
import sqlite3
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from src.djwriter.utils.path_manager import PathManager

DB_NAME = "unattended.db"
_check_interval = 20
_thread = None
_started = False
_lock = threading.Lock()
BASE = "http://127.0.0.1:27020"


def _db() -> sqlite3.Connection:
    db_path = PathManager.get_article_dir() / DB_NAME
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    conn = _db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS unattended_runs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER,
                task_name TEXT,
                status TEXT,
                detail TEXT DEFAULT '',
                article TEXT DEFAULT '',
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS unattended_runs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER,
                task_name TEXT,
                status TEXT,
                detail TEXT DEFAULT '',
                article TEXT DEFAULT '',
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS unattended(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                gen_time TEXT,
                topic_mode TEXT DEFAULT '指定话题',
                topic_value TEXT DEFAULT '',
                platform TEXT DEFAULT '',
                publish INTEGER DEFAULT 0,
                publish_time TEXT DEFAULT '',
                publish_platforms TEXT DEFAULT '[]',
                auto_deai INTEGER DEFAULT 1,
                auto_image INTEGER DEFAULT 0,
                image_count INTEGER DEFAULT 3,
                style TEXT DEFAULT '微信公众号',
                run_now INTEGER DEFAULT 0,
                enabled INTEGER DEFAULT 1,
                stage TEXT DEFAULT '',
                last_status TEXT DEFAULT '',
                last_run TEXT DEFAULT '',
                last_article TEXT DEFAULT '',
                last_detail TEXT DEFAULT '',
                last_gen_date TEXT DEFAULT '',
                created_at TEXT
            );
            """
        )
        for col_sql in (
            "ALTER TABLE unattended ADD COLUMN auto_image INTEGER DEFAULT 0",
            "ALTER TABLE unattended ADD COLUMN image_count INTEGER DEFAULT 3",
            "ALTER TABLE unattended ADD COLUMN style TEXT DEFAULT '微信公众号'",
            "ALTER TABLE unattended ADD COLUMN run_now INTEGER DEFAULT 0",
            "ALTER TABLE unattended ADD COLUMN freq TEXT DEFAULT 'daily'",
            "ALTER TABLE unattended ADD COLUMN week_days TEXT DEFAULT ''",
            "ALTER TABLE unattended ADD COLUMN interval_days INTEGER DEFAULT 1",
            "ALTER TABLE unattended ADD COLUMN publish_mode TEXT DEFAULT 'draft'",
        ):
            try:
                conn.execute(col_sql)
            except Exception:
                pass  # 列已存在
        for _col, _ddl in (("styles", "TEXT DEFAULT '[]'"),):
            try:
                conn.execute(f"ALTER TABLE unattended ADD COLUMN {_col} {_ddl}")
            except Exception:
                pass
        conn.commit()
    finally:
        conn.close()


def list_tasks() -> list:
    conn = _db()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM unattended ORDER BY id DESC")]
        for r in rows:
            try:
                r["publish_platforms"] = json.loads(r.get("publish_platforms") or "[]")
            except Exception:
                r["publish_platforms"] = []
            try:
                r["next_run"] = next_run_at(r)
            except Exception:
                r["next_run"] = ""
        return rows
    finally:
        conn.close()


def create_task(**f) -> int:
    conn = _db()
    try:
        cur = conn.execute(
            "INSERT INTO unattended(name,gen_time,topic_mode,topic_value,platform,publish,"
            "publish_time,publish_platforms,auto_deai,auto_image,image_count,style,styles,enabled,"
            "freq,week_days,interval_days,publish_mode,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'))",
            (
                f.get("name", "无人值守任务"),
                f.get("gen_time", "08:00"),
                f.get("topic_mode", "指定话题"),
                f.get("topic_value", ""),
                f.get("platform", ""),
                1 if f.get("publish") else 0,
                f.get("publish_time", ""),
                json.dumps(f.get("publish_platforms", []), ensure_ascii=False),
                1 if f.get("auto_deai", True) else 0,
                1 if f.get("auto_image") else 0,
                max(1, min(6, int(f.get("image_count") or 3))),
                f.get("style", "微信公众号"),
                json.dumps(f.get("styles") or [], ensure_ascii=False) if isinstance(f.get("styles"), list) else (f.get("styles") or "[]"),                1 if f.get("enabled", True) else 0,
                f.get("freq", "daily"),
                f.get("week_days", ""),
                max(1, int(f.get("interval_days") or 1)),
                f.get("publish_mode", "draft"),
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def update_task(tid: int, **f) -> None:
    allowed = {
        "name", "gen_time", "topic_mode", "topic_value", "platform", "publish",
        "publish_time", "auto_deai", "enabled", "freq", "week_days", "interval_days", "publish_mode", "stage", "last_status", "last_run",
        "last_article", "last_detail", "last_gen_date", "run_now",
        "styles",
    }
    keys, vals = [], []
    for k, v in f.items():
        if k in allowed:
            if k == "styles":
                v = json.dumps(v, ensure_ascii=False) if isinstance(v, list) else (v or "[]")
            keys.append(f"{k}=?")
            vals.append(v)
    if not keys:
        return
    conn = _db()
    try:
        conn.execute(f"UPDATE unattended SET {', '.join(keys)} WHERE id=?", (*vals, tid))
        conn.commit()
    finally:
        conn.close()


def delete_task(tid: int) -> None:
    conn = _db()
    try:
        conn.execute("DELETE FROM unattended WHERE id=?", (tid,))
        conn.commit()
    finally:
        conn.close()


def _set(tid, **f):
    update_task(tid, **f)


def _http(method, path, body=None, timeout=30):
    req = urllib.request.Request(BASE + path, method=method)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, data=data, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))




def log_run(task_id: int, task_name: str, status: str, detail: str = "", article: str = "") -> None:
    conn = _db()
    try:
        conn.execute(
            "INSERT INTO unattended_runs(task_id,task_name,status,detail,article,created_at) "
            "VALUES(?,?,?,?,?,datetime('now','localtime'))",
            (task_id, task_name, status, detail[:200], article[:200]),
        )
        conn.commit()
    except Exception:
        pass
    finally:
        conn.close()


def recent_runs(limit: int = 20) -> list:
    conn = _db()
    try:
        rows = conn.execute(
            "SELECT * FROM unattended_runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
    finally:
        conn.close()


def _pick_topic(task: dict) -> str:
    mode = task.get("topic_mode", "指定话题")
    if mode == "热点抽样":
        from src.djwriter.tools import hotnews

        platform = task.get("platform") or "微博"
        return hotnews.select_platform_topic(platform, 5)
    if mode == "智能选题":
        from src.djwriter.core import topic_suggest

        sugs = topic_suggest.suggest(1)
        return sugs["suggestions"][0]["topic"] if sugs["suggestions"] else "历史上的今天"
    return task.get("topic_value") or "历史上的今天"


def _due(task: dict, now: "datetime") -> bool:
    """P2-7：生成到期判定（daily/weekly/interval）"""
    today = now.strftime("%Y-%m-%d")
    if task.get("last_gen_date", "") == today:
        return False
    freq = task.get("freq") or "daily"
    if freq == "weekly":
        days = [int(x) for x in (task.get("week_days") or "").split(",") if x.strip().isdigit()]
        return now.weekday() in days
    if freq == "interval":
        last = task.get("last_gen_date", "")
        if not last:
            return True
        try:
            d0 = datetime.strptime(last, "%Y-%m-%d")
            n = max(1, int(task.get("interval_days") or 1))
            return (now - d0).days >= n
        except Exception:
            return True
    return True


def next_run_at(task: dict) -> str:
    """P2-6：下次执行时间估算"""
    freq = task.get("freq") or "daily"
    gen_time = task.get("gen_time") or "08:00"
    now = datetime.now()
    try:
        last = datetime.strptime(task.get("last_gen_date") or "", "%Y-%m-%d")
    except Exception:
        last = None
    if freq == "weekly":
        days = [int(x) for x in (task.get("week_days") or "").split(",") if x.strip().isdigit()]
        days = days or [0]
        d = now
        for _ in range(8):
            d = d + timedelta(days=1)
            if d.weekday() in days:
                return d.strftime("%m-%d ") + gen_time
        return ""
    if freq == "interval":
        n = max(1, int(task.get("interval_days") or 1))
        base = last or now
        d = base + timedelta(days=n)
        return d.strftime("%m-%d ") + gen_time
    d = now if now.strftime("%H:%M") < gen_time and task.get("last_gen_date", "") != now.strftime("%Y-%m-%d") else now + timedelta(days=1)
    return d.strftime("%m-%d ") + gen_time




def _task_styles(task: dict) -> list:
    """任务的多选文风列表：styles(JSON) 优先，回退单值 style"""
    try:
        arr = json.loads(task.get("styles") or "[]")
        if isinstance(arr, list):
            arr = [x for x in arr if x]
            if arr:
                return arr
    except Exception:
        pass
    return [task.get("style")] if task.get("style") else []
def _run_pipeline(task: dict) -> None:
    tid = task["id"]
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")

    # —— 阶段一：生成 ——
    manual = bool(task.get("run_now"))
    if manual:
        update_task(task["id"], run_now=0)  # 立即清旗，避免重复触发
    if task.get("stage", "") == "" and (manual or _due(task, now)):
        gen_time = task.get("gen_time") or "08:00"
        if not manual and now.strftime("%H:%M") < gen_time:
            return
        topic = _pick_topic(task)
        log_run(task["id"], task.get("name", ""), "开始生成", f"话题：{topic[:40]}")
        _set(tid, last_status=f"生成中（{topic[:24]}）", last_run=now.isoformat(sep=" ", timespec="seconds"))
        try:
            r = _http(
                "POST",
                "/api/generate",
                {
                    "topic": topic,
                    "platform": task.get("platform") or "",
                    "auto_deai": bool(task.get("auto_deai")),
                    "styles": _task_styles(task),
                },
                timeout=60,
            )
        except Exception as e:
            detail = str(e)
            if "409" in detail:
                _set(tid, last_status="生成时通道被占用（有手动任务在跑），5分钟后重试")
            else:
                _set(tid, last_status=f"生成启动失败：{detail[:80]}", last_gen_date=today)
                log_run(tid, task.get("name", ""), "生成启动失败", detail[:100])
            return
        # 轮询结果（最长 30 分钟）
        article_path, deai_total, deadline = "", 0, time.time() + 1800
        while time.time() < deadline:
            time.sleep(10)
            try:
                st = _http("GET", "/api/generate/status", timeout=15)
            except Exception:
                continue
            if st.get("status") == "completed":
                article_path = st.get("article_path", "")
                deai_total = st.get("deai_total", 0)
                break
            if st.get("status") in ("failed", "stopped", "idle"):
                _set(tid, last_status=f"生成失败：{str(st.get('error'))[:80]}", last_gen_date=today)
                log_run(tid, task.get("name", ""), "生成失败", str(st.get("error"))[:100])
                return
        if not article_path:
            _set(tid, last_status="生成超时（30分钟）无产出", last_gen_date=today)
            log_run(tid, task.get("name", ""), "生成超时", "30分钟无产出")
            return
        if task.get("auto_image") and article_path.lower().endswith(".md"):
            try:
                from src.djwriter.core import article_images

                ir = article_images.enhance_article(article_path, int(task.get("image_count") or 3))
                if ir.get("inserted"):
                    deai_total = deai_total  # noqa
                    article_images_note = f"，已配图{ir['inserted']}张"
                else:
                    article_images_note = ""
            except Exception:
                article_images_note = ""
        else:
            article_images_note = ""
        bl_note = ""
        try:
            from src.djwriter.core import blacklist

            br = blacklist.scan_file(article_path)
            if br.get("replaced"):
                bl_note = f"，违禁词替换{br['replaced']}处"
            elif br.get("total"):
                bl_note = f"，检出违禁词{br['total']}处（未替换）"
        except Exception:
            pass
        done_status = (
            "生成完成"
            + (f"，已去AI味({deai_total}处)" if deai_total else "")
            + (article_images_note if task.get("auto_image") else "")
            + bl_note
        )
        log_run(tid, task.get("name", ""), "生成完成", done_status, article_path)
        if task.get("publish"):
            _set(
                tid,
                last_article=article_path,
                last_gen_date=today,
                last_status=done_status,
                stage="wait_publish",
            )
            task.update({"stage": "wait_publish", "last_article": article_path})
        else:
            _set(tid, last_article=article_path, last_gen_date=today, last_status=done_status)
            return  # 当天任务结束

    # —— 阶段二：发布 ——
    if task.get("stage") == "wait_publish":
        pub_time = task.get("publish_time") or ""
        if not pub_time or now.strftime("%H:%M") < pub_time:
            return
        platforms = task.get("publish_platforms") or []
        if not platforms or not task.get("last_article"):
            _set(tid, stage="", last_status="发布配置缺失（未勾选平台或无文章）")
            return
        _set(tid, last_status=f"发布中（{'、'.join(platforms)}）")
        try:
            r = _http(
                "POST",
                "/api/publish/run",
                {"path": task["last_article"], "platforms": platforms},
                timeout=900,
            )
            results = r.get("results", [])
        except Exception as e:
            _set(tid, stage="", last_status=f"发布请求失败：{str(e)[:80]}")
            log_run(tid, task.get("name", ""), "发布请求失败", str(e)[:100], task.get("last_article", ""))
            return
        ok = [x for x in results if x.get("ok")]
        detail = "；".join(f"{x['platform']}:{'成功' if x.get('ok') else x.get('detail', '失败')[:30]}" for x in results)
        _set(
            tid,
            stage="",
            last_status=f"发布完成 {len(ok)}/{len(results)}",
            last_detail=detail,
            last_run=now.isoformat(sep=" ", timespec="seconds"),
        )


def _loop():
    while True:
        try:
            init_db()
            tasks = list_tasks()
            for t in tasks:
                if not t.get("enabled"):
                    continue
                try:
                    with _lock:
                        _run_pipeline(t)
                except Exception as e:
                    try:
                        _set(t["id"], last_status=f"流水线异常：{str(e)[:80]}")
                    except Exception:
                        pass
        except Exception:
            pass
        time.sleep(_check_interval)


def start() -> None:
    """应用启动时调用：初始化 + 起守护线程"""
    global _thread, _started
    init_db()
    if not _started:
        _thread = threading.Thread(target=_loop, daemon=True, name="unattended-runner")
        _thread.start()
        _started = True
