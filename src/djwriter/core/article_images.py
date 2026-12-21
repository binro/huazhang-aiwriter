# -*- coding: utf-8 -*-
"""AI 配图引擎：为文章插入 N 张配图

- 图源：img_api.ali（通义万相，需 Key）→ 未配置时自动回退 Picsum 随机图
- 插入位置：按文章二级标题（##）均匀取点；无标题则按段落均匀取点
- 幂等：文件里图片引用已达目标数量时跳过；模块级锁防并发重复插入
"""
import hashlib
import re
import threading
import time
from pathlib import Path

from src.djwriter.config.config import Config
from src.djwriter.utils.path_manager import PathManager

_enhance_lock = threading.Lock()


def _img_dir() -> Path:
    d = PathManager.get_image_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _pick_spots(text: str, count: int) -> list:
    """返回要插入配图的行号列表（在该行之后插入）"""
    lines = text.split("\n")
    headings = [i for i, ln in enumerate(lines) if re.match(r"^#{2,3}\s+\S", ln)]
    if headings:
        step = max(1, len(headings) // count)
        picked = headings[::step][:count]
        while len(picked) < count and len(picked) < len(headings):
            nxt = [h for h in headings if h not in picked]
            if not nxt:
                break
            picked.append(nxt[len(picked) % len(nxt)])
        return sorted(picked[:count])
    # 无小标题：按段落均分
    paras = [i for i, ln in enumerate(lines) if ln.strip() and i > 0]
    if not paras:
        return []
    step = max(1, len(paras) // count)
    return sorted(set(paras[1::step][:count]))


def _ali_generate(prompt: str, api_key: str, model: str, size: str = "1024*512") -> str:
    """通义万相文生图：提交异步任务→轮询→返回图片 URL。失败抛异常"""
    import requests

    base = "https://dashscope.aliyuncs.com/api/v1"
    headers = {"Authorization": f"Bearer {api_key}", "X-DashScope-Async": "enable"}
    resp = requests.post(
        f"{base}/services/aigc/text2image/image-synthesis",
        headers=headers,
        json={
            "model": model or "wanx2.0-t2i-turbo",
            "input": {"prompt": prompt[:1800]},
            "parameters": {"size": size, "n": 1},
        },
        timeout=30,
    )
    resp.raise_for_status()
    task_id = resp.json()["output"]["task_id"]
    deadline = time.time() + 150
    while time.time() < deadline:
        time.sleep(3)
        t = requests.get(f"{base}/tasks/{task_id}", headers={"Authorization": f"Bearer {api_key}"}, timeout=20)
        tj = t.json()
        st = tj.get("output", {}).get("task_status")
        if st == "SUCCEEDED":
            return tj["output"]["results"][0]["url"]
        if st in ("FAILED", "CANCELED", "UNKNOWN"):
            raise RuntimeError(f"万相任务失败: {st}")
    raise RuntimeError("万相任务超时")


def _download(url: str, fname: str) -> str:
    import requests

    d = _img_dir()
    path = d / fname
    if path.exists():
        return path.name
    last_err = None
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            path.write_bytes(r.content)
            return path.name
        except Exception as e:
            last_err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"图片下载失败: {last_err}")


def _gen_one(prompt: str, provider: str) -> tuple:
    """返回 (本地文件名, 实际图源)"""
    h = hashlib.md5(prompt.encode("utf-8")).hexdigest()[:10]
    fname = f"aiimg-{h}.png"
    if (_img_dir() / fname).exists():
        return fname, provider
    if provider == "ali":
        cfg = (Config.get_instance().config.get("img_api") or {})
        ali = cfg.get("ali") or {}
        url = _ali_generate(prompt, ali.get("api_key", ""), ali.get("model", "wanx2.0-t2i-turbo"))
        return _download(url, fname), "ali"
    # Picsum 兜底（确定性随机图）
    return _download(f"https://picsum.photos/seed/{h}/900/500", fname), "picsum"


def enhance_article(path: str, count: int = 3) -> dict:
    """为 md 文章插入 AI 配图。返回 {inserted, provider, total_refs}"""
    count = max(1, min(6, int(count or 3)))
    p = Path(path)
    if not p.exists():
        raise ValueError("文章不存在")
    if p.suffix.lower() != ".md":
        return {"inserted": 0, "provider": "-", "total_refs": 0, "note": "仅 Markdown 文章支持自动配图"}

    cfg = (Config.get_instance().config.get("img_api") or {})
    provider = "ali" if (cfg.get("api_type") == "ali" and ((cfg.get("ali") or {}).get("api_key"))) else "picsum"

    with _enhance_lock:
        text = p.read_text(encoding="utf-8")
        existing = len(re.findall(r"!\[[^\]]*\]\(/images/", text))
        if existing >= count:
            return {"inserted": 0, "provider": provider, "total_refs": existing, "note": "配图已存在"}

        need = count - existing
        title = p.stem.replace("_", "|")
        spots = _pick_spots(text, need)
        if not spots:
            return {"inserted": 0, "provider": provider, "total_refs": existing, "note": "没有可插入的位置"}

        lines = text.split("\n")
        inserted, provider_used, errors = 0, provider, []
        # 从后往前插，避免行号偏移
        for ln_no in reversed(spots):
            heading = lines[ln_no].lstrip("#").strip()[:40] or title
            try:
                from src.djwriter.core import blacklist

                constraint = blacklist.image_prompt_suffix()
            except Exception:
                constraint = ""
            prompt = (
                f"公众号文章配图：{heading}（主题：{title}），现代简洁插画风格，高质量，"
                "no text, no watermark, subject centered, generous margin on all sides"
                f"{constraint}"
            )
            try:
                fname, used = _gen_one(prompt, provider)
                lines[ln_no] = lines[ln_no] + f"\n\n![AI配图 - {heading}](/images/{fname})"
                inserted += 1
                provider_used = used
            except Exception as e:
                errors.append(str(e)[:60])
            time.sleep(0.5)

        if inserted:
            p.write_text("\n".join(lines), encoding="utf-8")
        total = len(re.findall(r"!\[[^\]]*\]\(/images/", "\n".join(lines)))
        return {
            "inserted": inserted,
            "provider": provider_used,
            "total_refs": total,
            "errors": errors[:3],
            "note": ("AI 生成" if provider_used == "ali" else "随机图（未配置阿里 Key，可在账户管理配置 AI 配图服务）") if inserted else "配图生成失败",
        }
