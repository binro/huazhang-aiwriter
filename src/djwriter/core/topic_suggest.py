# -*- coding: utf-8 -*-
"""智能选题（M5）：热点 × 用户素材库交集 → LLM 建议"""
from datetime import datetime

from src.djwriter.core import radar
from src.djwriter.core.llm_client import chat_json
from src.djwriter.db import library

SYSTEM = (
    "你是资深新媒体选题策划。根据提供的【实时热点】和【用户素材库】（反映用户的选题偏好与既往内容），"
    "产出可直接开写的选题建议。要求：\n"
    "1. 优先找热点与用户素材库方向的交集/邻近区；若交集少，可给纯热点但角度要差异化；\n"
    "2. 选题必须具体可写（有明确的切入角度），不要泛泛的大词；\n"
    "3. 每条给出：topic（选题标题，20字内）、angle（切入角度一句话）、why（推荐理由，含热点数据或素材关联）、"
    "platform（适合首发平台）、score（爆款潜力1-10整数）；\n"
    '4. 严格输出 JSON：{"suggestions":[{...}]}，不要多余文字。'
)


def _library_titles(limit: int = 10) -> list:
    try:
        library.init_db()
        meta = library.all_meta()
        arts = sorted(meta.values(), key=lambda m: float(m.get("mtime") or 0), reverse=True)
        arts.sort(key=lambda m: not bool(m.get("favorite")))  # 稳定排序：收藏优先
        titles = [m.get("title", "") for m in arts if m.get("title")]
        return titles[:limit]
    except Exception:
        return []


def suggest(count: int = 5) -> dict:
    hot = radar.radar_topics_for_suggest()
    lib = _library_titles()
    hot_lines = "\n".join(f"- [{t['platform']}] {t['title']}（热度:{t['heat'] or '—'}）" for t in hot[:24])
    lib_lines = "\n".join(f"- {t}" for t in lib) or "（暂无）"

    user = f"【实时热点】\n{hot_lines}\n\n【用户素材库标题】\n{lib_lines}\n\n请给出 {count} 条选题建议。"

    data = chat_json(SYSTEM, user, temperature=0.85)
    items = data.get("suggestions") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise RuntimeError("LLM 返回结构异常")
    out = []
    for it in items[:count]:
        if not isinstance(it, dict) or not it.get("topic"):
            continue
        out.append(
            {
                "topic": str(it["topic"])[:60],
                "angle": str(it.get("angle", ""))[:200],
                "why": str(it.get("why", ""))[:300],
                "platform": str(it.get("platform", ""))[:20],
                "score": max(1, min(10, int(it.get("score", 5) or 5))),
            }
        )
    return {"suggestions": out, "hot_used": len(hot), "lib_used": len(lib), "generated_at": datetime.now().isoformat(sep=" ", timespec="seconds")}
