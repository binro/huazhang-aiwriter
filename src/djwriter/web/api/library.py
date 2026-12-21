# -*- coding: utf-8 -*-
"""素材文库 API（M1）：文章检索 / 收藏 / 分类 / 素材 CRUD"""
from datetime import datetime
from pathlib import Path
from typing import Optional

import re
import random as _random
import time

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from pydantic import BaseModel

from src.djwriter.db import library
from src.djwriter.utils.path_manager import PathManager

router = APIRouter(prefix="/api/library", tags=["library"])


class FavoriteRequest(BaseModel):
    path: str
    favorite: bool


class CategoryRequest(BaseModel):
    path: str
    category: str


class MaterialRequest(BaseModel):
    title: str
    content: str
    tags: str = ""


def _file_meta(p: Path, meta: Optional[dict]) -> dict:
    stat = p.stat()
    title = (meta or {}).get("title") or p.stem.replace("_", "|")
    return {
        "name": p.stem,
        "path": str(p),
        "title": title,
        "format": p.suffix[1:].upper(),
        "size": f"{stat.st_size / 1024:.2f} KB",
        "create_time": datetime.fromtimestamp(stat.st_ctime).strftime(
            "%Y-%m-%d %H:%M:%S"
        ),
        "favorite": bool((meta or {}).get("favorite", 0)),
        "category": (meta or {}).get("category", "未分类"),
        "style": (meta or {}).get("style", ""),
        "word_count": (meta or {}).get("word_count", 0),
    }


@router.get("/articles")
async def list_library_articles(
    tab: str = "all", q: str = "", category: str = "", style: str = ""
):
    """文章列表（带元数据），tab: all | favorites；q: 全文检索；category: 分类过滤"""
    try:
        library.sync_all()
        article_dir = PathManager.get_article_dir()
        matched = library.search_paths(q)

        rows = library.all_meta()

        articles = []
        for pattern in ("*.html", "*.md", "*.txt"):
            for p in article_dir.glob(pattern):
                if matched is not None and str(p) not in matched:
                    continue
                meta = rows.get(str(p))
                if tab == "favorites" and not (meta or {}).get("favorite"):
                    continue
                if category and (meta or {}).get("category", "未分类") != category:
                    continue
                if style and (meta or {}).get("style", "") != style:
                    continue
                articles.append(_file_meta(p, meta))

        articles.sort(key=lambda x: x["create_time"], reverse=True)
        return {
            "status": "success",
            "data": articles,
            "total": len(articles),
            "fts_mode": library._FTS_MODE,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/favorite")
async def set_favorite(req: FavoriteRequest):
    try:
        if not Path(req.path).exists():
            raise HTTPException(status_code=404, detail="文章不存在")
        library.set_favorite(req.path, req.favorite)
        return {"status": "success", "favorite": req.favorite}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/category")
async def set_category(req: CategoryRequest):
    try:
        if not Path(req.path).exists():
            raise HTTPException(status_code=404, detail="文章不存在")
        library.set_category(req.path, req.category)
        return {"status": "success", "category": req.category}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/categories")
async def get_categories():
    try:
        library.sync_all()
        return {"status": "success", "data": library.categories()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/reindex")
async def reindex():
    try:
        changed = library.sync_all()
        return {"status": "success", "changed": changed, "fts_mode": library._FTS_MODE}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------------- 素材 ----------------


@router.get("/materials")
async def list_materials(q: str = ""):
    try:
        library.init_db()
        return {"status": "success", "data": library.list_materials(q)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/materials")
async def add_material(req: MaterialRequest):
    try:
        if not req.content.strip():
            raise HTTPException(status_code=400, detail="素材内容不能为空")
        mid = library.add_material(
            req.title.strip() or "未命名素材", req.content, req.tags.strip()
        )
        return {"status": "success", "id": mid}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/materials/{mid}")
async def update_material(mid: int, req: MaterialRequest):
    try:
        library.update_material(mid, req.title.strip() or "未命名素材", req.content, req.tags.strip())
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/materials/{mid}")
async def delete_material(mid: int):
    try:
        library.delete_material(mid)
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/folders")
async def list_folders():
    try:
        library.init_db()
        return {"status": "success", "data": library.list_folders()}
    except Exception as e:
        return {"status": "error", "detail": str(e)[:100]}


@router.post("/folders")
async def add_folder(req: dict):
    name = (req.get("name") or "").strip()[:30]
    if not name:
        raise HTTPException(status_code=400, detail="文件夹名不能为空")
    library.add_folder(name)
    return {"status": "success"}


@router.delete("/folders")
async def delete_folder(req: dict):
    name = (req.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="文件夹名不能为空")
    library.delete_folder(name)
    return {"status": "success"}


@router.post("/upload")
async def upload_library_file(file: UploadFile = File(...), category: str = Form("未分类")):
    """上传素材文件（md/txt）到指定文件夹"""
    if not (file.filename or "").lower().endswith((".md", ".markdown", ".txt")):
        raise HTTPException(status_code=400, detail="仅支持 md/txt 文件")
    data = await file.read()
    if len(data) > 4 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="文件不能超过 4MB")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("gbk", errors="replace")
    art_dir = PathManager.get_article_dir()
    art_dir.mkdir(parents=True, exist_ok=True)
    safe_cat = "".join(ch for ch in category if ch not in '\\/:*?"<>|').strip() or "未分类"
    fname = f"素材_{safe_cat}_{int(time.time())}_{Path(file.filename).stem[:30]}.md"
    dest = art_dir / fname
    dest.write_text(text, encoding="utf-8")
    library.register_library_file(str(dest), Path(file.filename).stem[:60], safe_cat, len(text))
    return {"status": "success", "path": str(dest), "category": safe_cat}


@router.delete("/article")
async def delete_library_article(req: dict):
    path = req.get("path") or ""
    pth = Path(path).resolve()
    root = PathManager.get_article_dir().resolve()
    if not str(pth).startswith(str(root)) or not pth.exists():
        raise HTTPException(status_code=400, detail="路径无效")
    pth.unlink()
    library.delete_article_record(str(pth))
    return {"status": "success"}


@router.get("/gen_materials")
async def gen_materials(scope: str = "all", random_n: int = 0, per_file: int = 700):
    """生成时取参考素材文本（scope: all=全部 / 文件夹名；random_n>0 时随机抽 n 篇）"""
    try:
        arts = library.get_articles_by_category("" if scope in ("", "all") else scope, limit=40)
        if random_n and random_n > 0 and len(arts) > random_n:
            arts = _random.sample(arts, random_n)
        parts = []
        for a in arts:
            try:
                t = Path(a["path"]).read_text(encoding="utf-8")
            except Exception:
                continue
            t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
            t = re.sub(r"\s+", " ", t).strip()
            if len(t) > per_file:
                t = t[:per_file] + "…"
            if t:
                parts.append(f"《{a['title']}》：{t}")
        joined = "\n\n---\n\n".join(parts)[:6000]
        return {"status": "success", "count": len(parts), "text": joined}
    except Exception as e:
        return {"status": "error", "detail": str(e)[:100]}

