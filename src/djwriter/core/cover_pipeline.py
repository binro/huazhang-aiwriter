# -*- coding: utf-8 -*-
"""批次C：封面管线——母图裁剪 + 封面标题文字本地渲染

《文章风格与提示词库》11.4/11.5 落地：
- 一篇文章只生成 1-3 张母图（无文字、主体居中、四周留白），渠道封面全部本地裁剪合成，不按渠道重复调生图 API
- 封面文字一律本地渲染（Pillow），杜绝 AI 生成中文乱码
- 生图提示词强制带构图指令（no text / subject centered / generous margin）
- 实拍导向平台（什么值得买等）不走 AI 图，本模块不提供其封面

对外主入口：
- ensure_master(article_path, title, vertical) -> {path, phrase, source}
- generate_cover(article_path, platform, title, allow_generate=True) -> {ok, path?, note?, source?, phrase?}
"""
import hashlib
import json
import re
from pathlib import Path

from src.djwriter.config.config import Config
from src.djwriter.utils.path_manager import PathManager

# 渠道封面规格（文档 11.4）：ratio 用像素比精确表达；style=strip 底部横带标题 / big 竖版大字
PLATFORM_COVER_SPECS = {
    "wechat": {"ratio": (900, 383), "size": (900, 383), "style": "strip"},
    "xiaohongshu": {"ratio": (3, 4), "size": (1080, 1440), "style": "big", "vertical": True},
    "toutiao": {"ratio": (16, 9), "size": (1175, 667), "style": "strip"},
    "baijiahao": {"ratio": (3, 2), "size": (1200, 800), "style": "strip"},
    "zhihu": {"ratio": (690, 280), "size": (690, 280), "style": "strip"},
    "weibo": {"ratio": (16, 9), "size": (1000, 562), "style": "strip", "center_band": True},
}

MASTER_PROMPT_H = (
    "{scene}, editorial illustration style, clean composition, "
    "subject centered with generous negative space on all sides, "
    "soft natural lighting, high detail, no text, no watermark, no logo, "
    "suitable for cropping to multiple aspect ratios"
)
MASTER_PROMPT_V = (
    "{scene}, lifestyle photography aesthetic, vertical composition, "
    "main subject in the center 60% of frame, clean bright background, "
    "ample empty space at top and bottom for title overlay, "
    "no text, no watermark, no logo, photorealistic"
)

_ALI_SIZE_H = "1440*720"
_ALI_SIZE_V = "960*1280"


def _img_dir() -> Path:
    d = PathManager.get_image_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _channel_key(platform_name: str) -> str:
    """渠道名→注册表键（公众号/微信公众号→wechat 等）"""
    try:
        from src.djwriter.core.channel_registry import CHANNELS
    except Exception:
        return ""
    pname = (platform_name or "").strip()
    if pname in CHANNELS:
        return pname
    for k, v in CHANNELS.items():
        _n = v.get("name") or ""
        if _n == pname or (_n and (_n in pname or pname in _n)):
            return k
    return ""


def _image_provider() -> str:
    cfg = (Config.get_instance().config.get("img_api") or {})
    return "ali" if (cfg.get("api_type") == "ali" and ((cfg.get("ali") or {}).get("api_key"))) else "picsum"


def _load_font(size: int):
    from PIL import ImageFont

    for name in ("msyhbd.ttc", "msyh.ttc", "simhei.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _read_marker() -> dict:
    f = _img_dir() / "master.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_marker(m: dict) -> None:
    f = _img_dir() / "master.json"
    f.write_text(json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")


def _find_master(vertical: bool):
    """按方向优先找已有母图；marker 里记录方向，其次按图片宽高判断"""
    marker = _read_marker()
    for info in marker.values():
        p = _img_dir() / (info.get("file") or "")
        if p.exists() and info.get("vertical") == vertical:
            return p, info.get("phrase") or ""
    for p in sorted(_img_dir().glob("master-*.png"), reverse=True):
        try:
            from PIL import Image

            with Image.open(p) as im:
                is_v = im.height > im.width
            if is_v == vertical:
                return p, ""
        except Exception:
            continue
    return None, ""


def _scene_and_phrase(title: str, body_excerpt: str) -> tuple:
    """LLM 生成英文场景句 + ≤10字中文封面短语；失败降级用标题"""
    scene, phrase = "", ""
    try:
        from src.djwriter.core.llm_client import chat_json

        out = chat_json(
            "你为文章封面母图生成英文场景描述与中文封面短语，只输出 JSON。",
            "【标题】%s\n【正文节选】%s\n输出 JSON：{\"scene\": \"英文场景描述一句话(<=30词, 主体居中, 适合裁剪)\", \"phrase\": \"中文封面短语(<=10字, 提炼核心亮点)\"}"
            % (title[:60], body_excerpt[:400]),
            temperature=0.7,
        )
        if isinstance(out, dict):
            scene = (out.get("scene") or "").strip()
            phrase = (out.get("phrase") or "").strip()
    except Exception:
        pass
    if not scene:
        scene = "modern editorial illustration about " + re.sub(r"\s+", " ", title)[:40]
    return scene, phrase[:10]


def ensure_master(article_path: str, title: str, vertical: bool = False, allow_generate: bool = True) -> dict:
    """确保存在封面母图。返回 {path, phrase, source}；无母图且不允许生成时 path 为空"""
    found, phrase = _find_master(vertical)
    if found:
        return {"path": str(found), "phrase": phrase, "source": "cache"}

    body_excerpt = ""
    try:
        body_excerpt = Path(article_path).read_text(encoding="utf-8")[:600]
    except Exception:
        pass

    if not allow_generate:
        return {"path": "", "phrase": "", "source": "none"}

    scene, phrase = _scene_and_phrase(title, body_excerpt)
    try:
        from src.djwriter.core import blacklist

        constraint = blacklist.image_prompt_suffix()
    except Exception:
        constraint = ""

    tpl = MASTER_PROMPT_V if vertical else MASTER_PROMPT_H
    prompt = tpl.format(scene=scene) + constraint

    provider = _image_provider()
    h = hashlib.md5((title + str(vertical)).encode("utf-8")).hexdigest()[:10]
    fname = f"master-{h}.png"
    out = _img_dir() / fname

    if provider == "ali":
        from src.djwriter.core.article_images import _ali_generate, _download

        cfg = (Config.get_instance().config.get("img_api") or {})
        ali = cfg.get("ali") or {}
        size = _ALI_SIZE_V if vertical else _ALI_SIZE_H
        try:
            url = _ali_generate(prompt, ali.get("api_key", ""), ali.get("model", "wanx2.0-t2i-turbo"), size=size)
        except Exception:
            # 尺寸不被支持等异常 → 回退默认尺寸
            url = _ali_generate(prompt, ali.get("api_key", ""), ali.get("model", "wanx2.0-t2i-turbo"))
        _download(url, fname)
        source = "ali"
    else:
        import requests

        w, hh = (960, 1280) if vertical else (1440, 720)
        r = requests.get(f"https://picsum.photos/seed/{h}/{w}/{hh}", timeout=60)
        r.raise_for_status()
        out.write_bytes(r.content)
        source = "picsum"

    marker = _read_marker()
    marker[f"{title}|{int(vertical)}"] = {"file": fname, "phrase": phrase, "vertical": vertical}
    _write_marker(marker)
    return {"path": str(out), "phrase": phrase, "source": source}


def smart_crop(src_path: str, ratio: tuple, size: tuple, center_band: bool = False):
    """等比裁剪到目标比例再缩放到目标尺寸；center_band=True 时垂直方向聚焦中央带（微博安全区）"""
    from PIL import Image

    im = Image.open(src_path).convert("RGB")
    w, h = im.size
    tr_w, tr_h = ratio
    src_r, tgt_r = w / h, tr_w / tr_h
    if src_r > tgt_r:
        nw = int(h * tgt_r)
        x0 = (w - nw) // 2
        box = (x0, 0, x0 + nw, h)
    else:
        nh = int(w / tgt_r)
        if center_band:
            y0 = max(0, int(h * 0.5 - nh * 0.5))
        else:
            y0 = (h - nh) // 2
        box = (0, y0, w, y0 + nh)
    return im.crop(box).resize(size, Image.LANCZOS)


def _fit_font(draw, text: str, max_width: int, base: int):
    size = base
    while size > 18:
        f = _load_font(size)
        if draw.textlength(text, font=f) <= max_width:
            return f, size
        size -= 4
    return _load_font(size), size


def _wrap2(draw, text: str, font, max_width: int) -> list:
    lines, line = [], ""
    for ch in text:
        if ch == "\n" or (line and draw.textlength(line + ch, font=font) > max_width):
            lines.append(line)
            line = "" if ch == "\n" else ch
        else:
            line += ch
        if len(lines) == 2:
            break
    if line and len(lines) < 2:
        lines.append(line)
    return lines or [text[:1]]


def _overlay_strip(im, title: str):
    """底部半透明横带 + 标题（≤2行，白字描边）"""
    from PIL import ImageDraw

    W, H = im.size
    band_h = max(56, int(H * 0.22))
    overlay = im.copy().convert("RGBA")
    d = ImageDraw.Draw(overlay)
    d.rectangle([(0, H - band_h), (W, H)], fill=(0, 0, 0, 150))
    text = (title or "").strip()[:40]
    if text:
        f, fs = _fit_font(d, text if len(text) <= 18 else text[:18], W - 48, int(band_h * 0.5))
        lines = _wrap2(d, text, f, W - 48) if len(text) > 18 else [text]
        y = H - band_h + (band_h - fs * len(lines)) // 2 - 4
        for ln in lines[:2]:
            d.text((24, y), ln, font=f, fill=(255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0))
            y += fs + 6
    return overlay.convert("RGB")


def _overlay_big(im, phrase: str):
    """小红书竖版大字：下方 25% 区域大号标题短语（≤10字，白字粗描边）"""
    from PIL import ImageDraw

    W, H = im.size
    overlay = im.copy().convert("RGBA")
    d = ImageDraw.Draw(overlay)
    text = (phrase or "").strip()[:10] or ""
    if text:
        zone_top = int(H * 0.72)
        d.rectangle([(0, zone_top), (W, H)], fill=(0, 0, 0, 110))
        f, fs = _fit_font(d, text, W - 96, 120)
        tw = d.textlength(text, font=f)
        y = zone_top + (H - zone_top - fs) // 2
        d.text(((W - tw) // 2, y), text, font=f, fill=(255, 255, 255), stroke_width=6, stroke_fill=(0, 0, 0))
    return overlay.convert("RGB")


def _first_body_image(article_path: str):
    """正文第一张本地配图（母图缺失时的降级源）"""
    try:
        text = Path(article_path).read_text(encoding="utf-8")
    except Exception:
        return None
    m = re.search(r"!\[[^\]]*\]\(/images/([^)]+)\)", text)
    if not m:
        return None
    p = _img_dir() / m.group(1)
    return p if p.exists() else None


def generate_cover(article_path: str, platform: str, title: str, allow_generate: bool = True) -> dict:
    """为渠道生成封面：母图裁剪 + 本地文字渲染。失败返回 {ok: False, note}（发布流降级 make_cover）"""
    key = _channel_key(platform)
    spec = PLATFORM_COVER_SPECS.get(key)
    if not spec:
        return {"ok": False, "note": "该渠道无封面规格"}

    vertical = bool(spec.get("vertical"))
    master = ensure_master(article_path, title, vertical=vertical, allow_generate=allow_generate)
    src = master.get("path")
    source = master.get("source", "none")
    phrase = master.get("phrase") or ""
    if not src:
        body_img = _first_body_image(article_path)
        if not body_img:
            return {"ok": False, "note": "无母图且正文无配图"}
        src = str(body_img)
        source = "body-image"

    try:
        im = smart_crop(src, spec["ratio"], spec["size"], center_band=bool(spec.get("center_band")))
        if spec["style"] == "big":
            im = _overlay_big(im, phrase or title)
        else:
            im = _overlay_strip(im, title)
        out = _img_dir() / f"cover-{key}.png"
        im.save(out, "PNG")
        return {"ok": True, "path": str(out), "source": source, "phrase": phrase}
    except Exception as e:
        return {"ok": False, "note": str(e)[:80]}
