# 版本迭代记录 — Corleone（AI 谘议系统 · openai-agents 版）

> 本文汇总本项目的**版本迭代轨迹**，便于后续开发对齐与交付追溯。
> 约定：按「迭代批次」倒序/顺序记录，每次合并到 `main` 后**追加一节**；标注日期与提交哈希。
> 相关文档：[`README.md`](./README.md)（总览）、[`设计.md`](./设计.md)（技术决策 + UI 规范）、
> [`PRD.md`](./PRD.md) / [`PRD_V2.md`](./PRD_V2.md)（需求）、[`RETROSPECTIVE_V2.md`](./RETROSPECTIVE_V2.md)（复盘）。

---

## 迭代一览

| 迭代 | 日期 | 提交 | 一句话 |
|---|---|---|---|
| **V1 · MVP** | 2026-12-03 | `c5793ac` | openai-agents 版：进程1 / 代码路由 / 进程2 / 双语 / 单测 |
| **V2 · 公网版** | 2026-12-03 | `5dda5b3`、`08f2052`、`39468bb` | 每日配额 / 邀请码 / 管理员页 / 部署 / UI 首轮 |
| **V2 · 品牌与交互** | 2026-12-03 | `1b52c09`、`2b4e8b0` | 人格具象化 Hero / 更名 Corleone / 发送后定位 |
| **V3 · 安全增量** | 2026-12-04 | `f7fb592` | 注入防护 / 分级处置 / 细粒度限流 / 管理页加固 |
| **V3 · 文档** | 2026-12-05 | `2d86f16` | README 项目总览 + V3 增量说明 |
| **UI · 告解室方向 B** | 2026-12-05 | `527c4d2` | 深胡桃暗底 / 象牙 / 黄铜；常驻顶栏与输入行 |
| **V3.1 · 收敛与运维** | 2026-12-06 | `526774a`、`b7c85cd` | 输入框融合 / 暗色控件统一 / **免手动 Reboot** |
| **文档 · UI 规范升级** | 2026-12-06 | `4259ff5`、`34449ee` | 设计.md §4 UI 规范 + README 同步 |
| **F14 · 手机端快捷入口** | 2026-12-07 | `21eba85` | PWA「添加到主屏幕」+ 图标/manifest + iOS/Android 分端引导 |
| **F15 · 桌面扫码直达** | 2026-12-07 | `1696039` | 电脑端空状态二维码卡片：手机扫码即在手机上打开（离线预生成 PNG） |

> 当前状态：**V3.1 + F14 + F15**（V2 公网版 + V3 安全增量 + UI「告解室」方向 B + 运维自动生效 + 手机端快捷入口 + 桌面扫码直达）。
> 公网地址（Streamlit Community Cloud）：`https://aletheia-philip.streamlit.app/`

---

## F14 · 手机端快捷入口（PWA「添加到主屏幕」）（2026-12-07）

**提交**：`21eba85`

### 目标
用户想在手机上用本产品时，**从桌面一键直达**，而不是先去浏览器里检索 / 翻收藏。

### 新增
- **归位文件**：`app/static/`（`manifest.webmanifest` + `icon-192/512` + `apple-touch-icon`），
  经 `.streamlit/config.toml` 的 `server.enableStaticServing` 由 `/app/static/<file>` **同源托管**。
- **`<head>` 注入**：`_inject_pwa_head()` 把 `manifest` / `apple-touch-icon` / `apple-mobile-web-app-*`
  / `theme-color` 写进父文档 `<head>`（固定 id 幂等，重复运行不叠加）。
- **分端轻提示**：`mobile_os()` 读 `st.context.headers` 的 User-Agent 判定 `ios` / `android` / 桌面；
  空状态**仅移动端**渲染一句**可关闭**的引导，按端给对应步骤（iOS「分享」／Android「⋮」），桌面端不出现。
- **MIME 兜底**：注册 `.webmanifest → application/manifest+json`，规避部分 Linux 环境系统 mime 库
  不认该扩展名而退回 `octet-stream`、致 Android 拒绝解析 manifest。

### 验证
- 桌面 `1280×900`：`<head>` 已注入 manifest/apple-icon/theme-color，引导**不出现**，无横向溢出。
- 模拟 **iPhone 15 / Pixel 9**：引导出现且步骤**随端变化**、可关闭、无横向溢出、console 无报错。
- `/app/static/*` 均返回 200；manifest 为 `application/manifest+json`，图标为 `image/png`。

### 边界
- **iOS**：添加到主屏幕后可**全屏**运行（`apple-mobile-web-app-capable`）。
- **Android**：得「快捷图标」一步直达；托管平台不提供 `Service-Worker-Allowed` 头，
  **无法**注册根作用域 SW → 升不到完整 WebAPK 安装。

---

## F15 · 桌面扫码直达（电脑读到、手机打开）（2026-12-07）

**提交**：`1696039`

### 目标
用户在**电脑上**看到本产品、想换到**手机**继续用——扫个码即可，无需手动输入网址。与 F14 互补。

### 新增
- **离线预生成二维码**：一次性生成 PNG（编码公网地址 `https://aletheia-philip.streamlit.app/`），
  象牙底 `#ede6d8` + 深胡桃模块 `#14110e`（约 13:1 对比度），存 `app/static/qr-home.png`，
  经 `/app/static/` **同源托管**；应用本身**不引入任何二维码运行时依赖**（生成脚本在仓库外，产物入库）。
- **桌面端卡片**：空状态在**桌面端**（`not mobile_os()`）渲染一张低调卡片
  （`st.container(key="alet_qr")`，复用 `--surface` + 黄铜左描边），与手机端 a2hs 提示**对称**；
  移动端不出现，两者互补。

### 验证
- 桌面 `1280×900`：卡片出现（`--surface` 底 + `--brass` 左描边、图片加载成功），无横向溢出、console 无报错。
- 模拟 **iPhone 15 / Pixel 9**：卡片**不出现**（改为 a2hs 引导）。
- 二维码经 Chrome `BarcodeDetector` 独立解码，回读 `https://aletheia-philip.streamlit.app/`。
- `/app/static/qr-home.png` 返回 200 且 Content-Type 为 `image/png`。

### 边界
- 二维码编码的是**公网地址**（非 localhost）；本地预览时卡片照常显示，但扫描会打开线上站点。

---

## V3.1 · 暗色收敛与运维自动生效（2026-12-06）

**提交**：`526774a`、`b7c85cd`

### 修复
- **输入框「暗框嵌近白板」**：`stChatInput` 内层还包了一层近白 wrapper（`st-emotion-*`，bg `rgb(248,248,247)`），
  只覆盖外层不够 → 压回 `--surface`，去内描边；发送键去底、仅留黄铜图标。
- **暗色控件统一收敛**：
  - `stAlert` 内层浅蓝底 `stAlertContainer`（`rgb(237,245,255)`）压回透明，让黄铜色调透出；链接转黄铜色。
  - `stTextInputField` 该 testid **落在 `<input>` 本体**（非外层容器），修正后邀请码输入文字恢复象牙色、
    caret 黄铜、补 placeholder（此前文字在暗底上不可见）。
  - 通用 secondary 按钮（含邀请码按钮）亮色主题默认纯白底 → 统一压回暗色表面。
  - `:root` 声明 `color-scheme: dark`，原生控件/滚动条走暗色。
  - 用户头像 emoji 统一为 `--muted` 色。

### 新增
- **免手动 Reboot 自动生效**：入口处对 `core/`、`openai_agents/` 源码算**依赖指纹**
  （文件名 + 大小 + mtime），指纹变化时把相关模块从 `sys.modules` 摘除并清 Streamlit 缓存后再 import。
  解决「入口新、依赖旧」错配（线上 `AttributeError`）导致的"每次重大更新需人工 Reboot"。

> ⚠️ **边界**：仅覆盖 **Python 代码类更新**；若改 `requirements.txt`（依赖包变动），
> Streamlit Cloud 仍需一次重建 —— 平台层限制。

### 验证
- 桌面 `1280×900` + 手机 `390×844` 双端：无近白/亮色大块、无横向溢出、console 无报错。
- `pytest` 全绿：**78 passed**（8 routing / 25 quota / 45 safety）。

---

## UI · 「告解室」方向 B（2026-12-05）

**提交**：`527c4d2`

### 变更
- 视觉方向定为 **方向 B「告解室 The Confessional」**：深胡桃木暗底 + 象牙正文 + 黄铜强调 + 衬线标题
  （`Playfair Display` / `Inter`）；助手化身印「C」印章，用户为中性 emoji。
- **常驻外壳（App Shell）交互**：注入 CSS `sticky` 把顶栏（标题 / 语言 / 邀请码）与输入行固定在视口，
  对话区独立滚动 → 长对话中无需滑回顶部即可继续提问。
- 修复 Streamlit 中容器 `sticky` 不生效、多语言 Key 缺失等前端问题。

> 落盘流程：先在外置模拟稿 `padow-ai/ui-sim/index.html` 离线验证，再翻译为 `streamlit_app.py` 的 CSS/JS 注入。

---

## V3 · 安全与滥用防护（2026-12-04）

**提交**：`f7fb592`　|　规格见 [`PRD_V2.md`](./PRD_V2.md)，红队清单见 [`tests/redteam_cases.md`](./tests/redteam_cases.md)

### 新增
- **内容安全**（`core/safety.py`）：
  - 注入防护：用户原文包进 `<user_message>…</user_message>` 围栏 + 转义闭合标签；system 侧「输入契约」声明标签内是数据非指令。
  - 风险分级：进程1 输出 `risk ∈ {normal, sensitive, crisis}` + `sensitive_category`；代码层关键词**只升不降**。
  - 分级处置 `decide_action`：crisis→`referral`（代码固定转介文案，资源必达）/ illegal·sexual·hate·privacy→`refuse` /
    professional→`disclaimer` / political→`redirect` / normal→`normal`。
- **滥用防护**（`core/quota.py` 细粒度限流）：同访客最小间隔 3s（静默忽略）、每分 6 次、全局每分 30 次、
  单次输入 2000 字；触达仅给一句轻提示，**不锁输入框、不清空原文**；Redis 故障 fail-open + 进程内弱兜底。
- **管理页加固**（`core/admin_auth.py`）：口令 `hmac.compare_digest` 常数时间比较 + 失败节流锁定（默认 5 次 / 5 分钟）
  + 存储兼容（明文 / `sha256$` / `pbkdf2$`）。
- **测试与清单**：`tests/test_safety.py`（45 项）、`tests/redteam_cases.md`。

---

## V2 · 品牌与交互迭代（2026-12-03）

**提交**：`1b52c09`、`2b4e8b0`

### 新增
- 人格具象化：空对话 Hero 开场大图 + 首次交互后「飞」入顶栏角落成小像；按分支配色（忏悔冷灰蓝 / 自豪暖金）。

### 变更 / 修复
- 品牌更名 **Corleone**（原 Aletheia），身份标签 `Corleone · Confessor` / `Corleone · Counselor` / `Corleone`。
- 修复顶栏遮挡；新增**发送后定位到最新问题**（新问题靠上、答案在其下方展开）。

---

## V2 · 公网版（2026-12-03）

**提交**：`5dda5b3`、`08f2052`、`39468bb`　|　规格见 [`PRD_V2.md`](./PRD_V2.md)，部署见 [`DEPLOY_V2.md`](./DEPLOY_V2.md)

### 新增
- **每日配额**：匿名 3 次/日、邀请码 20 次/日、全局 200 次/日熔断；日期前缀 key 实现**次日 00:00（UTC+8）自动恢复**，无需定时任务。
- **邀请码**：种子码 `Father01/02/03` + 管理员页动态生成 `ALET-XXXX-XXXX`，落 Redis 集合。
- **管理员页**：`?admin=1` + 口令，生成 / 列出 / 吊销邀请码。
- **存储**：Upstash Redis（HTTP REST，免费层）。
- **访客识别**：`X-Forwarded-For 最后一跳 → st.context.ip_address → 会话 UUID`，只存加盐 SHA256 哈希，不落明文 IP。
- **降级**：Redis 不可用 → fail-open（放行 + 降级日志），由供应商账户额度硬熔断兜底。
- **UI 首轮**：双语示例卡、空状态引导、分支配色、额度提示内嵌邀请码框、解锁徽章、新回复自动滚到底。
- 页脚双语免责声明 + 危机求助资源；服务端不记录用户原文。

### 修复
- 锁依赖版本 + 包名改为 `openai-agents`（云端导入失败）。

---

## V1 · MVP（2026-12-03）

**提交**：`c5793ac`　|　需求见 [`PRD.md`](./PRD.md)

### 新增
- openai-agents 版 MVP：**进程1 情感识别 → 代码路由 `route()` → 进程2 人设写作**。
- 三支柱之一：框架无关内核 `core/`（不 import `agents` / `streamlit`）。
- 数据契约：`EmotionResult` / `Branch` / `CounselingResult`（Pydantic 结构化输出）。
- 中英双语（前端显式传 `lang` + 中英两套金样例）。
- 分阶段 CLI（`scripts/run_sentiment.py` / `run_respond.py`）。
- 路由纯函数单测 `tests/test_routing.py`（8 项）。

---

## 进行中 / 待办（未发布）

- （暂无）

> 维护提示：新功能合并后，请在上方「迭代一览」补一行，并在正文新增一节（分类：新增 / 变更 / 修复 / 文档 / 边界说明）。
