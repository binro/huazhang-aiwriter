#!/usr/bin/env python
# -*- coding: UTF-8 -*-

import time
import asyncio
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.middleware.gzip import GZipMiddleware

import uvicorn

from src.djwriter.version import get_version
from src.djwriter.version import get_version_with_prefix 
from src.djwriter.utils.path_manager import PathManager
from src.djwriter.config.config import Config
from src.djwriter.utils import utils

# 导入状态管理
from .state import app_state

# 导入API路由
from .api.config import router as config_router
from .api.templates import router as templates_router
from .api.articles import router as articles_router
from .api.library import router as library_router
from .api.scheduler import router as scheduler_router
from .api.batch import router as batch_router
from .api.m4m9 import router as m4m9_router
from .api.unattended import router as unattended_router
from .api.editor import router as editor_router
from src.djwriter.core import license as license_mod
from src.djwriter.core import diag as diag_mod
from src.djwriter.core import updater as updater_mod
from .api.editor import router as editor_router
from .api.generate import router as generate_router
from .api.agents import router as agents_router
from .api.autopub import router as autopub_router

# 添加全局状态
app_shutdown_event = asyncio.Event()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        import queue
        from src.djwriter.utils import comm, log

        # 初始化主进程日志队列
        app_state.log_queue = queue.Queue()
        app_state.is_running = True

        # 初始化 UI 模式
        log.init_ui_mode()

        # 连接 comm 到队列
        comm.set_log_queue(app_state.log_queue)

        # 其他初始化...
        app_state.config = Config.get_instance()

        # 素材文库初始化（M1）
        from src.djwriter.db import library as library_db
        library_db.init_db()
        library_db.sync_all()

        # 定时任务初始化（M2）
        from src.djwriter.core import task_scheduler
        task_scheduler.init()

        # 批量生成初始化（M3）：中断恢复
        from src.djwriter.core import batch_manager
        batch_manager.init()

        # 无人值守任务中心：启动流水线扫描线程
        from src.djwriter.core import unattended as unattended_runner
        unattended_runner.start()

        # 授权验证线程：启动即验证 + 每24h轮询（此前挂在 on_event 上被 lifespan 忽略，从未执行）
        license_mod.start_background_verify()
        if not app_state.config.load_config():
            log.print_log("配置加载失败，使用默认配置", "warning")

    except Exception as e:
        log.print_log(f"Web服务启动失败: {str(e)}", "error")

    yield

    # 关闭时执行
    app_state.is_running = False
    log.print_log("大鲸华章 Web服务正在关闭", "info")


# 创建FastAPI应用，使用lifespan
app = FastAPI(
    title="大鲸华章 Web API",
    version=get_version(),
    description="智能内容创作平台Web接口",
    lifespan=lifespan,
)

# 获取Web模块路径
# 获取Web模块路径
if utils.get_is_release_ver():
    web_path = Path(utils.get_res_path("web"))
else:
    web_path = Path(__file__).parent

static_path = web_path / "static"
templates_path = web_path / "templates"

# 挂载静态文件
app.mount("/static", StaticFiles(directory=str(static_path)), name="static")
app.mount("/images", StaticFiles(directory=PathManager.get_image_dir()), name="images")

app.add_middleware(GZipMiddleware, minimum_size=1000)

# 模板引擎
templates = Jinja2Templates(directory=str(templates_path))

# 注册API路由
app.include_router(config_router)
app.include_router(templates_router)
app.include_router(articles_router)
app.include_router(library_router)
app.include_router(scheduler_router)
app.include_router(batch_router)
app.include_router(m4m9_router)
app.include_router(unattended_router)
from src.djwriter.web.api.channels import router as channels_router  # noqa: E402
app.include_router(channels_router)
from src.djwriter.web.api.style_library import router as style_library_router  # noqa: E402
app.include_router(style_library_router)
app.include_router(editor_router)
app.include_router(editor_router)
app.include_router(generate_router)
app.include_router(agents_router)
app.include_router(autopub_router)


@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    """返回主界面"""
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"version": get_version_with_prefix()},  # 传递版本号
        headers={"Cache-Control": "no-cache"},
    )


# ============ 授权（密钥激活/验证） ============
@app.get("/api/license/info")
async def license_info():
    return license_mod.license_info()


@app.post("/api/license/activate")
async def license_activate(req: Request):
    d = await req.json()
    key = (d.get("key") or "").strip()
    result = license_mod.activate(key)
    return result


@app.post("/api/license/check")
async def license_check():
    return license_mod.check_now()





# ============ 静默升级 ============
@app.get("/api/update/status")
async def update_status():
    return updater_mod.check_update()


@app.get("/api/update/progress")
async def update_progress():
    return updater_mod.download_progress()


@app.post("/api/update/download")
async def update_download():
    return updater_mod.start_download()


@app.post("/api/update/apply")
async def update_apply():
    return updater_mod.apply_upgrade()


@app.post("/api/update/next-startup")
async def update_next_startup():
    return updater_mod.mark_next_startup()


@app.get("/editor", response_class=HTMLResponse)
async def editor_page(request: Request):
    """内置文章编辑器"""
    return templates.TemplateResponse(
        request=request,
        name="editor.html",
        context={"version": get_version_with_prefix()},
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/editor", response_class=HTMLResponse)
async def editor_page(request: Request):
    """内置文章编辑器"""
    return templates.TemplateResponse(
        request=request,
        name="editor.html",
        context={"version": get_version_with_prefix()},
        headers={"Cache-Control": "no-cache"},
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """全局异常：AI 诊断 + 上报云端（异步不阻塞响应）"""
    import asyncio

    summary = str(exc)[:180]
    try:
        loop = asyncio.get_event_loop()
        loop.run_in_executor(
            None,
            lambda: diag_mod.capture_exception("error"),
            None,
        )
    except Exception:
        pass
    return JSONResponse({"detail": f"服务器内部错误: {summary}"}, status_code=500)


@app.post("/api/feedback/proxy")
async def feedback_proxy(req: Request):
    """前端反馈 → 转发云端"""
    import json as _json
    import urllib.request

    d = await req.json()
    try:
        payload = _json.dumps(
            {
                "type": (d.get("type") or "建议")[:20],
                "contact": (d.get("contact") or "")[:60],
                "content": (d.get("content") or "")[:4000],
                "version": d.get("version") or "",
                "machine_id": license_mod.machine_id(),
            }
        ).encode("utf-8")
        api_req = urllib.request.Request(
            diag_mod.BACKEND + "/api/feedback", data=payload, method="POST"
        )
        api_req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(api_req, timeout=10) as resp:
            body = _json.loads(resp.read().decode("utf-8"))
        return body
    except Exception as e:
        return {"status": "error", "detail": f"反馈提交失败: {str(e)[:80]}"}


@app.get("/health")
async def health_check():
    """健康检查接口"""
    return {"status": "healthy", "timestamp": time.time()}


# 添加关闭接口
@app.post("/shutdown")
async def shutdown():
    """关闭服务器"""
    app_shutdown_event.set()
    return {"status": "shutting down"}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
