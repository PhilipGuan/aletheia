"""Upstash Redis（HTTP REST）轻封装。

选型理由（PRD_V2 §5.1）：REST 接口无需长连接，最契合 Streamlit Cloud 这类
短生命周期、无状态、可能多副本的运行环境。

用法::

    client = get_redis_client()
    if client.enabled:
        n = client.incr_with_ttl("alet:q:abcd:20261203", 172800)

设计原则：
- **只做薄的命令转发**，业务判定放在 ``core/quota.py``；
- URL/Token 缺失时构造出 ``enabled=False`` 的客户端，调用方据此**降级**；
- 任何网络/协议错误抛 ``RedisError``，由调用方决定 fail-open / fail-closed。
"""

from __future__ import annotations

import json
from typing import Any

import requests

from .config import get_upstash_settings


class RedisError(RuntimeError):
    """Redis（Upstash REST）调用失败。"""


class RedisClient:
    """极简 Upstash REST 客户端。"""

    def __init__(self, url: str, token: str, timeout: float = 5.0) -> None:
        self._url = (url or "").rstrip("/")
        self._token = token or ""
        self._timeout = timeout

    @property
    def enabled(self) -> bool:
        """URL 与 Token 均已配置时才可用。"""
        return bool(self._url and self._token)

    # ------------------------------------------------------------------ #
    # 底层
    # ------------------------------------------------------------------ #
    def _post(self, path: str, payload: Any) -> Any:
        if not self.enabled:
            raise RedisError("Upstash 未配置（缺 URL 或 Token）")
        try:
            resp = requests.post(
                f"{self._url}{path}",
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Content-Type": "application/json",
                },
                data=json.dumps(payload),
                timeout=self._timeout,
            )
        except requests.RequestException as exc:  # 网络层失败
            raise RedisError(f"Upstash 请求失败：{type(exc).__name__}") from exc

        if resp.status_code >= 400:
            raise RedisError(f"Upstash HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise RedisError("Upstash 返回非 JSON") from exc
        if isinstance(data, dict) and data.get("error"):
            raise RedisError(f"Upstash error: {data['error']}")
        return data

    def command(self, *args: str) -> Any:
        """执行单条命令，返回 ``result``。"""
        data = self._post("", list(args))
        return data.get("result")

    def pipeline(self, *commands: list[str]) -> list[Any]:
        """一次 HTTP 提交多条命令，返回各命令的 ``result`` 列表。"""
        data = self._post("/pipeline", [list(c) for c in commands])
        if not isinstance(data, list):
            raise RedisError("Upstash pipeline 返回格式异常")
        results: list[Any] = []
        for item in data:
            if isinstance(item, dict) and item.get("error"):
                raise RedisError(f"Upstash pipeline error: {item['error']}")
            results.append(item.get("result") if isinstance(item, dict) else None)
        return results

    # ------------------------------------------------------------------ #
    # 业务快捷方法
    # ------------------------------------------------------------------ #
    def get_int(self, key: str) -> int:
        value = self.command("GET", key)
        if value is None:
            return 0
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    def incr_with_ttl(self, key: str, ttl_seconds: int) -> int:
        """INCR 并设置 TTL（一次 pipeline）；返回自增后的值。"""
        incr, _ = self.pipeline(["INCR", key], ["EXPIRE", key, str(ttl_seconds)])
        try:
            return int(incr)
        except (TypeError, ValueError):
            return 0

    def set_if_absent(self, key: str, ttl_seconds: int, value: str = "1") -> bool:
        """``SET key value NX EX ttl``：键不存在并设置成功返回 True，键已存在返回 False。"""
        result = self.command("SET", key, value, "NX", "EX", str(ttl_seconds))
        return result is not None

    def sadd(self, key: str, *members: str) -> int:
        if not members:
            return 0
        return int(self.command("SADD", key, *members) or 0)

    def sismember(self, key: str, member: str) -> bool:
        return bool(self.command("SISMEMBER", key, member))

    def srem(self, key: str, *members: str) -> int:
        if not members:
            return 0
        return int(self.command("SREM", key, *members) or 0)

    def smembers(self, key: str) -> list[str]:
        value = self.command("SMEMBERS", key)
        return [str(v) for v in value] if isinstance(value, list) else []


def get_redis_client(timeout: float = 5.0) -> RedisClient:
    """按配置构造客户端；未配置时返回 ``enabled=False`` 的实例。"""
    url, token = get_upstash_settings()
    return RedisClient(url, token, timeout=timeout)
