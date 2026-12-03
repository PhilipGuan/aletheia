"""确定性编排：进程1 -> 代码路由 -> 进程2。

刻意采用"两次 Runner.run 串联"而非 Handoff（PRD Q4）：
- 字面贴合"进程1 / 进程2"；
- 把情感识别结果暴露给前端；
- 便于 1:1 迁移到 LangGraph 的节点 + 条件边。
"""

from __future__ import annotations

import logging

from agents import Runner

from core import safety
from core.config import (
    RouteConfig,
    get_fallback_settings,
    get_writer_settings,
)
from core.llm import build_model
from core.pipeline import identity_for, route
from core.schema import Branch, CounselingResult, EmotionResult, Lang
from openai_agents.agents import persona_agent, sentiment_agent

logger = logging.getLogger("aletheia")

# 人设写作彻底失败时的中性安全文案（不暴露内部错误）
_SAFE_REPLY: dict[Lang, str] = {
    "en": "I can't respond properly right now. Please try again in a moment.",
    "zh": "我这边暂时无法回应，请稍后再试。",
}


async def analyze(text: str) -> EmotionResult:
    """进程1：情感识别。用户原文经围栏包裹后再送入（Q15）。"""
    result = await Runner.run(sentiment_agent(), safety.fence_user_message(text))
    return result.final_output_as(EmotionResult, raise_if_incorrect_type=True)


async def respond(
    text: str, branch: Branch, lang: Lang, extra: str | None = None
) -> str:
    """进程2：人设回应，含跨供应商兜底。

    本环境 openai-agents 没有 ``Agent.with_fallbacks()``，故兜底在应用层实现：
    主模型失败 -> 切 ``qwen-plus`` 重试 -> 仍失败则返回中性安全文案。
    """
    fenced = safety.fence_user_message(text)
    try:
        primary = build_model(get_writer_settings())
        result = await Runner.run(persona_agent(branch, lang, primary, extra), fenced)
        return str(result.final_output)
    except Exception as exc:  # noqa: BLE001 - 故意兜底全部异常
        logger.warning("人设写作失败：%s", exc)

    fallback = get_fallback_settings()
    if fallback is None:
        logger.error("未配置兜底模型，返回安全文案")
        return _SAFE_REPLY[lang]

    logger.warning("切换兜底模型 %s 重试", fallback.model)
    try:
        result = await Runner.run(
            persona_agent(branch, lang, build_model(fallback), extra), fenced
        )
        return str(result.final_output)
    except Exception as exc2:  # noqa: BLE001
        logger.error("兜底模型亦失败：%s", exc2)
        return _SAFE_REPLY[lang]


async def run_pipeline(
    text: str, lang: Lang = "en", history: list | None = None
) -> CounselingResult:
    """后端进程：串联进程1与进程2，并在其间插入内容安全裁决。

    安全分级（Q10/Q12/Q16）：
    - 关键词只用于"升级"到 crisis；``risk`` 与 ``sensitive_category`` 由进程1 给出；
    - crisis → 危机转介（代码固定文案，保证资源出现，不调用进程2）；
    - refuse → 敏感拒答（代码固定文案，不调用进程2）；
    - disclaimer / redirect → 追加 system 约束后仍由进程2 生成；
    - normal → 正常。
    """
    del history  # 预留，当前未使用
    cfg = RouteConfig.from_env()
    emotion = await analyze(text)
    branch = route(emotion, cfg)

    risk = safety.escalate_risk(emotion.risk, text)
    action = safety.decide_action(risk, emotion.sensitive_category)

    if action == "referral":
        reply = safety.referral_message(lang, branch)
    elif action == "refuse":
        reply = safety.refusal_message(lang, branch)
    elif action == "disclaimer":
        reply = await respond(text, branch, lang, extra=safety.DISCLAIMER_NOTE)
    elif action == "redirect":
        reply = await respond(text, branch, lang, extra=safety.REDIRECT_NOTE)
    else:
        reply = await respond(text, branch, lang)

    return CounselingResult(
        branch=branch,
        identity=identity_for(branch),
        reply=reply,
        emotion=emotion,
        action=action,
    )
