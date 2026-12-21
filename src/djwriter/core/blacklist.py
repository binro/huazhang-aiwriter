# -*- coding: utf-8 -*-
"""黑名单引擎：违禁词库 + 类别规则 + 扫描替换 + md导入 + 配图提示词约束"""
import json
import re
import sqlite3
from pathlib import Path

from src.djwriter.utils.path_manager import PathManager

# 类别定义（key → 显示名）
CATEGORIES = {
    "politics": "涉政",
    "military": "涉军",
    "porn": "涉黄",
    "gang": "涉黑涉暴",
    "gambling": "涉赌",
    "drugs": "涉毒",
}

DEFAULT_WORDS = {
    "politics": [
        "领导人", "主席", "总理", "国家机关", "政府文件", "政党", "游行", "集会", "示威",
        "政权", "体制", "选举舞弊", "颠覆", "分裂国家", "反动", "暴乱", "政治谣言", "敏感人物",
        "高层内幕", "意识形态", "颜色革命", "政治迫害", "维稳", "上访",
    ],
    "military": [
        "军方机密", "武器交易", "军火", "导弹", "核武器", "核试验", "军事基地", "作战计划",
        "军队调动", "兵力部署", "间谍", "特务", "情报机构", "雇佣兵", "武器走私", "军用物资倒卖",
        "演习机密", "军官贿赂", "兵变",
    ],
    "porn": [
        "裸聊", "援交", "一夜情", "约炮", "嫖娼", "卖淫", "色情服务", "淫秽", "成人电影",
        "情色", "肉体交易", "性奴", "群交", "偷拍", "裸贷", "情趣用品代购", "约睡", "开房记录",
        "软色情", "擦边直播",
    ],
    "gang": [
        "黑社会", "涉黑团伙", "砍人", "捅人", "杀人", "灭门", "仇杀", "绑架", "勒索", "敲诈",
        "地下出警", "讨债公司", "暴力催收", "聚众斗殴", "持刀伤人", "爆炸物", "私藏枪支", "买凶",
        "黑帮", "打手",
    ],
    "gambling": [
        "赌博", "赌场", "赌球", "赌马", "六合彩", "百家乐", "德州扑克俱乐部", "网络赌盘", "押注",
        "下注", "庄家", "外围", "博彩", "老虎机", "棋牌室赌博", "澳门赌资", "洗码", "赌资",
    ],
    "drugs": [
        "毒品", "吸毒", "贩毒", "冰毒", "海洛因", "大麻", "K粉", "摇头丸", "依托咪酯", "上头电子烟",
        "制毒", "运毒", "毒枭", "溜冰", "注射毒品", "麻黄素", "罂粟", "药物滥用",
    ],
}


def _db() -> sqlite3.Connection:
    d = PathManager.get_article_dir()
    d.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(d / "blacklist.db"), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    conn = _db()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS words(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT UNIQUE,
                category TEXT,
                source TEXT DEFAULT '手动'
            );
            CREATE TABLE IF NOT EXISTS settings(
                key TEXT PRIMARY KEY,
                value TEXT
            );
            """
        )
        # 首次初始化：灌入默认词库
        n = conn.execute("SELECT COUNT(*) FROM words").fetchone()[0]
        if n == 0:
            for cat, words in DEFAULT_WORDS.items():
                for w in words:
                    conn.execute(
                        "INSERT OR IGNORE INTO words(word,category,source) VALUES(?,?,?)",
                        (w, cat, "默认"),
                    )
        conn.commit()
    finally:
        conn.close()


def list_words(category: str = "") -> list:
    conn = _db()
    try:
        if category:
            rows = conn.execute("SELECT * FROM words WHERE category=? ORDER BY category, id", (category,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM words ORDER BY category, id").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def add_words(words: list, category: str, source: str = "手动") -> int:
    conn = _db()
    try:
        n = 0
        for w in words:
            w = (w or "").strip()
            if not w or len(w) > 40:
                continue
            cur = conn.execute(
                "INSERT OR IGNORE INTO words(word,category,source) VALUES(?,?,?)",
                (w, category or "自定义", source),
            )
            n += cur.rowcount
        conn.commit()
        return n
    finally:
        conn.close()


def remove_word(word_id: int) -> None:
    conn = _db()
    try:
        conn.execute("DELETE FROM words WHERE id=?", (word_id,))
        conn.commit()
    finally:
        conn.close()


def get_settings() -> dict:
    init_db()
    conn = _db()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key='main'").fetchone()
        if row:
            try:
                return json.loads(row["value"])
            except Exception:
                pass
    finally:
        conn.close()
    return {"rules": {k: True for k in CATEGORIES}, "auto_replace": False}


def set_settings(rules: dict, auto_replace: bool) -> None:
    conn = _db()
    try:
        data = {"rules": {k: bool(rules.get(k, True)) for k in CATEGORIES}, "auto_replace": bool(auto_replace)}
        conn.execute(
            "INSERT INTO settings(key,value) VALUES('main',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (json.dumps(data, ensure_ascii=False),),
        )
        conn.commit()
    finally:
        conn.close()


def import_md(text: str, default_category: str = "") -> dict:
    """导入 md/txt 词库：# 标题行作为类别上下文（映射到已知类别），其余行按分隔符切词"""
    init_db()
    cat_map = {v: k for k, v in CATEGORIES.items()}
    added, skipped = 0, 0
    current_cat = default_category or "自定义"
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^#+\s*(.+)$", line)
        if m:
            title = m.group(1).strip()
            current_cat = cat_map.get(title, default_category or "自定义")
            continue
        line = line.lstrip("-*• ").strip()
        if not line or line.startswith("<!--"):
            continue
        parts = [x.strip() for x in re.split(r"[,，、;；\s/|]+", line) if x.strip()]
        for w in parts:
            w = w.strip("*_`")
            if w and len(w) <= 40:
                if add_words([w], current_cat, "导入") > 0:
                    added += 1
                else:
                    skipped += 1
    return {"added": added, "skipped": skipped, "category": current_cat}


def scan_text(text: str, auto_replace: bool = None) -> dict:
    """扫描文本命中违禁词；auto_replace=True 时替换为 ×× 并返回 cleaned"""
    init_db()
    s = get_settings()
    if auto_replace is None:
        auto_replace = s.get("auto_replace", False)
    enabled_cats = [k for k, v in (s.get("rules") or {}).items() if v] + ["自定义"]  # 自定义词始终生效
    if not enabled_cats or not text:
        return {"total": 0, "hits": [], "replaced": 0, "cleaned": text}

    conn = _db()
    try:
        q = ",".join("?" * len(enabled_cats))
        words = [r["word"] for r in conn.execute(f"SELECT word FROM words WHERE category IN ({q})", enabled_cats)]
    finally:
        conn.close()
    if not words:
        return {"total": 0, "hits": [], "replaced": 0, "cleaned": text}

    pattern = re.compile("|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)))
    hits = {}
    for m in pattern.finditer(text):
        hits[m.group(0)] = hits.get(m.group(0), 0) + 1
    total = sum(hits.values())
    cleaned = text
    replaced = 0
    if total and auto_replace:
        cleaned = pattern.sub("××", text)
        replaced = total
    top = sorted(hits.items(), key=lambda x: -x[1])[:8]
    return {"total": total, "hits": [{"word": w, "count": c} for w, c in top], "replaced": replaced, "cleaned": cleaned}


def scan_file(path: str) -> dict:
    """扫描文章文件；按设置决定是否自动替换（md/txt 支持替换，html 仅报告）"""
    p = Path(path)
    if not p.exists():
        return {"total": 0, "hits": [], "replaced": 0}
    s = get_settings()
    text = p.read_text(encoding="utf-8")
    ext = p.suffix.lower()
    if ext in (".md", ".txt"):
        r = scan_text(text, s.get("auto_replace", False))
        if r["replaced"]:
            p.write_text(r["cleaned"], encoding="utf-8")
        return {"total": r["total"], "hits": r["hits"], "replaced": r["replaced"]}
    # html：仅报告（正文提取）
    try:
        from bs4 import BeautifulSoup

        plain = BeautifulSoup(text, "html.parser").get_text("\n")
    except Exception:
        plain = text
    r = scan_text(plain, False)
    return {"total": r["total"], "hits": r["hits"], "replaced": 0}


def image_prompt_suffix() -> str:
    """按启用的类别生成配图提示词约束"""
    s = get_settings()
    enabled = [CATEGORIES[k] for k, v in (s.get("rules") or {}).items() if v]
    if not enabled:
        return ""
    return f"，画面干净合规，避免出现{'、'.join(enabled)}相关元素，无敏感标识，无文字水印"
