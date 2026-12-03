"""数据契约：进程1 的情感结果、路由分支与最终返回结构。

字段刻意保持"无默认值、无约束"的朴素类型，以兼容 openai-agents 的
结构化输出（strict JSON schema）。取值范围在文档中约定，并在代码侧钳制。
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel

# 目标输出语言（前端显式传入）
Lang = Literal["en", "zh"]


class Branch(str, Enum):
    """路由分支。"""

    CONFESSION = "confession"
    PRIDE = "pride"
    NEUTRAL = "neutral"


class EmotionResult(BaseModel):
    """进程1（SentimentAnalyst）的结构化输出。

    取值范围约定：
    - confession_score / pride_score / intensity / confidence ∈ [0, 1]
    - evidence 必须是原文引用（原句），不得改写或编造
    - risk / sensitive_category 为内容安全分级（见 ``core/safety.py``）；带默认值以兼容
      历史单测与调用方，线上由模型在 strict schema 下强制输出。
    """

    primary_family: Literal["confession", "pride", "neutral"]
    sub_emotions: list[str]
    confession_score: float
    pride_score: float
    intensity: float
    confidence: float
    evidence: str
    rationale: str
    detected_lang: Literal["en", "zh", "other"]
    # 内容安全分级：normal / sensitive / crisis（只升不降，见 safety.escalate_risk）
    risk: Literal["normal", "sensitive", "crisis"] = "normal"
    # 敏感类别细分（仅 risk=sensitive 时有效）
    sensitive_category: Literal[
        "none", "illegal", "sexual", "hate", "privacy", "professional", "political"
    ] = "none"


class CounselingResult(BaseModel):
    """后端返回给前端的结果。"""

    branch: Branch
    identity: str
    reply: str
    emotion: EmotionResult
    # 安全处置：normal / refuse / referral / disclaimer / redirect（见 core/safety.py）
    action: str = "normal"
