# -*- coding: utf-8 -*-
"""写作风格库 API（内置只读 + 自定义 CRUD）"""
from fastapi import APIRouter, HTTPException, Request

from src.djwriter.core import style_library

router = APIRouter()


@router.get("/api/style-library")
async def get_style_library():
    return {
        "status": "success",
        "builtin": style_library.list_builtin(),
        "custom": style_library.list_custom(),
    }


@router.post("/api/style-library/custom")
async def add_custom_style(req: Request):
    try:
        d = await req.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体错误")
    name = (d.get("name") or "").strip()
    prompt = (d.get("prompt") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="风格名称不能为空")
    if not prompt:
        raise HTTPException(status_code=400, detail="AI 提示词不能为空")
    entry = style_library.add_custom(
        name=name, prompt=prompt, channels=d.get("channels") or [], word_range=d.get("word_range")
    )
    return {"status": "success", "data": entry}


@router.delete("/api/style-library/custom/{sid}")
async def delete_custom_style(sid: str):
    ok = style_library.remove_custom(sid)
    if not ok:
        raise HTTPException(status_code=404, detail="自定义风格不存在（内置风格不可删除）")
    return {"status": "success"}
