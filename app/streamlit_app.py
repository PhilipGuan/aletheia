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
import hashlib
import json
import logging
import mimetypes
import re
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

# 静态托管（/app/static/）按扩展名推断 Content-Type；部分 Linux 环境的系统 mime 库
# 不认 .webmanifest，会退回 application/octet-stream，浏览器即拒绝解析 manifest。
# 应用与静态服务同进程，这里显式注册即可保证双端（尤其 Android）拿到正确类型。
mimetypes.add_type("application/manifest+json", ".webmanifest")


def _deps_fingerprint() -> str:
    """给 core / openai_agents 源码算一个轻量指纹（文件名 + 大小 + mtime）。

    Streamlit 的热重载只重跑入口脚本，已被 import 的模块会留在 ``sys.modules`` 中、
    不会重新加载；因此发布涉及后端模块的更新后，会出现"入口是新的、依赖还是旧的"错配
    （例如 AttributeError）。这里在入口处探测依赖是否变化，变化时把它们从 ``sys.modules``
    摘除，下一次 import 即加载最新代码——重大更新无需人工 Reboot 即可在前端生效。
    """
    _digest = hashlib.sha256()
    for _pkg in ("core", "openai_agents"):
        _dir = _ROOT / _pkg
        if not _dir.is_dir():
            continue
        for _file in sorted(_dir.rglob("*.py")):
            _s = _file.stat()
            _digest.update(f"{_file.name}:{_s.st_size}:{int(_s.st_mtime)}".encode())
    return _digest.hexdigest()


_deps_fp = _deps_fingerprint()
if st.session_state.get("_deps_fp") != _deps_fp:
    for _name in [
        m for m in list(sys.modules)
        if m in ("core", "openai_agents") or m.startswith(("core.", "openai_agents."))
    ]:
        del sys.modules[_name]
    # 依赖有变：同时清掉 Streamlit 缓存，避免缓存的资源/数据仍是旧代码的产物
    st.cache_data.clear()
    st.cache_resource.clear()
    st.session_state["_deps_fp"] = _deps_fp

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
        "tagline": "Sit.",
        "tagline_lit": "Tell me what you did.",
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
        # --- 手机端快捷入口（添加到主屏幕）---
        "a2hs_title": "Add Corleone to your home screen",
        "a2hs_intro": "Open it next time in one tap — no need to dig through the browser.",
        "a2hs_step_ios": "Tap Share, then “Add to Home Screen”.",
        "a2hs_step_android": "Open the ⋮ menu, then “Add to Home screen”.",
        "a2hs_dismiss": "Got it",
        # --- 桌面扫码直达（二维码卡片）---
        "qr_title": "Scan to open on your phone",
        "qr_intro": "Point your camera at the code — it opens Corleone on your phone.",
        "footer": (
            "Corleone offers reflective conversation only—not psychological, "
            "medical, or legal advice. If you are in crisis, please contact your "
            "local emergency services or a crisis hotline immediately."
        ),
    },
    "zh": {
        "title": "Corleone",
        "subtitle": "一位以真相为先的谘议者。写下你的懊悔，或你的得意。",
        "tagline": "坐下。",
        "tagline_lit": "说出你的心里事。",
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
        # --- 手机端快捷入口（添加到主屏幕）---
        "a2hs_title": "把 Corleone 加到手机桌面",
        "a2hs_intro": "下次一步直达，不必再去浏览器里找。",
        "a2hs_step_ios": "点「分享」，再选「添加到主屏幕」。",
        "a2hs_step_android": "点右上角「⋮」，再选「添加到主屏幕」。",
        "a2hs_dismiss": "知道了",
        # --- 桌面扫码直达（二维码卡片）---
        "qr_title": "扫码在手机上打开",
        "qr_intro": "用手机相机扫一扫，就能在手机上继续。",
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
        f"<div class='alet-tagline'>{t['tagline']} "
        f"<span class='lit'>{t['tagline_lit']}</span></div>"
        f"</div>"
    )


def thumb_html(hero_done: bool) -> str:
    """顶栏标记：未交互时显示印章「C」；交互后换成人物小像（收起动画的目标）。"""
    p = find_asset("portrait")
    thumb_cls = "alet-thumb on" if (hero_done and p is not None) else "alet-thumb"
    thumb_img = f"<img src='{_asset_data_uri(str(p))}' alt=''>" if p is not None else ""
    return (
        f"<div class='alet-seal'>C</div>"
        f"<div class='{thumb_cls}' id='alet-thumb'>{thumb_img}</div>"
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


# 「添加到主屏幕」入口层：把 manifest 与 iOS/Android 各自的 meta 写进父文档 <head>。
# 经既有的 window.parent 注入法（同 _FLY_JS / _inject_scroll）——平台不改动我们的
# 页面头部，故这里主动补齐：iOS 依赖 apple-touch-icon / apple-mobile-web-app-*；
# Android 依赖 manifest + theme-color。以固定 id 幂等去重，重复执行不会叠加。
_PWA_HEAD_JS = """
<script>
(function () {
  try {
    var d = window.parent.document;
    var head = d.head || d.getElementsByTagName('head')[0];
    if (!head) return;
    function upsert(tag, attrs, id) {
      if (d.getElementById(id)) return;
      var el = d.createElement(tag);
      el.id = id;
      for (var k in attrs) { if (Object.prototype.hasOwnProperty.call(attrs, k)) el.setAttribute(k, attrs[k]); }
      head.appendChild(el);
    }
    upsert('link', {rel: 'manifest', href: '/app/static/manifest.webmanifest'}, 'alet-manifest');
    upsert('link', {rel: 'apple-touch-icon', sizes: '180x180', href: '/app/static/apple-touch-icon.png'}, 'alet-apple-icon');
    upsert('meta', {name: 'apple-mobile-web-app-capable', content: 'yes'}, 'alet-a2hs-capable');
    upsert('meta', {name: 'mobile-web-app-capable', content: 'yes'}, 'alet-mobile-capable');
    upsert('meta', {name: 'apple-mobile-web-app-status-bar-style', content: 'black-translucent'}, 'alet-a2hs-sb');
    upsert('meta', {name: 'apple-mobile-web-app-title', content: 'Corleone'}, 'alet-a2hs-title');
    upsert('meta', {name: 'application-name', content: 'Corleone'}, 'alet-appname');
    upsert('meta', {name: 'theme-color', content: '#14110e'}, 'alet-theme-color');
  } catch (e) {}
})();
</script>
"""


def _inject_pwa_head() -> None:
    """注入「添加到主屏幕」所需的 meta 与 manifest（幂等，可每次运行调用）。"""
    components.html(_PWA_HEAD_JS, height=0, width=0)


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


def mobile_os() -> str:
    """返回 ``"ios"`` / ``"android"`` / ``""``（桌面或未知）。

    读首个请求的 User-Agent（``st.context.headers`` 只读、可用）。iOS 与 Android 的
    「添加到主屏幕」路径不同（分享菜单 vs ⋮ 菜单），据此在空状态给出对应引导。
    """
    try:
        ua = st.context.headers.get("user-agent", "") or ""
    except Exception:
        return ""
    if re.search(r"iPhone|iPad|iPod", ua, re.I):
        return "ios"
    if re.search(r"Android", ua, re.I):
        return "android"
    return ""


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

# 「添加到主屏幕」：把 manifest / apple-touch-icon / theme-color 等写进父文档 <head>。
# 平台托管不会替我们注入这些，故在页面渲染早期调用一次（固定 id，幂等可重复调用）。
_inject_pwa_head()

# 低饱和度 + 蓝色切换按钮 + 分支配色
st.markdown(
    """
    <style>
    /* ================= Corleone · 告解室 The Confessional（方向 B） ================= */
    @import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@500;600;700&family=Inter:wght@400;500;600&display=swap');

    :root {
        color-scheme: dark;
        --bg:#14110e; --surface:#1c1814; --surface-2:#221d18;
        --ink:#ede6d8; --muted:#9a9080; --hair:#2a251f;
        --conf:#6e8aae; --pride:#c8a24a; --neut:#7a7266;
        --light:#d9a441; --brass:#c8a24a; --brass-dim:#8a6e33;
        --serif:'Playfair Display', Georgia, 'Songti SC', 'Noto Serif SC', 'Times New Roman', serif;
        --sans:'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif;
        --maxw: 760px;
    }

    /* ---- 全局底色 / 文字 / 字体（房间感晕影） ---- */
    html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMainBlockContainer"] {
        background-color: var(--bg) !important;
        color: var(--ink);
    }
    html, body, .stApp { font-family: var(--sans); }
    .stApp::before {
        content: ""; position: fixed; inset: 0; pointer-events: none; z-index: 0;
        background:
            radial-gradient(120% 90% at 50% 8%, rgba(217,164,65,.06) 0%, rgba(0,0,0,0) 42%),
            radial-gradient(140% 120% at 50% 50%, rgba(0,0,0,0) 55%, rgba(0,0,0,.55) 100%);
    }
    /* 收起 Streamlit 自带头部工具条，让顶栏成为唯一头部 */
    [data-testid="stHeader"], [data-testid="stToolbar"],
    [data-testid="stAppDeployButton"], [data-testid="stMainMenu"] { display: none !important; }

    .block-container, [data-testid="stMainBlockContainer"] {
        max-width: var(--maxw) !important;
        padding-top: 1.3rem !important;
        padding-bottom: 2.4rem !important;
    }
    p, li, .stMarkdown { color: var(--ink); }

    /* ---- 顶栏（常驻：sticky） ---- */
    /* Streamlit 会在容器外再包一层 stLayoutWrapper；sticky 的约束块是"父元素"，
       若只给内层容器加 sticky，父 wrapper 与它等高 → 没有可停留的行程，滚一下就消失。
       因此把 sticky 放到外层 wrapper 上，它随主滚动区一路常驻。 */
    [data-testid="stLayoutWrapper"]:has(> .st-key-alet_topbar) {
        position: sticky; top: 0; z-index: 30;
        background: var(--bg);
    }
    .st-key-alet_topbar {
        background: var(--bg);
        padding: .55rem 0 .6rem;
        border-bottom: 1px solid var(--hair);
    }
    .alet-head { display: flex; align-items: center; gap: .7rem; }
    .alet-headtext h2 {
        margin: 0; padding: 0; font-family: var(--serif); font-weight: 600;
        font-size: 1.45rem; line-height: 1; letter-spacing: .04em; color: var(--ink);
    }
    .alet-headtext a { display: none !important; }
    /* 印章（替代原先的 ◇ 占位符） */
    .alet-seal {
        width: 42px; height: 42px; flex: 0 0 42px; border-radius: 50%;
        display: flex; align-items: center; justify-content: center;
        font-family: var(--serif); font-size: 1.3rem; font-weight: 700; color: var(--brass);
        border: 1px solid var(--brass-dim);
        background: radial-gradient(circle at 50% 35%, #2a2318 0%, #17130e 70%);
        box-shadow: 0 0 0 3px rgba(200,162,74,.06), inset 0 0 10px rgba(0,0,0,.6);
    }
    .alet-thumb {
        width: 42px; height: 42px; flex: 0 0 42px; border-radius: 50%; overflow: hidden;
        border: 1px solid var(--brass-dim); background: #12100e;
        opacity: 0; transform: scale(.7); display: none;
        transition: opacity .5s ease, transform .5s ease;
    }
    .alet-thumb.on { display: block; opacity: 1; transform: scale(1); }
    .alet-thumb img { width: 100%; height: 100%; object-fit: cover; display: block; }
    .alet-head:has(.alet-thumb.on) .alet-seal { display: none; }

    /* 语言切换 */
    .st-key-lang_toggle button {
        background: transparent !important; color: var(--brass) !important;
        border: 1px solid var(--brass-dim) !important; border-radius: 6px !important;
        font-weight: 600 !important; font-size: .8rem !important; letter-spacing: .06em;
    }
    .st-key-lang_toggle button:hover { background: rgba(200,162,74,.08) !important; }

    /* ---- 通用按钮（secondary）：亮色主题默认白底，在暗室里太扎眼；
       统一压回暗色表面。语言切换 / 示例按钮有更具体的规则，不受影响。 ---- */
    [data-testid="stBaseButton-secondary"] {
        background: var(--surface) !important; color: var(--ink) !important;
        border: 1px solid var(--hair) !important; border-radius: 8px !important;
        transition: background .18s ease, border-color .18s ease, color .18s ease;
    }
    [data-testid="stBaseButton-secondary"]:hover {
        background: var(--surface-2) !important; border-color: var(--brass-dim) !important;
        color: var(--brass) !important;
    }

    /* 身份标签 pill（按分支着色） */
    .identity-pill {
        display: inline-block; margin-top: .45rem;
        padding: .1rem .6rem; border: 1px solid var(--hair); border-radius: 4px;
        color: var(--muted); font-size: .72rem; letter-spacing: .1em; text-transform: uppercase;
    }
    .identity-pill.confession { border-color: var(--conf); color: var(--conf); }
    .identity-pill.pride { border-color: var(--pride); color: var(--pride); }
    .identity-pill.neutral { border-color: var(--hair); color: var(--muted); }

    [data-testid="stCaptionContainer"] { color: var(--muted) !important; }
    [data-testid="stCaptionContainer"] p { font-size: .84rem; }

    /* 解锁徽章 */
    .invite-badge {
        display: inline-block; margin-top: .5rem;
        padding: .14rem .6rem; border-radius: 999px;
        border: 1px solid var(--brass-dim); color: var(--brass); font-size: .74rem;
    }
    .inline-invite { margin-top: .4rem; }

    /* ---- Hero：一束光 ---- */
    .alet-hero { margin: 1.8rem 0 .2rem; text-align: center; }
    .alet-hero-band {
        position: relative; padding: 1.6rem 1rem;
        display: flex; align-items: center; justify-content: center;
    }
    .alet-hero-band::before {
        content: ""; position: absolute; inset: -8% -6%;
        background: radial-gradient(60% 60% at 50% 45%, rgba(217,164,65,.28) 0%, rgba(217,164,65,.07) 38%, rgba(0,0,0,0) 70%);
        animation: aletBreathe 9s ease-in-out infinite;
    }
    @keyframes aletBreathe { 0%,100% { opacity: .85; } 50% { opacity: 1; } }
    .alet-hero-img {
        position: relative; z-index: 1;
        max-height: 340px; max-width: 100%; width: auto; display: block;
        border-radius: 6px; box-shadow: 0 24px 60px rgba(0,0,0,.7);
        -webkit-mask-image: radial-gradient(120% 100% at 50% 50%, #000 62%, transparent 100%);
                mask-image: radial-gradient(120% 100% at 50% 50%, #000 62%, transparent 100%);
    }
    .alet-tagline {
        text-align: center; margin: 1rem auto 0; max-width: 30ch;
        font-family: var(--serif); font-weight: 500;
        font-size: 1.45rem; letter-spacing: .02em; color: var(--ink);
    }
    .alet-tagline .lit { color: var(--brass); }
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
        .alet-hero-band::before { animation: none !important; }
    }

    /* ---- 示例：编辑式列表（非卡片） ---- */
    .examples-title {
        color: var(--muted); font-size: .72rem; letter-spacing: .16em;
        text-transform: uppercase; margin: .4rem 0 .2rem 0;
    }
    .empty-hint { color: var(--muted); font-size: .9rem; margin: .1rem 0 .6rem 0; }

    /* ---- 「添加到主屏幕」轻提示（仅空状态、移动端；可关闭） ---- */
    .st-key-alet_a2hs {
        position: relative;
        background: var(--surface); border: 1px solid var(--hair);
        border-left: 2px solid var(--brass); border-radius: 0 10px 10px 0;
        padding: .85rem 3.2rem .85rem 1.05rem; margin: 1.1rem 0 .2rem;
    }
    .a2hs-h { font-family: var(--serif); color: var(--ink); font-size: 1.02rem; margin-bottom: .22rem; }
    .a2hs-s { color: var(--muted); font-size: .84rem; line-height: 1.75; }
    .st-key-alet_a2hs .st-key-a2hs_dismiss { position: absolute; top: .45rem; right: .45rem; }
    .st-key-alet_a2hs .st-key-a2hs_dismiss button {
        min-height: 0 !important; padding: .12rem .5rem !important;
        background: transparent !important; border: none !important; box-shadow: none !important;
        color: var(--muted) !important; font-size: 1rem !important; line-height: 1.35 !important;
    }
    .st-key-alet_a2hs .st-key-a2hs_dismiss button:hover {
        color: var(--brass) !important; background: transparent !important; border: none !important;
    }
    @media (max-width: 640px) { .st-key-alet_a2hs { padding-right: 2.6rem; } }

    /* ---- 「桌面扫码直达」低调卡片（仅空状态、桌面；手机相机扫码即在手机上打开） ---- */
    .st-key-alet_qr [data-testid="stVerticalBlock"] { gap: 0 !important; }
    .qr-card {
        display: flex; align-items: center; gap: 1.05rem;
        background: var(--surface); border: 1px solid var(--hair);
        border-left: 2px solid var(--brass); border-radius: 0 10px 10px 0;
        padding: .8rem 1.05rem; margin: 1.1rem 0 .2rem;
    }
    .qr-body { flex: 1 1 auto; min-width: 0; }
    .qr-h { font-family: var(--serif); color: var(--ink); font-size: 1.02rem; margin-bottom: .22rem; }
    .qr-s { color: var(--muted); font-size: .84rem; line-height: 1.75; }
    .qr-card img {
        flex: 0 0 auto; width: 116px; height: 116px; display: block;
        border-radius: 8px; border: 1px solid var(--hair);
    }
    .st-key-alet_examples [data-testid="stVerticalBlock"] { gap: 0 !important; }
    [class*="st-key-ex_"] button {
        width: 100% !important;
        justify-content: flex-start !important;
        background: transparent !important;
        border: none !important;
        border-bottom: 1px solid var(--hair) !important;
        border-radius: 0 !important;
        padding: .8rem .2rem !important;
        color: var(--ink) !important;
        font-weight: 400 !important;
        text-align: left !important;
        transition: background .18s ease, padding-left .18s ease;
    }
    [class*="st-key-ex_"] button:hover {
        background: rgba(255,255,255,.03) !important;
        padding-left: .55rem !important;
    }
    [class*="st-key-ex_"] button p {
        text-align: left !important; margin: 0 !important; font-size: .92rem !important;
    }
    [class*="st-key-ex_"] button::before {
        content: ""; flex: 0 0 3px; width: 3px; height: 18px; border-radius: 2px;
        background: var(--neut); margin-right: .8rem;
    }
    [class*="st-key-ex_confession"] button::before { background: var(--conf); }
    [class*="st-key-ex_pride"] button::before { background: var(--pride); }

    /* ---- 对话流 ---- */
    [data-testid="stChatMessage"] { background: transparent !important; gap: .8rem !important; }
    [data-testid="stChatMessage"] [data-testid="stChatMessageContent"] { color: var(--ink) !important; }
    [data-testid="stChatMessage"]:has([aria-label="Chat message from assistant"]) [data-testid="stChatMessageContent"] {
        background: var(--surface) !important;
        border: 1px solid var(--hair) !important;
        border-radius: 10px !important;
        padding: .9rem 1.05rem !important;
    }
    /* 头像：去 emoji，助手改印「C」 */
    [data-testid="stChatMessage"] > div[aria-hidden="true"] {
        width: 30px; height: 30px; flex: 0 0 30px; border-radius: 50%;
        display: flex; align-items: center; justify-content: center; line-height: 1;
        border: 1px solid var(--hair); background: var(--surface);
        font-family: var(--serif); overflow: hidden;
    }
    [data-testid="stChatMessage"]:has([aria-label="Chat message from user"]) > div[aria-hidden="true"] {
        font-size: .82rem; color: var(--muted);
    }
    [data-testid="stChatMessage"]:has([aria-label="Chat message from assistant"]) > div[aria-hidden="true"] {
        border-color: var(--brass-dim); color: var(--brass); font-size: 0;
    }
    [data-testid="stChatMessage"]:has([aria-label="Chat message from assistant"]) > div[aria-hidden="true"]::after {
        content: "C"; font-size: .85rem; font-weight: 700;
    }

    /* 每条回复的轻量分支色标 */
    .accent { height: 3px; width: 52px; border-radius: 2px; margin: 0 0 .7rem 0; background: var(--conf); }
    .accent.confession { background: var(--conf); }
    .accent.pride { background: var(--pride); }
    .accent.neutral { background: var(--neut); }

    /* ---- 明细折叠 / 指标 ---- */
    [data-testid="stExpander"] details { border: none !important; background: transparent !important; }
    [data-testid="stExpander"] summary { color: var(--muted) !important; font-size: .84rem; }
    [data-testid="stExpander"] summary:hover { color: var(--ink) !important; }
    [data-testid="stExpander"] summary svg { color: var(--muted) !important; }
    [data-testid="stMetric"] { background: transparent !important; }
    [data-testid="stMetricLabel"] { color: var(--muted) !important; }
    [data-testid="stMetricValue"] { color: var(--ink) !important; font-size: 1.15rem !important; }

    /* ---- 输入控件 ---- */
    [data-testid="stTextInputRootElement"] {
        background: var(--surface) !important; border: 1px solid var(--hair) !important;
        border-radius: 8px !important;
    }
    [data-testid="stTextInputRootElement"]:focus-within { border-color: var(--brass-dim) !important; }
    /* 注意：Streamlit 1.67 里 data-testid="stTextInputField" 就落在 <input> 本身，
       并非外层容器；只写 "[...] input" 会选不中，导致输入文字仍是亮色主题的深色（暗底上不可见）。 */
    [data-testid="stTextInputField"],
    [data-testid="stTextInputField"] input {
        color: var(--ink) !important; background: transparent !important;
        caret-color: var(--brass);
    }
    [data-testid="stTextInputField"]::placeholder,
    [data-testid="stTextInputField"] input::placeholder { color: var(--muted) !important; }
    [data-testid="stBottom"] { background: transparent !important; }
    [data-testid="stBottom"] > div { background: var(--bg) !important; }
    [data-testid="stBottomBlockContainer"] { max-width: var(--maxw) !important; padding-bottom: 1.1rem !important; }
    [data-testid="stChatInput"] {
        background: var(--surface) !important; border: 1px solid var(--hair) !important;
        border-radius: 10px !important;
    }
    /* 修复"暗框里嵌一块近白板"：Streamlit 亮色主题会在内层再包一层近白底 wrapper
       （st-emotion-*），只覆盖外层不够。这里把内层压回暗色表面、去掉其浅色内描边，
       让输入区与暗室背景融为一体。 */
    [data-testid="stChatInput"] > div {
        background: var(--surface) !important;
        border-color: transparent !important;
        border-radius: 10px !important;
    }
    [data-testid="stChatInput"]:focus-within { border-color: var(--brass-dim) !important; }
    [data-testid="stChatInput"] textarea { color: var(--ink) !important; caret-color: var(--brass); }
    [data-testid="stChatInput"] textarea::placeholder { color: var(--muted) !important; }
    /* 发送键：去底、只留黄铜色图标，避免亮色小块扎眼 */
    [data-testid="stChatInputSubmitButton"] {
        color: var(--brass) !important; background: transparent !important;
    }
    [data-testid="stChatInputSubmitButton"]:hover { background: rgba(200,162,74,.10) !important; }

    /* ---- 提示 / 分隔 / 页脚 ---- */
    [data-testid="stAlert"] {
        background: rgba(200,162,74,.06) !important; color: #e6d9bf !important;
        border: none !important; border-left: 2px solid var(--brass) !important;
        border-radius: 0 8px 8px 0 !important;
    }
    /* 亮色主题下 stAlert 内层还会再包一层浅蓝底容器（stAlertContainer，
       bg rgb(237,245,255)），只覆盖外层会让暗室里冒出一块浅蓝。压回透明，
       让外层的黄铜色调（rgba(200,162,74,.06)）正常透出。 */
    [data-testid="stAlertContainer"] { background: transparent !important; color: #e6d9bf !important; }
    [data-testid="stAlert"] svg { color: var(--brass) !important; }
    [data-testid="stAlert"] a { color: var(--brass) !important; }
    hr, [data-testid="stDivider"] { border-color: var(--hair) !important; background: transparent !important; }
    .footer-note { color: var(--muted); font-size: .75rem; line-height: 1.7; margin-top: .5rem; }

    /* ================= 手机端（<=640px）适配 ================= */
    @media (max-width: 640px) {
        /* 修复 iOS Safari 聚焦输入框时"自动放大整页"：字号统一提到 16px */
        input, textarea, select,
        [data-testid="stChatInputTextArea"],
        [data-testid="stTextInputField"] { font-size: 16px !important; }

        /* 顶栏：标题与语言按钮保持同一行、不换行 */
        [data-testid="stHorizontalBlock"]:has(.st-key-lang_toggle) {
            flex-wrap: nowrap !important; align-items: flex-start; gap: .35rem;
        }
        [data-testid="stHorizontalBlock"]:has(.st-key-lang_toggle) > [data-testid="stColumn"]:first-child {
            flex: 1 1 auto !important; width: auto !important; min-width: 0 !important;
        }
        [data-testid="stHorizontalBlock"]:has(.st-key-lang_toggle) > [data-testid="stColumn"]:last-child {
            flex: 0 0 auto !important; width: auto !important; min-width: 0 !important;
        }
        .st-key-lang_toggle button {
            width: auto !important; min-width: 2.6rem !important;
            padding: .26rem .5rem !important; font-size: .78rem !important;
            line-height: 1.15 !important; border-radius: 8px !important;
        }
        .alet-headtext h2 { font-size: 1.3rem; }
        .alet-head { gap: .55rem; }
        .alet-seal, .alet-thumb { width: 36px; height: 36px; flex-basis: 36px; }
        .alet-seal { font-size: 1.15rem; }

        .alet-hero { margin-top: 1.2rem; }
        .alet-hero-img { max-height: 38svh; max-width: 88vw; }
        .alet-tagline { font-size: 1.2rem; }
    }
    @media (max-width: 640px) and (max-height: 760px) {
        .alet-hero-img { max-height: 30svh; }
        .alet-tagline { font-size: 1.05rem; }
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
    ("a2hs_dismissed", False),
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
with st.container(key="alet_topbar"):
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
            f"<span class='identity-pill{pill_cls}'>{last_identity}</span>",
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
            t["invite_placeholder"], key="invite_input",
            placeholder=t["invite_placeholder"], label_visibility="collapsed",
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


# 空状态：示例（单列编辑式列表）+ 引导语
if not st.session_state.messages:
    st.markdown(f"<div class='empty-hint'>{t['empty_hint']}</div>", unsafe_allow_html=True)

    # 手机端：一句可关闭的「添加到主屏幕」引导（桌面端不出现，按 iOS/Android 给对应步骤）
    _mos = mobile_os()
    if _mos and not st.session_state.a2hs_dismissed:
        _step = t["a2hs_step_ios"] if _mos == "ios" else t["a2hs_step_android"]
        with st.container(key="alet_a2hs"):
            st.markdown(
                f"<div class='a2hs-h'>{t['a2hs_title']}</div>"
                f"<div class='a2hs-s'>{t['a2hs_intro']}<br>{_step}</div>",
                unsafe_allow_html=True,
            )
            if st.button(t["a2hs_dismiss"], key="a2hs_dismiss"):
                st.session_state.a2hs_dismissed = True
                st.rerun()

    # 桌面端：一张低调的二维码卡片——用手机相机扫码，即可在手机上打开（与移动端提示互补）
    elif not _mos:
        with st.container(key="alet_qr"):
            st.markdown(
                "<div class='qr-card'>"
                f"<div class='qr-body'><div class='qr-h'>{t['qr_title']}</div>"
                f"<div class='qr-s'>{t['qr_intro']}</div></div>"
                "<img src='/app/static/qr-home.png' alt='QR code'>"
                "</div>",
                unsafe_allow_html=True,
            )

    st.markdown(f"<div class='examples-title'>{t['examples_title']}</div>", unsafe_allow_html=True)
    with st.container(key="alet_examples"):
        _seen: dict[str, int] = {}
        for branch, zh, en in EXAMPLES:
            n = _seen.get(branch, 0)
            _seen[branch] = n + 1
            label = zh if st.session_state.lang == "zh" else en
            if st.button(label, key=f"ex_{branch}{n}", use_container_width=True):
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
                    f"<span class='identity-pill {data['branch']}'>{data['identity']}</span>",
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
