# -*- coding: utf-8 -*-
"""本地内容文件解析（自动发布）：md/docx/txt/html 扫描与标题/正文/内嵌图提取"""
import html as _html
import os
import re
from pathlib import Path

SUPPORT_EXT = (".md", ".docx", ".txt", ".html", ".htm")


def scan_dir(directory: str) -> list:
    """扫描目录下支持格式，返回 [{path,title,fmt,size,ok}]（按文件名排序）"""
    out = []
    base = Path(directory)
    if not base.is_dir():
        return out
    for p in sorted(base.iterdir(), key=lambda x: x.name):
        if not p.is_file() or p.suffix.lower() not in SUPPORT_EXT:
            continue
        try:
            info = parse_file(str(p))
            out.append({"path": str(p), "title": info["title"], "fmt": p.suffix.lower().lstrip("."), "size": p.stat().st_size, "ok": True})
        except Exception as e:
            out.append({"path": str(p), "title": p.stem, "fmt": p.suffix.lower().lstrip("."), "size": p.stat().st_size, "ok": False, "err": str(e)[:80]})
    return out


def parse_file(path: str) -> dict:
    """解析单文件 → {title, body, images, fmt}；解析失败抛异常"""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".docx":
        return _parse_docx(p)
    raw = p.read_text(encoding="utf-8", errors="replace")
    if ext in (".html", ".htm"):
        title, body, images = _parse_html(raw, p.parent)
    elif ext == ".md":
        title, body, images = _parse_md(raw, p.parent)
    else:  # txt
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        title = lines[0][:60] if lines else p.stem
        body = "\n".join(lines)
        images = []
    if not (title or "").strip():
        title = p.stem
    return {"title": title.strip(), "body": body.strip(), "images": images, "fmt": ext.lstrip(".")}


def _parse_md(raw: str, base_dir: Path) -> tuple:
    title = ""
    lines = raw.splitlines()
    for ln in lines:
        if ln.strip().startswith("# "):
            title = ln.strip().lstrip("#").strip()
            break
    body = re.sub(r"^#\s+[^\n]+\n", "", raw, count=1).strip() if title else raw.strip()
    images = _md_images(raw, base_dir)
    return title, body, images


def _md_images(raw: str, base_dir: Path) -> list:
    out = []
    for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", raw):
        ref = m.group(1).strip().split()[0]
        if ref.startswith("http"):
            continue
        ref = ref.split("#")[0]
        p = (base_dir / ref).resolve() if not os.path.isabs(ref) else Path(ref)
        if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
            out.append(str(p))
    return out


def _parse_html(raw: str, base_dir: Path) -> tuple:
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(raw, "html.parser")
        title = (soup.title.get_text(strip=True) if soup.title else "") or ""
        h1 = soup.find("h1")
        if h1 and not title:
            title = h1.get_text(strip=True)
        for tag in soup(["script", "style"]):
            tag.decompose()
        body = soup.get_text("\n")
        body = re.sub(r"\n{3,}", "\n\n", body).strip()
        images = []
        for img in soup.find_all("img"):
            src = img.get("src") or ""
            if src.startswith("http") or src.startswith("data:"):
                continue
            p = (base_dir / src).resolve() if not os.path.isabs(src) else Path(src)
            if p.is_file():
                images.append(str(p))
        return _html.unescape(title), body, images
    except Exception:
        lines = [ln.strip() for ln in re.sub(r"<[^>]+>", "\n", raw).splitlines() if ln.strip()]
        return (lines[0][:60] if lines else ""), "\n".join(lines), []


def _parse_docx(p: Path) -> dict:
    import docx

    doc = docx.Document(str(p))
    paras = [pa.text.strip() for pa in doc.paragraphs if pa.text.strip()]
    title = paras[0][:60] if paras else p.stem
    body = "\n".join(paras)
    images = []
    tmp = p.parent / f"_docx_img_{p.stem}"
    try:
        for rel in doc.part.rels.values():
            if "image" in rel.reltype:
                blob = rel.target_part.blob
                name = os.path.basename(rel.target_part.partname)
                out = tmp / name
                tmp.mkdir(parents=True, exist_ok=True)
                out.write_bytes(blob)
                images.append(str(out))
    except Exception:
        pass
    return {"title": title, "body": body[:20000], "images": images, "fmt": "docx"}


def extract_title_from_file(path: str) -> str:
    """轻量标题提取（扫描预览用）：md 一级标题 / docx·txt 首行 / html title"""
    try:
        return parse_file(path)["title"]
    except Exception:
        return Path(path).stem
