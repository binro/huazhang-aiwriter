# -*- coding: utf-8 -*-
"""渠道注册表 API（P1-2）"""
from fastapi import APIRouter

from src.djwriter.core.channel_registry import CHANNELS

router = APIRouter()


@router.get("/api/channels")
async def get_channels():
    """全量渠道注册表（含二期占位）"""
    channels = [
        {"key": k, **v} for k, v in CHANNELS.items()
    ]
    return {"status": "success", "data": channels}
