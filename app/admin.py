"""Corleone — 管理员页（V2）：邀请码的生成 / 列出 / 吊销。

访问方式（PRD_V2 §5.6，双重保护）：
1. URL 带 ``?admin=1``（普通用户看不到入口）；
2. 输入 ``ALETHEIA_ADMIN_PASSWORD``（来自 secrets / 环境变量）解锁。

启动：主入口 ``streamlit_app.py`` 检测到 ``?admin=1`` 时调用 ``render_admin(client)``。
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import streamlit as st

# 允许以 `admin` 直接 import 时也能找到项目内的 core
_APP_DIR = Path(__file__).resolve().parent
_ROOT = _APP_DIR.parent
for _p in (str(_APP_DIR), str(_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from core import admin_auth, quota  # noqa: E402
from core.config import (  # noqa: E402
    AdminAuthConfig,
    get_admin_password,
    get_ip_salt,
    get_seed_invites,
)
from core.redis_client import RedisClient  # noqa: E402

CSS = """
<style>
.block-container { padding-top: 2.2rem; max-width: 780px; }
.admin-title { font-size: 1.4rem; font-weight: 700; color: #2f4256; }
.admin-sub { color: #6b7a8d; font-size: 0.9rem; margin-bottom: 1rem; }
.admin-warn { color: #a15c1f; font-size: 0.85rem; }
code { font-size: 0.85rem; }
</style>
"""


def _admin_vh() -> str:
    """管理员访客标识（用于失败计数隔离，不落明文 IP）。"""
    headers: dict[str, str] = {}
    ip = None
    try:
        headers = dict(st.context.headers)
    except Exception:
        headers = {}
    try:
        ip = st.context.ip_address
    except Exception:
        ip = None
    if "admin_visitor_id" not in st.session_state:
        st.session_state.admin_visitor_id = uuid.uuid4().hex
    return quota.visitor_key(
        quota.resolve_client_ip(headers, ip),
        st.session_state.admin_visitor_id,
        get_ip_salt(),
    )


def _gate(client: RedisClient) -> bool:
    """口令门禁（Q13=A）：常数时间比较 + 连续失败临时锁定。"""
    if st.session_state.get("admin_unlocked"):
        return True

    password = get_admin_password()
    if not password:
        st.error("未配置 ALETHEIA_ADMIN_PASSWORD，管理员页不可用。")
        return False

    cfg = AdminAuthConfig.from_env()
    vh = _admin_vh()
    lock_minutes = max(1, cfg.lock_seconds // 60)

    if admin_auth.is_locked(client, vh, cfg):
        st.error(f"口令尝试过于频繁，已临时锁定，请约 {lock_minutes} 分钟后再试。")
        return False

    st.markdown("<div class='admin-sub'>请输入管理员口令解锁。</div>", unsafe_allow_html=True)
    with st.form("admin_login"):
        pwd = st.text_input("管理员口令", type="password", label_visibility="collapsed")
        submitted = st.form_submit_button("解锁")
    if submitted:
        if admin_auth.verify_password(password, pwd):
            admin_auth.clear_failures(client, vh)
            st.session_state.admin_unlocked = True
            st.rerun()
        elif admin_auth.register_failure(client, vh, cfg):
            st.error(f"口令错误次数过多，已临时锁定，请约 {lock_minutes} 分钟后再试。")
        else:
            st.error("口令错误。")
    return False


def render_admin(client: RedisClient) -> None:
    """管理员页入口。"""
    st.set_page_config(page_title="Corleone · Admin", page_icon="🔑", layout="centered")
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown("<div class='admin-title'>Corleone · 邀请码管理</div>", unsafe_allow_html=True)

    if not _gate(client):
        return

    if not client.enabled:
        st.warning(
            "未配置 Upstash Redis：可生成/查看种子码，但新增与吊销无法持久化。"
        )

    seed_codes = get_seed_invites()

    # --- 生成 ---
    st.subheader("生成邀请码")
    c1, c2 = st.columns([1, 2])
    with c1:
        count = st.number_input("数量", min_value=1, max_value=50, value=1, step=1)
    with c2:
        st.write("")
        st.caption("形如 ALET-3F9C-71B2；生成后请自行分发。")
    if st.button("生成", type="primary"):
        codes = [quota.generate_code() for _ in range(int(count))]
        if client.enabled:
            quota.add_invites(client, codes)
            st.success("已生成并写入：")
        else:
            st.warning("Redis 未配置，以下邀请码**仅本次显示**，未持久化：")
        st.code("\n".join(codes), language="text")

    st.divider()

    # --- 列出 ---
    st.subheader("现有邀请码")
    codes = quota.list_invites(client, seed_codes)
    seeds = set(seed_codes)
    if not codes:
        st.info("暂无邀请码。")
    else:
        rows = [
            {"邀请码": c, "来源": "种子码" if c in seeds else "Redis"} for c in codes
        ]
        st.dataframe(rows, use_container_width=True, hide_index=True)
        st.caption(f"共 {len(codes)} 个（种子码为只读兜底，吊销仅对 Redis 中生效）。")

    st.divider()

    # --- 吊销 ---
    st.subheader("吊销邀请码")
    revoke_in = st.text_input("输入要吊销的邀请码（逗号分隔）", key="admin_revoke")
    if st.button("吊销"):
        targets = [c.strip() for c in revoke_in.replace("\n", ",").split(",") if c.strip()]
        if not targets:
            st.error("请输入至少一个邀请码。")
        else:
            protected = [c for c in targets if c in seeds]
            removable = [c for c in targets if c not in seeds]
            if removable and client.enabled:
                quota.revoke_invites(client, removable)
            if protected:
                st.warning(f"以下为种子码，未吊销（如需移除请改 ALETHEIA_SEED_INVITES）：{', '.join(protected)}")
            if removable:
                st.success(f"已吊销：{', '.join(removable)}")

    st.divider()
    if st.button("锁定管理页"):
        st.session_state.admin_unlocked = False
        st.rerun()
