# -*- coding: utf-8 -*-
"""素材文库数据层（M1）：文章元数据 + 全文检索 + 素材库

存储：output/article/library.db（SQLite）
- article_meta  文章元数据（收藏、分类、字数）
- article_fts   FTS5 trigram 全文索引（>=3 字符走 FTS，<3 字符回退 LIKE）
- material      素材（标题/正文/标签）
"""
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.djwriter.utils.path_manager import PathManager

_FTS_MODE = None  # 'trigram' | 'unicode61'


def _db() -> sqlite3.Connection:
    db_path = PathManager.get_article_dir() / "library.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    global _FTS_MODE
    conn = _db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS article_meta(
                path TEXT PRIMARY KEY,
                title TEXT,
                fmt TEXT,
                favorite INTEGER DEFAULT 0,
                category TEXT DEFAULT '未分类',
                word_count INTEGER DEFAULT 0,
                style TEXT DEFAULT '',
                ctime REAL,
                mtime REAL
            );
            CREATE TABLE IF NOT EXISTS material(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                content TEXT,
                tags TEXT DEFAULT '',
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS folders(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE,
                created_at TEXT
            );
            """
        )
        if _FTS_MODE is None:
            for mode in ("trigram", "unicode61"):
                try:
                    conn.execute(
                        f"CREATE VIRTUAL TABLE IF NOT EXISTS article_fts "
                        f"USING fts5(path UNINDEXED, title, content, tokenize='{mode}')"
                    )
                    _FTS_MODE = mode
                    break
                except sqlite3.OperationalError:
                    continue
        try:
            conn.execute("ALTER TABLE article_meta ADD COLUMN style TEXT DEFAULT ''")
        except Exception:
            pass  # 列已存在
        conn.commit()
    finally:
        conn.close()


def set_style(path: str, style: str) -> None:
    """记录文章的平台风格标签"""
    conn = _db()
    try:
        conn.execute(
            "INSERT INTO article_meta(path, style) VALUES(?,?) "
            "ON CONFLICT(path) DO UPDATE SET style=excluded.style",
            (str(path), str(style or "")),
        )
        conn.commit()
    finally:
        conn.close()


# ---------------- 标题提取 ----------------

def _strip_tags(html: str) -> str:
    return re.sub(r"<[^>]+>", "", html).strip()


def extract_title(content: str, fmt: str, fallback: str) -> str:
    try:
        if fmt == "HTML":
            m = re.search(r"<title[^>]*>(.*?)</title>", content, re.S | re.I)
            if m and m.group(1).strip():
                return _strip_tags(m.group(1))[:120]
            m = re.search(r"<h1[^>]*>(.*?)</h1>", content, re.S | re.I)
            if m and m.group(1).strip():
                return _strip_tags(m.group(1))[:120]
        elif fmt == "MD":
            for line in content.splitlines():
                if line.strip().startswith("#"):
                    return line.lstrip("#").strip()[:120]
        else:
            for line in content.splitlines():
                if line.strip():
                    return line.strip()[:120]
    except Exception:
        pass
    return fallback


# ---------------- 同步（文件 -> 库） ----------------

def sync_article_file(file_path: str) -> bool:
    """单个文章文件入库（mtime 变化才重建索引）。返回是否有写入。"""
    p = Path(file_path)
    if not p.exists() or p.suffix.lower() not in (".html", ".md", ".txt"):
        return False
    stat = p.stat()
    conn = _db()
    try:
        row = conn.execute(
            "SELECT mtime FROM article_meta WHERE path=?", (str(p),)
        ).fetchone()
        if row and abs(row["mtime"] - stat.st_mtime) < 1:
            return False

        content = p.read_text(encoding="utf-8", errors="replace")
        fmt = p.suffix[1:].upper()
        title = extract_title(content, fmt, p.stem.replace("_", "|"))
        word_count = len(re.sub(r"\s", "", content))

        conn.execute(
            "INSERT INTO article_meta(path, title, fmt, favorite, category, word_count, ctime, mtime) "
            "VALUES(?,?,?,?,?,?,?,?) "
            "ON CONFLICT(path) DO UPDATE SET title=excluded.title, fmt=excluded.fmt, "
            "word_count=excluded.word_count, mtime=excluded.mtime",
            (str(p), title, fmt, 0, "未分类", word_count, stat.st_ctime, stat.st_mtime),
        )
        conn.execute("DELETE FROM article_fts WHERE path=?", (str(p),))
        conn.execute(
            "INSERT INTO article_fts(path, title, content) VALUES(?,?,?)",
            (str(p), title, content),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def sync_all() -> int:
    """扫描文章目录全量增量同步。返回更新条数。"""
    init_db()
    article_dir = PathManager.get_article_dir()
    changed = 0
    seen: set = set()
    for pattern in ("*.html", "*.md", "*.txt"):
        for p in article_dir.glob(pattern):
            seen.add(str(p))
            try:
                if sync_article_file(str(p)):
                    changed += 1
            except Exception:
                continue
    conn = _db()
    try:
        stale = [
            r["path"]
            for r in conn.execute("SELECT path FROM article_meta").fetchall()
            if r["path"] not in seen
        ]
        for path in stale:
            conn.execute("DELETE FROM article_meta WHERE path=?", (path,))
            conn.execute("DELETE FROM article_fts WHERE path=?", (path,))
        if stale:
            conn.commit()
            changed += len(stale)
    finally:
        conn.close()
    return changed


# ---------------- 检索 ----------------

def search_paths(q: str) -> Optional[List[str]]:
    """全文检索，返回命中的 path 列表；q 为空返回 None（不过滤）。"""
    q = (q or "").strip()
    if not q:
        return None
    conn = _db()
    try:
        if len(q) >= 3 and _FTS_MODE == "trigram":
            phrase = '"' + q.replace('"', '""') + '"'
            try:
                rows = conn.execute(
                    "SELECT path FROM article_fts WHERE article_fts MATCH ?", (phrase,)
                ).fetchall()
                return [r["path"] for r in rows]
            except sqlite3.OperationalError:
                pass
        like = f"%{q}%"
        rows = conn.execute(
            "SELECT path FROM article_fts WHERE title LIKE ? OR content LIKE ?",
            (like, like),
        ).fetchall()
        return [r["path"] for r in rows]
    finally:
        conn.close()


# ---------------- 元数据操作 ----------------

def set_favorite(path: str, favorite: bool) -> None:
    conn = _db()
    try:
        conn.execute(
            "UPDATE article_meta SET favorite=? WHERE path=?",
            (1 if favorite else 0, path),
        )
        conn.commit()
    finally:
        conn.close()


def set_category(path: str, category: str) -> None:
    conn = _db()
    try:
        conn.execute(
            "UPDATE article_meta SET category=? WHERE path=?", (category or "未分类", path)
        )
        conn.commit()
    finally:
        conn.close()


def categories() -> List[str]:
    conn = _db()
    try:
        rows = conn.execute(
            "SELECT DISTINCT category FROM article_meta WHERE category IS NOT NULL"
        ).fetchall()
        cats = {r["category"] for r in rows} | {"未分类"}
        return sorted(cats)
    finally:
        conn.close()


def all_meta() -> Dict[str, Dict[str, Any]]:
    init_db()
    """全量文章元数据，path 为键"""
    conn = _db()
    try:
        return {r["path"]: dict(r) for r in conn.execute("SELECT * FROM article_meta").fetchall()}
    finally:
        conn.close()


def get_meta(path: str) -> Optional[Dict[str, Any]]:
    conn = _db()
    try:
        row = conn.execute(
            "SELECT * FROM article_meta WHERE path=?", (path,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


# ---------------- 素材 ----------------

def list_folders() -> List[str]:
    init_db()
    conn = _db()
    try:
        rows = conn.execute("SELECT name FROM folders ORDER BY id").fetchall()
        return [r["name"] for r in rows]
    finally:
        conn.close()


def add_folder(name: str) -> bool:
    init_db()
    conn = _db()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO folders(name, created_at) VALUES(?, ?)",
            (name, datetime.now().isoformat(sep=" ", timespec="seconds")),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def delete_folder(name: str) -> None:
    """删除文件夹（文章保留，category 置为未分类）"""
    init_db()
    conn = _db()
    try:
        conn.execute("DELETE FROM folders WHERE name=?", (name,))
        conn.execute("UPDATE article_meta SET category='未分类' WHERE category=?", (name,))
        conn.commit()
    finally:
        conn.close()


def register_library_file(path: str, title: str, category: str, word_count: int = 0) -> None:
    """素材文件入库（article_meta）"""
    init_db()
    conn = _db()
    try:
        st = Path(path).stat()
        conn.execute(
            "INSERT OR REPLACE INTO article_meta(path, title, fmt, favorite, category, word_count, ctime, mtime) "
            "VALUES(?, ?, 'md', 0, ?, ?, ?, ?)",
            (path, title, category, word_count, st.st_ctime, st.st_mtime),
        )
        conn.commit()
    finally:
        conn.close()


def delete_article_record(path: str) -> None:
    """删除文章元数据记录"""
    init_db()
    conn = _db()
    try:
        conn.execute("DELETE FROM article_meta WHERE path=?", (path,))
        try:
            conn.execute("DELETE FROM article_fts WHERE path=?", (path,))
        except Exception:
            pass
        conn.commit()
    finally:
        conn.close()


def get_articles_by_category(category: str = "", limit: int = 12) -> List[Dict[str, Any]]:
    """按分类取文章（供生成参考素材）"""
    init_db()
    conn = _db()
    try:
        if category:
            rows = conn.execute(
                "SELECT path, title FROM article_meta WHERE category=? ORDER BY mtime DESC LIMIT ?",
                (category, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT path, title FROM article_meta ORDER BY mtime DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def list_materials(q: str = "") -> List[Dict[str, Any]]:
    conn = _db()
    try:
        if q.strip():
            like = f"%{q.strip()}%"
            rows = conn.execute(
                "SELECT * FROM material WHERE title LIKE ? OR content LIKE ? OR tags LIKE ? "
                "ORDER BY id DESC",
                (like, like, like),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM material ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def add_material(title: str, content: str, tags: str = "") -> int:
    conn = _db()
    try:
        cur = conn.execute(
            "INSERT INTO material(title, content, tags, created_at) VALUES(?,?,?,?)",
            (title, content, tags, time.strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def update_material(mid: int, title: str, content: str, tags: str = "") -> None:
    conn = _db()
    try:
        conn.execute(
            "UPDATE material SET title=?, content=?, tags=? WHERE id=?",
            (title, content, tags, mid),
        )
        conn.commit()
    finally:
        conn.close()


def delete_material(mid: int) -> None:
    conn = _db()
    try:
        conn.execute("DELETE FROM material WHERE id=?", (mid,))
        conn.commit()
    finally:
        conn.close()


def build_gen_materials_text(scope: str = "all", random_n: int = 0, per_file: int = 700, max_total: int = 6000) -> str:
    """生成用参考素材文本：scope=all/文件夹名；random_n>0 随机抽样"""
    import random as _r

    arts = get_articles_by_category("" if scope in ("", "all") else scope, limit=40)
    if random_n and random_n > 0 and len(arts) > random_n:
        arts = _r.sample(arts, random_n)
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
    return ("\n\n---\n\n".join(parts))[:max_total]
