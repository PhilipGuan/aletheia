"""配额与邀请码：访客身份解析、每日计数、限额判定（PRD_V2 §5）。

框架无关：**不 import streamlit**。Web 层负责把
``st.context.headers`` / ``st.session_state`` 里的信息解析后传进来。

关键设计：
- **日期做 key 前缀** ⇒ 次日自然读到新键=0，**无需定时任务**（PRD_V2 §5.3）；
- Redis 不可用时 **fail-open（放行）**，由供应商账户额度硬熔断兜底（PRD_V2 §5.8）；
- 邀请码在 Redis 集合 ``alet:invites`` 中；**种子码**作为 Redis 故障时的兜底。
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from .config import QuotaConfig
from .redis_client import RedisClient, RedisError

# 中国无夏令时，固定 +08:00 即可精确表示 Asia/Shanghai，且不依赖 tzdata。
CN_TZ = timezone(timedelta(hours=8), "Asia/Shanghai")

INVITES_SET = "alet:invites"


# --------------------------------------------------------------------------- #
# 身份与日期
# --------------------------------------------------------------------------- #
def now_cn() -> datetime:
    return datetime.now(CN_TZ)


def today_str(now: datetime | None = None) -> str:
    """返回 Asia/Shanghai 的 YYYYMMDD。"""
    moment = (now or now_cn()).astimezone(CN_TZ)
    return moment.strftime("%Y%m%d")


def hash_visitor(raw: str, salt: str) -> str:
    """访客标识哈希（截断 16 位）；明文 IP 不落库。"""
    return hashlib.sha256(f"{raw}|{salt}".encode()).hexdigest()[:16]


def resolve_client_ip(
    headers: Mapping[str, str] | None, ip_address: str | None
) -> str | None:
    """尽力解析真实客户端 IP：X-Forwarded-For 首跳 → st.context.ip_address。

    代理/负载均衡场景下 ``ip_address`` 常为 None（PRD_V2 F4），故优先看 XFF。
    """
    if headers:
        for key in ("X-Forwarded-For", "x-forwarded-for"):
            value = headers.get(key)
            if value:
                first = value.split(",")[0].strip()
                if first:
                    return first
    return ip_address or None


def visitor_key(ip: str | None, session_id: str, salt: str) -> str:
    """IP 可得 → 按 IP；否则降级为按会话（PRD_V2 §5.2）。"""
    raw = ip if ip else f"session:{session_id}"
    return hash_visitor(raw, salt)


# --------------------------------------------------------------------------- #
# 键
# --------------------------------------------------------------------------- #
def daily_key(vk: str, day: str) -> str:
    return f"alet:q:{vk}:{day}"


def global_key(day: str) -> str:
    return f"alet:g:{day}"


def cap_for(invited: bool, cfg: QuotaConfig) -> int:
    return cfg.invite_daily if invited else cfg.free_daily


# --------------------------------------------------------------------------- #
# 判定
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Decision:
    """一次门禁判定结果。"""

    allowed: bool
    reason: Literal["ok", "quota", "global"]
    used: int
    cap: int
    degraded: bool = False


def decide(
    client: RedisClient,
    vk: str,
    day: str,
    invited: bool,
    cfg: QuotaConfig,
) -> Decision:
    """调用 LLM 前的门禁判定。Redis 不可用 → fail-open。"""
    cap = cap_for(invited, cfg)
    if not client.enabled:
        return Decision(True, "ok", 0, cap, degraded=True)
    try:
        gused = client.get_int(global_key(day))
        used = client.get_int(daily_key(vk, day))
    except RedisError:
        return Decision(True, "ok", 0, cap, degraded=True)

    if gused >= cfg.global_daily_max:
        return Decision(False, "global", used, cap)
    if used >= cap:
        return Decision(False, "quota", used, cap)
    return Decision(True, "ok", used, cap)


def register_use(
    client: RedisClient, vk: str, day: str, cfg: QuotaConfig
) -> int | None:
    """记录一次成功使用；返回当日累计次数（Redis 不可用返回 None）。"""
    if not client.enabled:
        return None
    try:
        used = client.incr_with_ttl(daily_key(vk, day), cfg.count_ttl_seconds)
        client.incr_with_ttl(global_key(day), cfg.count_ttl_seconds)
        return used
    except RedisError:
        return None


# --------------------------------------------------------------------------- #
# 邀请码
# --------------------------------------------------------------------------- #
def validate_invite(
    client: RedisClient, code: str, seed_codes: Iterable[str] | None
) -> bool:
    """校验邀请码：种子码始终可用；否则查 Redis 集合。"""
    code = (code or "").strip()
    if not code:
        return False
    if code in set(seed_codes or ()):
        return True
    if not client.enabled:
        return False
    try:
        return client.sismember(INVITES_SET, code)
    except RedisError:
        return False


def ensure_seed_invites(
    client: RedisClient, seed_codes: Iterable[str] | None
) -> None:
    """启动时把种子码写入 Redis（幂等）；失败静默。"""
    codes = [c for c in (seed_codes or ()) if c]
    if not client.enabled or not codes:
        return
    try:
        client.sadd(INVITES_SET, *codes)
    except RedisError:
        pass


def list_invites(
    client: RedisClient, seed_codes: Iterable[str] | None
) -> list[str]:
    """列出全部有效邀请码（Redis ∪ 种子码）。"""
    codes = set(seed_codes or ())
    if client.enabled:
        try:
            codes.update(client.smembers(INVITES_SET))
        except RedisError:
            pass
    return sorted(codes)


def add_invites(client: RedisClient, codes: Iterable[str]) -> None:
    """新增邀请码（写入 Redis）。"""
    items = [c for c in codes if c]
    if items:
        client.sadd(INVITES_SET, *items)


def revoke_invites(client: RedisClient, codes: Iterable[str]) -> None:
    """吊销邀请码（从 Redis 集合移除）。"""
    items = [c for c in codes if c]
    if items:
        client.srem(INVITES_SET, *items)


def generate_code() -> str:
    """生成随机邀请码，形如 ``ALET-3F9C-71B2``。"""
    import secrets

    block = lambda: secrets.token_hex(2).upper()  # noqa: E731
    return f"ALET-{block()}-{block()}"
