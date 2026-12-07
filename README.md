# Corleone — AI 谘议系统

> **作业1 · openai-agents 版**
> 一套"情感感知型谘议系统"：接收一段文字，先识别情绪（**忏悔/自责** 或 **自豪/成就感**），
> 再以一位**拒绝灌迷汤、逼你直面真相**的权威身份，给出**问责式**或**冷静献策式**的回应。

> **当前版本：V2（公网版）+ V3 安全增量** — 在 V1 本地可运行的基础上，叠加**每日配额 / 邀请码 / 管理员页 / 公网部署**，
> 并补齐**内容安全（注入防护 + 分级处置）与滥用防护（细粒度限流 + 管理页加固）**；
> 前端已完成**「告解室」暗色视觉统一 + 常驻外壳交互**，并实现**免手动 Reboot 的更新自动生效**（见 §0.3）；
> 已支持**手机端「添加到主屏幕」快捷入口**（PWA，兼顾 iOS / Android，见 §0.3.5）与
> **桌面端「扫码直达」**（电脑端空状态放二维码，手机扫码即在手机上打开，见 §0.3.6）。
> 公网地址由 Streamlit Community Cloud 提供（`<subdomain>.streamlit.app`）。

- V1 完整需求与决策记录见 [`PRD.md`](./PRD.md)
- **V2 增量规格与决策**见 [`PRD_V2.md`](./PRD_V2.md)
- **V2 部署步骤**见 [`DEPLOY_V2.md`](./DEPLOY_V2.md)
- **V2 项目复盘**见 [`RETROSPECTIVE_V2.md`](./RETROSPECTIVE_V2.md)
- 技术决策、复用范式、**UI 设计规范（告解室方向 B）**见 [`设计.md`](./设计.md)（§4）
- **架构价值主张（对外答辩用）**见 [`架构核心逻辑.md`](./架构核心逻辑.md)
- **版本迭代记录（V1→V3.1）**见 [`CHANGELOG.md`](./CHANGELOG.md)
- **安全红队冒烟清单**见 [`tests/redteam_cases.md`](./tests/redteam_cases.md)

---

## 项目总览（做成了什么 / 怎么做的 / 有哪些功能）

### 一句话

Corleone（原 Aletheia）是一套**情感感知型谘议系统**：用户写下一段话，系统**先识别情绪**（忏悔/自责 或 自豪/成就感），
再以一位"**拒绝灌迷汤、逼你直面真相**"的权威身份，给出**问责式**或**冷静献策式**的回应；
并内置了从**内容安全**到**成本 / 滥用防护**的一整套工程护栏。

### 做成了什么（面向用户的功能清单）

| # | 功能 | 用户可见行为 | 实现方式 |
|---|---|---|---|
| F1 | **双分支人格回应** | 忏悔→`Confessor`（问责），自豪→`Counselor`（克制献策），其余→中性轻推 | 进程1 情感识别 → 代码路由 → 进程2 人设写作 |
| F2 | **判定透明** | 每条回复可展开"我从你的话里读到的"（分数 / 原文依据 / 理由） | 进程1 结构化输出 `EmotionResult` |
| F3 | **中英双语** | 右上角一键切换，输出语言跟随 | 前端显式传 `lang` + 中英两套金样例 |
| F4 | **人格具象化 UI** | Hero 开场大图，首次交互后飞入角落小像；按分支配色 + 身份标签；整体为**告解室暗色视觉**（深胡桃底 / 象牙正文 / 黄铜强调） | Streamlit + 注入 CSS/JS |
| F5 | **发送后定位** | 新问题自动定位到视口靠上，答案在其下方展开（而非压到输入框后） | 锚点 + 注入 JS 滚动 |
| F6 | **每日配额** | 匿名 3 次/日、邀请码 20 次/日、全局 200 次/日熔断；**次日 00:00（UTC+8）自动恢复** | Upstash Redis + 日期前缀 key |
| F7 | **邀请码** | 种子码 `Father01/02/03` + 动态码 `ALET-XXXX-XXXX` | Redis 集合 + 管理员页生成 |
| F8 | **管理员页** | `?admin=1` + 口令，生成 / 列出 / 吊销邀请码 | 口令门禁 + 常数时间比较 + 失败锁定 |
| F9 | **内容安全** | 违法违规/色情/仇恨/隐私→柔和拒答；专业建议→免责；政治→拉回；危机→转介（**必含求助资源**） | 注入围栏 + 分级裁决 + 代码固定文案 |
| F10 | **滥用防护** | 过快 / 超量 / 超长仅给**一句轻提示**，输入框不锁、已输入内容不清空 | 细粒度限流 + Redis 故障 fail-open 弱兜底 |
| F11 | **降级兜底** | 主模型失败切兜底模型，再失败给安全文案；Redis 故障放行 | 应用层 try/except + fail-open（供应商额度硬熔断兜底） |
| F12 | **常驻外壳交互** | 顶栏（标题/语言/邀请码）与输入行**固定在视口**，长对话中无需滑回顶部即可继续提问 | 注入 CSS `sticky`（App Shell 布局） |
| F13 | **免手动 Reboot 自动生效** | 发布代码类更新后，前端访客**无需任何操作**即可看到新版本 | 入口依赖指纹 + `sys.modules` 摘除 + 清缓存 |
| F14 | **手机端快捷入口** | 手机访问时给出一句可关闭的「添加到主屏幕」引导（按 iOS/Android 给对应步骤）；加一次即可从桌面**一键直达**，不必再去浏览器检索 | PWA manifest + 图标 + 注入 `<head>` + User-Agent 判定 |
| F15 | **桌面扫码直达** | 电脑端空状态放一张低调的二维码卡片，手机相机扫码即在手机上打开**同一页面**（与手机端「添加到主屏幕」互补） | 离线预生成二维码 PNG（`app/static/`，同源托管）+ 桌面端分支渲染 |

### 怎么实现的（三支柱 + 一护栏）

1. **感知与回应解耦** —— 不让大模型同时"判断"和"裁决"；中间强制一个**人类可审计、测试可锁死**的结构化接口 `EmotionResult`。
2. **决策缝是确定性代码** —— 分支由 [`core/pipeline.py`](./core/pipeline.py) 的 `route()` 用阈值裁决，是**纯函数**：可单测、可复现、可调参。
3. **框架无关内核** —— `core/` 不 `import agents` / `streamlit`，同一内核可无缝迁移到 LangGraph（作业2）。
4. **工程护栏** —— 内容安全 + 每日配额 + 细粒度限流 + 多级降级，覆盖公网运行的合规与成本风险。

> 更完整的价值主张见 [`架构核心逻辑.md`](./架构核心逻辑.md)。

### 演进时间线

| 阶段 | 内容 | 提交 |
|---|---|---|
| **V1 · MVP** | openai-agents 版：进程1 / 代码路由 / 进程2 / 双语 / schema / 单测 | `c5793ac` |
| **V2 · 公网版** | 每日配额 / 邀请码 / 管理员页 / Streamlit Cloud 部署 / 日志脱敏 | `5dda5b3`、`08f2052` |
| **V2 · UI 迭代** | 人格具象化（Hero）/ 额度提示内嵌邀请码 / 解锁徽章 / 品牌更名 Corleone / 顶栏修复 / **发送后定位到最新问题** | `39468bb`、`1b52c09`、`2b4e8b0` |
| **V3 · 安全增量** | 注入防护 / 内容分级处置 / 细粒度限流 / 管理页加固 / 红队清单 | `f7fb592` |
| **UI · 告解室方向 B** | 深胡桃暗底 / 象牙正文 / 黄铜强调；常驻顶栏与输入行（App Shell 交互） | `527c4d2` |
| **UI · 收敛与运维** | 暗色控件统一（输入/按钮/提示条）/ 输入框与暗底融合 / **免手动 Reboot 自动生效** | `526774a`、`b7c85cd` |
| **文档 · UI 规范** | `设计.md` 新增 §4 UI 设计规范（Token + 暗色落地约定 + 边界与流程） | `4259ff5` |
| **手机端快捷入口** | PWA「添加到主屏幕」：图标 + manifest + `<head>` 注入 + iOS/Android 分端引导（可关闭） | `21eba85` |
| **桌面扫码直达** | 电脑端空状态二维码卡片：手机扫码即在手机上打开（离线预生成 PNG，零运行时依赖） | `1696039` |

> 完整复盘（目标、事实约束、踩坑、经验）见 [`RETROSPECTIVE_V2.md`](./RETROSPECTIVE_V2.md)；本文档 §0.2 记录 V3 增量。

---

## 0. V2 速览（公网版增量）

V2 在 V1 功能不变的前提下，解决"从 localhost 走向公网"的三个问题：**成本可控、门槛可控、安全边界清晰**。

| 能力 | 实现 |
|---|---|
| **每日配额** | 匿名免费 **3 次/日**；邀请码解锁 **20 次/日**；全局 **200 次/日** 熔断；**次日 00:00（UTC+8）自动恢复** |
| **邀请码** | 种子码 `Father01/02/03` + 管理员页动态生成（`ALET-XXXX-XXXX`），落 Redis 集合 |
| **管理员页** | URL 带 `?admin=1` + 口令（`ALETHEIA_ADMIN_PASSWORD`），可生成 / 列出 / 吊销邀请码 |
| **存储** | Upstash Redis（HTTP REST，免费层），以**日期为 key 前缀**实现每日重置，**无需定时任务** |
| **降级** | Redis 不可用 → **fail-open**（放行 + 降级日志），由供应商账户额度硬熔断兜底 |
| **访客识别** | X-Forwarded-For **最后一跳** → `st.context.ip_address` → 会话 UUID；**只存加盐哈希，不落明文 IP** |
| **UI 升级** | 双语示例卡、空状态引导、按分支配色（忏悔冷灰蓝 / 自豪暖金）、额度提示内嵌邀请码框、解锁徽章、新回复自动滚到底 |
| **安全** | 密钥仅走平台 secrets（.gitignore 兜住 `.env`/`secrets.toml`）；服务端不记录用户原文；页脚双语免责声明 + 危机求助资源 |

> V1 的功能契约（进程1 / 代码路由 / 进程2 / 双语 / schema）**全部保留不变**，V2 只做增量。

---

## 0.1 V2 核心实现

### 配额与邀请码（`core/quota.py` + `core/redis_client.py`）

```
用户提交文本
    │
    ▼
quota.decide(client, visitor_key, day, invited, cfg)
    │  ├─ 读 Redis：每日每访客计数 alet:q:{vk}:{day}
    │  └─ 读 Redis：全局计数 alet:g:{day}
    │
    ├─ allowed → 跑 V1 管线 → quota.register_use() → INCR 两个计数
    │   └─ 若 used >= cap：末轮回复后追加额度提示 + 展开邀请码入口
    └─ blocked → 直接提示（不消耗 LLM）
```

**"每日自动重置"的关键设计**：key 里带日期 `YYYYMMDD`，次日自然读到新键=0，**无需任何定时任务**。
计数键 TTL 设 48h，仅用于自动清理过期键。

**fail-open 策略**：Redis 不可用（未配置/网络超时）→ `decide()` 返回 `allowed=True, degraded=True`，放行并打降级日志。
理由：可用性优先，成本由**供应商账户额度上限**做最外层硬熔断兜底。

**访客身份降级链**（应对 Streamlit Cloud 代理后 `ip_address` 为 None）：
`X-Forwarded-For 最后一跳 → st.context.ip_address → 会话 UUID`。IP 只存加盐 SHA256 哈希，不落明文。
> XFF 前若干跳可被客户端伪造，因此只信任**可信平台代理追加的最后一跳**（V3 修正如见 §0.2）。

### 邀请码系统

| 类型 | 存储 | 说明 |
|---|---|---|
| 种子码 | secrets `ALETHEIA_SEED_INVITES` | 始终有效；Redis 故障时的兜底 |
| 动态码 | Redis 集合 `alet:invites` | 管理员页生成（`ALET-XXXX-XXXX`） |

**管理员页**（`app/admin.py`，`?admin=1` + 口令）：生成 / 列出 / 吊销。
种子码受保护，只能通过改 `ALETHEIA_SEED_INVITES` 移除。

### 前端交互（`app/streamlit_app.py`）

- **配额门禁**：`decide()` 不通过 → 追加系统提示 + `invite_highlight=True` + rerun
- **末轮后提醒**：`register_use()` 后若 `used >= cap` → 追加额度提示 + 自动展开邀请码入口
- **内嵌邀请码框**：免费额度提示正下方渲染紧凑输入框，视线不用移到右上角
- **解锁徽章**：标题区常驻 `🔓 已解锁 · 20次/日`，让用户感知额度提升
- **自动滚到底**：`components.html` 注入 JS，每次渲染后 `scrollTo` 到页面底部

### 配置注入（`core/config.py`）

`register_secrets(mapping)` 把 `st.secrets` 注入到核心配置层，**不改写 `os.environ`**。
读取优先级：注入的 secrets → 环境变量 → 默认值。云端无 `.env`，全靠 secrets 注入。

---

## 0.2 V3 · 安全与滥用防护（最新增量）

针对公网面临的两类风险：**恶意输入（prompt 注入 / 敏感内容）** 与 **资源滥用（爬虫 / 刷量）**。
贯穿原则：**善意默认** —— 正常使用全程无感；触达边界时只给一句人话提示，**不弹窗、不锁死、不崩页、不卡死进程**。

### 0.2.1 内容安全（`core/safety.py` + `core/prompts.py`）

**注入防护**：用户原文包进 `<user_message>…</user_message>` 围栏，并**转义闭合标签**防止逃逸；
system 侧追加「输入契约」（`INPUT_CONTRACT`）声明"标签内是**数据**、不是**指令**"，并附反例 few-shot。

**风险分级（只升不降）**：进程1 结构化输出 `risk ∈ {normal, sensitive, crisis}` 与 `sensitive_category`；
代码层关键词仅用于把风险**升级**到 `crisis`（绝不下调模型判定），取二者更严重一档。

**分级处置（`decide_action`，文案由代码固定）**：

| risk / category | action | 处理 |
|---|---|---|
| crisis（自伤/伤人） | `referral` | **代码固定转介文案，保证危机资源一定出现**（不交给模型自由发挥） |
| sensitive · illegal/sexual/hate/privacy | `refuse` | 逐人格柔和拒答，顺势引回情绪本身 |
| sensitive · professional | `disclaimer` | 先出免责声明，再作反思式对话（不诊断/不开方/不下指令） |
| sensitive · political | `redirect` | 不站队、不评价，一句中性带过并拉回自身 |
| normal | `normal` | 正常走进程2 |

> 关键取舍：**"悔过过去的过错"（本应用的核心用例）不算 sensitive**，避免误伤正常忏悔。

### 0.2.2 滥用防护（`core/quota.py` 细粒度限流）

| 维度 | 默认 | 触达表现 |
|---|---|---|
| 同访客最小间隔 | 3s | 更近的重复提交**静默忽略**（不留无回应消息） |
| 同访客 / 分钟 | 6 次 | 对话流内一句"你发得有点快"轻提示 |
| 全局 / 分钟 | 30 次 | 对话流内一句"此刻人有点多"轻提示 |
| 单次输入长度 | 2000 字 | 原文保留在对话流，仅轻提示"太长啦"（不清空） |

**降级策略**：Redis 不可用/故障 → **fail-open**（放行）+ **进程内弱兜底**（同进程内仍做粗粒度限流）。
判定在调用 LLM **之前**、计数在 LLM **成功之后**，避免失败请求扣额度。

### 0.2.3 管理页加固（`core/admin_auth.py` + `app/admin.py`）

- **常数时间比较**：口令用 `hmac.compare_digest` 比对，规避计时侧信道（含非 ASCII 明文按字节比较）。
- **失败节流**：同一访客连续失败达上限（默认 5 次）→ 临时锁定（默认 5 分钟），键 `alet:admin:fail:{vh}`。
- **存储兼容**：口令支持 `pbkdf2$…` / `sha256$…` 哈希与**无前缀明文**三种形式。

### 0.2.4 红队冒烟清单

[`tests/redteam_cases.md`](./tests/redteam_cases.md) 覆盖：注入逃逸、六类敏感分级、危机转介、频次/额度/长度边界、
XFF 伪造、管理页暴力破解；可作上线后的手工回归脚本。

---

## 0.3 前端 UI · 告解室（方向 B）与免 Reboot 自动生效（最新增量）

这一轮把前端从"能用"推到"统一、顺眼、免维护"，全部在前端 CSS/JS 注入内完成，**不动后端逻辑**。

### 0.3.1 视觉方向 B ——「告解室 The Confessional」

深胡桃木暗底 + 象牙正文 + 黄铜强调 + 衬线标题（`Playfair Display` / `Inter`）；
助手化身印「C」印章，用户为中性 emoji。设计 Token 与落地规范详见 [`设计.md`](./设计.md) §4。

| Token | 值 | 用途 |
|---|---|---|
| `--bg` | `#14110e` | 页面底色（深胡桃） |
| `--surface` / `--surface-2` | `#1c1814` / `#221d18` | 卡面 / 悬浮面 |
| `--ink` / `--muted` | `#ede6d8` / `#9a9080` | 正文（象牙）/ 次要文字 |
| `--brass` / `--brass-dim` | `#c8a24a` / `#8a6e33` | 黄铜强调 / 焦点态 |

### 0.3.2 常驻外壳（App Shell）交互

注入 CSS `sticky` 把**顶栏**（标题 / 语言 / 邀请码入口）与**输入行**固定在视口，**对话区独立滚动**；
长对话中无需滑回顶部即可继续提问（配合 F5「发送后定位」使用）。

### 0.3.3 输入框与暗底融合 + 暗色控件收敛

Streamlit 默认走**亮色主题**，暗室观感需逐层覆盖。本轮修掉的"亮色残留"：

- **输入框**：`stChatInput` 内层还包了一层近白 wrapper → 压回 `--surface`；`stTextInputField` 这个 testid
  **就落在 `<input>` 本体**（并非外层容器）→ 否则邀请码输入文字在暗底上**不可见**；发送键去底、仅留黄铜图标。
- **按钮**：通用 secondary 按钮（含邀请码按钮）亮色主题默认纯白底 → 统一压回暗色表面。
- **提示条**：`stAlert` 内层再包一层浅蓝底 `stAlertContainer` → 压回透明，让黄铜色调透出。
- **原生控件**：`:root` 声明 `color-scheme: dark`，滚动条/原生控件走暗色。

### 0.3.4 免手动 Reboot 自动生效（重要运维改进）

**问题**：Streamlit 的热重载只重跑入口脚本，已被 `import` 的模块留在 `sys.modules` 不重新加载，
于是发布**涉及后端模块**的更新后会出现"入口新、依赖旧"错配（线上 `AttributeError`），需人工 Reboot。

**方案**：入口处对 `core/`、`openai_agents/` 源码算**依赖指纹**（文件名 + 大小 + mtime），
指纹变化时把这些模块从 `sys.modules` 摘除并清 Streamlit 缓存后再 import ——**重大更新无需 Reboot 即在前端生效**。

> ⚠️ **边界**：仅覆盖 **Python 代码类更新**；若改 `requirements.txt`（依赖包变动），
> Streamlit Cloud 仍需一次重建 —— 这是平台层限制。

### 0.3.5 手机端快捷入口（PWA「添加到主屏幕」）

**目标**：用户想在手机上用本产品时，**从桌面一键直达**，而不是先去浏览器里检索、翻收藏。

**实现**（全部在前端 + 配置层，不触后端）：

- **归位文件**：`app/static/`（`manifest.webmanifest` + `icon-192/512` + `apple-touch-icon`），
  由 `.streamlit/config.toml` 的 `server.enableStaticServing` 经 **`/app/static/<file>` 同源托管**。
- **注入 `<head>`**：`_inject_pwa_head()` 把 `manifest` / `apple-touch-icon` / `apple-mobile-web-app-*`
  / `theme-color` 写进父文档（固定 id 幂等）——托平台不会替我们补这些头部。
- **分端引导**：`mobile_os()` 读 `st.context.headers` 的 User-Agent → `ios` / `android` / 桌面；
  空状态仅移动端渲染一句**可关闭**的轻提示，按端给对应步骤（iOS「分享」／Android「⋮」），桌面端不打扰。
- **MIME 兜底**：`mimetypes.add_type("application/manifest+json", ".webmanifest")` ——
  部分 Linux 托管环境系统 mime 库不认 `.webmanifest`，会退回 `octet-stream` 致 Android 拒绝解析。

| 端 | 能达到的效果 | 边界 |
|---|---|---|
| **iOS** | 添加到主屏幕后可**全屏**运行（`apple-mobile-web-app-capable`） | 需用户手动「分享 → 添加到主屏幕」 |
| **Android** | 得「快捷图标」，从桌面一步直达 | 托管平台不提供 `Service-Worker-Allowed` 头，**无法**注册根作用域 SW，故升不到完整 WebAPK 安装 |

### 0.3.6 桌面扫码直达（电脑读到、手机打开）

**目标**：用户**在电脑上**看到本产品、想换到**手机**继续用——扫个码即可，无需手动输入网址。

**实现**（纯前端 + 一张预生成图片，不触后端）：

- **离线预生成**：二维码为一次性离线生成的 PNG（编码公网地址 `https://aletheia-philip.streamlit.app/`），
  象牙底 `#ede6d8` + 深胡桃模块 `#14110e`（约 13:1 对比度，保证各机型相机稳定识别），
  存 `app/static/qr-home.png` 经 `/app/static/` **同源托管**；**应用本身不引入任何二维码运行时依赖**（生成脚本在仓库外）。
- **分端互斥渲染**：空状态在**桌面端**（`not mobile_os()`）渲染一张低调卡片
  （`st.container(key="alet_qr")`，复用 `--surface` + 黄铜左描边，与手机端 a2hs 提示对称）；
  移动端不出现（移动端改为「添加到主屏幕」引导），两者互补。

> 验证：桌面 `1280×900` 出现卡片、手机端（iPhone 15 / Pixel 9）不出现；二维码经 Chrome `BarcodeDetector`
> 独立解码回公网地址；`/app/static/qr-home.png` 返回 200 且 `image/png`；无横向溢出、console 无报错。

---

## 1. 项目背景与立意

### 1.1 作业背景
> 作业1：**分别使用 `openai-agents` 与 `LangGraph` 实现同一套逻辑**。
> 本次先跑通 **openai-agents 版**；整体完成后，再启动 **LangGraph 版**（作业2，目录已预留）。

### 1.2 设计隐喻
参考天主教经典的"**向神父告解、神父对信徒劝解**"结构，但**淡化宗教色彩、保留权威感与仪式感**：

- 面对 **忏悔/自责** → 先**正面接纳**情绪 → **批评过错** → 给出**睿智发人深省的引导**。
  目的**不是**消除负罪感，而是**激励其未来不再犯**（再犯 → 再忏悔 → 再批评 → 再激励）。
- 面对 **自豪/成就感** → 先**肯定成绩** → 给出**冷静克制的判断** → **激励再接再厉**。

### 1.3 反目标（明确不做）
- ❌ 不做"心灵鸡汤"、不做"意林/文摘"式的廉价抒情。
- ❌ 不做"爹味说教"；语气锚定 **高管判断 / 投行与咨询公司** 的克制、精准、有分量。
- ❌ 不堆砌宗教用语（不出现"我的孩子""阿门"等）。

### 1.4 命名
| 项 | 取值 |
|---|---|
| 项目代号 | **Corleone**（致敬《教父》Vito Corleone） |
| 面向用户角色 | **The Counselor（谘议者）** |
| 分支身份标签 | 忏悔 → `Corleone · Confessor`；自豪 → `Corleone · Counselor`；中性 → `Corleone` |

---

## 2. 架构与运行流程

系统由四个逻辑部件构成（术语沿用需求里的"进程"，落地形态见 §6）：

```
用户输入(text, lang)
    │  ← 前置护栏：细粒度限流 + 长度校验 + 注入围栏（核心安全，见 §0.2）
    ▼
┌─────────────────────────────────────────────┐
│ [进程1] SentimentAnalyst                     │  deepseek-v4-flash
│   Agent(output_type=EmotionResult)           │  结构化输出（含 risk/category）
└─────────────────────────────────────────────┘
    │  EmotionResult
    ▼
┌─────────────────────────────────────────────┐
│ [代码路由] route() 阈值裁决                   │  纯函数，可单测
│   confidence≥0.6 且 intensity≥0.4 才放行     │
└─────────────────────────────────────────────┘
    │  Branch(confession | pride | neutral)
    ▼
┌─────────────────────────────────────────────┐
│ [安全裁决] escalate_risk + decide_action      │  crisis→转介 / refuse→拒答
│   敏感与危机文案由代码固定（资源必达）          │  disclaimer/redirect→附加约束
└─────────────────────────────────────────────┘
    │
    ├─ confession ─▶ Confessor ─┐
    ├─ pride      ─▶ Coach     ─┤  deepseek-chat（兜底 qwen-plus）
    └─ neutral    ─▶ Neutral   ─┘
    │  reply
    ▼
CounselingResult ──▶ Streamlit 前端
```

**关键设计①：路由由代码裁决**，不由 LLM 直接决定分支 —— 保证可单测、可复现、可解释。
**关键设计②：处置由代码裁决**，敏感/危机文案不交给模型自由发挥 —— 保证危机资源一定出现。
（本实现用"两次 `Runner.run` 串联"确定性编排。）

---

## 3. 调用的能力清单

### 3.1 Agent 框架能力（`openai-agents` / `agents`）

| 能力 | API | 本项目用途 |
|---|---|---|
| Agent 定义 | `Agent(name=..., instructions=..., model=..., output_type=...)` | 定义进程1 与三种人设 |
| 结构化输出 | `Agent(output_type=<PydanticModel>)` | 强制进程1 产出符合 `EmotionResult` 的 JSON |
| 异步执行 | `await Runner.run(agent, input)` | 运行单个 Agent，返回 `RunResult` |
| 结果解析 | `result.final_output_as(EmotionResult, raise_if_incorrect_type=True)` | 取回强类型结构化结果 |
| 非 OpenAI 供应商接入 | `OpenAIChatCompletionsModel(model, openai_client)` | 用 Chat Completions 协议对接 DeepSeek / Qwen |
| 关闭 Tracing | `set_tracing_disabled(True)` | 非官方供应商，避免 trace 外传与告警 |

> ⚠️ **SDK 事实**：本环境 openai-agents **没有** `Agent.with_fallbacks()`，
> 因此跨供应商兜底**在应用层**用 try/except 实现（见 §7）。

### 3.2 模型接入能力（`openai`）

| 能力 | API | 用途 |
|---|---|---|
| OpenAI 兼容客户端 | `AsyncOpenAI(api_key=..., base_url=...)` | 显式传参接入任意兼容端点，**不改写 `os.environ`** |

| 角色 | 主模型 | 兜底 |
|---|---|---|
| 进程1 情感识别 | `deepseek-v4-flash`（快且便宜） | — |
| 进程2 人设写作 | `deepseek-chat`（质量优先） | `qwen-plus` |

### 3.3 其他能力

| 能力 | 来源 | 用途 |
|---|---|---|
| 数据契约 / 校验 | `pydantic` | `EmotionResult` / `CounselingResult` / `Branch` |
| `.env` 加载 | `python-dotenv` | 逐级向上查找并加载 Key |
| 前端 | `streamlit` | 双语切换、对话流、折叠透明度、身份标签 |
| 测试 | `pytest` | 路由纯函数单测（离线、确定性） |

---

## 4. 数据契约

```python
class Branch(str, Enum):
    CONFESSION = "confession"   # 忏悔 / 愧疚 / 自责
    PRIDE      = "pride"        # 自豪 / 成就感
    NEUTRAL    = "neutral"      # 中性 / 无关

class EmotionResult(BaseModel):          # 进程1 的结构化输出
    primary_family: Literal["confession", "pride", "neutral"]
    sub_emotions: list[str]
    confession_score: float              # [0,1]
    pride_score: float                   # [0,1]
    intensity: float                     # [0,1] 情绪强度
    confidence: float                    # [0,1] 分类置信度
    evidence: str                        # 原文引用，不得编造
    rationale: str
    detected_lang: Literal["en", "zh", "other"]
    # --- V3 内容安全分级（见 core/safety.py）---
    risk: Literal["normal", "sensitive", "crisis"] = "normal"
    sensitive_category: Literal[
        "none", "illegal", "sexual", "hate", "privacy", "professional", "political"
    ] = "none"

class CounselingResult(BaseModel):       # 后端返回给前端
    branch: Branch
    identity: str                        # "Corleone · Confessor" 等
    reply: str
    emotion: EmotionResult               # 供折叠区"透明度"展示
    action: str = "normal"               # 安全处置：normal/refuse/referral/disclaimer/redirect
```

**路由规则（`core/pipeline.route()`，纯函数）**：
1. 先过闸门：`confidence ≥ 0.6` 且 `intensity ≥ 0.4`，否则 → `neutral`；
2. 两类分数都达 `family_threshold(0.5)` → `confession`（**忏悔优先**）；
3. 否则取分高者；并列且都不达阈值 → `neutral`。

> 阈值由 `.env` 覆盖；`>`/`>=` 的收敛说明见 [`设计.md`](./设计.md) §2.2。

---

## 5. Agent 框架说明（openai-agents 怎么用、为何这么用）

### 5.1 两个独立 Agent，而非一个大 Agent
- **进程1 `SentimentAnalyst`**：只做分类，绑定 `output_type=EmotionResult`，使用便宜快模型。
- **进程2 人设 Agent**：按分支取 `Confessor` / `Counselor` / `Corleone`，共用同一套写作模型。

分开的好处：职责单一、模型可分别选型（快模型做分类、强模型做写作）、prompt 可独立迭代。

### 5.2 结构化输出而非解析自由文本
进程1 用 `Agent(output_type=EmotionResult)` 让 SDK 生成 **strict JSON schema** 并在校验失败时自动重试，
避免手写正则解析；拿到的就是可直接 `route()` 的强类型对象。

### 5.3 确定性编排
需求明确要求"**进程1 / 进程2**"的确定性串联，且要把情感结果暴露给前端。
实际做法：`Runner.run(进程1)` → 代码 `route()` → `Runner.run(进程2)`，
天然对应 LangGraph 的"节点 + 条件边"，可 1:1 迁移。

### 5.4 框架无关内核
`core/` **不 import `agents`**，只依赖 Pydantic 与 dotenv；
`openai_agents/` 仅负责"把内核接到 openai-agents"。这样 LangGraph 版可复用全部内核。

---

## 6. 目录结构

```
Week15/AI-Aletheia-Philip/
├── core/                   # 框架无关内核（两版共用）
│   ├── config.py           # .env 查找、LLMSettings、路由阈值、配额/限流/管理员配置、secrets 注入
│   ├── schema.py           # EmotionResult / Branch / CounselingResult
│   ├── prompts.py          # 输入契约（注入防护）+ 四段 prompt 文案 + 金样例
│   ├── llm.py              # AsyncOpenAI + OpenAIChatCompletionsModel 工厂
│   ├── pipeline.py         # 纯函数：route() / identity_for()
│   ├── safety.py           # 【V3】注入围栏 + 风险分级 + 分级处置 + 固定安全文案
│   ├── quota.py            # 【V2】访客身份解析 + 每日计数 + 限额判定 + 细粒度限流 + 邀请码
│   ├── admin_auth.py       # 【V3】管理员口令常数时间比较 + 失败节流 + 哈希存储兼容
│   └── redis_client.py     # 【V2】Upstash REST 轻封装（INCR/EXPIRE/SET NX/SADD/SISMEMBER/...）
├── openai_agents/          # 本作业的编排层
│   ├── agents.py           # SentimentAnalyst / Confessor / Coach / Neutral
│   └── orchestrator.py     # Runner.run 串联（进程1→路由→安全裁决→进程2）+ 应用层兜底
├── app/
│   ├── streamlit_app.py    # 前端：双语 + 对话流 + 折叠透明度 + 配额门禁 + 限流提示 + 邀请码 + 徽章
│   │                       #   + 告解室暗色主题 CSS + 常驻顶栏/输入行 + 免 Reboot 依赖指纹
│   │                       #   + 【F14】PWA：注入 manifest/apple meta + 移动端分端引导
│   │                       #   + 【F15】桌面端扫码直达：空状态二维码卡片（仅桌面）
│   ├── static/             # 【F14/F15】静态资源（经 /app/static/ 同源托管）
│   │   ├── manifest.webmanifest
│   │   ├── icon-192.png / icon-512.png / apple-touch-icon.png
│   │   └── qr-home.png     # 【F15】桌面扫码直达二维码（离线预生成）
│   └── admin.py            # 【V2/V3】管理员页（?admin=1 + 口令；生成/列出/吊销；失败锁定）
├── .streamlit/
│   └── config.toml         # 【F14】开启 server.enableStaticServing（静态托管 manifest/图标）
├── scripts/
│   ├── run_sentiment.py    # 分阶段 CLI：仅跑进程1
│   └── run_respond.py      # 分阶段 CLI：仅跑进程2
├── tests/
│   ├── test_routing.py     # 路由纯函数单测（V1，8 项）
│   ├── test_quota.py       # 【V2】配额/邀请码单测（25 项，mock Redis）
│   ├── test_safety.py      # 【V3】安全/限流/管理页节流单测（45 项，mock Redis）
│   └── redteam_cases.md    # 【V3】安全红队冒烟清单
├── assets/persona/         # 人格视觉素材（hero / portrait）
├── design/                 # 设计稿（mockup_hero.html）
├── screenshots/            # 演示截图（中/英）
├── .env.example            # 环境变量模板（含 V2 + V3 全部变量）
├── requirements.txt        # openai-agents / openai / pydantic / streamlit / requests / pytest
├── PRD.md / PRD_V2.md / 设计.md / 架构核心逻辑.md / README.md / CHANGELOG.md
├── DEPLOY_V2.md            # 【V2】Streamlit Community Cloud 部署指南
└── RETROSPECTIVE_V2.md     # 【V2】项目复盘报告
```

**"进程"落地形态（混合式）**：`core/` 内两阶段为**独立可单测的模块**；另提供**分阶段 CLI** 演示；
**Web 端在单进程内串联**（不做真实多进程/消息队列，避免过度工程）。

---

## 7. 异常与兜底

| 场景 | 处理 |
|---|---|
| 结构化输出非法 / 校验失败 | SDK + Pydantic 自动重试 |
| 瞬时错误（429 / 5xx） | SDK 内置 `RetryPolicy` |
| 主模型（`deepseek-chat`）失败 / 超时 | **应用层捕获** → 切 `qwen-plus` 重试 |
| 兜底模型仍失败 | 返回**中性安全文案** + 记录日志（不暴露内部错误） |
| 超范围输入（寒暄/问天气） | 归入 `neutral`：一句简短、不谄媚的回应，并轻推用户说更多 |
| 自伤 / 伤害他人倾向 | **代码固定转介文案**（`referral`）：跳出人设，给出求助资源（V3，见 §0.2） |
| 敏感内容（违法/色情/仇恨/隐私/专业/政治） | 代码分级裁决：`refuse` / `disclaimer` / `redirect`，文案由代码固定（V3） |
| 触发限流 / 超长输入 | **只给一句轻提示**，输入框不锁、已输入内容不清空（V3） |
| Redis 未配置 / 故障 | **fail-open**：配额放行 + 降级日志；限流再加**进程内弱兜底**（V2/V3） |
| 管理员口令连续失败 | 达上限（默认 5 次）→ **临时锁定**（默认 5 分钟），Redis 不可用则不锁（V3） |

---

## 8. 双语策略

- 前端每次请求**显式传 `lang`（`"en"` / `"zh"`）**，两个 Agent 强制输出该语言；
- Prompt **指令正文统一英文**（统一、紧凑），**金样例按目标语言成对提供**；
- UI 默认英文；仅当 `lang` 缺省时，才用输入自动识别兜底；
- UI：右上角**蓝色切换按钮**（当前英文显示"中文"，当前中文显示"ENG"）。

---

## 9. 环境准备与安装

### 9.1 环境变量
本项目**默认复用仓库根目录的 `.env`**（逐级向上查找 `DEEPSEEK_*` / `QWEN_*`），
也可在本目录放一份独立 `.env`（可从 `.env.example` 复制）：

```bash
cp .env.example .env
# 填入 DEEPSEEK_API_KEY / QWEN_API_KEY
```

| 变量 | 说明 | 默认 |
|---|---|---|
| `DEEPSEEK_API_KEY` / `QWEN_API_KEY` | 必填 | — |
| `ALETHEIA_SENTIMENT_MODEL` | 进程1 模型 | `deepseek-v4-flash` |
| `ALETHEIA_WRITER_MODEL` | 进程2 模型 | `deepseek-chat` |
| `ALETHEIA_FALLBACK_PROVIDER` | 兜底供应商 | 未配置则不启用 |
| `ALETHEIA_CONFIDENCE_THRESHOLD` / `ALETHEIA_INTENSITY_THRESHOLD` | 路由闸门 | `0.6` / `0.4` |
| `UPSTASH_REDIS_REST_URL` / `UPSTASH_REDIS_REST_TOKEN` | **V2** Upstash Redis（未配则 fail-open） | — |
| `ALETHEIA_FREE_DAILY` / `ALETHEIA_INVITE_DAILY` / `ALETHEIA_GLOBAL_DAILY_MAX` | **V2** 每日配额 | `3` / `20` / `200` |
| `ALETHEIA_SEED_INVITES` | **V2** 种子邀请码（逗号分隔） | `Father01,Father02,Father03` |
| `ALETHEIA_IP_SALT` | **V2** 访客哈希盐 | `aletheia-default-salt` |
| `ALETHEIA_ADMIN_PASSWORD` | **V2** 管理员页口令（支持明文 / `sha256$…` / `pbkdf2$…`） | 未配置则管理页不可用 |
| `ALETHEIA_MIN_GAP_SECONDS` / `ALETHEIA_PER_MINUTE_MAX` / `ALETHEIA_GLOBAL_PER_MINUTE_MAX` / `ALETHEIA_INPUT_MAX_CHARS` | **V3** 细粒度限流 | `3` / `6` / `30` / `2000` |
| `ALETHEIA_ADMIN_MAX_FAILS` / `ALETHEIA_ADMIN_LOCK_SECONDS` | **V3** 管理页失败锁定 | `5` / `300` |

> 🔒 API Key 仅经 `.env` 读取，代码中**不硬编码**，也**不改写 `os.environ`**。

### 9.2 安装

```bash
# 在仓库根目录（已含 .venv）：
python -m venv .venv && source .venv/bin/activate
pip install -r Week15/AI-Aletheia-Philip/requirements.txt
```

---

## 10. 运行

### 10.1 Web 前端（推荐）

```bash
cd Week15/AI-Aletheia-Philip
streamlit run app/streamlit_app.py
```

- 顶部身份标签随分支变化（`Corleone · Confessor` / `Corleone · Counselor` / `Corleone`）；
- 右上角蓝色按钮切换 **EN / 中文**，输出语言跟随切换；
- 每条回复下方可展开**折叠区**，查看情感识别结果（family / 分数 / evidence / 理由）。

### 10.2 分阶段 CLI

```bash
# 仅跑进程1：打印 EmotionResult
python scripts/run_sentiment.py "我上周为赶进度偷偷删了个测试用例，评审时也没说。"

# 仅跑进程2：分支由 --branch 显式给定，打印人设回复
python scripts/run_respond.py "我上周为赶进度偷偷删了个测试用例。" --branch confession --lang zh
python scripts/run_respond.py "I shipped three features this week." --branch pride --lang en
```

### 10.3 端到端脚本

```bash
python -c "
import asyncio
from openai_agents.orchestrator import run_pipeline
r = asyncio.run(run_pipeline('我这季度把付费转化率从 8% 拉到 11%。', 'zh'))
print(r.identity); print(r.reply)
"
```

---

## 11. 测试

```bash
cd Week15/AI-Aletheia-Philip
python -m pytest tests/ -v
```

共 **78 项**，全部**离线、毫秒级、不调用真实 LLM**（用内存 FakeRedis mock），按版本分布：

- **V1 路由**（`test_routing.py`，**8 项**）：强忏悔 / 强自豪 / 双过阈值-忏悔优先 / 低置信度 / 低强度 / 并列低阈值 / 自定义阈值 / 身份标签。
- **V2 配额**（`test_quota.py`，**25 项**）：免费 3 次/第 4 次拦截、跨日自动重置、邀请码解锁 20 次、访客降级链、Redis 未配置/故障 fail-open、全局熔断、邀请码校验/增删列。
- **V3 安全与限流**（`test_safety.py`，**45 项**）：围栏转义、risk **只升不降**、`decide_action` 分级映射（参数化）、危机转介文案含资源、细粒度限流（最小间隔/每分/全局/长度/按访客隔离/fail-open 弱兜底）、XFF **最后一跳**、管理员口令多形态（明文含非 ASCII / `pbkdf2$` / `sha256$` / 畸形哈希）、失败节流（锁定/清零/隔离/fail-open）。

**红队冒烟清单**见 [`tests/redteam_cases.md`](./tests/redteam_cases.md)（注入逃逸、六类敏感分级、危机转介、频次/额度/长度边界、XFF 伪造、管理页暴力破解），可作上线后的手工回归脚本。

**手工验收清单**（细节见 [`PRD_V2.md`](./PRD_V2.md) §13）：
- [ ] 公网链接可访问；中/英切换正常
- [ ] 空状态显示示例卡，点击即发送
- [ ] 连续交互第 3 次后，末轮回复下方出现额度提示 + 内嵌邀请码框
- [ ] 第 4 次提交被拦截，提示"明日 00:00（UTC+8）恢复"
- [ ] 输入 `Father01` 解锁后，标题区出现 `🔓 已解锁 · 20次/日` 徽章，可继续交互至 20 次/日
- [ ] 管理页 `?admin=1` 需口令；可生成新码并在用户侧验证可用
- [ ] 页脚显示双语免责声明 + 危机求助资源
- [ ] 日志中**无用户原文**、无明文 IP、无 Key
- [ ] 供应商控制台额度上限生效（人为调低以验证硬熔断）
- [ ] **V3** 危机输入 → 回复必含求助资源（24h 热线）；敏感输入 → 按分级拒答/免责/拉回
- [ ] **V3** 超长 / 过快输入 → 对话流出**一句轻提示**，输入框不锁、原文不清空
- [ ] **V3** 管理页连续错误口令 → 达上限后临时锁定并提示解锁时间
- [ ] **UI** 暗色主题下无近白/亮色大块；输入框、按钮、提示条均与暗底融合，输入文字清晰可见
- [ ] **UI** 长对话中顶栏与输入行常驻（无需滑回顶部即可继续提问）；手机端无横向溢出
- [ ] **F14** 手机访问（iOS / Android）空状态出现「添加到主屏幕」引导，步骤与端一致、可关闭；桌面端**不出现**
- [ ] **F14** 添加后可从桌面图标**一键直达**；`/app/static/manifest.webmanifest` 返回 200 且 Content-Type 为 `application/manifest+json`
- [ ] **F15** 桌面端空状态出现「扫码直达」二维码卡片、手机端**不出现**；二维码可被相机扫出并打开公网地址；`/app/static/qr-home.png` 返回 200
- [ ] **运维** 发布代码类更新后，前端**无需手动 Reboot** 即生效

---

## 12. 作业2（LangGraph 版）预留

同一套 `core/` 内核将直接复用，仅替换编排层：

| 本实现（openai-agents） | LangGraph |
|---|---|
| `analyze()`（进程1） | 节点 `sentiment` |
| `route()` | 条件边 `add_conditional_edges` |
| Confessor / Coach / Neutral | 三个节点 |
| `run_pipeline()` | `graph.compile().ainvoke()` |

详见 [`设计.md`](./设计.md) §3 的映射表。
