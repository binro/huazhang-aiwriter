# -*- coding: utf-8 -*-
"""文章风格库 v3：Agent（skill）目录为唯一数据源

- 每个写作风格 = output/agents/styles/<id>/（SKILL.md + style.json + system_prompt.md + task_template.md + qc_checklist.md + image_profile.json）
- resolve(key) → 转换为统一 entry（spec/system_prompt/task_template/title_formula/quality_checks/deai_level/deai_protect/image_strategy），
  unified_workflow / batch_manager / 无人值守 的消费代码零改动
- 管理界面：「Agent 配置」页（新建/启停/删除/编辑/测试生成）；旧「写作风格」面板已下线
- 兜底链保留：Agent 未命中 → 旧 BUILTIN_STYLES/config.custom_styles → platform_styles（workflow 层）
"""
import json
import re
import os
from pathlib import Path

from src.djwriter.utils.path_manager import PathManager

_DATA = Path(__file__).resolve().parent / "styles_data.json"

PUBLIC_CONSTRAINTS = """【硬性约束】
1. 事实准确：只使用搜索与素材中出现的事实、数据、引语；没有的细节用一般性表述，禁止编造具体数字、人名、机构名和"据报道"的来源。
2. 合规：严禁出现以下违禁词及其变体：{blacklist}。涉及医疗、金融、法律建议时，使用科普口吻并避免确定性结论。
3. 去AI味：禁止"在当今社会/随着……的发展/总而言之/综上所述/值得注意的是/不难发现/众所周知"等套话；禁止"首先/其次/再次/最后"八股结构；段落长短交错，观点要有明确立场。
4. 原创：不得整句复刻参考资料，引用事实需用自己的话重组。
5. 输出格式：只输出 Markdown 正文（含一级标题），不要输出任何解释或"以下是文章"。"""


def _load_builtin():
    try:
        return json.loads(_DATA.read_text(encoding="utf-8"))
    except Exception:
        return []


BUILTIN_STYLES = _load_builtin()


def agents_styles_dir() -> Path:
    d = PathManager.get_article_dir().parent / "agents" / "styles"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _extract_spec(skill_md: str) -> str:
    """从 SKILL.md 抽取「风格规格」节；无则用去 frontmatter 的正文"""
    if not skill_md:
        return ""
    m = re.search(r"##\s*风格规格\s*\n(.*?)(?=\n##\s|\Z)", skill_md, re.S)
    if m:
        return m.group(1).strip()
    body = re.sub(r"^---\s*\n.*?\n---\s*\n?", "", skill_md, flags=re.S)
    return body.strip()[:400]


def _image_summary(profile: dict) -> str:
    if not isinstance(profile, dict) or not profile:
        return ""
    parts = []
    cover = profile.get("cover")
    if cover:
        parts.append(f"封面 {cover}")
    inline = profile.get("inline_range") or []
    if len(inline) == 2:
        parts.append(f"正文 {inline[0]}–{inline[1]}")
    src = " → ".join(profile.get("source_priority") or [])
    if src:
        parts.append(src)
    for n in profile.get("notes") or []:
        parts.append(str(n))
    return "；".join(parts)


def _qc_lines(qc_md: str) -> list:
    out = []
    for ln in (qc_md or "").splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            out.append(re.sub(r"^[0-9]+[.、）)]\s*", "", ln))
    return out


def _agent_to_entry(d: Path) -> dict:
    def _read(name: str) -> str:
        p = d / name
        return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""

    try:
        meta = json.loads(_read("style.json") or "{}")
    except Exception:
        meta = {}
    skill_md = _read("SKILL.md")
    fm = {}
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?", skill_md, re.S)
    if m:
        for ln in m.group(1).splitlines():
            if ":" in ln:
                k, v = ln.split(":", 1)
                fm[k.strip()] = v.strip()
    try:
        profile = json.loads(_read("image_profile.json") or "{}")
    except Exception:
        profile = {}
    return {
        "id": meta.get("id", d.name),
        "name": meta.get("name", d.name),
        "channels": meta.get("channels", []),
        "word_range": meta.get("word_range", [1000, 2000]),
        "positioning": fm.get("description", ""),
        "spec": _extract_spec(skill_md),
        "system_prompt": _read("system_prompt.md"),
        "task_template": _read("task_template.md"),
        "title_formula": meta.get("title_formula", ""),
        "quality_checks": _qc_lines(_read("qc_checklist.md")),
        "deai_level": meta.get("deai_level", "medium"),
        "deai_protect": meta.get("deai_protect", []),
        "image_strategy": _image_summary(profile),
        "custom": d.name.startswith("custom_"),
        "enabled": bool(meta.get("enabled", True)),
        "phase": meta.get("phase", 1),
        "dir": d.name,
    }


def _agent_entries() -> list:
    out = []
    try:
        for d in sorted(agents_styles_dir().iterdir()):
            if d.is_dir() and (d / "style.json").is_file():
                out.append(_agent_to_entry(d))
    except Exception:
        pass
    return out


def _migrate_custom_styles() -> None:
    """一次性迁移：config.custom_styles → agents/styles/<sid>/（幂等）"""
    try:
        from src.djwriter.config.config import Config

        cfg = Config.get_instance()
        cfg.load_config()
        rows = cfg.config.get("custom_styles") or []
        if not rows:
            return
        for x in rows:
            sid = str(x.get("id") or ("custom_" + str(abs(hash(x.get("name", ""))) % 100000)))
            d = agents_styles_dir() / sid
            d.mkdir(parents=True, exist_ok=True)
            (d / "style.json").write_text(
                json.dumps(
                    {
                        "id": sid,
                        "name": x.get("name", sid),
                        "version": "1.0",
                        "phase": x.get("phase", 1),
                        "enabled": bool(x.get("enabled", True)),
                        "channels": x.get("channels", []),
                        "word_range": x.get("word_range", [800, 2500]),
                        "title_formula": x.get("title_formula", ""),
                        "deai_level": x.get("deai_level", "medium"),
                        "deai_protect": x.get("deai_protect", []),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            (d / "system_prompt.md").write_text(x.get("system_prompt") or "", encoding="utf-8")
            (d / "task_template.md").write_text(x.get("task_template") or x.get("prompt") or "", encoding="utf-8")
            if not (d / "qc_checklist.md").is_file():
                (d / "qc_checklist.md").write_text("", encoding="utf-8")
            if not (d / "SKILL.md").is_file():
                (d / "SKILL.md").write_text(
                    f"---\nname: style-{sid}\ndescription: {x.get('name', sid)}——自定义写作风格（迁移自旧风格库）。\n---\n",
                    encoding="utf-8",
                )
        cfg.config["custom_styles"] = []
        cfg.save_config(cfg.config)
    except Exception:
        pass


def _migrated_once() -> list:
    if not getattr(_migrated_once, "_done", False):
        _migrated_once._done = True
        _migrate_custom_styles()
    return _agent_entries()


def list_agents_all() -> list:
    return _migrated_once()


def list_builtin(enabled_only=False):
    rows = [x for x in _migrated_once() if not x.get("custom")]
    if enabled_only:
        rows = [x for x in rows if x.get("enabled")]
    return rows


def list_custom() -> list:
    return [x for x in _migrated_once() if x.get("custom")]


def resolve(key: str):
    """按 id 或 name 解析文风：Agent 目录优先，未命中回退旧内置/自定义（兜底），再 None（platform_styles 兜底）"""
    if not key:
        return None
    for x in _migrated_once():
        if key in (x.get("id"), x.get("name"), x.get("dir")):
            return dict(x)
    for x in BUILTIN_STYLES:
        if key in (x.get("id"), x.get("name")):
            return dict(x)
    try:
        from src.djwriter.config.config import Config

        cfg = Config.get_instance()
        for x in cfg.config.get("custom_styles") or []:
            if key in (x.get("id"), x.get("name")):
                return dict(x)
    except Exception:
        pass
    return None


def add_custom(name: str, prompt: str, channels=None, word_range=None) -> dict:
    """兼容旧签名：创建自定义风格 Agent（persona 留空=通用兜底，task=模板 prompt）"""
    from src.djwriter.core import agent_registry as ag

    r = ag.create_agent(
        {
            "name": name,
            "agent_id": "",
            "channels": channels or [],
            "word_range": word_range or [800, 2500],
            "deai_level": "medium",
            "system_prompt": "",
            "task_template": prompt or "",
            "copy_from": "wechat-deep",
        }
    )
    return resolve(r["id"]) or {}


def remove_custom(sid: str) -> bool:
    from src.djwriter.core import agent_registry as ag

    if not str(sid).startswith("custom"):
        return False
    return ag.delete_agent(str(sid))


def public_constraints(blacklist_text: str = "") -> str:
    """公共约束段（0.2）：拼在 writer backstory 末尾，全风格共用"""
    return PUBLIC_CONSTRAINTS.replace("{blacklist}", blacklist_text or "（无）")
