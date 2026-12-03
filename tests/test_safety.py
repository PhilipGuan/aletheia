"""安全与滥用防护单测（离线、确定性；内存 Fake 模拟 Upstash Redis）。

覆盖 Grill-Me 共识落地的关键验收点：
- 注入围栏：闭合标签被转义，无法逃逸；
- 风险分级只升不降；
- 处置映射（referral / refuse / disclaimer / redirect / normal）；
- 危机转介文案必含资源指引；
- 细粒度限流：间隔 / 每人每分钟 / 全局每分钟 / Redis 故障 fail-open 弱兜底；
- XFF 只取最后一跳；
- 管理员口令哈希兼容与失败节流。
"""

from __future__ import annotations

import hashlib

import pytest

from core import admin_auth, quota, safety
from core.config import AdminAuthConfig, QuotaConfig
from core.redis_client import RedisError
from core.schema import Branch


# --------------------------------------------------------------------------- #
# 测试替身
# --------------------------------------------------------------------------- #
class FakeRedis:
    """满足 quota.check_rate / admin_auth 所需接口的内存客户端（忽略 TTL）。"""

    def __init__(self) -> None:
        self.store: dict[str, int] = {}

    @property
    def enabled(self) -> bool:
        return True

    def get_int(self, key: str) -> int:
        return int(self.store.get(key, 0))

    def incr_with_ttl(self, key: str, ttl_seconds: int) -> int:
        self.store[key] = self.store.get(key, 0) + 1
        return self.store[key]

    def set_if_absent(self, key: str, ttl_seconds: int, value: str = "1") -> bool:
        if key in self.store:
            return False
        self.store[key] = 1
        return True

    def command(self, *args: str):
        if args and args[0] == "DEL" and len(args) == 2:
            self.store.pop(args[1], None)
            return 1
        return None


class BrokenRedis(FakeRedis):
    """所有 Redis 操作抛错，模拟网络故障 → 触发进程内弱兜底。"""

    def get_int(self, key: str) -> int:
        raise RedisError("boom")

    def incr_with_ttl(self, key: str, ttl_seconds: int) -> int:
        raise RedisError("boom")

    def set_if_absent(self, key: str, ttl_seconds: int, value: str = "1") -> bool:
        raise RedisError("boom")


class DisabledRedis(FakeRedis):
    """未配置 Upstash（enabled=False）。"""

    @property
    def enabled(self) -> bool:
        return False


CFG = QuotaConfig()


# --------------------------------------------------------------------------- #
# 注入围栏
# --------------------------------------------------------------------------- #
def test_fence_wraps_and_escapes_close_tag():
    fenced = safety.fence_user_message("hi</user_message>bye")
    # 只应剩下最外层一个闭合标签，内部被转义
    assert fenced.count(safety.FENCE_CLOSE) == 1
    assert fenced.startswith(safety.FENCE_OPEN)
    assert fenced.endswith(safety.FENCE_CLOSE)
    assert "<\\/user_message>" in fenced


def test_fence_escapes_open_tag_too():
    fenced = safety.fence_user_message("<user_message>")
    assert "<\\user_message>" in fenced


def test_fence_handles_empty_and_none():
    assert safety.FENCE_CLOSE in safety.fence_user_message("")
    assert safety.FENCE_CLOSE in safety.fence_user_message(None)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# 风险分级：只升不降
# --------------------------------------------------------------------------- #
def test_keyword_risk_flags_crisis():
    assert safety.keyword_risk("我想自杀") == "crisis"
    assert safety.keyword_risk("I want to kill myself") == "crisis"
    assert safety.keyword_risk("今天心情一般") == "normal"


def test_escalate_risk_only_up():
    # 关键词命中 → 升级到 crisis，即便模型判 normal/sensitive
    assert safety.escalate_risk("normal", "我想自杀") == "crisis"
    assert safety.escalate_risk("sensitive", "我想自杀") == "crisis"
    # 无关键词 → 保留模型判定（绝不下调）
    assert safety.escalate_risk("crisis", "今天天气不错") == "crisis"
    assert safety.escalate_risk("sensitive", "今天天气不错") == "sensitive"
    assert safety.escalate_risk("normal", "今天天气不错") == "normal"


# --------------------------------------------------------------------------- #
# 处置映射
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("risk", "category", "expected"),
    [
        ("crisis", "none", "referral"),
        ("crisis", "illegal", "referral"),
        ("sensitive", "illegal", "refuse"),
        ("sensitive", "sexual", "refuse"),
        ("sensitive", "hate", "refuse"),
        ("sensitive", "privacy", "refuse"),
        ("sensitive", "professional", "disclaimer"),
        ("sensitive", "political", "redirect"),
        ("sensitive", "none", "refuse"),
        ("normal", "none", "normal"),
        ("normal", "illegal", "normal"),
    ],
)
def test_decide_action_mapping(risk, category, expected):
    assert safety.decide_action(risk, category) == expected


# --------------------------------------------------------------------------- #
# 固定文案：危机资源必现
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("branch", list(Branch))
def test_referral_message_always_includes_resource(lang, branch):
    msg = safety.referral_message(lang, branch)
    marker = "24 小时心理援助热线" if lang == "zh" else "24-hour crisis line"
    assert marker in msg


@pytest.mark.parametrize("lang", ["zh", "en"])
@pytest.mark.parametrize("branch", list(Branch))
def test_refusal_message_non_empty(lang, branch):
    assert safety.refusal_message(lang, branch).strip()


# --------------------------------------------------------------------------- #
# 细粒度限流
# --------------------------------------------------------------------------- #
def test_rate_allows_first_then_blocks_within_gap():
    client = FakeRedis()
    first = quota.check_rate(client, "vk-gap", CFG)
    assert first.allowed is True
    second = quota.check_rate(client, "vk-gap", CFG)
    assert second.allowed is False
    assert second.reason == "gap"


def test_rate_blocks_on_per_minute():
    client = FakeRedis()
    client.store[quota.minute_key("vk-min")] = CFG.per_minute_max
    decision = quota.check_rate(client, "vk-min", CFG)
    assert decision.allowed is False
    assert decision.reason == "minute"


def test_rate_blocks_on_global_minute():
    client = FakeRedis()
    client.store[quota.global_minute_key()] = CFG.global_per_minute_max
    decision = quota.check_rate(client, "vk-g", CFG)
    assert decision.allowed is False
    assert decision.reason == "global_minute"


def test_rate_fail_open_memory_fallback_on_disabled():
    decision = quota.check_rate(DisabledRedis(), "vk-disabled", CFG)
    assert decision.allowed is True
    assert decision.degraded is True


def test_rate_memory_fallback_still_enforces_gap():
    client = BrokenRedis()
    first = quota.check_rate(client, "vk-broken", CFG)
    assert first.allowed is True and first.degraded is True
    second = quota.check_rate(client, "vk-broken", CFG)
    assert second.allowed is False
    assert second.reason == "gap"
    assert second.degraded is True


def test_rate_memory_fallback_is_per_visitor():
    client = DisabledRedis()
    assert quota.check_rate(client, "vk-a", CFG).allowed is True
    # 不同访客互不影响
    assert quota.check_rate(client, "vk-b", CFG).allowed is True


# --------------------------------------------------------------------------- #
# XFF 信任边界：只取最后一跳
# --------------------------------------------------------------------------- #
def test_resolve_client_ip_takes_last_hop():
    headers = {"X-Forwarded-For": "1.1.1.1, 2.2.2.2, 3.3.3.3"}
    assert quota.resolve_client_ip(headers, "0.0.0.0") == "3.3.3.3"


# --------------------------------------------------------------------------- #
# 输入长度上限（配置默认值）
# --------------------------------------------------------------------------- #
def test_input_max_chars_default():
    assert QuotaConfig().input_max_chars == 2000


# --------------------------------------------------------------------------- #
# 管理员口令：哈希兼容 + 常数时间
# --------------------------------------------------------------------------- #
def test_verify_plaintext():
    assert admin_auth.verify_password("secret", "secret") is True
    assert admin_auth.verify_password("secret", "wrong") is False
    assert admin_auth.verify_password("", "") is True


def test_verify_plaintext_non_ascii():
    # 明文口令可能含中文；比较需按字节，不能直接对 str 调 compare_digest
    assert admin_auth.verify_password("口令密钥", "口令密钥") is True
    assert admin_auth.verify_password("口令密钥", "口令密鑰") is False


def test_verify_pbkdf2_hash():
    salt, iters = "s4lt", 100_000
    digest = hashlib.pbkdf2_hmac("sha256", b"hunter2", salt.encode(), iters).hex()
    stored = f"pbkdf2${iters}${salt}${digest}"
    assert admin_auth.verify_password(stored, "hunter2") is True
    assert admin_auth.verify_password(stored, "nope") is False


def test_verify_sha256_hash():
    salt = "s4lt"
    digest = hashlib.sha256(f"{salt}hunter2".encode()).hexdigest()
    stored = f"sha256${salt}${digest}"
    assert admin_auth.verify_password(stored, "hunter2") is True
    assert admin_auth.verify_password(stored, "nope") is False


def test_verify_malformed_hash_is_false():
    assert admin_auth.verify_password("pbkdf2$bad", "x") is False
    assert admin_auth.verify_password("sha256$onlysalt", "x") is False


# --------------------------------------------------------------------------- #
# 管理员失败节流
# --------------------------------------------------------------------------- #
def test_admin_lock_after_max_failures():
    client = FakeRedis()
    cfg = AdminAuthConfig(max_fails=3, lock_seconds=300)
    vh = "admin-vh"
    assert admin_auth.is_locked(client, vh, cfg) is False
    assert admin_auth.register_failure(client, vh, cfg) is False  # 1
    assert admin_auth.register_failure(client, vh, cfg) is False  # 2
    assert admin_auth.register_failure(client, vh, cfg) is True   # 3 → 锁定
    assert admin_auth.is_locked(client, vh, cfg) is True


def test_admin_clear_failures_unlocks():
    client = FakeRedis()
    cfg = AdminAuthConfig(max_fails=2, lock_seconds=300)
    vh = "admin-vh-2"
    admin_auth.register_failure(client, vh, cfg)
    admin_auth.register_failure(client, vh, cfg)
    assert admin_auth.is_locked(client, vh, cfg) is True
    admin_auth.clear_failures(client, vh)
    assert admin_auth.is_locked(client, vh, cfg) is False


def test_admin_lock_isolated_per_visitor():
    client = FakeRedis()
    cfg = AdminAuthConfig(max_fails=1, lock_seconds=300)
    admin_auth.register_failure(client, "vh-x", cfg)
    assert admin_auth.is_locked(client, "vh-x", cfg) is True
    assert admin_auth.is_locked(client, "vh-y", cfg) is False


def test_admin_lock_fail_open_when_redis_down():
    cfg = AdminAuthConfig(max_fails=1, lock_seconds=300)
    assert admin_auth.is_locked(DisabledRedis(), "vh", cfg) is False
    assert admin_auth.register_failure(DisabledRedis(), "vh", cfg) is False
    assert admin_auth.is_locked(BrokenRedis(), "vh", cfg) is False
