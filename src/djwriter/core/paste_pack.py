# -*- coding: utf-8 -*-
"""多平台粘贴包（M6）：按平台适配文章（LLM 改写 + 硬约束，失败回退原文截取）"""
import json
import re
from datetime import datetime
from pathlib import Path

from src.djwriter.core.llm_client import chat_json

# 平台 → (硬约束提示, 标题上限, 正文上限字符)
PACK_SPECS = {
    "微信公众号": {
        "limit_title": 64,
        "limit_body": 20000,
        "prompt": "适合公众号长文：保留深度，段落短（每段不超过4行），小标题用「01/02/03」样式编号，结尾引导在看/转发。",
    },
    "小红书": {
        "limit_title": 20,
        "limit_body": 1000,
        "prompt": "小红书笔记风：标题带1-2个emoji且≤20字；正文口语化、多用短句和换行、适当emoji点缀、结尾3-6个#标签放 tags 字段（不带#号）。",
    },
    "微博": {
        "limit_title": 30,
        "limit_body": 2000,
        "prompt": "微博风格：正文≤1500字，开头抓眼球，正文内嵌2-3个 #话题#（话题放正文里），结尾可加互动提问。",
    },
    "今日头条": {
        "limit_title": 30,
        "limit_body": 8000,
        "prompt": "头条文章风：标题信息量大带数字更佳且≤30字；正文逻辑清晰、小标题分段、事实和观点分开，结尾总结提练行动点。",
    },
    "抖音口播": {
        "limit_title": 30,
        "limit_body": 800,
        "prompt": "短视频口播稿：标题≤30字；正文是口播台词（≤700字），前3秒钩子开头，口语化、有节奏、有停顿提示（如【停顿】），结尾引导关注。",
    },
}


def read_article_text(path: str) -> str:
    p = Path(path)
    content = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".html":
        try:
            from bs4 import BeautifulSoup

            text = BeautifulSoup(content, "html.parser").get_text("\n")
        except Exception:
            text = re.sub(r"<[^>]+>", "\n", content)
    else:
        text = content
    # 压缩空白
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:8000]


def _fallback(platform: str, title: str, text: str) -> dict:
    spec = PACK_SPECS[platform]
    body = text[: spec["limit_body"]]
    return {
        "platform": platform,
        "title": title[: spec["limit_title"]],
        "body": body,
        "tags": [],
        "note": "AI 改写失败，已用原文截取（可手动调整）",
    }


def make_pack(path: str, platform: str) -> dict:
    if platform not in PACK_SPECS:
        # 通用兜底：网页版发布流（百家号/抖音文章/微博等）与新增平台均可生成基础 pack
        spec = {
            "limit_title": 64,
            "limit_body": 20000,
            "prompt": (
                "保留原文标题、结构与全部要点，正文自然通顺，不要平台特有的格式符号。"
                "必须原样保留文中所有图片标记行（![...](...)），不得删除或改写。"
            ),
        }
    else:
        spec = PACK_SPECS[platform]
    p = Path(path)
    if not p.exists():
        raise ValueError("文章文件不存在")
    text = read_article_text(path)
    # 标题优先用文章 H1（平台化标题基底），无 H1 再用文件名
    import re as _re

    _m = _re.search(r"^#\s+(.+)$", text, _re.M)
    title = _m.group(1).strip() if _m else p.stem.replace("_", "|")

    system = (
        "你是多平台内容改编专家。把给定的文章改编成指定平台的内容，严格遵守字数与风格约束。"
        '严格输出 JSON：{"title":"...","body":"...","tags":["..."],"note":"..."}，note 留空即可。'
    )
    user = (
        f"【目标平台】{platform}\n"
        f"【平台要求】{spec['prompt']}\n"
        f"【硬约束】标题≤{spec['limit_title']}字；正文≤{spec['limit_body']}字。\n"
        f"【原标题】{title}\n"
        f"【文章内容】\n{text[:6000]}"
    )
    try:
        data = chat_json(system, user, temperature=0.75)
        body = str(data.get("body", "")).strip()
        if len(body) < 50:
            raise ValueError("正文过短")
        out = {
            "platform": platform,
            "title": str(data.get("title", "")).strip()[: spec["limit_title"]] or title,
            "body": body[: spec["limit_body"]],
            "tags": [str(t).strip("# ")[:20] for t in (data.get("tags") or [])[:8] if str(t).strip()],
            "note": str(data.get("note", ""))[:100],
        }
    except Exception as e:
        out = _fallback(platform, title, text)
        out["note"] = f"AI 改写失败（{str(e)[:60]}），已用原文截取"
    out["generated_at"] = datetime.now().isoformat(sep=" ", timespec="seconds")
    return out


def make_packs(path: str, platforms: list) -> dict:
    import concurrent.futures

    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(make_pack, path, pf): pf for pf in platforms}
        for f in concurrent.futures.as_completed(futs):
            try:
                pack = f.result()
            except ValueError as e:
                pack = {"platform": futs[f], "error": str(e)}
            results[pack["platform"]] = pack
    # 保持请求顺序输出
    return {"packs": [results[pf] for pf in platforms if pf in results]}


def platform_list():
    return [{"name": k, "limit_title": v["limit_title"], "limit_body": v["limit_body"]} for k, v in PACK_SPECS.items()]
