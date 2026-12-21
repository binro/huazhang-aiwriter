# -*- coding: utf-8 -*-
"""热点雷达（M4）：多平台热榜聚合 + 缓存；智能选题（M5）素材供给"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from src.djwriter.tools import hotnews

CACHE_TTL = 600  # 秒
_cache = {}  # platform -> {"ts": float, "data": dict}
_vvhan_cache = {"ts": 0.0, "data": None}
_lock = threading.Lock()

DEFAULT_PLATFORMS = ["微博", "抖音", "哔哩哔哩", "今日头条", "百度热点", "知乎热榜", "小红书"]


def _fetch_vvhan_all():
    if time.time() - _vvhan_cache["ts"] < CACHE_TTL and _vvhan_cache["data"] is not None:
        return _vvhan_cache["data"]
    data = hotnews.get_vvhan_hotnews()
    if data:
        _vvhan_cache["ts"] = time.time()
        _vvhan_cache["data"] = data
    return data


def _from_zhiwei(info) -> list:
    items = hotnews.get_zhiwei_hotnews(info["zhiwei_id"])
    if not items:
        return None
    return [
        {"rank": it.get("rank", i + 1), "name": it.get("name", ""), "heat": str(it.get("lastCount", "")), "url": it.get("url", "")}
        for i, it in enumerate(items)
        if it.get("name")
    ]


def _from_tophub(name, cnt) -> list:
    items = hotnews.get_tophub_hotnews(name, cnt)
    if not items:
        return None
    return [
        {"rank": it.get("rank", i + 1), "name": it.get("name", ""), "heat": str(it.get("lastCount", "")), "url": it.get("url", "")}
        for i, it in enumerate(items)
        if it.get("name")
    ]


def _from_vvhan(name, cnt) -> list:
    all_data = _fetch_vvhan_all()
    if not all_data:
        return None
    pf = next((p for p in all_data if p.get("name") == name), None)
    if not pf:
        return None
    return [
        {"rank": i + 1, "name": it.get("title", ""), "heat": str(it.get("hot", "")), "url": it.get("url", "")}
        for i, it in enumerate(pf.get("data", [])[:cnt])
        if it.get("title")
    ]


def fetch_platform(name: str, cnt: int = 10, use_cache: bool = True) -> dict:
    """单平台热榜：知微 → tophub → vvhan 三级回退"""
    with _lock:
        c = _cache.get(name)
        if use_cache and c and time.time() - c["ts"] < CACHE_TTL:
            return c["data"]

    result = {"platform": name, "source": "none", "items": [], "ok": False, "error": ""}
    info = next((p for p in hotnews.PLATFORMS if p["name"] == name), None)
    if not info:
        result["error"] = "未知平台"
    else:
        try:
            items = None
            if info["zhiwei_id"]:
                items = _from_zhiwei(info)
                if items:
                    result["source"] = "zhiwei"
            if not items and info["tophub_id"]:
                items = _from_tophub(name, cnt)
                if items:
                    result["source"] = "tophub"
            if not items:
                items = _from_vvhan(name, cnt)
                if items:
                    result["source"] = "vvhan"
            if items:
                result["items"] = items[:cnt]
                result["ok"] = True
            else:
                result["error"] = "三个数据源均不可用"
        except Exception as e:
            result["error"] = str(e)[:120]

    result["fetched_at"] = datetime.now().isoformat(sep=" ", timespec="seconds")
    with _lock:
        _cache[name] = {"ts": time.time(), "data": result}
    return result


def get_radar(platforms=None, cnt: int = 10, refresh: bool = False) -> dict:
    """多平台并行聚合"""
    platforms = platforms or DEFAULT_PLATFORMS
    platforms = [p for p in platforms if p][:11]
    out = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch_platform, p, cnt, not refresh): p for p in platforms}
        for f in as_completed(futs):
            out.append(f.result())
    # 保持请求顺序
    out.sort(key=lambda x: platforms.index(x["platform"]))
    ok_count = sum(1 for x in out if x["ok"])
    return {
        "platforms": out,
        "ok_count": ok_count,
        "total": len(out),
        "fetched_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
    }


def radar_topics_for_suggest(cnt: int = 12) -> list:
    """给智能选题供料：默认平台前 N 条热点标题"""
    radar = get_radar(DEFAULT_PLATFORMS, cnt=8)
    topics = []
    for pf in radar["platforms"]:
        if pf["ok"]:
            for it in pf["items"][:6]:
                topics.append({"title": it["name"], "platform": pf["platform"], "heat": it["heat"]})
    return topics[:cnt * 2]
