"""Corleone — Streamlit 前端（V2 公网版）。

在 V1 基础上叠加 PRD_V2 的增量：
- 空状态：双语**示例卡**（点击即发送）+ 引导语；
- **人格具象化**：空对话时渲染 Hero 开场大图 + 开场白，首次交互后「飞」入顶栏角落成小像；
- **按分支的轻量人格化配色**（忏悔=冷灰蓝 / 自豪=暖金）；
- 右上角"语言切换"下方：**不显眼的邀请码入口**；
- **每日配额门禁**：达上限后先完成最后一轮交互，再提示输入邀请码；
- 页脚：**双语免责声明 + 危机求助资源**。

素材替换：把新图放入 assets/persona/，命名为 hero / portrait（扩展名不限），
同名覆盖即可，无需改代码。

启动：
    streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import asyncio
import base64
import concurrent.futures
import json
import logging
import sys
import time
import uuid
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

# 让 app 能 import 项目内的 core / openai_agents，也能 import 同目录的 admin
_APP_DIR = Path(__file__).resolve().parent
_ROOT = _APP_DIR.parent
for _p in (str(_APP_DIR), str(_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from core import quota  # noqa: E402
from core.config import (  # noqa: E402
    QuotaConfig,
    get_ip_salt,
    get_seed_invites,
    register_secrets,
)
from core.redis_client import get_redis_client  # noqa: E402
from openai_agents.orchestrator import run_pipeline  # noqa: E402

logger = logging.getLogger("aletheia")

# --------------------------------------------------------------------------- #
# UI 文案（仅界面标签；模型输出语言由传入的 lang 决定）
# --------------------------------------------------------------------------- #
UI: dict[str, dict[str, str]] = {
    "en": {
        "title": "Corleone",
        "subtitle": "A truth-first counselor. Tell it what you did — or what you pulled off.",
        "tagline": "Sit. Tell me what you did.",
        "placeholder": "Write what weighs on you, or what you just pulled off…",
        "toggle": "中文",
        "thinking": "Reading you…",
        "details": "What I read in your message",
        "family": "Family",
        "sub_emotions": "Sub-emotions",
        "confession": "Confession",
        "pride": "Pride",
        "intensity": "Intensity",
        "confidence": "Confidence",
        "evidence": "Evidence",
        "rationale": "Why",
        "error": "Something went wrong. Please try again.",
        # --- V2 ---
        "examples_title": "Try one of these:",
        "empty_hint": "Just write it down—no judgment here, only clarity.",
        "invite_title": "Have an invite code?",
        "invite_placeholder": "Enter invite code",
        "invite_submit": "Unlock",
        "invite_ok": "Unlocked—thank you.",
        "invite_bad": "Invalid or expired code.",
        "unlocked_badge": "Unlocked · 20/day",
        "limit_free": "You've used today's free quota. It resets at midnight (UTC+8); enter an invite code to continue.",
        "limit_invited": "You've used today's quota. It resets at midnight (UTC+8).",
        "limit_global": "The service has reached today's capacity. Please try again tomorrow.",
        "rate_minute": "Easy there — you're going a bit fast. Take a breath, then carry on.",
        "rate_global": "It's busy here right now — give it a moment, then try again.",
        "too_long": "That's a bit long — trim it to under 2000 characters and let's talk.",
        "footer": (
            "Corleone offers reflective conversation only—not psychological, "
            "medical, or legal advice. If you are in crisis, please contact your "
            "local emergency services or a crisis hotline immediately."
        ),
    },
    "zh": {
        "title": "Corleone",
        "subtitle": "一位以真相为先的谘议者。写下你的懊悔，或你的得意。",
        "tagline": "坐下。说出你的心里事。",
        "placeholder": "写下让你耿耿于怀的事，或你刚刚做成的事……",
        "toggle": "ENG",
        "thinking": "正在读你……",
        "details": "我从你的话里读到的",
        "family": "情绪家族",
        "sub_emotions": "子情绪",
        "confession": "忏悔",
        "pride": "自豪",
        "intensity": "强度",
        "confidence": "置信度",
        "evidence": "原文依据",
        "rationale": "判断理由",
        "error": "出了点问题，请稍后再试。",
        # --- V2 ---
        "examples_title": "试试这些：",
        "empty_hint": "写下来就好——这里不评判对错，只帮你看清它。",
        "invite_title": "有邀请码？",
        "invite_placeholder": "输入邀请码",
        "invite_submit": "解锁",
        "invite_ok": "已解锁，感谢支持。",
        "invite_bad": "邀请码无效或已失效。",
        "unlocked_badge": "已解锁 · 20次/日",
        "limit_free": "今日免费额度已用完，明日 00:00（UTC+8）恢复；有邀请码可继续。",
        "limit_invited": "已用完今日额度，明日 00:00（UTC+8）恢复。",
        "limit_global": "今日服务已满，请明日再试。",
        "rate_minute": "你发得有点快，缓一缓，咱接着聊～",
        "rate_global": "此刻人有点多，稍等片刻再继续～",
        "too_long": "太长啦，精简到 2000 字以内，我们再聊～",
        "footer": (
            "Corleone 提供的是反思性对话，不构成心理、医疗或法律建议。"
            "如你正处于危机中，请立即联系当地紧急服务或心理援助热线。"
        ),
    },
}

# 示例卡：(branch, zh, en)
EXAMPLES: list[tuple[str, str, str]] = [
    ("confession", "最近又忍不住暴饮暴食了", "I've been binge-eating again lately."),
    ("confession", "没有按时锻炼", "I keep skipping my workouts."),
    ("confession", "没有每天固定足够多的时间学习", "I haven't been putting in enough study time each day."),
    ("pride", "我坚持了三个月终于有了结果", "I stuck with it for three months and it finally paid off."),
    ("pride", "我在压力下守住了底线", "I held my line under pressure."),
    ("pride", "我修好了别人都放弃的东西", "I fixed something everyone else had given up on."),
]

# 头像必须是 emoji / 图片路径（"◇" 这类几何符号会被当成图片路径而报错）
ASSISTANT_AVATAR = "⚖️"
USER_AVATAR = "🧭"


# --------------------------------------------------------------------------- #
# 人格具象化素材
# 替换方式：把新图放进 assets/persona/，命名为 hero / portrait（扩展名不限），
# 同名覆盖即可，无需改代码。缺失时优雅降级（不显示，不崩页）。
# --------------------------------------------------------------------------- #
_ASSETS_DIR = _ROOT / "assets" / "persona"
_IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp")
_IMG_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def find_asset(name: str) -> Path | None:
    """按扩展名优先级查找素材；缺失则返回 None。"""
    for ext in _IMG_EXTS:
        p = _ASSETS_DIR / f"{name}{ext}"
        if p.is_file():
            return p
    return None


@st.cache_data(show_spinner=False)
def _asset_data_uri(path_str: str) -> str:
    """把本地图片读成 base64 data URI，便于在自定义 HTML/CSS 中内联显示。"""
    p = Path(path_str)
    mime = _IMG_MIME.get(p.suffix.lower(), "image/png")
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"


def hero_html(fly: bool, t: dict[str, str]) -> str:
    """Hero 开场大图（fly=True 时附加渐隐类，作为 JS 失败时的兜底）。"""
    p = find_asset("hero")
    if p is None:
        return ""
    cls = "alet-hero fade-out" if fly else "alet-hero"
    return (
        f"<div class='{cls}' id='alet-hero'>"
        f"<div class='alet-hero-band'>"
        f"<img id='alet-hero-img' class='alet-hero-img' src='{_asset_data_uri(str(p))}' alt=''>"
        f"</div>"
        f"<div class='alet-tagline'>{t['tagline']}</div>"
        f"</div>"
    )


def thumb_html(show: bool) -> str:
    """顶栏角落小像（收起后的常驻人格锚点）。"""
    p = find_asset("portrait")
    if p is None:
        return ""
    cls = "alet-thumb on" if show else "alet-thumb"
    return (
        f"<div class='{cls}' id='alet-thumb'>"
        f"<img src='{_asset_data_uri(str(p))}' alt=''>"
        f"</div>"
    )


# 收起动画：把 Hero 大图克隆后"飞"到角落小像的位置（真·形变）。
# 与项目既有的"自动滚到底"脚本同法——经 window.parent 操作主文档。
_FLY_JS = """
<script>
(function () {
  function go() {
    try {
      var win = window.parent, doc = win.document;
      var hero = doc.getElementById('alet-hero');
      var heroImg = doc.getElementById('alet-hero-img');
      var thumb = doc.getElementById('alet-thumb');
      if (!hero || !heroImg || !thumb) return;
      var first = heroImg.getBoundingClientRect();
      var last = thumb.getBoundingClientRect();
      var clone = heroImg.cloneNode(true);
      clone.removeAttribute('id');
      clone.className = 'alet-flyer';
      clone.style.left = first.left + 'px';
      clone.style.top = first.top + 'px';
      clone.style.width = first.width + 'px';
      clone.style.height = first.height + 'px';
      doc.body.appendChild(clone);
      thumb.classList.add('on');
      requestAnimationFrame(function () {
        requestAnimationFrame(function () {
          clone.style.left = last.left + 'px';
          clone.style.top = last.top + 'px';
          clone.style.width = last.width + 'px';
          clone.style.height = last.height + 'px';
          clone.style.borderRadius = '50%';
        });
      });
      setTimeout(function () { if (clone.parentNode) clone.remove(); }, 900);
      setTimeout(function () { hero.style.display = 'none'; }, 850);
    } catch (e) {}
  }
  if (document.readyState === 'complete') go();
  else window.addEventListener('load', go);
})();
</script>
"""


def _inject_fly() -> None:
    """注入收起动画脚本。"""
    components.html(_FLY_JS, height=0, width=0)


def _inject_keep_top() -> None:
    """空对话首屏：把主滚动容器钉在顶部。

    规避 Streamlit 的已知问题——底部 chat_input + 空对话时，页面加载会自动
    滚到底部（上游 PR #16980 修复，但 1.67.0 尚未包含）。空对话首屏应停在
    顶部的 Hero 大图，因此这里在加载后短暂把滚动容器拉回顶部。
    """
    components.html(
        """
        <script>
        (function () {
          try {
            var d = window.parent.document;
            var m = d.querySelector('[data-testid="stAppScrollToBottomContainer"]')
                 || d.querySelector('[data-testid="stMain"]');
            if (!m) return;
            var prev = m.style.scrollBehavior;
            m.style.scrollBehavior = 'auto';
            var done = false;
            function stop() {
              if (done) return;
              done = true;
              clearInterval(iv);
              m.style.scrollBehavior = prev;
              ['wheel', 'touchstart', 'keydown', 'pointerdown'].forEach(function (ev) {
                d.removeEventListener(ev, stop, true);
              });
            }
            // 暴露给发送后的定位脚本：发送新问题时它与"钉住顶部"互斥，需立即放手
            try { window.parent.__aletStopKeepTop = stop; } catch (e) {}
            // 用户一旦主动交互（滚动/按键/触摸），立刻放手，不与其抢滚动
            ['wheel', 'touchstart', 'keydown', 'pointerdown'].forEach(function (ev) {
              d.addEventListener(ev, stop, true);
            });
            var n = 0;
            var iv = setInterval(function () {
              m.scrollTop = 0;
              if (++n > 60) stop();  // 约 3 秒后兜底停止
            }, 50);
          } catch (e) {}
        })();
        </script>
        """,
        height=0,
        width=0,
    )


_SCROLL_TPL = """
<script>
(function () {
  try {
    var mode = __MODE__;
    var win = window.parent, d = win.document;
    // 若首屏"钉住顶部"仍在运行，先让它放手，避免与本次定位互相抢滚动
    if (win.__aletStopKeepTop) { try { win.__aletStopKeepTop(); } catch (e) {} }

    function headerBottom() {
      var h = d.querySelector('header[data-testid="stHeader"]');
      return h ? h.getBoundingClientRect().bottom : 60;
    }
    // 靠上但不贴顶：顶栏之下，约 12% 视口高度处
    function targetTop() {
      return Math.max(headerBottom() + 8, win.innerHeight * 0.12);
    }
    function inputReserve() {
      var b = d.querySelector('[data-testid="stBottom"]')
           || d.querySelector('[data-testid="stChatInput"]');
      return b ? b.getBoundingClientRect().height : 96;
    }
    function scrollerOf(el) {
      var p = el;
      while (p && p !== d.body && p !== d.documentElement) {
        var s = win.getComputedStyle(p);
        if (/(auto|scroll|overlay)/.test(s.overflowY) && p.scrollHeight > p.clientHeight + 1) return p;
        p = p.parentElement;
      }
      return null;  // 退回 window 滚动
    }
    function scrollTo(el, top) {
      if (!el) return;
      var delta = el.getBoundingClientRect().top - top;
      if (!delta) return;
      var sc = scrollerOf(el);
      if (sc) sc.scrollTop += delta; else win.scrollBy(0, delta);
    }
    function lastAnswer() {
      var ms = d.querySelectorAll('[data-testid="stChatMessage"]');
      return ms.length ? ms[ms.length - 1] : null;
    }

    if (mode === 'question') {
      var tries = 0;
      (function find() {
        var a = d.getElementById('alet-q-anchor');
        if (!a && ++tries < 40) return void setTimeout(find, 50);
        if (!a) return;
        var holder = a.closest('[data-testid="stElementContainer"]') || a.parentElement || a;
        var nxt = holder.nextElementSibling || holder;
        // 优先取容器内的对话气泡本体，避免容器内边距带来的偏差
        var q = (nxt.matches && nxt.matches('[data-testid="stChatMessage"]')) ? nxt
              : ((nxt.querySelector && nxt.querySelector('[data-testid="stChatMessage"]')) || nxt);
        scrollTo(q, targetTop());  // 把刚发出的这条问题放到视口靠上位置
        // 答案渲染后轻滚一次：仅当首行被底部输入框遮住时，最小幅度上移
        setTimeout(function () {
          var ans = lastAnswer();
          if (!ans) return;
          var visibleBottom = win.innerHeight - inputReserve() - 12;
          if (ans.getBoundingClientRect().top > visibleBottom) {
            scrollTo(ans, win.innerHeight * 0.5);
          }
        }, 500);
      })();
    } else {
      var alerts = d.querySelectorAll('[data-testid="stAlert"]');
      var t = alerts.length ? alerts[alerts.length - 1] : lastAnswer();
      scrollTo(t, targetTop());
    }
  } catch (e) {}
})();
</script>
"""


def _inject_scroll(mode: str) -> None:
    """发送问题 / 出现系统提示后，柔和地把目标元素滚到视口靠上位置。

    - ``mode="question"``：定位到刚发出的用户问题（由 ``#alet-q-anchor`` 标记），
      并在答案渲染后轻滚一次，确保答案首行不被底部固定输入框遮住；
    - ``mode="last"``：定位到最后一条系统提示（如免费额度耗尽）。

    每次发送都会触发，故追问同样保持"问题靠上、答案在下"的展示效果。
    """
    components.html(
        _SCROLL_TPL.replace("__MODE__", '"question"' if mode == "question" else '"last"'),
        height=0,
        width=0,
    )


# --------------------------------------------------------------------------- #
# 基础设施
# --------------------------------------------------------------------------- #
@st.cache_resource(show_spinner=False)
def _bootstrap():
    """一次性：注入平台 secrets、构造 Redis 客户端、写入种子邀请码。"""
    try:
        register_secrets(dict(st.secrets))
    except Exception:  # 无 secrets 文件（本地开发）时忽略
        pass
    client = get_redis_client()
    quota.ensure_seed_invites(client, get_seed_invites())
    return client


def run_async(coro):
    """在 Streamlit（同步）里安全执行协程。"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # 已有事件循环时，另开线程跑，避免 "coroutine already running"
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def resolve_visitor_key(salt: str) -> str:
    """解析访客标识（IP 优先，拿不到则用会话 UUID 降级）。"""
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
    if "visitor_id" not in st.session_state:
        st.session_state.visitor_id = uuid.uuid4().hex
    return quota.visitor_key(
        quota.resolve_client_ip(headers, ip), st.session_state.visitor_id, salt
    )


def render_emotion(emo: dict, t: dict[str, str]) -> None:
    """折叠区内容：情感识别结果（透明度）。"""
    st.markdown(f"**{t['family']}** · `{emo['primary_family']}`")
    subs = ", ".join(emo.get("sub_emotions") or []) or "—"
    st.markdown(f"**{t['sub_emotions']}** · {subs}")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(t["confession"], f"{emo['confession_score']:.2f}")
    c2.metric(t["pride"], f"{emo['pride_score']:.2f}")
    c3.metric(t["intensity"], f"{emo['intensity']:.2f}")
    c4.metric(t["confidence"], f"{emo['confidence']:.2f}")

    st.markdown(f"**{t['evidence']}** · “{emo['evidence']}”")
    st.markdown(f"**{t['rationale']}** · {emo['rationale']}")


def log_interaction(**fields) -> None:
    """结构化日志（不含用户原文）。"""
    logger.info(json.dumps({"app": "aletheia", **fields}, ensure_ascii=False))


# --------------------------------------------------------------------------- #
# 页面
# --------------------------------------------------------------------------- #
st.set_page_config(page_title="Corleone", page_icon="◇", layout="centered")

client = _bootstrap()

# 管理员页：仅 URL 带 ?admin=1 时进入（普通用户不可见）
if st.query_params.get("admin") == "1":
    from admin import render_admin  # noqa: PLC0415

    render_admin(client)
    st.stop()

# 低饱和度 + 蓝色切换按钮 + 分支配色
st.markdown(
    """
    <style>
    /* 顶部留白需盖过 Streamlit 顶栏（约 3.75rem / 60px，背景与页面同色但会盖住内容），
       否则顶栏会把「头像缩小版 + Corleone 名称」的顶部裁掉。 */
    .block-container { padding-top: 3.1rem; max-width: 780px; }
    /* 语言切换按钮：蓝色底 */
    .st-key-lang_toggle button {
        background-color: #2f5d8a;
        color: #ffffff;
        border: none;
        font-weight: 600;
    }
    .st-key-lang_toggle button:hover {
        background-color: #274d72;
        color: #ffffff;
    }
    /* 身份标签 pill（按分支着色） */
    .identity-pill {
        display: inline-block;
        padding: 0.12rem 0.6rem;
        border: 1px solid #cfd8e3;
        border-radius: 999px;
        color: #3f5872;
        font-size: 0.8rem;
        letter-spacing: 0.02em;
    }
    .identity-pill.confession { border-color: #7c93ad; color: #3f5872; }
    .identity-pill.pride { border-color: #d8c082; color: #8a6a1f; }
    .identity-pill.neutral { border-color: #cfd8e3; color: #6b7a8d; }
    /* 每条回复的轻量分支色标 */
    .accent { height: 3px; width: 56px; border-radius: 3px; margin: 0 0 0.5rem 0; }
    .accent.confession { background: #3f5872; }
    .accent.pride { background: #b8892b; }
    .accent.neutral { background: #c9d2dc; }
    /* 示例卡按钮的轻微分支配色 */
    .st-key-ex_c0 button, .st-key-ex_c1 button, .st-key-ex_c2 button {
        border-color: #7c93ad; color: #3f5872;
    }
    .st-key-ex_p0 button, .st-key-ex_p1 button, .st-key-ex_p2 button {
        border-color: #d8c082; color: #8a6a1f;
    }
    .examples-title { color: #6b7a8d; font-size: 0.85rem; margin: 0.2rem 0 0.4rem 0; }
    .empty-hint { color: #8a94a3; font-size: 0.9rem; margin: 0.1rem 0 1rem 0; }
    .footer-note {
        color: #8a94a3; font-size: 0.75rem; line-height: 1.5;
        margin-top: 0.5rem;
    }
    /* 解锁徽章 */
    .invite-badge {
        display: inline-block;
        margin-top: 0.3rem;
        padding: 0.12rem 0.55rem;
        background: #eaf5ea;
        border: 1px solid #8ec39a;
        color: #2f6b3a;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
    }
    /* 消息流内的紧凑邀请码框 */
    .inline-invite {
        margin-top: 0.4rem;
    }
    /* ---------- 人格具象化：Hero 大图 / 角落小像 / 收起动画 ---------- */
    .alet-head { display: flex; align-items: center; gap: .7rem; }
    .alet-headtext h2 { margin: 0; padding: 0; font-size: 1.6rem; font-weight: 700; }
    .alet-thumb {
        width: 44px; height: 44px; border-radius: 50%; overflow: hidden; flex: 0 0 44px;
        border: 1px solid #e2ddd6; background: #12100e;
        opacity: 0; transition: opacity .5s ease;
    }
    .alet-thumb.on { opacity: 1; }
    .alet-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
    .alet-hero { margin: 1.4rem 0 .2rem; }
    .alet-hero-band {
        background: radial-gradient(ellipse at 50% 42%, #1e1b17 0%, #12100e 68%);
        border-radius: 18px;
        padding: 1.1rem;
        display: flex; align-items: center; justify-content: center;
        -webkit-mask-image: linear-gradient(to bottom, transparent 0%, #000 14%, #000 86%, transparent 100%);
                mask-image: linear-gradient(to bottom, transparent 0%, #000 14%, #000 86%, transparent 100%);
    }
    .alet-hero-img {
        max-height: 340px; max-width: 100%; width: auto; display: block; border-radius: 10px;
    }
    .alet-tagline {
        text-align: center; margin-top: 1rem;
        font-family: Georgia, "Songti SC", "Noto Serif SC", serif;
        font-size: 1.35rem; letter-spacing: .03em; color: #3a3632;
    }
    /* JS 失败时的兜底：直接渐隐收起 */
    .alet-hero.fade-out { animation: aletHeroOut .8s ease .05s forwards; }
    @keyframes aletHeroOut {
        to { opacity: 0; max-height: 0; margin: 0; padding: 0; overflow: hidden; }
    }
    /* 飞行中的克隆（真·收起动画） */
    .alet-flyer {
        position: fixed; z-index: 9999; object-fit: cover; pointer-events: none;
        border-radius: 10px;
        transition: left .72s cubic-bezier(.6,.02,.2,1), top .72s cubic-bezier(.6,.02,.2,1),
                    width .72s cubic-bezier(.6,.02,.2,1), height .72s cubic-bezier(.6,.02,.2,1),
                    border-radius .72s cubic-bezier(.6,.02,.2,1);
    }
    @media (prefers-reduced-motion: reduce) {
        .alet-flyer { transition: none !important; }
    }
    /* 顶栏语言按钮：与标题顶部对齐（原先靠一行空行占位，手机上会出现大片留白） */
    .st-key-lang_toggle { margin-top: 0.5rem; }

    /* ================= 手机端（<=640px）适配 ================= */
    @media (max-width: 640px) {
        /* 0) 修复 iOS Safari 聚焦输入框时"自动放大整页"（导致横向滑动、内容被裁切）：
              当 input/textarea 字号 < 16px 时 Safari 会强制放大，这里统一提到 16px。 */
        input, textarea, select,
        [data-testid="stChatInputTextArea"],
        [data-testid="stTextInputField"] {
            font-size: 16px !important;
        }
        /* 1) 顶栏：标题与语言按钮保持同一行、不换行；按钮收窄到约两个字符宽，靠右上角 */
        [data-testid="stHorizontalBlock"]:has(.st-key-lang_toggle) {
            flex-wrap: nowrap !important;
            align-items: flex-start;
            gap: 0.35rem;
        }
        [data-testid="stHorizontalBlock"]:has(.st-key-lang_toggle) > [data-testid="stColumn"]:first-child {
            flex: 1 1 auto !important;
            width: auto !important;
            min-width: 0 !important;
        }
        [data-testid="stHorizontalBlock"]:has(.st-key-lang_toggle) > [data-testid="stColumn"]:last-child {
            flex: 0 0 auto !important;
            width: auto !important;
            min-width: 0 !important;
        }
        .st-key-lang_toggle { margin-top: 0.15rem; }
        .st-key-lang_toggle button {
            width: auto !important;
            min-width: 2.6rem !important;
            padding: 0.26rem 0.5rem !important;
            font-size: 0.78rem !important;
            line-height: 1.15 !important;
            border-radius: 8px !important;
        }
        /* 顶栏元素整体略收，给正文腾空间 */
        .alet-headtext h2 { font-size: 1.4rem; }
        .alet-head { gap: 0.5rem; }
        .alet-thumb { width: 34px; height: 34px; flex: 0 0 34px; }

        /* 2) Hero：整屏垂直居中；图片完整展示（等比缩放、不裁切）
           高度扣掉顶栏与底部输入条后，让「图 + 开场白」落在手机屏正中。 */
        .alet-hero {
            min-height: calc(100svh - 23.1rem);
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            margin: 0.2rem 0 0 0;
        }
        .alet-hero-band { width: 100%; }
        .alet-hero-img { max-height: 40svh; max-width: 86vw; }
        .alet-tagline { font-size: 1.15rem; margin-top: 0.9rem; }
    }

    /* 矮屏（如 iPhone SE 667px）进一步压缩：底部输入条更占位，避免与图片/开场白重叠 */
    @media (max-width: 640px) and (max-height: 760px) {
        .alet-hero { min-height: calc(100svh - 25.6rem); }
        .alet-hero-img { max-height: 30svh; }
        .alet-tagline { font-size: 1.05rem; margin-top: 0.7rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# 会话状态
for _k, _v in (
    ("lang", "en"),
    ("messages", []),
    ("invited", False),
    ("invite_highlight", False),
    ("hero_done", False),
):
    st.session_state.setdefault(_k, _v)

t = UI[st.session_state.lang]
cfg = QuotaConfig.from_env()
salt = get_ip_salt()
vk = resolve_visitor_key(salt)


def handle_invite(code: str) -> None:
    """校验邀请码；成功则本次会话解锁更高额度。"""
    if quota.validate_invite(client, code, get_seed_invites()):
        st.session_state.invited = True
        st.success(t["invite_ok"])
        st.rerun()
    else:
        st.error(t["invite_bad"])


# --------------------------------------------------------------------------- #
# 顶栏：左标题 + 右语言切换；下方右侧：不显眼的邀请码入口
# --------------------------------------------------------------------------- #
left, right = st.columns([5, 1], vertical_alignment="top")
with left:
    st.markdown(
        f"<div class='alet-head'>{thumb_html(st.session_state.hero_done)}"
        f"<div class='alet-headtext'><h2>{t['title']}</h2></div></div>",
        unsafe_allow_html=True,
    )
    last_identity = next(
        (m.get("identity") for m in reversed(st.session_state.messages) if m["role"] == "assistant"),
        "Corleone",
    )
    last_branch = next(
        (
            m.get("branch")
            for m in reversed(st.session_state.messages)
            if m["role"] == "assistant" and m.get("branch")
        ),
        None,
    )
    pill_cls = f" {last_branch}" if last_branch else ""
    pill_slot = st.empty()
    pill_slot.markdown(
        f"<span class='identity-pill{pill_cls}'>◇ {last_identity}</span>",
        unsafe_allow_html=True,
    )
    st.caption(t["subtitle"])
    # 解锁后显示常驻徽章，让用户感知到额度提升
    if st.session_state.invited:
        st.markdown(
            f"<span class='invite-badge'>🔓 {t['unlocked_badge']}</span>",
            unsafe_allow_html=True,
        )
with right:
    if st.button(t["toggle"], key="lang_toggle", use_container_width=True):
        st.session_state.lang = "zh" if st.session_state.lang == "en" else "en"
        st.rerun()

# 人格具象化：Hero 开场大图（空对话时）
# - 空对话：渲染静态大图
# - 已有对话且尚未收起：渲染大图 + 注入飞行脚本，完成后置 hero_done
hero_slot = st.empty()
if not st.session_state.messages:
    _hero = hero_html(fly=False, t=t)
    if _hero:
        hero_slot.markdown(_hero, unsafe_allow_html=True)
    # 空对话首屏：规避 Streamlit 自动滚到底问题，让 Hero 停在首屏顶部
    _inject_keep_top()
elif not st.session_state.hero_done:
    _hero = hero_html(fly=True, t=t)
    if _hero:
        hero_slot.markdown(_hero, unsafe_allow_html=True)
        _inject_fly()
    st.session_state.hero_done = True

# 邀请码入口（居右、不显眼；命中上限时自动展开）
_, invite_col = st.columns([2.4, 1])
with invite_col:
    with st.expander(t["invite_title"], expanded=st.session_state.invite_highlight):
        code_in = st.text_input(
            t["invite_placeholder"], key="invite_input", label_visibility="collapsed"
        )
        if st.button(t["invite_submit"], key="invite_btn", use_container_width=True):
            handle_invite(code_in)

st.divider()


# --------------------------------------------------------------------------- #
# 历史对话流
# --------------------------------------------------------------------------- #
def render_message(m: dict, t: dict[str, str], idx: int = 0) -> None:
    if m.get("notice"):
        st.info(t[m["notice"]])
        # 免费额度耗尽时，在提示正下方内嵌紧凑邀请码输入框（视线不用移到右上角）
        if m["notice"] == "limit_free" and not st.session_state.invited:
            st.markdown("<div class='inline-invite'></div>", unsafe_allow_html=True)
            ic1, ic2 = st.columns([3, 1])
            with ic1:
                code_inline = st.text_input(
                    t["invite_placeholder"],
                    key=f"inline_invite_{idx}",
                    label_visibility="collapsed",
                )
            with ic2:
                if st.button(t["invite_submit"], key=f"inline_btn_{idx}", use_container_width=True):
                    handle_invite(code_inline)
        return
    avatar = ASSISTANT_AVATAR if m["role"] == "assistant" else USER_AVATAR
    with st.chat_message(m["role"], avatar=avatar):
        if m["role"] == "assistant" and m.get("branch"):
            st.markdown(
                f"<div class='accent {m['branch']}'></div>", unsafe_allow_html=True
            )
        st.markdown(m["content"])
        if m["role"] == "assistant" and m.get("emotion"):
            with st.expander(t["details"]):
                render_emotion(m["emotion"], t)


# 空状态：示例卡 + 引导语
if not st.session_state.messages:
    st.markdown(f"<div class='empty-hint'>{t['empty_hint']}</div>", unsafe_allow_html=True)
    st.markdown(f"<div class='examples-title'>{t['examples_title']}</div>", unsafe_allow_html=True)
    ex_left, ex_right = st.columns(2)
    for col, kind, prefix in ((ex_left, "confession", "ex_c"), (ex_right, "pride", "ex_p")):
        with col:
            for i, (branch, zh, en) in enumerate([e for e in EXAMPLES if e[0] == kind]):
                label = zh if st.session_state.lang == "zh" else en
                if st.button(label, key=f"{prefix}{i}", use_container_width=True):
                    st.session_state.queued_prompt = label
                    st.rerun()

for i, m in enumerate(st.session_state.messages):
    render_message(m, t, i)

# --------------------------------------------------------------------------- #
# 输入与配额门禁
# --------------------------------------------------------------------------- #
queued = st.session_state.pop("queued_prompt", None)
prompt = st.chat_input(t["placeholder"])
user_text = prompt or queued

if user_text:
    # --- 安全 / 滥用防护：细粒度限流 + 长度软限（善意默认：轻提示、不卡死进程）---
    # 间隔过近（3s 内重复提交）在写入对话之前拦截，静默忽略，避免留下无回应的消息。
    rate = quota.check_rate(client, vk, cfg)
    if not rate.allowed and rate.reason == "gap":
        st.rerun()

    st.session_state.messages.append({"role": "user", "content": user_text})
    # 页面锚点：与下方 _inject_scroll("question") 配合，把"刚发出的这条问题"
    # 定位到视口靠上位置（其下方空间自然用于展示答案）
    st.markdown("<div id='alet-q-anchor'></div>", unsafe_allow_html=True)
    with st.chat_message("user", avatar=USER_AVATAR):
        st.markdown(user_text)

    # 首次交互：Hero 大图收起为角落小像（完成"动线"闭环）
    if not st.session_state.hero_done:
        _hero = hero_html(fly=True, t=t)
        if _hero:
            hero_slot.markdown(_hero, unsafe_allow_html=True)
            _inject_fly()
        st.session_state.hero_done = True

    # 超长输入：保留原文于对话流，仅轻提示（不清空、不崩）
    if len(user_text) > cfg.input_max_chars:
        st.session_state.messages.append({"role": "system", "notice": "too_long"})
        log_interaction(
            visitor_key=vk, lang=st.session_state.lang, allowed=False,
            reason="too_long", chars=len(user_text),
        )
        st.rerun()

    # 频次超限：插入一句轻提示，输入框不锁死、已输入内容不清空
    if not rate.allowed:
        notice = "rate_global" if rate.reason == "global_minute" else "rate_minute"
        st.session_state.messages.append({"role": "system", "notice": notice})
        log_interaction(
            visitor_key=vk, lang=st.session_state.lang, allowed=False,
            reason=rate.reason, degraded=rate.degraded,
        )
        st.rerun()

    day = quota.today_str()
    decision = quota.decide(client, vk, day, st.session_state.invited, cfg)

    if not decision.allowed:
        notice = "limit_global" if decision.reason == "global" else (
            "limit_invited" if st.session_state.invited else "limit_free"
        )
        st.session_state.messages.append({"role": "system", "notice": notice})
        st.session_state.invite_highlight = True
        log_interaction(
            visitor_key=vk, lang=st.session_state.lang, allowed=False,
            reason=decision.reason, used=decision.used, cap=decision.cap,
            invited=st.session_state.invited, degraded=decision.degraded,
        )
        st.rerun()
    else:
        started = time.perf_counter()
        with st.chat_message("assistant", avatar=ASSISTANT_AVATAR):
            box = st.empty()
            box.markdown(t["thinking"])
            try:
                result = run_async(run_pipeline(user_text, st.session_state.lang))
                data = result.model_dump()
                st.markdown(
                    f"<div class='accent {data['branch']}'></div>", unsafe_allow_html=True
                )
                box.markdown(data["reply"])
                pill_slot.markdown(
                    f"<span class='identity-pill {data['branch']}'>◇ {data['identity']}</span>",
                    unsafe_allow_html=True,
                )
                with st.expander(t["details"]):
                    render_emotion(data["emotion"], t)
                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "content": data["reply"],
                        "identity": data["identity"],
                        "branch": data["branch"],
                        "emotion": data["emotion"],
                    }
                )
                used = quota.register_use(client, vk, day, cfg)
                log_interaction(
                    visitor_key=vk, lang=st.session_state.lang, allowed=True,
                    branch=data["branch"], used=used, cap=decision.cap,
                    invited=st.session_state.invited, degraded=decision.degraded,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                )
                # 完成最后一轮交互后，若已达上限 → 提示输入邀请码
                if used is not None and used >= decision.cap:
                    notice = "limit_invited" if st.session_state.invited else "limit_free"
                    st.session_state.messages.append({"role": "system", "notice": notice})
                    st.session_state.invite_highlight = True
                    st.rerun()
            except Exception as exc:  # noqa: BLE001 - 前端兜底，避免崩页
                box.error(t["error"])
                st.caption(f"{type(exc).__name__}: {exc}")
                log_interaction(
                    visitor_key=vk, lang=st.session_state.lang, allowed=True,
                    error=type(exc).__name__,
                )

# 恢复（本轮渲染后自动收起，避免长期展开）
st.session_state.invite_highlight = False

# 滚动定位（替代原先"每次滚到整页最底"——那会把最新答案压到固定输入框之后）：
# - 刚发送问题：把这条问题定位到视口靠上位置，下方腾出空间展示答案
# - 出现系统提示（如额度耗尽）：把提示滚入视野
if user_text:
    _inject_scroll("question")
elif st.session_state.messages and st.session_state.messages[-1].get("notice"):
    _inject_scroll("last")

# --------------------------------------------------------------------------- #
# 页脚
# --------------------------------------------------------------------------- #
st.divider()
st.markdown(f"<div class='footer-note'>{t['footer']}</div>", unsafe_allow_html=True)
