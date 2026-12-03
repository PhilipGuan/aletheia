"""管理员页口令校验与失败节流（框架无关，不 import streamlit）。

Grill-Me 共识落地（Q13=A）：
- **常数时间比较**：口令用 ``hmac.compare_digest`` 比对，避免计时侧信道；
- **失败节流**：同一访客连续失败达上限 → 临时锁定若干分钟（Redis 计数）；
- **存储兼容**：口令支持三种形式 —— ``pbkdf2$…`` / ``sha256$…`` 哈希，
  以及**无前缀的明文**（历史配置兼容）。

口令"存储形态"由 ``ALETHEIA_ADMIN_PASSWORD`` 决定；本模块只负责校验与节流，
真正的门禁展示交给 ``app/admin.py``。
"""

from __future__ import annotations

import hashlib
import hmac

from .config import AdminAuthConfig
from .redis_client import RedisClient, RedisError


# --------------------------------------------------------------------------- #
# 口令校验（哈希兼容 + 常数时间）
# --------------------------------------------------------------------------- #
def _pbkdf2_hex(provided: str, salt: str, iterations: int) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", provided.encode(), salt.encode(), iterations)
    return dk.hex()


def verify_password(stored: str, provided: str) -> bool:
    """校验口令，兼容 ``pbkdf2$`` / ``sha256$`` 哈希与无前缀明文。

    存储格式：
    - ``pbkdf2$<iterations>$<salt>$<hex>``
    - ``sha256$<salt>$<hex>``（sha256(salt + 口令) 的十六进制）
    - 其它 → 视为明文，直接常数时间比较。
    """
    stored = stored or ""
    provided = provided or ""

    if stored.startswith("pbkdf2$"):
        try:
            _, iters, salt, digest = stored.split("$", 3)
            calc = _pbkdf2_hex(provided, salt, int(iters))
        except (ValueError, TypeError):
            return False
        return hmac.compare_digest(calc, digest)

    if stored.startswith("sha256$"):
        try:
            _, salt, digest = stored.split("$", 2)
        except ValueError:
            return False
        calc = hashlib.sha256(f"{salt}{provided}".encode()).hexdigest()
        return hmac.compare_digest(calc, digest)

    # 无前缀 → 明文兼容（口令可能含非 ASCII，需按字节比较）
    return hmac.compare_digest(stored.encode("utf-8"), provided.encode("utf-8"))


# --------------------------------------------------------------------------- #
# 失败节流（连续失败达上限 → 临时锁定）
# --------------------------------------------------------------------------- #
def fail_key(vh: str) -> str:
    """失败计数键（按访客标识隔离）。"""
    return f"alet:admin:fail:{vh}"


def is_locked(client: RedisClient, vh: str, cfg: AdminAuthConfig) -> bool:
    """是否处于锁定中。Redis 不可用 → 不锁（放行，交由其它层兜底）。"""
    if not client.enabled:
        return False
    try:
        return client.get_int(fail_key(vh)) >= cfg.max_fails
    except RedisError:
        return False


def register_failure(client: RedisClient, vh: str, cfg: AdminAuthConfig) -> bool:
    """记录一次失败；返回是否**本次达到**锁定阈值。Redis 不可用 → 返回 False。"""
    if not client.enabled:
        return False
    try:
        count = client.incr_with_ttl(fail_key(vh), cfg.lock_seconds)
    except RedisError:
        return False
    return count >= cfg.max_fails


def clear_failures(client: RedisClient, vh: str) -> None:
    """解锁时清零失败计数（成功后调用）。"""
    if not client.enabled:
        return
    try:
        client.command("DEL", fail_key(vh))
    except RedisError:
        pass
