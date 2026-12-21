# -*- coding: utf-8 -*-
"""定时任务调度器（M2）：APScheduler 触发 -> HTTP 自调用生成链路

- 任务定义持久化在 scheduler.db，服务启动时自动重载
- 触发方式：一次性(datetime) / 每天(HH:MM) / 每N分钟
- 触发即 POST /api/generate（与界面生成完全同链路），随后轮询状态回写结果
"""
import threading
import time
from datetime import datetime
from typing import Optional

import requests
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from src.djwriter.db import scheduler_store
from src.djwriter.utils.path_manager import PathManager

_scheduler = None
_lock = threading.Lock()
LOCAL_TZ = datetime.now().astimezone().tzinfo
BASE_URL = "http://127.0.0.1:27020"
MONITOR_MAX_POLLS = 180  # 5s * 180 = 15 分钟


def get_scheduler() -> BackgroundScheduler:
    global _scheduler
    with _lock:
        if _scheduler is None:
            _scheduler = BackgroundScheduler()
            _scheduler.start()
    return _scheduler


def init() -> None:
    scheduler_store.init_db()
    reload_jobs()


def _job(topic: str, platform: str, task_id: int, task_name: str) -> None:
    """任务回调：触发生成并跟踪结果"""
    now = datetime.now().isoformat(sep=" ", timespec="seconds")
    try:
        r = requests.post(
            BASE_URL + "/api/generate",
            json={"topic": topic, "platform": platform or ""},
            timeout=20,
        )
        if r.status_code == 200:
            scheduler_store.set_result(task_id, "已触发，生成中", now)

            def monitor():
                import queue as _q
                from datetime import datetime as _dt

                from src.djwriter.utils import log as _log
                from src.djwriter.utils.path_manager import PathManager as _PM
                from src.djwriter.web.api import generate as _gen

                final = None
                run_started = time.time()
                last_lines = []
                # 确保日志文件句柄就绪（定时运行没有 WS 客户端，由本线程负责落盘）
                try:
                    log_file = _PM.get_log_dir() / f"WEB_{_dt.now().strftime('%Y-%m-%d')}.log"
                    _log.LogManager.get_instance().set_file_handler(log_file)
                except Exception:
                    pass
                for _ in range(MONITOR_MAX_POLLS):
                    time.sleep(5)
                    # 排空子进程日志队列 -> 写入 WEB 日志文件（定时运行也有日志可查）
                    try:
                        q = _gen._current_log_queue
                        if q:
                            while True:
                                msg = q.get_nowait()
                                text = str(msg.get("message", ""))
                                mtype = msg.get("type", "")
                                if mtype in ("internal", "status", "error") or "[STATUS]" in text:
                                    last_lines.append(f"[{mtype}] {text[-200:]}")
                                fh = _log.LogManager.get_instance().get_file_handler()
                                if fh:
                                    fh.write_log(msg)
                    except _q.Empty:
                        pass
                    except Exception:
                        pass
                    # 进程状态
                    try:
                        s = requests.get(BASE_URL + "/api/generate/status", timeout=8).json()
                        if s.get("status") in ("completed", "failed", "idle"):
                            final = s.get("status")
                            break
                    except Exception:
                        continue
                end = datetime.now().isoformat(sep=" ", timespec="seconds")
                # 核对文章真实产出
                try:
                    art_dir = PathManager.get_article_dir()
                    new_files = [
                        f for f in art_dir.glob("*.html")
                        if f.stat().st_mtime >= run_started
                    ] + [
                        f for f in art_dir.glob("*.md") if f.stat().st_mtime >= run_started
                    ]
                except Exception:
                    new_files = []
                tail = " | ".join(last_lines[-3:]) if last_lines else ""
                if final == "completed" and new_files:
                    scheduler_store.set_result(task_id, f"生成完成：{new_files[0].stem}", end)
                elif final == "completed":
                    detail = tail or "进程退出但未找到新文章文件"
                    scheduler_store.set_result(task_id, f"完成但无产出（{detail}）", end)
                elif final == "failed":
                    scheduler_store.set_result(task_id, f"生成失败（{tail[:80]}）", end)
                else:
                    scheduler_store.set_result(task_id, "结果未知(超时)", end)

            threading.Thread(target=monitor, daemon=True).start()
        else:
            try:
                detail = r.json().get("detail", "")
            except Exception:
                detail = r.text[:120]
            scheduler_store.set_result(task_id, f"触发失败: HTTP {r.status_code} {detail}", now)
    except Exception as e:
        scheduler_store.set_result(task_id, f"触发失败: {e}", now)


def _register(t: dict) -> None:
    """把一条任务注册进 APScheduler（已停用/已过期则不注册）"""
    sch = get_scheduler()
    job_id = f"sched_{t['id']}"
    if sch.get_job(job_id):
        sch.remove_job(job_id)
    if not t.get("enabled"):
        return

    st, val = t["schedule_type"], t["schedule_value"]
    kwargs = {
        "func": _job,
        "args": [t["topic"], t.get("platform", ""), t["id"], t["name"]],
        "id": job_id,
        "name": t["name"],
        "misfire_grace_time": 3600,
    }
    if st == "once":
        dt = datetime.fromisoformat(val)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=LOCAL_TZ)
        if dt < datetime.now(tz=dt.tzinfo):
            if t.get("last_status") in ("从未执行", ""):
                scheduler_store.set_result(
                    t["id"], "已过期，未执行", datetime.now().isoformat(sep=" ", timespec="seconds")
                )
            return
        kwargs["trigger"] = DateTrigger(run_date=dt)
    elif st == "daily":
        hh, mm = val.split(":")
        kwargs["trigger"] = CronTrigger(hour=int(hh), minute=int(mm))
    elif st == "interval":
        kwargs["trigger"] = IntervalTrigger(minutes=int(val))
    else:
        raise ValueError(f"未知计划类型: {st}")
    sch.add_job(**kwargs)


def reload_jobs() -> None:
    for t in scheduler_store.list_all():
        try:
            _register(t)
        except Exception:
            continue


def add(name: str, topic: str, schedule_type: str, schedule_value: str, platform: str = "") -> int:
    tid = scheduler_store.create(name, topic, schedule_type, schedule_value, platform)
    _register(scheduler_store.get(tid))
    return tid


def remove(tid: int) -> None:
    sch = get_scheduler()
    job = sch.get_job(f"sched_{tid}")
    if job:
        sch.remove_job(f"sched_{tid}")
    scheduler_store.delete(tid)


def toggle(tid: int) -> dict:
    t = scheduler_store.get(tid)
    if not t:
        raise ValueError("任务不存在")
    new_enabled = not bool(t["enabled"])
    scheduler_store.set_enabled(tid, new_enabled)
    t = scheduler_store.get(tid)
    _register(t)
    return {"enabled": bool(t["enabled"])}


def run_now(tid: int) -> None:
    t = scheduler_store.get(tid)
    if not t:
        raise ValueError("任务不存在")
    threading.Thread(target=_job, args=(t["topic"], t.get("platform", ""), tid, t["name"]), daemon=True).start()


def next_run(tid: int) -> Optional[str]:
    sch = get_scheduler()
    job = sch.get_job(f"sched_{tid}")
    if job and job.next_run_time:
        return job.next_run_time.strftime("%Y-%m-%d %H:%M:%S")
    return None
