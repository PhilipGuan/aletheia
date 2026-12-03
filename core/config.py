"""配置层：.env 查找、模型设置、路由阈值。

设计原则（沿用既有范式）：
- 只 **产出** 配置，绝不改写 ``os.environ``，避免模块间污染；
- Key 缺失时直接报错，报错信息只说"缺什么"，不回显任何密钥。
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


class ConfigError(RuntimeError):
    """配置缺失时抛出。"""


def find_up(filename: str) -> Path | None:
    """从当前工作目录逐级向上查找文件，返回第一个命中的绝对路径。"""
    here = Path.cwd().resolve()
    for p in [here, *here.parents]:
        if (p / filename).exists():
            return p / filename
    return None


def load_env() -> Path | None:
    """.env 逐级向上查找并加载；找不到返回 None（云端靠注入的 secrets 提供配置）。"""
    env_path = find_up(".env")
    if env_path is None:
        return None
    load_dotenv(env_path, override=False)
    return env_path


def redact(p: str | Path) -> str:
    """把家目录替换成 ~，避免把本机用户名 / 绝对路径写进输出。"""
    return str(p).replace(str(Path.home()), "~")


# --------------------------------------------------------------------------- #
# 配置来源：Web 层（Streamlit）启动时把平台 secrets 注入到这里，
# 从而在**不改写 os.environ** 的前提下让 core/ 也能读到云端密钥。
# --------------------------------------------------------------------------- #
_SECRETS: dict[str, str] = {}


def register_secrets(mapping: Mapping[str, object] | None) -> None:
    """注入平台 secrets（如 st.secrets）；优先级高于环境变量。"""
    if not mapping:
        return
    _SECRETS.update({str(k): str(v) for k, v in dict(mapping).items()})


def _env(name: str, default: str = "") -> str:
    """读取顺序：注入的 secrets → 环境变量 → 默认值。"""
    raw = _SECRETS.get(name)
    if raw is None:
        raw = os.environ.get(name, default)
    return str(raw).strip()


# provider -> (key_var, base_var, 默认 base_url, 默认 model)
_PROVIDERS: dict[str, tuple[str, str, str, str]] = {
    "deepseek": (
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_BASE_URL",
        "https://api.deepseek.com/v1",
        "deepseek-v4-flash",
    ),
    "qwen": (
        "QWEN_API_KEY",
        "QWEN_BASE_URL",
        "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        "qwen-plus",
    ),
}


@dataclass(frozen=True)
class LLMSettings:
    """一次 LLM 接入所需的全部信息（provider 无关）。"""

    provider: str
    model: str
    api_key: str
    base_url: str

    def describe(self) -> str:
        """脱敏描述，可直接打印 / 写进日志。"""
        return f"provider={self.provider} model={self.model} base_url={self.base_url}"


def get_settings(provider: str, model: str | None = None) -> LLMSettings:
    """按 provider（+ 可选 model 覆盖）组装模型设置。不改写 os.environ。"""
    load_env()
    provider = provider.strip().lower()
    if provider not in _PROVIDERS:
        raise ConfigError(f"不支持的 provider={provider!r}，可选：{sorted(_PROVIDERS)}")

    key_var, base_var, default_base, default_model = _PROVIDERS[provider]
    api_key = _env(key_var)
    if not api_key:
        raise ConfigError(f"环境变量 {key_var} 未配置（请检查 .env）")

    model_var = base_var.replace("_BASE_URL", "_MODEL")
    return LLMSettings(
        provider=provider,
        model=model or _env(model_var) or default_model,
        api_key=api_key,
        base_url=_env(base_var) or default_base,
    )


def get_sentiment_settings() -> LLMSettings:
    """进程1 情感识别：默认 deepseek-v4-flash（快且便宜）。"""
    return get_settings(
        _env("ALETHEIA_SENTIMENT_PROVIDER") or "deepseek",
        _env("ALETHEIA_SENTIMENT_MODEL") or "deepseek-v4-flash",
    )


def get_writer_settings() -> LLMSettings:
    """进程2 人设写作：默认 deepseek-chat（质量优先）。"""
    return get_settings(
        _env("ALETHEIA_WRITER_PROVIDER") or "deepseek",
        _env("ALETHEIA_WRITER_MODEL") or "deepseek-chat",
    )


def get_fallback_settings() -> LLMSettings | None:
    """兜底模型设置；未配置返回 None（由调用方决定是否启用）。"""
    provider = _env("ALETHEIA_FALLBACK_PROVIDER")
    if not provider:
        return None
    return get_settings(provider, _env("ALETHEIA_FALLBACK_MODEL") or None)


@dataclass(frozen=True)
class RouteConfig:
    """路由阈值。"""

    confidence_threshold: float = 0.6
    intensity_threshold: float = 0.4
    family_threshold: float = 0.5

    @classmethod
    def from_env(cls) -> "RouteConfig":
        load_env()

        def _f(name: str, default: float) -> float:
            raw = _env(name)
            try:
                return float(raw) if raw else default
            except ValueError:
                return default

        return cls(
            confidence_threshold=_f("ALETHEIA_CONFIDENCE_THRESHOLD", 0.6),
            intensity_threshold=_f("ALETHEIA_INTENSITY_THRESHOLD", 0.4),
            family_threshold=_f("ALETHEIA_FAMILY_THRESHOLD", 0.5),
        )


# --------------------------------------------------------------------------- #
# V2：公网版的配额 / 邀请码 / 存储配置（对应 PRD_V2 §5、§10）
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class QuotaConfig:
    """配额与限流参数。"""

    free_daily: int = 3
    invite_daily: int = 20
    global_daily_max: int = 200
    count_ttl_seconds: int = 172_800  # 48h，仅用于清理过期计数键
    # --- 细粒度限流（Q7=A 四条全上）---
    min_gap_seconds: int = 3           # 同访客两次提交的最小间隔（秒）
    per_minute_max: int = 6            # 同访客每分钟上限
    global_per_minute_max: int = 30    # 全局每分钟上限
    input_max_chars: int = 2000        # 单次输入长度上限

    @classmethod
    def from_env(cls) -> "QuotaConfig":
        load_env()

        def _i(name: str, default: int) -> int:
            raw = _env(name)
            try:
                return int(raw) if raw else default
            except ValueError:
                return default

        return cls(
            free_daily=_i("ALETHEIA_FREE_DAILY", 3),
            invite_daily=_i("ALETHEIA_INVITE_DAILY", 20),
            global_daily_max=_i("ALETHEIA_GLOBAL_DAILY_MAX", 200),
            min_gap_seconds=_i("ALETHEIA_MIN_GAP_SECONDS", 3),
            per_minute_max=_i("ALETHEIA_PER_MINUTE_MAX", 6),
            global_per_minute_max=_i("ALETHEIA_GLOBAL_PER_MINUTE_MAX", 30),
            input_max_chars=_i("ALETHEIA_INPUT_MAX_CHARS", 2000),
        )


@dataclass(frozen=True)
class AdminAuthConfig:
    """管理员页口令节流参数（Q13=A）。"""

    max_fails: int = 5          # 连续失败达此次数 → 临时锁定
    lock_seconds: int = 300     # 锁定时长（秒），同时也是失败计数的滑动窗口

    @classmethod
    def from_env(cls) -> "AdminAuthConfig":
        load_env()

        def _i(name: str, default: int) -> int:
            raw = _env(name)
            try:
                return int(raw) if raw else default
            except ValueError:
                return default

        return cls(
            max_fails=_i("ALETHEIA_ADMIN_MAX_FAILS", 5),
            lock_seconds=_i("ALETHEIA_ADMIN_LOCK_SECONDS", 300),
        )


def get_upstash_settings() -> tuple[str, str]:
    """Upstash Redis REST 的 (url, token)；未配置时返回两个空串。"""
    load_env()
    return _env("UPSTASH_REDIS_REST_URL"), _env("UPSTASH_REDIS_REST_TOKEN")


def get_seed_invites() -> list[str]:
    """种子邀请码（逗号分隔）；作为 Redis 不可用时的兜底。"""
    load_env()
    raw = _env("ALETHEIA_SEED_INVITES")
    return [c.strip() for c in raw.split(",") if c.strip()]


def get_ip_salt() -> str:
    """访客标识哈希用盐；避免明文 IP 落库。"""
    load_env()
    return _env("ALETHEIA_IP_SALT") or "aletheia-default-salt"


def get_admin_password() -> str:
    """管理员页口令；未配置则管理页不可用。"""
    load_env()
    return _env("ALETHEIA_ADMIN_PASSWORD")
