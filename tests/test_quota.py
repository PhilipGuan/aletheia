"""配额 / 邀请码单测（离线；用内存 Fake 模拟 Upstash Redis）。

覆盖 PRD_V2 §13 的关键验收点：
- 免费 3 次/日、第 4 次拦截；
- 跨日自动重置（日期做 key 前缀）；
- 邀请码解锁 20 次/日；
- IP 优先、不可得时降级为会话；
- Redis 未配置 / 报错 → fail-open 且标记 degraded；
- 全局每日熔断；
- 邀请码的校验 / 新增 / 吊销 / 列出。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core import quota
from core.config import QuotaConfig
from core.redis_client import RedisError


# --------------------------------------------------------------------------- #
# 测试替身
# --------------------------------------------------------------------------- #
class FakeRedis:
    """满足 core.quota 所需接口的内存版客户端。"""

    def __init__(self) -> None:
        self.store: dict[str, int] = {}
        self.sets: dict[str, set[str]] = {}

    @property
    def enabled(self) -> bool:
        return True

    def get_int(self, key: str) -> int:
        return int(self.store.get(key, 0))

    def incr_with_ttl(self, key: str, ttl_seconds: int) -> int:
        self.store[key] = self.store.get(key, 0) + 1
        return self.store[key]

    def sadd(self, key: str, *members: str) -> int:
        bucket = self.sets.setdefault(key, set())
        before = len(bucket)
        bucket.update(members)
        return len(bucket) - before

    def sismember(self, key: str, member: str) -> bool:
        return member in self.sets.get(key, set())

    def srem(self, key: str, *members: str) -> int:
        bucket = self.sets.setdefault(key, set())
        before = len(bucket)
        bucket.difference_update(members)
        return before - len(bucket)

    def smembers(self, key: str) -> list[str]:
        return list(self.sets.get(key, set()))


class BrokenRedis(FakeRedis):
    """所有读操作抛 RedisError，模拟网络故障。"""

    def get_int(self, key: str) -> int:
        raise RedisError("boom")

    def incr_with_ttl(self, key: str, ttl_seconds: int) -> int:
        raise RedisError("boom")

    def sismember(self, key: str, member: str) -> bool:
        raise RedisError("boom")


class DisabledRedis(FakeRedis):
    """未配置 Upstash 的客户端（enabled=False）。"""

    @property
    def enabled(self) -> bool:
        return False


CFG = QuotaConfig()
SEEDS = ["Father01", "Father02", "Father03"]


# --------------------------------------------------------------------------- #
# 日期与键
# --------------------------------------------------------------------------- #
def test_today_str_uses_china_timezone():
    # 2026-12-03 23:30 UTC == 2026-12-04 07:30 北京时间 → 应算出次日
    utc_moment = datetime(2026, 12, 3, 23, 30, tzinfo=timezone.utc)
    assert quota.today_str(utc_moment) == "20261204"


def test_keys_shape():
    assert quota.daily_key("abcd", "20261203") == "alet:q:abcd:20261203"
    assert quota.global_key("20261203") == "alet:g:20261203"


# --------------------------------------------------------------------------- #
# 访客标识
# --------------------------------------------------------------------------- #
def test_visitor_key_prefers_ip_over_session():
    by_ip = quota.visitor_key("1.2.3.4", "sess-x", "salt")
    by_ip_other_session = quota.visitor_key("1.2.3.4", "sess-y", "salt")
    assert by_ip == by_ip_other_session  # 同一 IP 不同会话 → 同一 key
    assert by_ip != quota.visitor_key(None, "sess-x", "salt")


def test_visitor_key_falls_back_to_session_when_no_ip():
    a = quota.visitor_key(None, "sess-1", "salt")
    b = quota.visitor_key(None, "sess-1", "salt")
    c = quota.visitor_key(None, "sess-2", "salt")
    assert a == b
    assert a != c


def test_hash_visitor_is_salted_and_truncated():
    h = quota.hash_visitor("1.2.3.4", "salt")
    assert len(h) == 16
    assert h != quota.hash_visitor("1.2.3.4", "other-salt")


def test_resolve_client_ip_prefers_xff_last_hop():
    # Q8=B：XFF 前若干跳可被伪造，只取可信平台代理追加的**最后一跳**。
    headers = {"X-Forwarded-For": "9.9.9.9, 10.0.0.1"}
    assert quota.resolve_client_ip(headers, "10.0.0.2") == "10.0.0.1"
    assert quota.resolve_client_ip({}, "10.0.0.1") == "10.0.0.1"
    assert quota.resolve_client_ip({}, None) is None


# --------------------------------------------------------------------------- #
# 免费额度：3 次/日，第 4 次拦截
# --------------------------------------------------------------------------- #
def test_free_quota_allows_three_then_blocks():
    client = FakeRedis()
    day = "20261203"
    for _ in range(3):
        assert quota.decide(client, "vk", day, False, CFG).allowed is True
        quota.register_use(client, "vk", day, CFG)
    decision = quota.decide(client, "vk", day, False, CFG)
    assert decision.allowed is False
    assert decision.reason == "quota"
    assert decision.used == 3
    assert decision.cap == CFG.free_daily


def test_register_use_returns_running_count():
    client = FakeRedis()
    assert quota.register_use(client, "vk", "20261203", CFG) == 1
    assert quota.register_use(client, "vk", "20261203", CFG) == 2


# --------------------------------------------------------------------------- #
# 跨日自动重置
# --------------------------------------------------------------------------- #
def test_quota_resets_on_new_day():
    client = FakeRedis()
    for _ in range(3):
        quota.register_use(client, "vk", "20261203", CFG)
    assert quota.decide(client, "vk", "20261203", False, CFG).allowed is False
    # 次日新键 = 0
    assert quota.decide(client, "vk", "20261204", False, CFG).allowed is True


# --------------------------------------------------------------------------- #
# 邀请码解锁更高额度
# --------------------------------------------------------------------------- #
def test_invite_raises_cap_to_twenty():
    client = FakeRedis()
    day = "20261203"
    # 已用 3 次（免费额度耗尽）
    for _ in range(3):
        quota.register_use(client, "vk", day, CFG)
    assert quota.decide(client, "vk", day, False, CFG).allowed is False
    # 解锁后 cap=20，仍可继续
    decision = quota.decide(client, "vk", day, True, CFG)
    assert decision.allowed is True
    assert decision.cap == CFG.invite_daily


# --------------------------------------------------------------------------- #
# 全局熔断
# --------------------------------------------------------------------------- #
def test_global_circuit_breaker():
    client = FakeRedis()
    day = "20261203"
    client.store[quota.global_key(day)] = CFG.global_daily_max
    decision = quota.decide(client, "vk", day, False, CFG)
    assert decision.allowed is False
    assert decision.reason == "global"


def test_global_counter_increments_on_use():
    client = FakeRedis()
    day = "20261203"
    quota.register_use(client, "vk", day, CFG)
    assert client.get_int(quota.global_key(day)) == 1


# --------------------------------------------------------------------------- #
# 降级 / fail-open
# --------------------------------------------------------------------------- #
def test_disabled_redis_fails_open_and_degraded():
    decision = quota.decide(DisabledRedis(), "vk", "20261203", False, CFG)
    assert decision.allowed is True
    assert decision.degraded is True


def test_broken_redis_fails_open_and_degraded():
    decision = quota.decide(BrokenRedis(), "vk", "20261203", False, CFG)
    assert decision.allowed is True
    assert decision.degraded is True


def test_register_use_returns_none_when_disabled():
    assert quota.register_use(DisabledRedis(), "vk", "20261203", CFG) is None
    assert quota.register_use(BrokenRedis(), "vk", "20261203", CFG) is None


# --------------------------------------------------------------------------- #
# 邀请码
# --------------------------------------------------------------------------- #
def test_validate_seed_code_always_works():
    assert quota.validate_invite(DisabledRedis(), "Father01", SEEDS) is True


def test_validate_redis_code():
    client = FakeRedis()
    quota.add_invites(client, ["ALET-AAAA-BBBB"])
    assert quota.validate_invite(client, "ALET-AAAA-BBBB", SEEDS) is True


def test_validate_rejects_unknown_and_empty():
    client = FakeRedis()
    assert quota.validate_invite(client, "nope", SEEDS) is False
    assert quota.validate_invite(client, "   ", SEEDS) is False
    assert quota.validate_invite(BrokenRedis(), "nope", SEEDS) is False


def test_validate_strips_whitespace():
    client = FakeRedis()
    quota.add_invites(client, ["ALET-AAAA-BBBB"])
    assert quota.validate_invite(client, "  ALET-AAAA-BBBB  ", SEEDS) is True


def test_list_invites_merges_seeds_and_redis():
    client = FakeRedis()
    quota.add_invites(client, ["ALET-AAAA-BBBB"])
    codes = quota.list_invites(client, SEEDS)
    assert set(SEEDS).issubset(set(codes))
    assert "ALET-AAAA-BBBB" in codes


def test_revoke_removes_code():
    client = FakeRedis()
    quota.add_invites(client, ["ALET-AAAA-BBBB"])
    quota.revoke_invites(client, ["ALET-AAAA-BBBB"])
    assert quota.validate_invite(client, "ALET-AAAA-BBBB", SEEDS) is False


def test_generate_code_shape():
    code = quota.generate_code()
    assert code.startswith("ALET-")
    assert len(code) == len("ALET-XXXX-XXXX")
    assert code != quota.generate_code()


@pytest.mark.parametrize("seed", SEEDS)
def test_ensure_seed_invites_is_idempotent(seed):
    client = FakeRedis()
    quota.ensure_seed_invites(client, SEEDS)
    quota.ensure_seed_invites(client, SEEDS)
    assert seed in client.smembers(quota.INVITES_SET)
