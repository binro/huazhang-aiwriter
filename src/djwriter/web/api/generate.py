#!/usr/bin/env python
# -*- coding: UTF-8 -*-

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional
import asyncio
import threading
import time
import queue

from ..state import get_app_state

from src.djwriter.config.config import Config
from src.djwriter.crew_main import djwriter_main
from src.djwriter.tools import hotnews
from src.djwriter.utils import utils, log

router = APIRouter(prefix="/api", tags=["generate"])

# 全局任务管理
_current_process = None
_current_log_queue = None
_task_status = {"status": "idle", "error": None}
_last_result = None  # 最近一次生成完成结果（幂等读取，直到下次启动）
_gen_started_at = 0.0
_gen_auto_deai = False
_gen_ai_image = False
_gen_image_count = 3
_gen_style_key = ""
_postproc_started = {}
_postproc_lock = None  # 延迟创建（避免 import 时建锁）
_postproc_results = {}


class ReferenceConfig(BaseModel):
    """借鉴模式配置"""

    template_category: Optional[str] = None
    template_name: Optional[str] = None
    reference_urls: Optional[str] = None
    reference_ratio: Optional[int] = 30


class GenerateRequest(BaseModel):
    """内容生成请求"""

    topic: Optional[str] = ""
    platform: Optional[str] = ""
    auto_deai: Optional[bool] = False
    ai_image: Optional[bool] = False
    image_count: Optional[int] = 3
    styles: Optional[list] = None  # 平台风格多选；>1 时委托批量
    style_hint: Optional[str] = ""  # 显式风格指令（无人值守直传）
    library_scope: Optional[str] = ""  # 素材范围：空=不用 / all=全部 / 文件夹名
    library_random_n: Optional[int] = 0  # 随机抽取素材篇数
    reference: Optional[ReferenceConfig] = None


@router.get("/config/validate")
async def validate_config():
    """
    验证系统配置

    返回友好的错误消息,前端可以直接显示给用户
    """
    try:
        config = Config.get_instance()

        if not config.validate_config():
            # 根据错误类型返回不同的消息
            error_msg = config.error_message

            # 检查是否是 API KEY 相关错误
            if "API KEY" in error_msg or "api_key" in error_msg:
                detail = f"{error_msg}\n\n请前往【账户管理 → AI 写作引擎】配置您的 API 密钥。"
            elif "Model" in error_msg or "model" in error_msg:
                detail = f"{error_msg}\n\n请前往【账户管理 → AI 写作引擎】配置模型参数。"
            elif "微信公众号" in error_msg or "appid" in error_msg:
                detail = f"{error_msg}\n\n请前往【账户管理 → 微信公众号】配置账号信息。"
            else:
                detail = f"配置错误: {error_msg}"

            raise HTTPException(status_code=400, detail=detail)

        return {"status": "success", "message": "配置验证通过"}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"配置验证失败: {str(e)}")


@router.post("/generate")
async def generate_content(request: GenerateRequest):
    global _current_process, _current_log_queue, _task_status, _last_result

    if _current_process and _current_process.is_alive():
        raise HTTPException(status_code=409, detail="任务正在运行中,请先停止当前任务")

    _last_result = None  # 新任务启动，清除上次完成结果

    # 平台风格多选：委托批量通道（每风格一篇）
    styles = [x for x in (request.styles or []) if x]
    if len(styles) > 1:
        try:
            from src.djwriter.core import batch_manager

            bid = batch_manager.create_batch(
                request.topic.strip(),
                len(styles),
                request.platform or "",
                ai_image=bool(request.ai_image),
                image_count=int(request.image_count or 3),
                auto_deai=bool(request.auto_deai),
                styles=styles,
            )
            return {
                "status": "success",
                "delegated": True,
                "batch_id": bid,
                "count": len(styles),
                "message": f"已按 {len(styles)} 个平台风格并行生成，到「任务中心→批量生成」查看进度",
            }
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"多风格批量创建失败: {e}")

    try:
        config = Config.get_instance()

        # 系统配置校验
        if not config.validate_config():
            raise HTTPException(status_code=400, detail=f"配置错误: {config.error_message}")

        config.custom_topic = (request.topic or "").strip()

        # 素材文库范围注入：all=全部素材 / 文件夹名=指定分类 / random_n 抽样
        try:
            _scope = (getattr(request, "library_scope", "") or "").strip()
            if _scope:
                from src.djwriter.db import library as _lib

                _mat_text = _lib.build_gen_materials_text(
                    _scope, int(getattr(request, "library_random_n", 0) or 0)
                )
                if _mat_text:
                    config.custom_topic = (
                        (request.topic or "").strip()
                        + "\n\n【写作时请充分参考以下素材库素材（来源：素材文库/"
                        + (_scope if _scope != "all" else "全部")
                        + "），融入其观点、案例与风格，但不要照抄原文】\n"
                        + _mat_text
                    )
        except Exception:
            pass

        # 借鉴模式只填链接、不填话题：自动抓取第一个链接的页面标题作为话题
        if (
            not config.custom_topic
            and request.reference
            and request.reference.reference_urls
        ):
            probe_urls = [
                u.strip()
                for u in request.reference.reference_urls.split("|")
                if u.strip()
            ]
            config.custom_topic = _fetch_title_as_topic(probe_urls[0]) if probe_urls else ""
            log.print_log(f"借鉴模式未填话题，已从参考链接取题：{config.custom_topic}", "info")
        config.urls = []
        config.reference_ratio = 0.0
        config.custom_template_category = ""
        config.custom_template = ""

        # 准备配置数据
        style_key = styles[0] if styles else ""
        style_hint = (request.style_hint or "").strip()
        if not style_hint and style_key:
            try:
                from src.djwriter.core import platform_styles

                style_hint = platform_styles.prompt_for(style_key) or style_key  # 新文风 key：交由 unified_workflow resolve 注入
            except Exception:
                style_hint = ""

        config_data = {
            "custom_topic": config.custom_topic,
            "urls": [],
            "reference_ratio": 0.0,
            "custom_template_category": "",
            "custom_template": "",
            "platform": request.platform or "",
            "style_hint": style_hint,
            "style_key": style_key,
        }

        # 如果启用借鉴模式,覆盖默认值
        if request.reference:
            config_data["custom_template_category"] = request.reference.template_category or ""
            config_data["custom_template"] = request.reference.template_name or ""

            if request.reference.reference_urls:
                urls = [
                    url.strip()
                    for url in request.reference.reference_urls.split("|")
                    if url.strip()
                ]
                valid_urls = [url for url in urls if utils.is_valid_url(url)]
                if len(valid_urls) != len(urls):
                    raise HTTPException(status_code=400, detail="存在无效的URL")
                config_data["urls"] = valid_urls

            config_data["reference_ratio"] = float(request.reference.reference_ratio or 30) / 100

        # 启动任务
        result = djwriter_main(config_data)

        if result and result[0] and result[1]:
            global _gen_started_at, _gen_auto_deai, _gen_ai_image, _gen_image_count, _gen_style_key
            global _postproc_results
            _current_process, _current_log_queue = result
            _task_status = {"status": "running", "error": None}
            _gen_started_at = time.time()
            _gen_auto_deai = bool(request.auto_deai)
            _gen_ai_image = bool(request.ai_image)
            _gen_image_count = int(request.image_count or 3)
            _gen_style_key = (request.styles or [""])[0] if request.styles else ""
            _postproc_started.clear()
            if _postproc_lock is not None:
                with _postproc_lock:
                    _postproc_results.clear()

            def _watch_and_postprocess(proc):
                """进程退出即执行后处理（服务端确定性，不依赖前端轮询）"""
                try:
                    proc.join()
                except Exception:
                    pass
                time.sleep(1.5)
                article = _newest_article_since(_gen_started_at - 2) if _gen_started_at > 0 else None
                if not article:
                    return
                akey = str(article)
                if _postproc_lock is None:
                    return
                with _postproc_lock:
                    if akey in _postproc_results or _postproc_started.get(akey):
                        return
                    _postproc_started[akey] = True
                _compute_and_store(akey, akey)

            threading.Thread(
                target=_watch_and_postprocess,
                args=(_current_process,),
                daemon=True,
                name="gen-postproc-watcher",
            ).start()
            _current_process.start()

            return {
                "status": "success",
                "message": "正在生成内容，请耐心等待...",
                "mode": "reference" if request.reference else "hot_search",
                "topic": request.topic,
            }
        else:
            raise HTTPException(status_code=500, detail="执行启动失败,请检查配置")

    except HTTPException:
        raise
    except Exception as e:

        log.print_log(f"生成启动失败: {str(e)}", "error")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/generate/stop")
async def stop_generation():
    """
    停止当前生成任务

    """
    global _current_process, _current_log_queue, _task_status

    if not _current_process or not _current_process.is_alive():
        return {"status": "info", "message": "没有正在运行的任务"}

    try:
        log.print_log("正在停止任务...", "info")

        # 首先尝试优雅终止
        _current_process.terminate()
        _current_process.join(timeout=2.0)

        # 检查是否真正终止
        if _current_process.is_alive():
            log.print_log("执行未响应,强制终止", "warning")
            _current_process.kill()
            _current_process.join(timeout=1.0)

            if _current_process.is_alive():
                log.print_log("警告:执行可能未完全终止", "warning")
            else:
                log.print_log("任务执行已强制终止", "info")
        else:
            log.print_log("任务执行已停止", "info")

        # 清理队列中的剩余消息
        if _current_log_queue:
            try:
                while True:
                    _current_log_queue.get_nowait()
            except queue.Empty:
                pass

        # 重置状态
        _current_process = None
        _current_log_queue = None
        _task_status = {"status": "stopped", "error": None}

        return {"status": "success", "message": "任务已停止"}

    except Exception as e:
        log.print_log(f"终止执行时出错: {str(e)}", "error")

        # 即使出错也要重置状态
        _current_process = None
        _current_log_queue = None
        _task_status = {"status": "error", "error": str(e)}

        raise HTTPException(status_code=500, detail=str(e))


def _do_postprocess(article_path: str) -> dict:
    """完成后的统一后处理：去AI味 → AI配图 → 黑名单扫描；返回写入 status 的字段"""
    from pathlib import Path as _P

    out = {}
    if _gen_style_key:
        try:
            from src.djwriter.db import library

            library.init_db()
            library.set_style(article_path, _gen_style_key)
            out["style"] = _gen_style_key
        except Exception:
            pass
    if _gen_auto_deai:
        try:
            from src.djwriter.core import deai

            text = _P(article_path).read_text(encoding="utf-8")
            r = deai.transform(text, "standard")
            if r["total"]:
                text = r["text"]
            _deai_level, _deai_protect = "medium", []
            try:
                from src.djwriter.core import style_library as _sl

                _se = _sl.resolve(_gen_style_key or "")
                if _se:
                    _deai_level = _se.get("deai_level") or "medium"
                    _deai_protect = _se.get("deai_protect") or []
            except Exception:
                pass
            rewritten = deai.llm_rewrite(text, _gen_style_key, level=_deai_level, protect=_deai_protect)  # LLM 深度去味（保留平台风格）
            if rewritten:
                text = rewritten
                out["deai_llm"] = True
            _P(article_path).write_text(text, encoding="utf-8")
            out["deai_total"] = r["total"]
        except Exception as e:
            out["deai_error"] = str(e)[:100]
    if _gen_ai_image and article_path.lower().endswith(".md"):
        try:
            from fastapi.concurrency import run_in_threadpool  # noqa: F401

            from src.djwriter.core import article_images

            ir = article_images.enhance_article(article_path, max(1, min(6, _gen_image_count)))
            out["images_inserted"] = ir.get("inserted", 0)
            out["image_provider"] = ir.get("provider", "")
            out["image_note"] = (ir.get("note") or "")[:60]
            if ir.get("errors"):
                out["image_error"] = str(ir["errors"][0])[:80]
        except Exception as e:
            out["image_error"] = str(e)[:100]
    try:
        from src.djwriter.core import blacklist

        br = blacklist.scan_file(article_path)
        out["blacklist_total"] = br.get("total", 0)
        out["blacklist_replaced"] = br.get("replaced", 0)
        out["blacklist_hits"] = br.get("hits", [])[:5]
    except Exception:
        pass
    return out


def _compute_and_store(key: str, article_path: str) -> None:
    """后处理统一执行入口（幂等）：结果写入 _postproc_results[key]"""
    with _postproc_lock:
        if key in _postproc_results:
            return
        _postproc_results[key] = {"status": "running"}  # 占位
    try:
        result = _do_postprocess(article_path)
    except Exception as e:
        result = {"postproc_error": str(e)[:120]}
    with _postproc_lock:
        _postproc_results[key] = result


def _newest_article_since(ts: float):
    """取文章目录中 ts 之后新产出的最新文件"""
    from pathlib import Path as _P

    from src.djwriter.utils.path_manager import PathManager

    art = _P(PathManager.get_article_dir())
    cands = [
        f
        for f in art.glob("*")
        if f.suffix.lower() in (".md", ".html", ".txt") and f.stat().st_mtime >= ts
    ]
    if not cands:
        return None
    return max(cands, key=lambda f: f.stat().st_mtime)


def _fetch_title_as_topic(url: str) -> str:
    """抓取网页标题作为话题（借鉴模式只填链接时）"""
    try:
        import requests
        from bs4 import BeautifulSoup

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
        }
        resp = requests.get(url, headers=headers, timeout=8)
        resp.raise_for_status()
        resp.encoding = resp.apparent_encoding or "utf-8"
        title = BeautifulSoup(resp.text, "html.parser").title
        text = (title.string or "").strip() if title else ""
        text = text.split("|")[0].split("-")[0].split("_")[0].strip()
        return text[:60] or "参考内容改写"
    except Exception:
        return "参考内容改写"


@router.get("/generate/status")
async def get_generation_status():
    global _current_process, _task_status, _current_log_queue
    global _gen_started_at, _gen_auto_deai, _gen_ai_image, _gen_image_count
    global _last_result

    # 无活动进程且有最近完成结果 → 幂等返回（避免轮询方错过 completed）
    if not _current_process and _last_result:
        return _last_result

    # 检查进程状态
    if _current_process:
        if _current_process.is_alive():
            return {"status": "running", "error": None}
        else:
            # 进程已结束,检查退出码
            exit_code = _current_process.exitcode
            if exit_code == 0:
                status = {"status": "completed", "error": None}
            else:
                status = {"status": "failed", "error": f"退出码: {exit_code}"}

            if exit_code == 0 and _gen_started_at > 0:
                
                article = _newest_article_since(_gen_started_at - 2)
                if article:
                    status["article_path"] = str(article)
                    status["article_title"] = article.stem.replace("_", "|")
                    # 后处理由 watcher 线程执行；未完成时让前端继续等待
                    global _postproc_results, _postproc_lock
                    if _postproc_lock is None:
                        _postproc_lock = threading.Lock()
                    key = str(article)
                    done = key in _postproc_results  # 免锁读（GIL 下安全）
                    if not done:
                        if not _postproc_started.get(key):
                            _postproc_started[key] = True
                            threading.Thread(
                                target=_compute_and_store, args=(key, str(article)), daemon=True, name="gen-postproc"
                            ).start()
                        return {"status": "running", "note": "生成完成，正在后处理（去AI味/配图/合规检测）…"}
                    result = _postproc_results[key]
                    if result.get("status") == "running":
                        return {"status": "running", "note": "生成完成，正在后处理…"}
                    status.update(result)

            # 清理资源（保留完成结果供幂等读取）
            _current_process = None
            _current_log_queue = None
            _task_status = {"status": "idle", "error": None}
            _gen_started_at = 0.0
            _gen_auto_deai = False
            _last_result = status

            return status

    return _task_status


@router.websocket("/ws/generate/logs")
async def websocket_logs(websocket: WebSocket):
    """WebSocket日志连接 - 统一处理主进程和子进程日志"""
    await websocket.accept()

    global _current_log_queue, _current_process

    # 初始化文件日志处理器
    from datetime import datetime
    from src.djwriter.utils.path_manager import PathManager

    app_state = get_app_state()
    log_file = PathManager.get_log_dir() / f"WEB_{datetime.now().strftime('%Y-%m-%d')}.log"
    log.LogManager.get_instance().set_file_handler(log_file)
    file_handler = log.LogManager.get_instance().get_file_handler()

    try:
        while True:
            # 1. 检查子进程状态
            if _current_process and not _current_process.is_alive():
                exit_code = _current_process.exitcode
                if exit_code != 0:
                    # 进程异常退出,发送失败消息
                    await websocket.send_json(
                        {
                            "type": "failed",
                            "message": f"任务执行失败,退出码: {exit_code}",
                            "error": f"进程异常退出(exitcode={exit_code})",
                        }
                    )
                    break

            # 2. 检查子进程日志队列
            if _current_log_queue:
                try:
                    msg = _current_log_queue.get_nowait()

                    # 发送到前端
                    await websocket.send_json(
                        {
                            "type": msg.get("type", "info"),
                            "message": msg.get("message", ""),
                            "timestamp": msg.get("timestamp", time.time()),
                        }
                    )

                    # 保存到文件
                    if file_handler:
                        file_handler.write_log(msg)

                    # 检查任务完成
                    if msg.get("type") == "internal":
                        if "任务执行完成" in msg.get("message", ""):
                            # 先清空队列中剩余的消息
                            while True:
                                try:
                                    remaining_msg = _current_log_queue.get_nowait()
                                    await websocket.send_json(
                                        {
                                            "type": remaining_msg.get("type", "info"),
                                            "message": remaining_msg.get("message", ""),
                                            "timestamp": remaining_msg.get(
                                                "timestamp", time.time()
                                            ),
                                        }
                                    )
                                    if file_handler:
                                        file_handler.write_log(remaining_msg)
                                except queue.Empty:
                                    break

                            # 最后发送完成消息
                            await websocket.send_json(
                                {
                                    "type": "completed",
                                    "message": "任务执行完成",
                                    "timestamp": time.time(),
                                }
                            )
                            break
                        elif "任务执行失败" in msg.get("message", ""):
                            await websocket.send_json(
                                {
                                    "type": "failed",
                                    "message": "任务执行失败",
                                    "error": msg.get("error", "未知错误"),
                                    "timestamp": time.time(),
                                }
                            )
                            break

                except queue.Empty:
                    pass

            # 3. 检查主进程日志队列
            if app_state.log_queue:
                try:
                    main_msg = app_state.log_queue.get_nowait()

                    # 发送到前端
                    await websocket.send_json(
                        {
                            "type": main_msg.get("type", "info"),
                            "message": main_msg.get("message", ""),
                            "timestamp": main_msg.get("timestamp", time.time()),
                        }
                    )

                    # 保存到文件
                    if file_handler:
                        file_handler.write_log(main_msg)

                except queue.Empty:
                    pass

            await asyncio.sleep(0.1)

    except WebSocketDisconnect:
        log.print_log("WebSocket 连接断开", "info")
    except Exception as e:
        log.print_log(f"WebSocket 错误: {str(e)}", "error")
    finally:
        if websocket.client_state.name != "DISCONNECTED":
            try:
                await websocket.close()
            except RuntimeError:
                pass


@router.get("/hot-topics")
async def get_hot_topics():
    """
    获取热搜话题
    """
    try:
        config = Config.get_instance()

        # 获取随机平台
        platform = utils.get_random_platform(config.platforms)

        # 选择平台话题 - 前5个热门话题根据权重选一个
        topic = hotnews.select_platform_topic(platform, 5)

        log.print_log(f"获取到热搜话题: 平台={platform}, 话题={topic}", "info")

        return {"status": "success", "platform": platform, "topic": topic}

    except Exception as e:
        log.print_log(f"获取热搜失败: {str(e)}", "error")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/logs/latest")
async def get_latest_log():
    """获取最新的日志文件"""
    from src.djwriter.utils.path_manager import PathManager

    log_dir = PathManager.get_log_dir()
    if not log_dir.exists():
        return {"error": "日志目录不存在"}

    # 查找最新的WEB_*.log文件
    log_files = sorted(log_dir.glob("WEB_*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not log_files:
        return {"error": "没有找到日志文件"}

    latest_log = log_files[0]
    return FileResponse(path=str(latest_log), filename=latest_log.name, media_type="text/plain")
