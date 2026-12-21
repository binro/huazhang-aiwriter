# -*- coding: utf-8 -*-
"""定时任务 API（M2）"""
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from src.djwriter.core import task_scheduler

router = APIRouter(prefix="/api/scheduler", tags=["scheduler"])


class TaskCreate(BaseModel):
    name: str
    topic: str
    schedule_type: str  # once | daily | interval
    schedule_value: str  # ISO datetime | HH:MM | 分钟数
    platform: Optional[str] = ""


@router.get("/tasks")
async def list_tasks():
    try:
        tasks = task_scheduler.scheduler_store.list_all()
        for t in tasks:
            t["enabled"] = bool(t["enabled"])
            t["next_run"] = task_scheduler.next_run(t["id"]) if t["enabled"] else None
        return {"status": "success", "data": tasks}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/tasks")
async def create_task(req: TaskCreate):
    try:
        if not req.name.strip():
            raise HTTPException(status_code=400, detail="任务名称不能为空")
        if not req.topic.strip():
            raise HTTPException(status_code=400, detail="话题不能为空")
        if req.schedule_type not in ("once", "daily", "interval"):
            raise HTTPException(status_code=400, detail="计划类型无效")
        if req.schedule_type == "daily" and ":" not in req.schedule_value:
            raise HTTPException(status_code=400, detail="每天计划需 HH:MM 格式")
        if req.schedule_type == "interval":
            try:
                if int(req.schedule_value) < 5:
                    raise ValueError()
            except ValueError:
                raise HTTPException(status_code=400, detail="间隔分钟数需为不小于 5 的整数")
        tid = task_scheduler.add(
            req.name.strip(), req.topic.strip(), req.schedule_type, req.schedule_value.strip(), req.platform or ""
        )
        return {"status": "success", "id": tid, "next_run": task_scheduler.next_run(tid)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/tasks/{tid}")
async def delete_task(tid: int):
    try:
        task_scheduler.remove(tid)
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/tasks/{tid}/toggle")
async def toggle_task(tid: int):
    try:
        r = task_scheduler.toggle(tid)
        return {"status": "success", **r}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/tasks/{tid}/run")
async def run_task_now(tid: int):
    try:
        task_scheduler.run_now(tid)
        return {"status": "success", "message": "已手动触发"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
