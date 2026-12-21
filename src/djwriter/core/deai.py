# -*- coding: utf-8 -*-
"""去 AI 味引擎 v1（M8）：规则替换 + 套话删除 + 标点收敛，输出变更清单"""
import json
import re
from datetime import datetime
from pathlib import Path

# (正则, 替换, 标签, 是否套话删除)
RULES = [
    # —— 套话开头/结尾（整句删除）——
    (r"^在当今(这个|这个飞速发展|信息化|数字化)?[^\n。；]{0,20}时代[，,]?", "", "套话开头", True),
    (r"^随着[^\n。；]{2,25}的(不断发展|快速发展和进步|日益发展)[，,]?", "", "套话开头", True),
    (r"^众所周知[，,]?", "", "套话开头", True),
    (r"(希望(这篇|本文|以上)?(文章)?(能)?(对你|对大家|给大家)?(有所帮助|有帮助|有启发)[。！!]?\s*)+", "", "套话结尾", True),
    (r"(总之，?(写作|创作)不易[^\n]{0,40}[。！!]?\s*)+$", "", "套话结尾", True),
    (r"(如果(你|您)(喜欢|觉得)(这篇|本文|我的)?[^\n]{0,30}(点赞|关注|收藏|转发)[^\n]{0,20}[。！!]\s*)+$", "", "求关注尾巴", True),
    # —— AI 高频词替换 ——
    (r"赋能", "助力", "AI高频词", False),
    (r"抓手", "方法", "AI高频词", False),
    (r"闭环", "完整流程", "AI高频词", False),
    (r"底层逻辑", "基本原理", "AI高频词", False),
    (r"顶层设计", "整体规划", "AI高频词", False),
    (r"颗粒度", "细致程度", "AI高频词", False),
    (r"组合拳", "成套做法", "AI高频词", False),
    (r"护城河", "竞争优势", "AI高频词", False),
    (r"心智模型", "思维模式", "AI高频词", False),
    (r"新范式", "新方式", "AI高频词", False),
    # —— 空洞强调/过渡 ——
    (r"值得注意的是[，,]?", "", "空洞强调", True),
    (r"值得一提的是[，,]?", "", "空洞强调", True),
    (r"不得不说[，,]?", "", "空洞强调", True),
    (r"毋庸置疑[，,]?", "", "空洞强调", True),
    (r"首先[，,]?([^。\n]{3,40})其次", r"一开始\1接下来", "八股过渡", False),
    (r"综上所述[，,]?", "总的来说，", "八股过渡", False),
    (r"总而言之[，,]?", "总的来说，", "八股过渡", False),
    # —— 标点收敛 ——
    (r"[！!]{2,}", "！", "感叹号收敛", False),
    (r"[？?]{2,}", "？", "标点收敛", False),
    (r"[~～]{2,}", "~", "波浪号收敛", False),
    (r"。{2,}", "。", "标点收敛", False),
]


def transform(text: str, strength: str = "standard") -> dict:
    """返回 {text, changes:[{label, before, after, count}], total}"""
    changes = []
    out = text
    for pat, repl, label, _del in RULES:
        if strength == "light" and label in ("AI高频词", "八股过渡"):
            continue
        new_out, n = re.subn(pat, repl, out, flags=re.MULTILINE)
        if n and new_out != out:
            # 取一个示例
            m = re.search(pat, out, flags=re.MULTILINE)
            sample = m.group(0)[:40] if m else pat[:30]
            changes.append({"label": label, "before": sample, "after": (repl if isinstance(repl, str) else "")[:40], "count": n})
            out = new_out
    # 清理删除后的多余空行
    cleaned, n = re.subn(r"\n{3,}", "\n\n", out)
    if n:
        changes.append({"label": "空行清理", "before": "多段空行", "after": "单空行", "count": n})
        out = cleaned
    # 清理行首多余空白（套话删除残留）
    out = re.sub(r"^[ \t]+", "", out, flags=re.MULTILINE)
    return {"text": out, "changes": changes, "total": sum(c["count"] for c in changes)}


def llm_rewrite(text: str, style_key: str = "", level: str = "medium", protect: list = None) -> str:
    """LLM 深度去 AI 味改写（保留事实/结构/平台风格）"""
    try:
        from src.djwriter.core.llm_client import chat
    except Exception:
        return ""
    style_note = ""
    try:
        from src.djwriter.core import platform_styles

        if style_key:
            style_note = f"\n改写后必须保持{style_key}的平台风格特征。"
    except Exception:
        pass
    system = "你是资深编辑，专长是消除文章的AI写作痕迹，让文字像真人写的。"
    user = (
        "请改写下面这篇文章，消除AI写作痕迹。要求：\n"
        "1. 打碎模板化行文（不要'首先/其次/最后'式的机械结构）\n"
        "2. 把空洞、通用、套话式的表达换成具体、有画面感的说法\n"
        "3. 句式长短交错，加自然的口语化衔接\n"
        "4. 保留全部事实、数据和 Markdown 标题结构\n"
        "5. 不增删信息，不复述你的修改过程\n"
        "6. 直接输出改写后的全文（不要代码围栏）"
        + style_note
        + "\n\n文章：\n" + text
    )
    try:
        resp = chat(system, user, temperature=0.7)
    except Exception:
        return ""
    resp = resp.strip()
    if resp.startswith("```"):
        resp = resp.strip("`")
        if resp.lower().startswith("markdown"):
            resp = resp[8:]
    resp = resp.strip()
    if len(resp) < len(text) * 0.4 or len(resp) > len(text) * 2:
        return ""  # 改写结果异常，弃用
    return resp


def process_file(path: str, strength: str = "standard", apply: bool = False, use_llm: bool = False, style_key: str = "") -> dict:
    p = Path(path)
    if not p.exists():
        raise ValueError("文章文件不存在")
    text = p.read_text(encoding="utf-8")
    result = transform(text, strength)
    out_path = ""
    llm_applied = False
    if use_llm:
        try:
            rewritten = llm_rewrite(text, style_key)
            if rewritten:
                llm_applied = True
                result["total"] += 1  # 计一次深度改写
                result["text"] = rewritten
        except Exception:
            pass
    if apply and result["total"] > 0:
        out_path = str(p.with_name(p.stem + "_人味" + p.suffix))
        Path(out_path).write_text(result["text"], encoding="utf-8")
    result["out_path"] = out_path
    result["processed_at"] = datetime.now().isoformat(sep=" ", timespec="seconds")
    return result
