# -*- coding: utf-8 -*-
"""内置编辑器 API：保存/图片上传/AI 对话优化"""
import re
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from src.djwriter.utils.path_manager import PathManager

router = APIRouter()


def _article_root() -> Path:
    return PathManager.get_article_dir().resolve()


def _safe_path(path: str) -> Path:
    """文章路径白名单校验（防穿越）"""
    p = Path(path).resolve()
    root = _article_root()
    if not str(p).startswith(str(root)):
        raise HTTPException(status_code=400, detail="路径不在文章目录内")
    if p.suffix.lower() not in (".md", ".markdown", ".txt"):
        raise HTTPException(status_code=400, detail="仅支持 md/txt 文件")
    return p


class SaveReq(BaseModel):
    path: str
    content: str


@router.post("/api/editor/save")
async def editor_save(req: SaveReq):
    p = _safe_path(req.path)
    p.write_text(req.content, encoding="utf-8")
    return {"status": "success", "saved_at": time.strftime("%H:%M:%S")}


@router.post("/api/editor/upload")
async def editor_upload(file: UploadFile = File(...)):
    """编辑器插图：保存到 image/ 目录，返回 /images/ 引用"""
    if not (file.filename or "").lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
        raise HTTPException(status_code=400, detail="仅支持图片文件")
    img_dir = PathManager.get_image_dir()
    img_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename).suffix.lower() or ".png"
    fname = f"editor-{int(time.time())}-{abs(hash(file.filename)) % 10000}{ext}"
    data = await file.read()
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="图片不能超过 8MB")
    (img_dir / fname).write_bytes(data)
    # 文章内引用相对 /images/（web 静态映射 article 图片目录）
    return {"status": "success", "url": f"/images/{fname}"}


class AiReq(BaseModel):
    path: str
    instruction: str
    mode: str = "full"  # full=全文优化 selection=选中改写
    selected_text: str = ""
    context_before: str = ""
    context_after: str = ""


@router.post("/api/editor/ai")
async def editor_ai(req: AiReq):
    """AI 对话优化/局部改写"""
    if not req.instruction.strip():
        raise HTTPException(status_code=400, detail="指令不能为空")
    try:
        from src.djwriter.core.llm_client import chat
    except Exception:
        raise HTTPException(status_code=500, detail="LLM 客户端不可用")

    if req.mode == "selection":
        if not req.selected_text.strip():
            raise HTTPException(status_code=400, detail="未选中任何文本")
        system = (
            "你是资深编辑助手。只改写用户给定的文本片段，严格保持原意与事实，"
            "按用户指令调整风格或表达，直接输出改写后的片段（Markdown），不要任何解释或前后缀。"
        )
        user = (
            f"【选中文本】\n{req.selected_text}\n\n"
            f"【上文】{req.context_before[-200:]}\n【下文】{req.context_after[-200:]}\n\n"
            f"【用户指令】{req.instruction}"
        )
        result = chat(system, user, temperature=0.6)
        result = result.strip()
        if result.startswith("```"):
            result = re.sub(r"^```[a-z]*\n?", "", result)
            result = re.sub(r"\n?```$", "", result)
        return {"status": "success", "mode": "selection", "new_text": result}

    # full 模式
    p = _safe_path(req.path)
    md = p.read_text(encoding="utf-8")
    system = (
        "你是资深文章编辑助手。根据用户指令对给定文章进行优化或局部改写："
        "保持整体结构与所有图片标记（!...）不变（除非指令明确要求），"
        "保持文章的字数量级。直接输出修改后的完整文章（Markdown），不要任何解释。"
    )
    user = f"【当前文章】\n{md}\n\n【用户指令】{req.instruction}"
    result = chat(system, user, temperature=0.6)
    result = result.strip()
    if result.startswith("```"):
        result = re.sub(r"^```[a-z]*\n?", "", result)
        result = re.sub(r"\n?```$", "", result)
    if len(result) < len(md) * 0.3:
        return JSONResponse(status_code=500, content={"detail": "AI 返回内容异常，已放弃应用"})
    p.write_text(result, encoding="utf-8")
    return {"status": "success", "mode": "full", "new_md": result}
