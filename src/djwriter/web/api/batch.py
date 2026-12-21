# -*- coding: utf-8 -*-
"""批量生成 API（M3）"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional

from src.djwriter.core import batch_manager

router = APIRouter(prefix="/api/batch", tags=["batch"])


class BatchCreate(BaseModel):
    topic: str
    count: int = 3
    platform: Optional[str] = ""
    ai_image: bool = False
    image_count: int = 3
    auto_deai: bool = False
    styles: Optional[list] = None


class BatchSelect(BaseModel):
    item_id: int


@router.get("")
async def list_batches():
    try:
        return {"status": "success", "data": batch_manager.batch_store.list_batches()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("")
async def create_batch(req: BatchCreate):
    try:
        if not req.topic.strip():
            raise HTTPException(status_code=400, detail="话题不能为空")
        count = max(1, min(5, int(req.count)))
        bid = batch_manager.create_batch(
            req.topic.strip(),
            count,
            req.platform or "",
            req.ai_image,
            req.image_count,
            req.auto_deai,
            req.styles,
        )
        return {"status": "success", "id": bid, "count": count}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{bid}/select")
async def select_best(bid: int, req: BatchSelect):
    try:
        r = batch_manager.select_best(bid, req.item_id)
        return {"status": "success", **r}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/{bid}")
async def delete_batch(bid: int):
    try:
        b = batch_manager.batch_store.get_batch(bid)
        if b and b["status"] == "running":
            raise HTTPException(status_code=400, detail="批次仍在运行，请等待完成后再删除")
        batch_manager.batch_store.delete_batch(bid)
        return {"status": "success"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
