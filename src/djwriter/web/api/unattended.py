# -*- coding: utf-8 -*-
"""无人值守任务中心 API"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional

from src.djwriter.core import unattended

router = APIRouter(prefix="/api/unattended", tags=["unattended"])


class UnaTask(BaseModel):
    name: str
    gen_time: str = "08:00"
    topic_mode: str = "指定话题"
    topic_value: str = ""
    platform: str = ""
    publish: bool = False
    publish_time: str = ""
    publish_platforms: Optional[List[str]] = []
    auto_deai: bool = True
    auto_image: bool = False
    image_count: int = 3
    style: str = "微信公众号"
    styles: Optional[List[str]] = None
    enabled: bool = True
    freq: str = "daily"
    week_days: str = ""
    interval_days: int = 1
    publish_mode: str = "draft"


@router.get("")
async def list_all():
    try:
        return {"status": "success", "data": unattended.list_tasks()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("")
async def create(req: UnaTask):
    try:
        if not req.name.strip():
            raise HTTPException(status_code=400, detail="任务名不能为空")
        tid = unattended.create_task(
            name=req.name.strip(),
            gen_time=req.gen_time,
            topic_mode=req.topic_mode,
            topic_value=req.topic_value.strip(),
            platform=req.platform,
            publish=req.publish,
            publish_time=req.publish_time,
            publish_platforms=req.publish_platforms or [],
            auto_deai=req.auto_deai,
            auto_image=req.auto_image,
            image_count=req.image_count,
            style=req.style,
            styles=req.styles,
            enabled=req.enabled,
            freq=req.freq,
            week_days=req.week_days,
            interval_days=req.interval_days,
            publish_mode=req.publish_mode,
        )
        return {"status": "success", "id": tid}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/{tid}")
async def update(tid: int, req: dict):
    try:
        if "enabled" in req:
            unattended.update_task(tid, enabled=1 if req["enabled"] else 0)
        if "publish" in req:
            unattended.update_task(tid, publish=1 if req["publish"] else 0)
        for k in ("name", "gen_time", "topic_mode", "topic_value", "publish_time", "style", "styles", "freq", "week_days", "interval_days", "publish_mode"):
            if k in req:
                unattended.update_task(tid, **{k: req[k]})
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{tid}/run")
async def una_run_now(tid: int):
    """手动执行：立即触发一次流水线（测试用）"""
    try:
        unattended.update_task(tid, run_now=1)
        return {"status": "success", "message": "已触发手动执行，流水线将在 20 秒内启动（生成约需 1-3 分钟）"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/runs")
async def una_runs(limit: int = 20):
    try:
        return {"status": "success", "data": unattended.recent_runs(max(1, min(50, limit)))}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/{tid}")
async def remove(tid: int):
    try:
        unattended.delete_task(tid)
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
