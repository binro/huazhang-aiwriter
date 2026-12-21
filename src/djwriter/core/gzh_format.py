# -*- coding: utf-8 -*-
"""公众号排版器：md → 按序 blocks（排版HTML块 / 本地图片），供网页版草稿流粘贴"""
import base64
import re
from pathlib import Path

import markdown


def _wrap_html(fragment: str) -> str:
    """给 markdown 生成的 HTML 片段包内联样式（公众号不认 class，只能内联）"""
    style_p = (
        "margin:0 0 16px 0; font-size:15px; line-height:1.75; "
        "color:#3f3f3f; letter-spacing:0.5px; word-break:break-word;"
    )
    style_h1 = (
        "margin:28px 0 18px 0; font-size:20px; font-weight:700; color:#222; "
        "line-height:1.4; padding-left:10px; border-left:4px solid #1a73e8;"
    )
    style_h2 = (
        "margin:24px 0 16px 0; font-size:18px; font-weight:700; color:#222; "
        "line-height:1.4; padding-left:10px; border-left:4px solid #1a73e8;"
    )
    style_h3 = (
        "margin:20px 0 14px 0; font-size:16px; font-weight:700; color:#333; line-height:1.4;"
    )
    style_bq = (
        "margin:16px 0; padding:10px 14px; background:#f5f7fa; border-left:3px solid #1a73e8; "
        "color:#666; font-size:14px; line-height:1.7;"
    )
    style_li = (
        "margin:0 0 8px 0; font-size:15px; line-height:1.75; color:#3f3f3f; letter-spacing:0.5px;"
    )
    style_code = (
        "background:#f5f7fa; padding:2px 6px; border-radius:3px; "
        "font-family:Consolas,monospace; font-size:13px; color:#c7254e;"
    )
    style_pre = (
        "background:#f5f7fa; padding:12px; border-radius:6px; overflow-x:auto; "
        "font-size:13px; line-height:1.6; margin:16px 0;"
    )
    style_strong = "color:#1a73e8; font-weight:700;"
    style_hr = "border:none; border-top:1px solid #e5e5e5; margin:24px 0;"

    out = fragment
    out = re.sub(r"<p(\s[^>]*)?>", f"<p style=\"{style_p}\">", out)
    out = re.sub(r"<h1(\s[^>]*)?>", f"<h1 style=\"{style_h1}\">", out)
    out = re.sub(r"<h2(\s[^>]*)?>", f"<h2 style=\"{style_h2}\">", out)
    out = re.sub(r"<h3(\s[^>]*)?>", f"<h3 style=\"{style_h3}\">", out)
    out = re.sub(r"<blockquote(\s[^>]*)?>", f"<blockquote style=\"{style_bq}\">", out)
    out = re.sub(r"<li(\s[^>]*)?>", f"<li style=\"{style_li}\">", out)
    out = re.sub(r"<code(\s[^>]*)?>", f"<code style=\"{style_code}\">", out)
    out = re.sub(r"<pre(\s[^>]*)?>", f"<pre style=\"{style_pre}\">", out)
    out = re.sub(r"<strong>", f"<strong style=\"{style_strong}\">", out)
    out = re.sub(r"<hr(\s[^>]*)?>", f"<hr style=\"{style_hr}\">", out)
    return out


def md_to_gzh_blocks(md_text: str, image_base: Path) -> list:
    """解析 md → 按文档顺序的块列表：
    {'type': 'html', 'b64': base64(html)} / {'type': 'img', 'b64': base64(file), 'name': xx}
    """
    blocks = []
    # 抽出图片行 → 占位符（保持顺序）
    placeholders = {}

    def _img_sub(m):
        key = f"@@GZHIMG{len(placeholders)}@@"
        src = m.group(2).strip()
        # /images/xx.png → image_base/xx.png；http(s) 外链图片无法本地读取，跳过占位（保留原 img 标签）
        path = None
        if src.startswith("/"):
            path = image_base / src.lstrip("/").split("/", 1)[-1] if src.count("/") > 1 else image_base / Path(src).name
        elif not src.startswith("http"):
            path = image_base / Path(src).name
        if path and Path(path).exists():
            placeholders[key] = Path(path)
            return f"\n\n{key}\n\n"
        return m.group(0)  # 外链图保留原样（公众号会转存）

    md2 = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _img_sub, md_text)
    html = markdown.markdown(md2, extensions=["extra", "tables", "fenced_code", "nl2br"])

    # 按占位符切分
    parts = re.split(r"(?:<p>\s*)?(@@GZHIMG\d+@@)(?:\s*</p>)?", html)
    for part in parts:
        if not part:
            continue
        mkey = re.match(r"^@@GZHIMG(\d+)@@$", part)
        if mkey:
            pth = placeholders.get(part)
            if pth:
                blocks.append(
                    {
                        "type": "img",
                        "b64": base64.b64encode(Path(pth).read_bytes()).decode(),
                        "name": Path(pth).name,
                        "path": str(Path(pth)),
                    }
                )
            continue
        frag = part.strip()
        if not frag or frag in ("<p></p>", "<p><br></p>"):
            continue
        blocks.append({"type": "html", "b64": base64.b64encode(_wrap_html(frag).encode("utf-8")).decode()})

    # 兜底：没有任何块（纯图文章）
    if not blocks:
        blocks.append({"type": "html", "b64": base64.b64encode(_wrap_html("<p>（正文）</p>").encode()).decode()})
    return blocks


def md_to_plain_summary(md_text: str, limit: int = 100) -> str:
    """md → 纯文本摘要（去标记、去图片行、并段落）"""
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md_text)
    t = re.sub(r"[#>*`\-]{1,}\s?", "", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"\s+", "", t)
    return t[:limit]
