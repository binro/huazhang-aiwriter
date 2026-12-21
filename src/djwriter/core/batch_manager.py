# -*- coding: utf-8 -*-
"""批量生成管理器（M3）：同话题 N 版并行生成，逐项跟踪产出

- 每个批次项 = 独立 crew 子进程（djwriter_main，多进程隔离）
- 启动错峰 1.5s，避免 API 瞬时压力
- 监视线程：进程退出后，把该时间窗内新出现的文章文件认领到对应项
- 服务重启时：running 项标记为「中断」（孤儿子进程的文章仍会出现在文章管理）
"""
import threading
import time
from datetime import datetime
from pathlib import Path

from src.djwriter.crew_main import djwriter_main
from src.djwriter.db import batch_store
from src.djwriter.utils import log
from src.djwriter.utils.path_manager import PathManager

MAX_PARALLEL = 5
ITEM_TIMEOUT_S = 20 * 60  # 单篇生成超时（夜间 API 拥挤保护）

_processes = {}  # item_id -> {"proc": Process, "dir_snapshot": set, "batch_id": int}
_lock = threading.Lock()
_init_done = False


def _snapshot_article_dir() -> set:
    art = PathManager.get_article_dir()
    return {str(p) for p in art.glob("*") if p.suffix.lower() in (".html", ".md", ".txt")}


def init() -> None:
    """服务启动：初始化 DB + 中断恢复"""
    global _init_done
    batch_store.init_db()
    if not _init_done:
        for b in batch_store.list_batches():
            if b["status"] == "running":
                for it in b["items"]:
                    if it["status"] == "running":
                        batch_store.set_item(
                            it["id"], status="failed", error="服务重启，任务中断", finished_at=_now()
                        )
                batch_store.set_batch_finished(b["id"], "interrupted")
        _init_done = True


def _now() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")


def create_batch(
    topic: str,
    count: int,
    platform: str = "",
    ai_image: bool = False,
    image_count: int = 3,
    auto_deai: bool = False,
    styles=None,
) -> int:
    init()
    styles = [x for x in (styles or []) if x]
    if styles:
        count = len(styles)
    count = max(1, min(MAX_PARALLEL, int(count)))
    bid = batch_store.create_batch(topic, platform, count)
    th = threading.Thread(
        target=_run_batch,
        args=(bid, topic, platform, count, bool(ai_image), int(image_count or 3), bool(auto_deai), styles),
        daemon=True,
    )
    th.start()
    return bid


def _run_batch(
    bid: int,
    topic: str,
    platform: str,
    count: int,
    ai_image: bool = False,
    image_count: int = 3,
    auto_deai: bool = False,
    styles=None,
) -> None:
    try:
        pre_existing = _snapshot_article_dir()
    except Exception as e:
        log.print_log(f"[batch] 批次 {bid} 快照文章目录失败：{e}", "error")
        batch_store.set_batch_finished(bid, "all_failed")
        return
    for idx in range(1, count + 1):
        started = time.time()
        style_key = ""
        style_hint = ""
        if styles and idx - 1 < len(styles):
            style_key = styles[idx - 1]
            try:
                from src.djwriter.core import platform_styles

                style_hint = platform_styles.prompt_for(style_key) or style_key  # 新文风 key：交由 unified_workflow resolve 注入
            except Exception as e:
                log.print_log(f"[batch] 风格提示词解析失败 {style_key}：{e}", "error")
                style_hint = style_key if style_key else ""
        try:
            iid = batch_store.create_item(bid, idx, started, style_key)
        except Exception as e:
            # 守护线程不得静默死亡（曾导致批次永远 running、0 个子项，2026-11-11）
            log.print_log(f"[batch] 批次 {bid} 第 {idx} 项创建失败：{e}", "error")
            batch_store.set_batch_finished(bid, "all_failed")
            return
        config_data = {
            "custom_topic": topic,
            "urls": [],
            "reference_ratio": 0.0,
            "platform": platform or "",
            "style_hint": style_hint,
            "style_key": style_key,
            # P1-8：同题多版本标题可区分（如 |小红书版），替代裸流水号
            "variant_label": (style_key or ("第%d版" % idx)) if count > 1 else "",
        }
        try:
            proc, _q = djwriter_main(config_data=config_data)
            if proc:
                proc.start()
                with _lock:
                    _processes[iid] = {
                        "proc": proc,
                        "batch_id": bid,
                        "started": started,
                        "pre_existing": pre_existing,
                        "ai_image": bool(ai_image),
                        "image_count": int(image_count or 3),
                        "auto_deai": bool(auto_deai),
                    }
            else:
                batch_store.set_item(iid, status="failed", error="启动失败", finished_at=_now())
        except Exception as e:
            batch_store.set_item(iid, status="failed", error=str(e), finished_at=_now())
        time.sleep(1.5)  # 错峰启动
    _watch_batch(bid)


def _watch_batch(bid: int) -> None:
    """轮询批次内所有项直到全部结束"""
    while True:
        time.sleep(3)
        try:
            b = batch_store.get_batch(bid)
            if not b:
                return
            done, total = 0, len(b["items"])
            all_terminal = True
            for it in b["items"]:
                if it["status"] == "running":
                    _check_item(it)
                it = next(x for x in batch_store.get_batch(bid)["items"] if x["id"] == it["id"])
                if it["status"] in ("completed", "failed"):
                    done += 1
                else:
                    all_terminal = False
            if all_terminal:
                ok = sum(1 for it in batch_store.get_batch(bid)["items"] if it["status"] == "completed")
                batch_store.set_batch_finished(bid, "finished" if ok else "all_failed")
                _cleanup(bid)
                return
        except Exception as e:
            # 监视轮询异常不再退出线程（曾导致整批永远 running），记日志后继续
            log.print_log(f"[batch] 批次 {bid} 监视轮询异常（继续）：{e}", "error")


def _check_item(it: dict) -> None:
    iid = it["id"]
    with _lock:
        info = _processes.get(iid)
    if not info:
        return
    proc = info["proc"]
    if proc.is_alive():
        # 超时保护：单篇超过阈值直接终止并标记失败
        if time.time() - info.get("started", time.time()) > ITEM_TIMEOUT_S:
            try:
                proc.terminate()
                proc.join(timeout=5)
            except Exception:
                pass
            batch_store.set_item(iid, status="failed", error="生成超时（20分钟），已自动终止", finished_at=_now())
            with _lock:
                _processes.pop(iid, None)
        return
    # 进程退出：认领新产出的文章文件（认领异常不再遗留 running 态，2026-11-11）
    with _lock:
        _processes.pop(iid, None)
    try:
        art = PathManager.get_article_dir()
        claimed = batch_store.claimed_paths(it["batch_id"])
        candidates = [
            p
            for p in art.glob("*")
            if p.suffix.lower() in (".html", ".md", ".txt")
            and str(p) not in info["pre_existing"]
            and str(p) not in claimed
            and p.stat().st_mtime >= info["started"]
        ]
        if proc.exitcode == 0 and candidates:
            newest = max(candidates, key=lambda f: f.stat().st_mtime)
            if info.get("ai_image") and newest.suffix.lower() == ".md":
                try:
                    from src.djwriter.core import article_images

                    article_images.enhance_article(str(newest), info.get("image_count", 3))
                except Exception as e:
                    log.print_log(f"[batch] AI 配图失败（不影响文章）：{e}", "error")
            if info.get("auto_deai") and newest.suffix.lower() == ".md":
                try:
                    from src.djwriter.core import deai

                    deai.process_file(str(newest), "standard", apply=True)
                except Exception as e:
                    log.print_log(f"[batch] 去 AI 味失败（不影响文章）：{e}", "error")
            try:
                from src.djwriter.core import blacklist

                blacklist.scan_file(str(newest))  # 按设置自动替换违禁词
            except Exception as e:
                log.print_log(f"[batch] 违禁词扫描失败（不影响文章）：{e}", "error")
            # 修复：原写法引用 _run_batch 循环变量 style_key（不在本函数作用域）→
            # NameError 曾使监视线程死亡/认领中断，文章已写盘但批次永远 running
            style_of_item = it.get("style") or ""
            if style_of_item:
                try:
                    from src.djwriter.db import library

                    library.init_db()
                    library.set_style(str(newest), style_of_item)
                except Exception as e:
                    log.print_log(f"[batch] 文章标记风格失败：{e}", "error")
            title = newest.stem.replace("_", "|")
            batch_store.set_item(
                iid,
                status="completed",
                article_path=str(newest),
                title=title,
                finished_at=_now(),
            )
        else:
            batch_store.set_item(
                iid,
                status="failed",
                error=f"退出码 {proc.exitcode}" + ("" if not candidates else "（产出未识别）"),
                finished_at=_now(),
            )
    except Exception as e:
        log.print_log(f"[batch] 批次 {it['batch_id']} 项 {iid} 认领产出异常：{e}", "error")
        try:
            batch_store.set_item(iid, status="failed", error=f"认领产出异常：{e}", finished_at=_now())
        except Exception:
            log.print_log("[batch] 认领异常后写失败状态也失败，项保持原状", "error")


def _cleanup(bid: int) -> None:
    with _lock:
        for iid in [k for k, v in _processes.items() if v["batch_id"] == bid]:
            _processes.pop(iid, None)


def select_best(bid: int, item_id: int) -> dict:
    """择优：把选中项的文章设为收藏（接入 M1 素材文库）"""
    b = batch_store.get_batch(bid)
    if not b:
        raise ValueError("批次不存在")
    it = next((x for x in b["items"] if x["id"] == item_id), None)
    if not it or not it["article_path"]:
        raise ValueError("该项没有可入库的文章")
    from src.djwriter.db import library

    library.init_db()
    library.sync_article_file(it["article_path"])
    library.set_favorite(it["article_path"], True)
    batch_store.mark_picked(item_id)
    return {"article_path": it["article_path"], "title": it["title"], "picked": True}
