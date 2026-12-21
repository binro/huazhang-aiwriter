# -*- coding: utf-8 -*-
"""故障采集 + AI 诊断 + 上报云端"""
import json
import os
import traceback
from pathlib import Path

from src.djwriter.utils.path_manager import PathManager

BACKEND = os.environ.get("DJ_BACKEND", "https://backend.example.com/dj-api")


def _machine_id():
    try:
        from src.djwriter.core.license import machine_id

        return machine_id()
    except Exception:
        return "unknown"


def _app_ver():
    try:
        vfile = Path(__file__).resolve().parents[1] / "VERSION"
        return vfile.read_text(encoding="utf-8").strip()
    except Exception:
        return "dev"


def collect_context() -> str:
    """收集故障上下文：最近日志尾部 + 版本"""
    parts = [f"app_ver={_app_ver()}"]
    try:
        log_dir = PathManager.get_article_dir().parent / "logs"
        if log_dir.exists():
            logs = sorted(log_dir.glob("WEB_*.log"), key=lambda f: f.stat().st_mtime, reverse=True)
            if logs:
                tail = logs[0].read_text(encoding="utf-8", errors="replace")[-3000:]
                parts.append("最近日志尾部:\n" + tail)
    except Exception:
        pass
    return "\n".join(parts)[:6000]


def ai_diagnose(error_text: str) -> str:
    """LLM 分析故障（失败返回简单摘要）"""
    try:
        from src.djwriter.core.llm_client import chat

        system = "你是软件故障诊断助手。分析错误日志，用不超过3句话给出：1)最可能的根因 2)影响范围 3)建议处理方式。直接输出，不要客套。"
        user = f"【错误信息】\n{error_text[:2000]}\n\n【运行上下文】\n{collect_context()[:2000]}"
        result = chat(system, user, temperature=0.3)
        return (result or "").strip()[:1500] or "（AI 未返回诊断）"
    except Exception as e:
        return f"（AI 诊断不可用: {str(e)[:80]}）"


def report_to_backend(level: str, summary: str, detail: str, ai_diagnosis: str = "") -> bool:
    """上报云端（失败静默，不影响主流程）"""
    try:
        import urllib.request

        payload = json.dumps(
            {
                "machine_id": _machine_id(),
                "level": level,
                "summary": summary[:200],
                "detail": detail[:8000],
                "app_ver": _app_ver(),
                "ai_diagnosis": ai_diagnosis[:4000],
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            BACKEND + "/api/diag/report", data=payload, method="POST"
        )
        req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except Exception:
        return False


def capture_exception(level: str = "error") -> dict:
    """捕获当前异常（在 except 块中调用）→ AI 诊断 → 上报，返回 {summary, diagnosis}"""
    tb = traceback.format_exc()
    summary = tb.strip().splitlines()[-1][:180] if tb.strip() else "unknown"
    try:
        diag = ai_diagnose(tb[:3000])
    except Exception:
        diag = ""
    try:
        report_to_backend(level, summary, tb[:8000], diag)
    except Exception:
        pass
    return {"summary": summary, "diagnosis": diag}
