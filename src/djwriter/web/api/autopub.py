# -*- coding: utf-8 -*-
"""自动发布 API"""
import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.djwriter.core import article_io, auto_publish as ap

router = APIRouter()


@router.get("/api/autopub/tasks")
async def tasks():
    ap.ensure_scheduler()
    return {"status": "success", "data": ap.list_tasks()}


class CreateReq(BaseModel):
    name: str
    source_type: str = "folder"       # folder | selection
    source_dir: str = ""
    paths: list = []                  # selection 模式的文件路径列表
    platforms: list = []
    cover_mode: str = "ai"            # ai | embedded
    schedule_type: str = "cycle"      # once | cycle（兼容旧 daily/weekdays/interval）
    schedule_param: dict = {}         # once: {at}；cycle: {repeat: daily|workday|weekend|custom, days: [0-6], win: ["09:00","21:00"]}
    pick_order: str = "random"        # random | name
    time_window: list = [9, 21]


@router.post("/api/autopub/tasks")
async def create_task(req: CreateReq):
    if not (req.name or "").strip():
        raise HTTPException(status_code=400, detail="任务名称必填")
    if not (req.platforms or []):
        raise HTTPException(status_code=400, detail="请至少选择一个发布平台")
    if req.source_type == "folder" and not (req.source_dir or "").strip():
        raise HTTPException(status_code=400, detail="请填写本地文件夹目录")
    if req.source_type == "selection" and not (req.paths or []):
        raise HTTPException(status_code=400, detail="文章管理勾选内容为空")
    return {"status": "success", **ap.create_task(req.model_dump())}


class ScanReq(BaseModel):
    dir: str


@router.post("/api/autopub/select-dir")
async def select_dir():
    """弹出系统文件夹选择框（pywebview 原生优先，tkinter 兑底）"""
    path = ""
    try:
        import webview

        wins = list(getattr(webview, "windows", []) or [])
        if wins:
            res = wins[0].create_file_dialog(webview.FOLDER_DIALOG)
            if isinstance(res, (list, tuple)) and res:
                path = str(res[0])
            elif isinstance(res, str):
                path = res
    except Exception:
        path = ""
    if not path:
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            path = filedialog.askdirectory(parent=root) or ""
            root.destroy()
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"无法打开文件夹选择框：{e}")
    return {"status": "success", "path": path}


@router.post("/api/autopub/scan")
async def scan(req: ScanReq):
    if not os.path.isdir(req.dir):
        raise HTTPException(status_code=400, detail="目录不存在")
    files = article_io.scan_dir(req.dir)
    ok = [f for f in files if f["ok"]]
    fail = [f for f in files if not f["ok"]]
    fmts = {}
    for f in ok:
        fmts[f["fmt"]] = fmts.get(f["fmt"], 0) + 1
    return {
        "status": "success",
        "total": len(files),
        "ok": len(ok),
        "failed": fail[:10],
        "fmts": fmts,
        "preview": [
            {"path": f["path"], "title": f["title"], "fmt": f["fmt"]}
            for f in ok[:5]
        ],
    }


class RunNowReq(BaseModel):
    id: int


@router.post("/api/autopub/run-now")
async def run_now(req: RunNowReq):
    ap.ensure_scheduler()
    return {"status": "success", "accepted": ap.run_now(req.id)}


class StatusReq(BaseModel):
    id: int
    status: str


@router.post("/api/autopub/status")
async def set_status(req: StatusReq):
    if req.status not in ("running", "paused"):
        raise HTTPException(status_code=400, detail="状态非法")
    return {"status": "success", "changed": ap.set_status(req.id, req.status)}


@router.delete("/api/autopub/tasks/{task_id}")
async def delete_task(task_id: int):
    return {"status": "success", "deleted": ap.delete_task(task_id)}


@router.get("/api/autopub/report")
async def report(days: int = 7):
    ap.ensure_scheduler()
    return {"status": "success", **ap.report(days)}
