# -*- coding: utf-8 -*-
"""M4-M9 统一 API：热点雷达 / 智能选题 / 粘贴包 / 去AI味 / 自动发布 / 看板"""
import json as _json
from pathlib import Path as _P

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from typing import List, Optional

from src.djwriter.core import cover_pipeline, dashboard as dashboard_mod
from src.djwriter.core import deai, paste_pack, publisher, radar, topic_suggest
from src.djwriter.utils.path_manager import PathManager

router = APIRouter(tags=["m4m9"])


def _wechat_publish_sync(article_path: str) -> dict:
    """调用上游公众号官方 API 发布（草稿箱）"""
    import json as _json
    import urllib.request

    req = urllib.request.Request(
        "http://127.0.0.1:27020/api/articles/publish",
        method="POST",
    )
    req.add_header("Content-Type", "application/json")
    body = _json.dumps({"article_paths": [article_path], "account_indices": [0]}).encode("utf-8")
    try:
        with urllib.request.urlopen(req, data=body, timeout=120) as r:
            return _json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:160]
        raise RuntimeError(f"上游发布接口返回 {e.code}：{detail}")


def _wechat_detail(resp: dict) -> str:
    ok_n = resp.get("success_count", 0)
    if ok_n:
        return f"已存入公众号草稿箱（成功 {ok_n} 篇）"
    errs = resp.get("error_details") or []
    return "草稿失败: " + (errs[0] if errs else str(resp)[:80])


# ---------- M4 热点雷达 ----------
@router.get("/api/radar")
async def get_radar(platforms: str = "", cnt: int = 10, refresh: int = 0):
    try:
        pls = [p.strip() for p in platforms.split(",") if p.strip()] or None
        # 同步网络聚合必须移出事件循环（原直接调用会冻结整个服务，其他页面全部超时空白）
        r = await run_in_threadpool(radar.get_radar, pls, cnt, bool(refresh))
        return {"status": "success", **r}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------- M5 智能选题 ----------
class SuggestReq(BaseModel):
    count: int = 5


@router.post("/api/topics/suggest")
async def topics_suggest(req: SuggestReq):
    try:
        count = max(1, min(8, int(req.count or 5)))
        return {"status": "success", **topic_suggest.suggest(count)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------- M6 粘贴包 ----------
@router.get("/api/paste/platforms")
async def paste_platforms():
    return {"status": "success", "platforms": paste_pack.platform_list()}


class PackReq(BaseModel):
    path: str
    platforms: List[str]


@router.post("/api/paste/packs")
async def paste_packs(req: PackReq):
    try:
        if not req.platforms:
            raise HTTPException(status_code=400, detail="至少选择一个平台")
        return {"status": "success", **paste_pack.make_packs(req.path, req.platforms)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------- M8 去AI味 ----------
class DeaiReq(BaseModel):
    path: str
    strength: str = "standard"
    apply: bool = False
    use_llm: bool = False


@router.post("/api/deai")
async def deai_process(req: DeaiReq):
    try:
        if req.strength not in ("light", "standard"):
            raise HTTPException(status_code=400, detail="strength 只能是 light/standard")
        return {
            "status": "success",
            **deai.process_file(req.path, req.strength, req.apply, use_llm=req.use_llm),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------- M7 自动发布 ----------
@router.get("/api/publish/status")
async def publish_status():
    return {"status": "success", "platforms": publisher.login_status()}


class LoginReq(BaseModel):
    platform: str
    timeout_s: int = 300  # 等待用户完成登录的最长时间


@router.post("/api/publish/login")
async def publish_login(req: LoginReq):
    try:
        # playwright 同步 API 必须在非 asyncio 线程运行
        r = await run_in_threadpool(publisher.login, req.platform, max(15, min(600, req.timeout_s)))
        return {"status": "success", **r}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class WordAddReq(BaseModel):
    word: str = ""
    words: Optional[list] = None
    category: str = "自定义"


class BlacklistImportReq(BaseModel):
    text: str
    category: str = ""


class BlacklistSettingsReq(BaseModel):
    rules: dict
    auto_replace: bool = False


@router.get("/api/blacklist")
async def blacklist_all():
    try:
        from src.djwriter.core import blacklist

        return {
            "status": "success",
            "words": blacklist.list_words(),
            "settings": blacklist.get_settings(),
            "categories": blacklist.CATEGORIES,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/blacklist/words")
async def blacklist_add(req: WordAddReq):
    try:
        from src.djwriter.core import blacklist

        words = req.words or ([req.word] if req.word.strip() else [])
        if not words:
            raise HTTPException(status_code=400, detail="没有可添加的词")
        n = blacklist.add_words(words, req.category)
        return {"status": "success", "added": n}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/api/blacklist/words/{wid}")
async def blacklist_del(wid: int):
    try:
        from src.djwriter.core import blacklist

        blacklist.remove_word(wid)
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/blacklist/import")
async def blacklist_import(req: BlacklistImportReq):
    try:
        from src.djwriter.core import blacklist

        if not (req.text or "").strip():
            raise HTTPException(status_code=400, detail="导入内容为空")
        r = blacklist.import_md(req.text, req.category)
        return {"status": "success", **r}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/blacklist/settings")
async def blacklist_settings(req: BlacklistSettingsReq):
    try:
        from src.djwriter.core import blacklist

        blacklist.set_settings(req.rules, req.auto_replace)
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/platform-styles")
async def platform_styles():
    try:
        from src.djwriter.core import platform_styles as ps

        logged = []
        try:
            st = publisher.login_status()
            logged = [k for k, v in st.items() if v.get("logged_in")]
        except Exception:
            pass
        styles_pure = [{"key": k, "name": v["name"]} for k, v in ps.STYLES.items()]
        # 文风库 v2 前插（内置一期 6 种 + 自定义）；旧平台文风兜底保留
        merged = []
        try:
            from src.djwriter.core import style_library as _sl

            for _s in _sl.list_builtin(enabled_only=True):
                merged.append({"key": _s["id"], "name": _s["name"], "inherited_from": "", "logged_in": True})
            for _s in _sl.list_custom():
                merged.append({"key": _s.get("id"), "name": _s.get("name"), "inherited_from": "", "logged_in": True})
        except Exception:
            pass
        _old = ps.choices(logged)
        seen = {m["key"] for m in merged}
        merged.extend([s for s in _old if s.get("key") not in seen])
        return {"status": "success", "styles": merged, "styles_pure": [{"key": s["key"], "name": s["name"]} for s in merged]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/llm/test")
async def llm_test():
    """大模型 API 测通：发一条极短消息，测延迟与连通"""
    import time as _time

    try:
        from src.djwriter.core.llm_client import chat

        t0 = _time.time()
        reply = chat("你是连通性测试助手", "只回复两个字：正常", temperature=0.0)
        dt = round(_time.time() - t0, 1)
        return {"status": "success", "ok": True, "latency_s": dt, "reply": (reply or "").strip()[:30]}
    except Exception as e:
        return {"status": "success", "ok": False, "error": str(e)[:160]}


class ArticleImagesReq(BaseModel):
    path: str
    count: int = 3


@router.post("/api/article-images")
async def article_images(req: ArticleImagesReq):
    try:
        from src.djwriter.core import article_images

        r = await run_in_threadpool(article_images.enhance_article, req.path, req.count)
        return {"status": "success", **r}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class OpenReq(BaseModel):
    platform: str
    headless: bool = False
    auto_close_s: int = 0


@router.post("/api/publish/open")
async def publish_open(req: OpenReq):
    try:
        r = await run_in_threadpool(publisher.open_console, req.platform, req.headless, req.auto_close_s)
        if not r.get("opened"):
            raise HTTPException(status_code=400, detail=r.get("error", "打开失败"))
        return {"status": "success", **r}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class PublishReq(BaseModel):
    path: str
    platforms: List[str]
    packs: Optional[dict] = None  # {platform: {title, body, tags}}
    dry_run: bool = False  # 只填充不点发布（测试用）


class CoverReq(BaseModel):
    path: str
    platforms: List[str]
    title: str = ""
    allow_generate: bool = True


@router.post("/api/cover/generate")
async def api_cover_generate(req: CoverReq):
    """批次C：生成渠道封面（母图裁剪+封面文字本地渲染），返回各渠道结果"""
    try:
        data = {}
        for pf in req.platforms:
            try:
                data[pf] = await run_in_threadpool(
                    cover_pipeline.generate_cover, req.path, pf, req.title or "", req.allow_generate
                )
            except Exception as e:
                data[pf] = {"ok": False, "note": str(e)[:80]}
        return {"status": "success", "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    use_pack: bool = True
    dry_run: bool = False  # 只填充不点发布（测试用）


def _channel_key(platform_name: str) -> str:
    from src.djwriter.core.channel_registry import CHANNELS

    pname = (platform_name or "").strip()
    if pname in CHANNELS:
        return pname
    for k, v in CHANNELS.items():
        _n = v.get("name") or ""
        if _n == pname or (_n and (_n in pname or pname in _n)):
            return k
    return ""


def _channel_publish_meta(platform_name: str) -> dict:
    from src.djwriter.core.channel_registry import CHANNELS

    ch = CHANNELS.get(_channel_key(platform_name)) or {}
    return ch.get("publish_meta") or {}


async def _generate_channel_meta(platform: str, title: str, body: str) -> dict:
    """批次B：渠道元数据生成器（标题改写 / 摘要 / 话题标签）——LLM 一次轻量调用，失败返回空（降级用原文案）"""
    meta = _channel_publish_meta(platform)
    if not meta:
        return {}
    try:
        from src.djwriter.core.llm_client import chat_json

        tm = meta.get("title") or {}
        dm = meta.get("digest") or {}
        tp = meta.get("topics") or {}
        rules = "标题不超过 %s 字" % tm.get("max_len", 64)
        if tm.get("min_len"):
            rules += "、不少于 %s 字" % tm["min_len"]
        if tm.get("recommend"):
            rules += "（建议 %s 字内，核心关键词放最前）" % tm["recommend"]
        parts = [
            "【渠道】" + platform,
            "【原标题】" + (title or "")[:100],
            "【正文节选】" + (body or "")[:800],
            "【渠道规则】" + rules,
        ]
        if dm:
            parts.append(
                "摘要不超过 %s 字，说清「解决什么问题 + 有什么独特信息」，禁止直接复制正文开头" % dm.get("max_len", 120)
            )
        if tp:
            parts.append("话题标签最多 %s 个，与内容强相关，禁止蹭无关热门话题" % tp.get("max", 5))
        parts.append('输出 JSON：{"channel_title": "...", "digest": "...", "topics": ["...", "..."]}')
        out = await run_in_threadpool(
            chat_json,
            "你是发布元数据生成器，根据正文为目标渠道生成发布配套文案，只输出 JSON。",
            "\n".join(parts),
        )
        if isinstance(out, dict) and out.get("channel_title"):
            return out
    except Exception:
        pass
    return {}


def _validate_before_publish(platform: str, title: str, body: str, tags: list) -> list:
    """批次B：提交前校验清单（按渠道 publish_meta 规则，不合规该渠道拦截并说明原因）"""
    issues = []
    meta = _channel_publish_meta(platform)
    tm = meta.get("title") or {}
    if tm.get("max_len") and len(title or "") > tm["max_len"]:
        issues.append("标题超长（%s/%s 字）" % (len(title or ""), tm["max_len"]))
    if tm.get("min_len") and len(title or "") < tm["min_len"]:
        issues.append("标题过短（%s/%s 字）" % (len(title or ""), tm["min_len"]))
    bm = meta.get("body") or {}
    if bm.get("max_len") and len(body or "") > bm["max_len"]:
        issues.append("正文超长（%s/%s 字，建议走粘贴包压缩）" % (len(body or ""), bm["max_len"]))
    tp = meta.get("topics") or {}
    if tp.get("max") and len(tags or []) > tp["max"]:
        issues.append("话题标签超限（%s/%s 个）" % (len(tags or []), tp.get("max")))
    return issues


@router.get("/api/publish/recent-runs")
async def publish_recent_runs(limit: int = 20):
    """近期手动发布任务状态（读 publish_records.json 扁平化，按时间倒序）"""
    records_file = PathManager.get_article_dir() / "publish_records.json"
    rows = []
    try:
        records = _json.loads(records_file.read_text(encoding="utf-8"))
    except Exception:
        records = {}
    for title, recs in (records or {}).items():
        for rec in recs or []:
            rows.append(
                {
                    "ts": rec.get("timestamp", ""),
                    "title": str(title).replace("|", "_"),
                    "platform": rec.get("platform", "") or "-",
                    "success": bool(rec.get("success")),
                    "error": (rec.get("error") or "")[:80],
                }
            )
    rows.sort(key=lambda r: r["ts"], reverse=True)
    return {"status": "success", "data": rows[: max(1, min(100, limit))]}


@router.post("/api/publish/run")
async def publish_run(req: PublishReq):
    try:
        from pathlib import Path as _P

        p = _P(req.path)
        if not p.exists():
            raise HTTPException(status_code=400, detail="文章不存在")
        results = []

        async def _record_fail(path, r, dry_run=False):
            """发布失败（含未保存登录态）也写发布记录，保证记录完整性"""
            if dry_run or not isinstance(r, dict) or r.get("ok"):
                return
            try:
                from src.djwriter.web.api.articles import save_publish_record

                await run_in_threadpool(
                    save_publish_record,
                    path,
                    r.get("platform", ""),
                    {},
                    False,
                    (r.get("detail") or "发布失败")[:200],
                )
            except Exception:
                pass

        for pf in req.platforms:
            pack = (req.packs or {}).get(pf)
            if not pack:
                pack = await run_in_threadpool(paste_pack.make_pack, req.path, pf)
            # 批次B：渠道元数据生成（标题改写/摘要/话题标签）+ 提交前校验
            channel_meta = {}
            if not req.dry_run:
                try:
                    channel_meta = await _generate_channel_meta(pf, pack.get("title", ""), (pack.get("body") or "")[:1200])
                except Exception:
                    channel_meta = {}
            _pmeta = _channel_publish_meta(pf)
            if channel_meta.get("channel_title"):
                _t = channel_meta["channel_title"]
                _tm = _pmeta.get("title") or {}
                if _tm.get("max_len") and len(_t) > _tm["max_len"]:
                    _t = _t[: _tm["max_len"]]
                pack["title"] = _t
            if channel_meta.get("topics"):
                _tp = _pmeta.get("topics") or {}
                pack["tags"] = [t for t in channel_meta.get("topics", []) if t][: (_tp.get("max") or 10)]
            meta_issues = _validate_before_publish(pf, pack.get("title", ""), pack.get("body", ""), pack.get("tags", []))
            if meta_issues:
                try:
                    from src.djwriter.web.api.articles import save_publish_record

                    await run_in_threadpool(
                        save_publish_record,
                        req.path,
                        pf,
                        {},
                        False,
                        "提交前校验未通过：" + "；".join(meta_issues),
                    )
                except Exception:
                    pass
                results.append(
                    {
                        "platform": pf,
                        "ok": False,
                        "detail": "提交前校验未通过：" + "；".join(meta_issues),
                        "shot": "",
                    }
                )
                continue
            # 批次C：渠道封面（母图裁剪+本地文字渲染）；dry_run 仅用已有母图不触发生图
            cover_path = ""
            try:
                _cov = await run_in_threadpool(
                    cover_pipeline.generate_cover, req.path, pf, pack.get("title", ""), not req.dry_run
                )
                if _cov.get("ok"):
                    cover_path = _cov.get("path", "")
            except Exception:
                cover_path = ""
            meta_warnings = _warnings_before_publish(pf, pack.get("body", ""))
            if pf == "微信公众号":
                # 双通道：已配置 AppID/Secret → 官方 API 草稿箱；否则 → 网页版草稿流（扫码登录态）
                creds_ok = False
                try:
                    from src.djwriter.config.config import Config as _C

                    _cfg = _C.get_instance()
                    _cred = (_cfg.config.get("wechat", {}) or {}).get("credentials", [])
                    _c0 = _cred[0] if _cred else {}
                    creds_ok = bool(_c0.get("appid")) and bool(_c0.get("appsecret"))
                except Exception:
                    creds_ok = False

                if creds_ok:
                    try:
                        resp = await run_in_threadpool(_wechat_publish_sync, req.path)
                        results.append({"platform": pf, "ok": bool(resp.get("success_count")), "detail": _wechat_detail(resp), "shot": ""})
                    except Exception as e:
                        _rf = {"platform": pf, "ok": False, "detail": f"公众号草稿失败: {str(e)[:120]}", "shot": ""}
                        await _record_fail(req.path, _rf, req.dry_run)
                        results.append(_rf)
                    continue
                # 网页版草稿流（正文用原文md：保真+图片必在，不经LLM改编）
                try:
                    from src.djwriter.core.paste_pack import read_article_text

                    raw_body = read_article_text(req.path)
                except Exception:
                    raw_body = pack.get("body", "")
                r = await run_in_threadpool(
                    publisher.publish_one,
                    pf,
                    pack.get("title", ""),
                    raw_body,
                    pack.get("tags", []),
                    cover_path,
                    req.dry_run,
                )
                if meta_warnings:
                    r["warnings"] = meta_warnings
                await _record_fail(req.path, r, req.dry_run)
                results.append(r)
                continue
            cover = cover_path
            r = await run_in_threadpool(
                publisher.publish_one,
                pf,
                pack.get("title", ""),
                pack.get("body", ""),
                pack.get("tags", []),
                cover,
                req.dry_run,
            )
            if meta_warnings:
                r["warnings"] = meta_warnings
            await _record_fail(req.path, r, req.dry_run)
            results.append(r)
        return {"status": "success", "results": results}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
def _warnings_before_publish(platform: str, body: str) -> list:
    """批次B补充：提示性警告（不拦截）。原创门槛等非硬性规则"""
    meta = _channel_publish_meta(platform)
    om = meta.get("original_min_body")
    if om and len(body or "") < om:
        return ["正文 %s 字低于该渠道原创门槛（%s 字），如需声明原创请先扩充" % (len(body or ""), om)]
    return []


# ---------- M9 看板 ----------
@router.get("/api/dashboard")
async def get_dashboard():
    try:
        return {"status": "success", "data": dashboard_mod.dashboard()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
