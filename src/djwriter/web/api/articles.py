import os
import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, Response
from fastapi import File, UploadFile
import uuid
from pydantic import BaseModel
from typing import List, Optional
import json

from src.djwriter.config.config import Config
from src.djwriter.utils.path_manager import PathManager
from src.djwriter.tools.wx_publisher import pub2wx
from src.djwriter.utils import utils


router = APIRouter(prefix="/api/articles", tags=["articles"])


class ArticleContentUpdate(BaseModel):
    content: str


class PublishRequest(BaseModel):
    article_paths: List[str]
    account_indices: List[int]
    platform: str = "wechat"


_LIST_SIG = {"sig": None}


def _list_articles_impl() -> dict:
    """列表 v2：SQLite 索引为主数据源（db/library article_meta），目录签名变化才重扫；
    publish_records 单次读取；逐文件容错——单文件异常不再拖垮整个列表"""
    from src.djwriter.db import library

    articles_dir = PathManager.get_article_dir()
    if not articles_dir.exists():
        return {"status": "success", "data": []}

    files = []
    for pattern in ("*.html", "*.md", "*.txt"):
        files.extend(articles_dir.glob(pattern))
    try:
        sig = (
            len(files),
            max((f.stat().st_mtime for f in files), default=0.0),
            articles_dir.stat().st_mtime,
        )
    except Exception:
        sig = None
    if sig is not None and sig != _LIST_SIG["sig"]:
        try:
            library.sync_all()
            _LIST_SIG["sig"] = sig
        except Exception:
            pass

    try:
        meta_rows = library.all_meta()
    except Exception:
        meta_rows = {}
    records = _read_records_safe()

    articles = []
    for path_str, row in (meta_rows or {}).items():
        file_path = Path(path_str)
        try:
            stat = file_path.stat()
        except Exception:
            continue  # 文件已被删/占用：跳过，不拖垮列表
        title = file_path.stem.replace("_", "|")
        detail = _aggregate_status(records.get(title, []))
        articles.append(
            {
                "name": file_path.stem,
                "path": path_str,
                "title": title,
                "format": file_path.suffix[1:].upper(),
                "size": f"{stat.st_size / 1024:.2f} KB",
                "create_time": datetime.fromtimestamp(stat.st_ctime).strftime("%Y-%m-%d %H:%M:%S"),
                "status": detail["status"],
                "channels": detail["channels"],
            }
        )

    articles.sort(key=lambda x: x["create_time"], reverse=True)
    return {"status": "success", "data": articles}


@router.get("/")
async def list_articles():
    """获取文章列表（SQLite 索引 + 容错，线程池执行不阻塞事件循环）"""
    try:
        return await run_in_threadpool(_list_articles_impl)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/content")
async def get_article_content(path: str):
    """获取文章内容 - 使用查询参数"""
    file_path = Path(path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文章不存在")

    content = file_path.read_text(encoding="utf-8")
    return Response(content=content, media_type="text/plain; charset=utf-8")


@router.put("/content")
async def update_article_content(path: str, update: ArticleContentUpdate):
    """更新文章内容"""
    file_path = Path(path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="文章不存在")

    file_path.write_text(update.content, encoding="utf-8")
    try:
        from src.djwriter.db import library

        library.sync_article_file(str(file_path))
    except Exception:
        pass
    return {"status": "success", "message": "文章已保存"}


PREVIEW_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title} · 大鲸华章</title>
<style>
  body{{margin:0;background:#f0f2f4;font-family:"Microsoft YaHei","PingFang SC",sans-serif;color:#24292f}}
  .wrap{{max-width:720px;margin:0 auto;background:#fff;padding:48px 56px;min-height:100vh;box-sizing:border-box}}
  h1.doc-title{{font-size:26px;line-height:1.35;margin:0 0 10px}}
  .doc-meta{{font-size:12px;color:#8a94a6;margin-bottom:24px;padding-bottom:12px;border-bottom:1px solid #e8ebee}}
  .doc-cover{{margin:0 0 28px}} .doc-cover img{{width:100%;border-radius:8px;display:block}}
  .doc-body{{font-size:16px;line-height:1.85;word-break:break-word}}
  .doc-body h1,.doc-body h2,.doc-body h3{{margin:30px 0 12px;line-height:1.4}}
  .doc-body h1{{font-size:22px}} .doc-body h2{{font-size:19px;border-bottom:1px solid #eef0f2;padding-bottom:8px}}
  .doc-body p{{margin:14px 0}}
  .doc-body img{{max-width:100%;height:auto;border-radius:6px;display:block;margin:16px auto}}
  .doc-body blockquote{{margin:16px 0;padding:10px 18px;border-left:3px solid #d0d7de;background:#f6f8fa;color:#57606a}}
  .doc-body code{{background:#f0f2f4;padding:2px 6px;border-radius:3px;font-size:14px}}
  .doc-body pre{{background:#f6f8fa;padding:14px;border-radius:8px;overflow:auto}}
  .doc-body pre code{{background:none;padding:0}}
  .doc-body table{{border-collapse:collapse;width:100%;margin:16px 0}}
  .doc-body td,.doc-body th{{border:1px solid #d8dee6;padding:7px 12px}}
  .doc-body ul,.doc-body ol{{padding-left:26px}} .doc-body li{{margin:6px 0}}
  @media print {{ body{{background:#fff}} .wrap{{padding:0;max-width:none}} }}
</style></head>
<body><div class="wrap">
  <h1 class="doc-title">{title}</h1>
  <div class="doc-meta">{meta}</div>
  {cover}
  <div class="doc-body">{body}</div>
</div></body></html>"""


@router.get("/preview")
async def preview_article(path: str):
    """文章预览：Markdown 渲染成排版阅读页；HTML 原样展示（无图时补题图）"""
    file_path = Path(path)
    if not file_path.exists():
        return HTMLResponse("<p style='font-family:sans-serif'>文章不存在</p>")

    ext = file_path.suffix.lower()
    # 图片按原始字节返回。此前 PNG 被当文本读进 HTML 模板，截图 img/预览永远加载失败，
    # 触发全局 error 监听弹「JS错误: undefined @:」（2026-11-11）
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        media = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
        }[ext]
        return Response(content=file_path.read_bytes(), media_type=media)

    content = file_path.read_text(encoding="utf-8")
    import html as _html
    import uuid

    title = file_path.stem.replace("_", "|")
    meta = (
        f"{ext.strip('.').upper()} · "
        f"{datetime.fromtimestamp(file_path.stat().st_mtime).strftime('%Y-%m-%d %H:%M')} · 大鲸华章"
    )
    seed = str(uuid.uuid5(uuid.NAMESPACE_URL, title))[:10]

    if ext == ".md":
        import markdown as _md

        body = _md.markdown(content, extensions=["extra", "tables", "fenced_code", "nl2br"])
        cover = ""
        if "<img" not in body:
            cover = (
                '<div class="doc-cover"><img src="https://picsum.photos/seed/' + seed + '/720/320" '
                'onerror="this.parentElement.remove()"></div>'
            )
        page = PREVIEW_TEMPLATE.format(
            title=_html.escape(title), meta=meta, cover=cover, body=body
        )
        return HTMLResponse(page)

    if ext == ".txt":
        body = "<p>" + _html.escape(content).replace("\n", "<br>") + "</p>"
        page = PREVIEW_TEMPLATE.format(title=_html.escape(title), meta=meta, cover="", body=body)
        return HTMLResponse(page)

    # HTML 文章：原样展示；若完全没有图片，注入一张题图
    if "<img" not in content:
        inject = (
            '<div style="max-width:720px;margin:0 auto"><img src="https://picsum.photos/seed/' + seed + '/720/320" '
            'style="width:100%;border-radius:8px;display:block" onerror="this.remove()"></div>'
        )
        if "<body" in content:
            content = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + inject, content, count=1, flags=re.I)
        else:
            content = inject + content

    return HTMLResponse(
        content, headers={"Content-Security-Policy": "default-src 'self' 'unsafe-inline' https:"}
    )


@router.delete("/{article_path:path}")
async def delete_article(article_path: str):
    """删除文章"""
    file_path = Path(article_path)
    if file_path.exists():
        file_path.unlink()
        try:
            from src.djwriter.db import library

            conn = library._db()
            try:
                conn.execute("DELETE FROM article_meta WHERE path=?", (str(file_path),))
                conn.execute("DELETE FROM article_fts WHERE path=?", (str(file_path),))
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
        return {"status": "success", "message": "文章已删除"}
    raise HTTPException(status_code=404, detail="文章不存在")


@router.post("/publish")
async def publish_articles(request: PublishRequest):
    """发布文章到平台"""
    try:
        config = Config.get_instance()
        credentials = config.wechat_credentials

        if not credentials:
            raise HTTPException(status_code=400, detail="未配置微信账号")

        success_count = 0
        fail_count = 0
        error_details = []
        warning_details = []
        format_publish = config.format_publish

        for article_path in request.article_paths:
            file_path = Path(article_path)
            if not file_path.exists():
                fail_count += 1
                error_details.append(f"{article_path}: 文件不存在")
                continue

            content = file_path.read_text(encoding="utf-8")

            ext = file_path.suffix.lower()

            try:
                if ext == ".html":
                    title, digest = utils.extract_html(content)
                elif ext == ".md":
                    title, digest = utils.extract_markdown_content(content)
                elif ext == ".txt":
                    title, digest = utils.extract_text_content(content)
                else:
                    fail_count += 1
                    error_details.append(f"{article_path}: 不支持的文件格式 {ext}")
                    continue
            except Exception as e:
                fail_count += 1
                error_details.append(f"{article_path}: 内容提取失败 - {str(e)}")
                continue

            if title is None:
                fail_count += 1
                error_details.append(f"{article_path}: 标题提取失败，无法发布")
                continue

            for account_index in request.account_indices:
                if account_index >= len(credentials):
                    continue

                cred = credentials[account_index]
                try:
                    article_to_publish = content
                    if ext != ".html" and format_publish:
                        article_to_publish = utils.get_format_article(ext, content)

                    message, _, success = pub2wx(
                        title=title,
                        digest=digest,
                        article=article_to_publish,
                        appid=cred["appid"],
                        appsecret=cred["appsecret"],
                        author=cred.get("author", ""),
                        cover_path=utils.get_cover_path(article_path),
                    )

                    if success:
                        success_count += 1
                        # 如果message包含权限回收提示,添加到warning_details
                        if message and "草稿箱" in message:
                            warning_details.append(f"{cred.get('author', '未命名')}: {message}")

                        save_publish_record(
                            article_path=article_path,
                            platform="wechat",
                            account_info={
                                "appid": cred["appid"],
                                "author": cred.get("author", ""),
                                "account_type": "wechat_official",
                            },
                            success=True,
                            error=message if "草稿箱" in message else None,
                        )
                    else:
                        fail_count += 1
                        save_publish_record(
                            article_path=article_path,
                            platform="wechat",
                            account_info={
                                "appid": cred["appid"],
                                "author": cred.get("author", ""),
                                "account_type": "wechat_official",
                            },
                            success=False,
                            error=message,
                        )

                except Exception as e:
                    fail_count += 1
                    error_msg = str(e)
                    save_publish_record(
                        article_path=article_path,
                        platform="wechat",
                        account_info={
                            "appid": cred["appid"],
                            "author": cred.get("author", ""),
                            "account_type": "wechat_official",
                        },
                        success=False,
                        error=error_msg,
                    )
                    error_details.append(f"{cred.get('author', '未命名')}: {error_msg}")

        return {
            "status": "success" if success_count > 0 else "error",
            "success_count": success_count,
            "fail_count": fail_count,
            "warning_details": warning_details,
            "error_details": error_details,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _read_records_safe() -> dict:
    """单次容错读取 publish_records.json（损坏/半写状态返回空，不外泄异常）"""
    records_file = PathManager.get_article_dir() / "publish_records.json"
    try:
        return json.loads(records_file.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _aggregate_status(article_records: list) -> dict:
    """纯内存聚合：每渠道取最新记录 → 六态（供列表与详情共用）"""
    if not article_records:
        return {"status": "unpublished", "channels": []}
    latest = {}
    for rec in article_records:
        pf = rec.get("platform", "未知")
        if pf not in latest or rec.get("timestamp", "") > latest[pf].get("timestamp", ""):
            latest[pf] = rec
    channels = []
    for pf, rec in sorted(latest.items()):
        success = bool(rec.get("success"))
        err = rec.get("error") or ""
        channels.append(
            {
                "platform": pf,
                "success": success,
                "draft": success and ("草稿箱" in err),
                "error": ("" if success else err) or ("草稿箱" if success and "草稿箱" in err else ""),
                "timestamp": rec.get("timestamp", ""),
            }
        )
    n = len(channels)
    n_ok = sum(1 for c in channels if c["success"])
    if n_ok == n:
        status = "draft_box" if all(c["draft"] for c in channels) else "all_success"
    elif n_ok == 0:
        status = "failed"
    else:
        status = "partial_success"
    return {"status": status, "channels": channels}


def get_publish_status_detail(title: str) -> dict:
    """渠道级发布状态聚合（P1-5/P1-6）：每渠道取最新记录 → 六态"""
    records = _read_records_safe()
    return _aggregate_status(records.get(title, []))


def get_publish_status(title: str) -> str:
    """获取文章发布状态（聚合六态，兼容旧调用）"""
    return get_publish_status_detail(title)["status"]


def save_publish_record(
    article_path: str, platform: str, account_info: dict, success: bool, error: Optional[str]
):
    """保存发布记录 - 新的通用格式"""
    records_file = PathManager.get_article_dir() / "publish_records.json"

    title = Path(article_path).stem.replace("_", "|")

    records = {}
    if records_file.exists():
        try:
            records = json.loads(records_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    if title not in records:
        records[title] = []

    records[title].append(
        {
            "timestamp": datetime.now().isoformat(),
            "platform": platform,
            "success": success,
            "error": error,
            "account_info": account_info,
        }
    )

    # 原子写：避免并发读半写状态导致状态丢失
    tmp = records_file.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, records_file)


@router.get("/platforms")
async def get_supported_platforms():
    """获取支持的发布平台列表"""
    config = Config.get_instance()

    platforms = []

    # 微信公众号
    wechat_credentials = config.wechat_credentials or []
    if wechat_credentials:
        platforms.append(
            {
                "id": "wechat",
                "name": "微信公众号",
                "icon": "wechat",
                "accounts": [
                    {
                        "index": idx,
                        "author": cred.get("author", "未命名"),
                        "appid": cred["appid"],
                        "full_info": f"{cred.get('author', '未命名')} ({cred['appid']})",
                    }
                    for idx, cred in enumerate(wechat_credentials)
                ],
            }
        )

    # 未来可扩展其他平台
    # if config.other_platform_credentials:
    #     platforms.append({...})

    return {"status": "success", "data": platforms}


@router.get("/publish-history/{article_path:path}")
async def get_publish_history(article_path: str):
    """获取文章发布历史"""
    records_file = PathManager.get_article_dir() / "publish_records.json"

    title = Path(article_path).stem.replace("_", "|")

    if not records_file.exists():
        return {"status": "success", "data": {"article_path": article_path, "records": []}}

    try:
        records = json.loads(records_file.read_text(encoding="utf-8"))
        article_records = records.get(title, [])

        sorted_records = sorted(article_records, key=lambda x: x.get("timestamp", ""), reverse=True)

        return {
            "status": "success",
            "data": {"article_path": article_path, "records": sorted_records},
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class ArticleDesign(BaseModel):
    article: str
    html: str
    css: str
    cover: Optional[str] = ""


@router.post("/design")
async def save_article_design(design: ArticleDesign):
    """保存文章设计(包括封面)"""
    try:
        article_path = Path(design.article)
        design_path = article_path.with_suffix(".design.json")

        design_data = {"html": design.html, "css": design.css, "cover": design.cover}  # 保存封面

        with open(design_path, "w", encoding="utf-8") as f:
            json.dump(design_data, f, ensure_ascii=False, indent=2)

        return {"success": True, "message": "设计已保存"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/design")
async def load_article_design(article: str):
    """加载文章设计(包括封面)"""
    try:
        article_path = Path(article)
        design_path = article_path.with_suffix(".design.json")

        if not design_path.exists():
            return {"html": "", "css": "", "cover": ""}

        with open(design_path, "r", encoding="utf-8") as f:
            design_data = json.load(f)

        return {
            "html": design_data.get("html", ""),
            "css": design_data.get("css", ""),
            "cover": design_data.get("cover", ""),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/upload-image")
async def upload_image(image: UploadFile = File(...)):
    """上传图片并返回路径"""
    try:
        # 获取图片保存目录
        image_dir = PathManager.get_image_dir()

        # 生成唯一文件名
        file_ext = Path(image.filename).suffix or ".jpg"
        unique_filename = f"{uuid.uuid4().hex}{file_ext}"
        file_path = image_dir / unique_filename

        # 保存图片
        with open(file_path, "wb") as f:
            content = await image.read()
            f.write(content)

        # 返回相对路径(用于 HTML src 属性)
        relative_path = f"/images/{unique_filename}"

        return {"status": "success", "path": relative_path, "filename": unique_filename}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/images")
async def get_images():
    """获取已上传的图片列表"""
    try:
        image_dir = PathManager.get_image_dir()
        images = []

        # 支持的图片格式
        image_extensions = {".jpg", ".jpeg", ".png", ".gif", ".webp"}

        for file_path in image_dir.iterdir():
            if file_path.is_file() and file_path.suffix.lower() in image_extensions:
                images.append({"filename": file_path.name, "path": f"/images/{file_path.name}"})

        return images
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
