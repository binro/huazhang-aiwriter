# -*- coding: utf-8 -*-
"""Agent 配置 API（风格 skill 包）"""
import os
import tempfile

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from src.djwriter.core import agent_registry as ag

router = APIRouter()


@router.get("/api/agents")
async def list_agents():
    ag.init_official()
    return {"status": "success", "data": ag.list_agents()}


@router.get("/api/agents/base")
async def base_skills():
    return {"status": "success", "data": ag.base_skills()}


@router.get("/api/agents/{aid}")
async def get_agent(aid: str):
    data = ag.get_agent(aid)
    if not data:
        raise HTTPException(status_code=404, detail="Agent 不存在")
    return {"status": "success", "data": data}


class ToggleReq(BaseModel):
    enabled: bool


@router.post("/api/agents/{aid}/toggle")
async def toggle_agent(aid: str, req: ToggleReq):
    if not ag.set_enabled(aid, req.enabled):
        raise HTTPException(status_code=404, detail="Agent 不存在")
    return {"status": "success"}


@router.delete("/api/agents/{aid}")
async def delete_agent(aid: str):
    return {"status": "success", "deleted": ag.delete_agent(aid)}


@router.post("/api/agents/import")
async def import_agents(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="请上传 .zip 格式的 skills 包")
    fd, tmp = tempfile.mkstemp(suffix=".zip")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(await file.read())
        result = ag.import_zip(tmp)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"包解析失败：{str(e)[:150]}")
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass
    return {"status": "success", **result}


class CreateReq(BaseModel):
    name: str
    agent_id: str = ""
    channels: list = []
    word_range: list = [1000, 2000]
    deai_level: str = "medium"
    title_formula: str = ""
    system_prompt: str = ""
    task_template: str = ""
    copy_from: str = ""


@router.post("/api/agents/create")
async def create_agent(req: CreateReq):
    try:
        result = ag.create_agent(req.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"status": "success", **result}


class GenReq(BaseModel):
    topic: str


@router.post("/api/agents/{aid}/generate")
async def generate_with_agent(aid: str, req: GenReq):
    """测试生成：按 skill 组装提示词 → LLM → 存文章库"""
    if not (req.topic or "").strip():
        raise HTTPException(status_code=400, detail="请输入话题")
    try:
        system, task, meta = ag.compose_prompts(aid, req.topic.strip())
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    from src.djwriter.core import llm_client

    try:
        content = llm_client.chat(system, task)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"生成失败：{str(e)[:150]}")
    title = req.topic.strip()[:30]
    first = ""
    for ln in content.splitlines():
        if ln.strip().startswith("#"):
            title = ln.strip().lstrip("#").strip()[:40]
            break
    path = ag.save_generated(aid, title, content)
    return {"status": "success", "path": path, "title": title, "content": content}
