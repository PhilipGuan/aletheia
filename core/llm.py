"""模型工厂：把 LLMSettings 变成 openai-agents 可用的模型对象。

使用 OpenAI 兼容接口（DeepSeek / Qwen 均可），通过显式传入 AsyncOpenAI 客户端，
不依赖 OPENAI_API_KEY、也不改写 os.environ。
"""

from __future__ import annotations

from agents import OpenAIChatCompletionsModel
from openai import AsyncOpenAI

from .config import LLMSettings

# 本项目使用非 OpenAI 官方供应商，关闭 trace 上传，避免无谓的外传与告警。
# 不同版本的 openai-agents 该函数位置/签名可能不同，故用 try 兜底，避免导入期崩。
try:
    from agents import set_tracing_disabled

    set_tracing_disabled(True)
except Exception:  # noqa: BLE001 - 仅为兼容性兜底
    pass


def build_model(settings: LLMSettings) -> OpenAIChatCompletionsModel:
    """按 LLMSettings 构建一个 Chat Completions 模型。"""
    client = AsyncOpenAI(api_key=settings.api_key, base_url=settings.base_url)
    return OpenAIChatCompletionsModel(model=settings.model, openai_client=client)
