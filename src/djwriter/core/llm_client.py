# -*- coding: utf-8 -*-
"""轻量 LLM 客户端：复用 litellm（crewai 同款调用路径，M2 已验证用户 key 可用）"""
import json

from src.djwriter.config.config import Config
from src.djwriter.utils import log


def chat(system: str, user: str, json_mode: bool = False, temperature: float = 0.8) -> str:
    """调用配置的 LLM，返回文本。失败抛 RuntimeError（带可读原因）"""
    config = Config.get_instance()
    try:
        import litellm

        kwargs = {}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        model = (
            config.api_model
            if "/" in config.api_model
            else f"{config.api_type.lower()}/{config.api_model}"
        )
        resp = litellm.completion(
            model=model,
            api_key=config.api_key,
            api_base=config.api_apibase,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=temperature,
            timeout=90,
            **kwargs,
        )
        try:
            from src.djwriter.core import llm_usage

            u = getattr(resp, "usage", None)
            cost = 0.0
            try:
                import litellm

                cost = litellm.completion_cost(completion_response=resp) or 0.0
            except Exception:
                cost = 0.0
            llm_usage.record(
                model,
                getattr(u, "prompt_tokens", 0) or 0,
                getattr(u, "completion_tokens", 0) or 0,
                cost,
                kind="chat",
            )
        except Exception:
            pass
        return resp.choices[0].message.content or ""
    except Exception as e:
        log.print_log(f"LLM 调用失败: {e}", "error")
        raise RuntimeError(f"LLM 调用失败：{e}") from e


def chat_json(system: str, user: str, temperature: float = 0.8):
    """调用 LLM 并解析 JSON（容忍 ```json 围栏）"""
    text = chat(system, user, temperature=temperature)
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # 兜底：截取首个 [ ... ] 或 { ... }
        for a, b in (("[", "]"), ("{", "}")):
            i, j = text.find(a), text.rfind(b)
            if i != -1 and j > i:
                return json.loads(text[i : j + 1])
        raise
