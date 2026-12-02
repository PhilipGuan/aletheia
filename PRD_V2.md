# PRD V2 — Aletheia 公网版（MVP）

> 版本：v2.0（公网可访问 · 最小可行路径）
> 落盘位置：`Week15/AI-Aletheia-Philip/PRD_V2.md`
> 关系：在 `PRD.md`（V1 本地版）之上增量。V1 的功能契约（进程1 / 路由 / 进程2 / 双语 / schema）**全部保留不变**，本文只描述"从 localhost 走向公网"所需的**增量**。
> 本文档由"V2 三轮 Grill-Me 需求对齐"收敛而成，所有决策均已与需求方确认。

---

## 1. V2 目标与非目标

### 1.1 一句话目标
把 V1（本地可用）**发布到公网**，让任何拿到链接的人都能访问，同时以 **MVP 最小成本**跑通三道守护：**安保（安全边界）、成本守护、安全守护（内容与隐私）**。

### 1.2 目标
- 公网入口可访问（任何人拿到链接可用）。
- **成本可控**：单次/单日/全局三层用量约束 + 供应商账户硬熔断兜底。
- **门槛可控**：匿名免费 **3 次/日**；输入**邀请码**解锁 **20 次/日**；每日 **00:00（Asia/Shanghai）自动恢复**。
- **安全边界清晰**：密钥不外泄、服务端不留存用户原文、有内容免责声与求助资源。
- **UI 升级**：示例提示卡、空状态引导、按分支的轻量人格化配色、页脚声明。
- **可观测**：日志 + 用量计数（不含原文）。

### 1.3 非目标（明确不做）
- 不做用户账号体系 / 登录注册。
- 不做多轮记忆、不做流式输出（沿用 V1 单轮无状态，Q5）。
- 不做支付、不做复杂 RBAC。
- 不追求公网"生产级 SRE"；本阶段目标是把 MVP 路径跑通。

---

## 2. 事实与约束（核查结论，非决策）

| # | 事实 | 结论/影响 |
|---|---|---|
| F1 | **Streamlit Community Cloud 免费版不支持自定义域名**，应用固定挂在 `xxx.streamlit.app` 子域。 | 无法把自有域名指向 Cloudflare，**Cloudflare 的限流/WAF/CDN 在本路线不可用**。 |
| F2 | **Cloudflare 限流是"边缘 HTTP 请求级"，不是业务级配额**；免费版仅 1 条规则、窗口 10s/1min。 | 即便能用，也无法表达"每 IP 免费 3 次 LLM 调用"。**不能替代应用层配额。** |
| F3 | **Cloudflare Turnstile**（人机校验）可作为独立组件嵌入页面，**无需反代**。 | 可选的机器人拦截，MVP 不强制。 |
| F4 | `st.context.ip_address` 在代理/负载均衡后**返回 None**（Streamlit 未开 Tornado `xheaders`）；Community Cloud 正是共享入口 + 代理。 | **"每 IP"限流天然脆弱**，必须做降级（见 §6.3）。 |
| F5 | Community Cloud 空闲约 12 小时休眠、重启即进程内存清零。 | **纯内存计数无法实现"次日恢复"**；每日额度必须落外部存储（Q18）。 |
| F6 | 供应商（DeepSeek / 阿里百炼）控制台可设置账户额度上限。 | 作为**最外层硬熔断**（Q2=乙）。 |

---

## 3. 已对齐决策总表（V2 Round 1–3）

| 轮次 | 决策项 | 结论 |
|---|---|---|
| R1-Q1 | 托管平台 | **Streamlit Community Cloud（免费版）** |
| R1-Q2 | 成本硬熔断 | **供应商账户额度上限**做最终兜底 |
| R1-Q3 | 配额模型 | 免费 **3 次**、邀请码解锁提额（**双限**） |
| R1-Q4 | 匿名策略 | 匿名免费 3 次 + 邀请码 |
| R1-Q5 | 会话形态 | 保持**单轮无状态、不做流式** |
| R1-Q6 | 引导 UI | 双语**示例提示卡 + 空状态引导** |
| R1-Q7 | 人格化 | **按分支轻量配色**（忏悔=冷灰蓝 / 自豪=暖金），不上插画/真人 |
| R1-Q8 | 合规 | 页脚**双语免责声明 + 危机求助资源**；服务端**不记录原文** |
| R1-Q9 | 观测 | **日志 + 用量计数** |
| R2-Q10 | 限流落点 | **会话限流为主 + 尽力解析 `X-Forwarded-For` 做 IP 辅助**（拿不到则降级） |
| R2-Q11 | 邀请码形态 | **多静态码**（可分发给不同人），**需生成入口** |
| R2-Q12 | 额度语义 | 免费额度基准 **3**；**改为"每日重置"**（次日恢复） |
| R2-Q13 | 计数存储 | 倾向内存（**被 Q18 取代**，见下） |
| R2-Q14 | UI 文案 | 采用示例卡 + 分支配色；**忏悔示例改主题**，**中英双语** |
| R2-Q15 | 日志字段 | 含**分阶段耗时**（进程1 / 进程2） |
| R3-Q16 | 邀请码入口 | **应用内管理员页**（口令门禁，Redis 落库）；前端在**语言切换下方**加**不显眼**的邀请码输入入口 |
| R3-Q17 | 邀请码内容 | `Father01` / `Father02` / `Father03` |
| R3-Q18 | 每日重置实现 | **引入 Upstash Redis 免费层**（HTTP REST），以**日期为 key 前缀**实现自动重置 |

> **一致性修正**：R2-Q13 选择"内存计数"，但 R2-Q12（每日重置）与 R3-Q18（Redis）要求跨重启保持，二者冲突。**以 R3-Q18 为准**：每日额度计数落 Redis；`st.session_state` 仅保留**会话内**辅助计数与 UI 状态。

---

## 4. 三大守护总览

```
                     ┌──────────────────────────────────────────┐
公网用户 ──▶ 入口门禁 ─┤ ① 安保：密钥不外泄 / 不存原文 / 免责声明   │
                     │ ② 成本守护：会话 + 每日IP + 全局 三层限额  │
                     │ ③ 安全守护：中立语气 / 危机求助资源 / 脱敏 │
                     └──────────────────────────────────────────┘
                                    │ 通过
                                    ▼
                        V1 管线（进程1 → 路由 → 进程2）
```

| 守护 | 落点 | 关键手段 |
|---|---|---|
| **安保** | 入口 + 运行时 | 密钥仅走平台 secrets；日志脱敏；前端不暴露内部错误 |
| **成本守护** | 调用前 | 会话计数 + 每日每访客计数（Redis）+ 全局日上限（Redis）+ 供应商硬熔断 |
| **安全守护** | 内容 + 页脚 | 服务端**不落原文**；页脚双语免责声明 + 危机求助资源 |

---

## 5. 成本守护：配额与邀请码系统（核心）

> 这是 V2 的增量主战场。目标：**"最稳妥"地实现每日限额的 MVP**——跨重启可靠、次日自动恢复、异常可降级、零运维负担。

### 5.1 存储选型：Upstash Redis（免费层，HTTP REST）

**为什么是它**（对比见 §5.8）：
- **HTTP REST 接口**（`requests` 即可调），**不需要长连接**——在 Streamlit Cloud 这类短生命周期/无状态环境最稳。
- 免费层对 MVP 足够；`INCR` / `EXPIRE` / `SISMEMBER` 全是 O(1)。
- **日期做 key 前缀**即可实现"次日自动恢复"，**无需任何定时任务**。

**配置（secrets）**
```toml
UPSTASH_REDIS_REST_URL   = "https://xxxx.upstash.io"
UPSTASH_REDIS_REST_TOKEN = "xxxx"
```

### 5.2 访客身份解析（`visitor_key`）——应对 F4 的降级设计

```
1) 客户端 IP = st.context.headers 里 X-Forwarded-For 的第一跳
2) 若 1) 缺失 → st.context.ip_address
3) 若 2) 仍为 None → 用会话内 UUID（st.session_state.visitor_id，首次生成后固定）
visitor_key = sha256(f"{ip_or_uuid}|{ALETHEIA_IP_SALT}")[:16]
```

- **IP 可得** → 按 IP 计数，跨会话稳定，是真正的"每人每日"。
- **IP 不可得**（F4 场景）→ 自动降级为**按会话**计数，页面刷新/换标签页即重新计数（可接受的退让）。
- `ALETHEIA_IP_SALT` 为随机盐，**明文 IP 不落库**（只存哈希）。

### 5.3 计数键与自动重置

| 键 | 含义 | 写入方式 |
|---|---|---|
| `alet:q:{visitor_key}:{YYYYMMDD}` | 某访客当日已用次数 | `INCR` + `EXPIRE 172800`（一次 pipeline） |
| `alet:g:{YYYYMMDD}` | 全局当日总次数（防跑飞） | `INCR` + `EXPIRE 172800` |
| `alet:invites` | 有效邀请码集合（Set） | `SADD` / `SISMEMBER` / `SREM` |

- **日期为 key 前缀 ⇒ 次日自然读到新键=0**，旧键由 TTL（48h）自动清理。**无需 cron**。
- `INCR` 与 `EXPIRE` 用 **Upstash `/pipeline`** 一次 HTTP 提交，降低往返与超时面。

### 5.4 额度数值（可在 secrets 覆盖）

| 项 | 值 | 变量 |
|---|---|---|
| 匿名免费 | **3 次/日** | `ALETHEIA_FREE_DAILY=3` |
| 邀请码解锁 | **20 次/日** | `ALETHEIA_INVITE_DAILY=20` |
| 全局日上限（保护，防跑飞） | 200 次/日 | `ALETHEIA_GLOBAL_DAILY_MAX=200` |
| Redis 计数 TTL | 48h | 常量 |

### 5.5 门禁判定流程（服务端，调用 LLM 前）

```python
cap   = INVITE_DAILY if st.session_state.get("invited") else FREE_DAILY
used  = redis_get(f"alet:q:{visitor_key}:{today}")        # 只读
gused = redis_get(f"alet:g:{today}")

if gused >= GLOBAL_DAILY_MAX:          # 全局熔断（最内层）
    block("今日服务已满，请明日再试") ; return
if used >= cap:                        # 个人额度用尽
    block("今日额度已用完，明日 00:00 恢复；有邀请码可解锁更多") ; return

run_pipeline(...)                      # 通过 → 调 LLM
redis_incr(f"alet:q:{visitor_key}:{today}")   # 计数 +1
redis_incr(f"alet:g:{today}")
```

### 5.6 邀请码定义与生成入口

- **定义**：邀请码是字符串，集合唯一来源是 Redis `alet:invites`。
  - **种子码**（Q17）：`Father01`、`Father02`、`Father03`，写在 secrets `ALETHEIA_SEED_INVITES`，应用启动时 `SADD`（幂等）。
  - **生成码**：由管理员页实时生成（随机 `ALET-XXXX-XXXX`，或自定义可读串）。
- **生成入口（Q16=B）：应用内管理员页**，**双重保护**：
  1. 仅在 URL 带 `?admin=1` 时渲染（普通用户不可见）；
  2. 需输入 `ALETHEIA_ADMIN_PASSWORD`（secrets）解锁。
  - 功能：**生成**新码（`SADD`）、**列出**现有码（`SMEMBERS`）、**吊销**（`SREM`）。
- **用户侧验证**：提交码 → `SISMEMBER alet:invites code`；命中则 `st.session_state.invited=True`（本次会话解锁 20 次/日）。
- **Redis 不可用降级**：邀请码校验回退到 secrets 里的**种子码**，保证种子码始终可用。

### 5.7 前端邀请码交互（Q16 指定的交互细节）

**入口位置**：置于**右上角"语言切换按钮"的正下方**，**不显眼**（小号 expander，标题为"有邀请码？/ Have an invite code?"），点开后才出现输入框 + 提交按钮。

**额度用尽时的提醒时机**（严格按 Q16 描述）：**"完成最后一轮交互、触发额度上限后，再提醒用户输入邀请码。"**

```
用户第 N 次提交
   │
   ├─ N < cap ─▶ 正常跑管线 → 返回回复
   │                └─ 计数=N；若 N == cap ⇒ 回复下方追加一条"额度已用完"提示
   │                              并高亮右上角邀请码入口（引导展开）
   │
   └─ N ≥ cap ─▶ 不调 LLM；直接在对话流追加系统提示：
                  「今日免费额度已用完，明日 00:00 恢复。
                    有邀请码？展开右上角"有邀请码？"解锁更多。」
   │
   输入有效邀请码 ─▶ 解锁 20 次/日；提示"已解锁"，可继续对话
```

**文案（双语，草案）**
| 场景 | zh | en |
|---|---|---|
| 入口标题（收起态） | 有邀请码？ | Have an invite code? |
| 输入占位 | 输入邀请码 | Enter invite code |
| 提交成功 | 已解锁，感谢支持。 | Unlocked—thank you. |
| 码无效 | 邀请码无效或已失效。 | Invalid or expired code. |
| 达到上限（末轮后提示） | 今日免费额度已用完，明日 00:00 恢复；有邀请码可继续。 | You've used today's free quota. It resets at midnight; enter an invite code to continue. |

### 5.8 存储选型对比（记录取舍）

| 方案 | 每日重置 | 跨重启 | 依赖成本 | 结论 |
|---|---|---|---|---|
| **A. Upstash Redis** | ✅（日期前缀） | ✅ | 免费层，HTTP | **采用** |
| B. 纯内存 | ❌ | ❌ | 0 | 与 Q12 冲突，弃 |
| C. Supabase / Google Sheets | ✅ | ✅ | 更重、延迟高 | MVP 不选 |

> **Redis 故障时的行为**：本 MVP 采用 **fail-open（放行）+ 告警日志**，理由是 **Q2 的供应商账户硬熔断**已是最终兜底，能在成本失控前截断；相比 fail-closed 导致"全员不可用"，更符合演示可用性优先。该策略写入日志便于后续收紧。

---

## 6. 安保（安全边界）

| 项 | 措施 |
|---|---|
| 密钥 | 仅经平台 **secrets**（`st.secrets`）或本地 `.env` 读取；**严禁硬编码**；`.gitignore` 已兜住 `.env`/`secrets.toml`（V1 已做） |
| 前端错误 | 用户界面只显示**中性提示**；内部异常仅写日志（沿用 V1 前端兜底方式） |
| 日志脱敏 | 沿用 `redact()`：家目录替换为 `~`；IP 只存**哈希**；不回显任何 Key |
| 管理员页 | `?admin=1` + 口令双门禁；口令错误仅提示，不泄露任何码 |
| 可选加固 | Cloudflare **Turnstile**（F3）作为进门机器人拦截，MVP 暂不启用 |

---

## 7. 安全守护（内容与隐私）

| 项 | 措施 |
|---|---|
| 不存原文 | **服务端不持久化用户输入文本**；Redis 只存计数与邀请码，**不含内容**；日志只记元数据（§9） |
| 页脚声明 | 双语免责声明（"非专业心理咨询/医疗建议"）+ **危机求助资源**（如需要：当地心理援助热线） |
| 语气 | 沿用 V1"拒绝灌迷汤、逼你直面真相"，但**不侮辱、不诊断**；越界输入走 neutral 安全回应 |
| 兜底 | 模型全失败 → 中性安全文案（V1 已有） |

**页脚文案（草案）**
> **zh**：Aletheia 提供的是反思性对话，不构成心理/医疗/法律建议。如你正处于危机中，请立即联系当地紧急服务或心理援助热线。
> **en**：Aletheia offers reflective conversation only—not psychological, medical, or legal advice. If you are in crisis, please contact your local emergency services or a crisis hotline immediately.

---

## 8. UI / UX V2 优化

### 8.1 示例提示卡（双语）
空对话时展示 2 组（忏悔 / 自豪）可点击示例，**点击即填入输入框**。

| 分支 | 中文 | English |
|---|---|---|
| 忏悔 | 最近又忍不住暴饮暴食了 | I've been binge-eating again lately. |
| 忏悔 | 没有按时锻炼 | I keep skipping my workouts. |
| 忏悔 | 没有每天固定足够多的时间学习 | I haven't been putting in enough study time each day. |
| 自豪 | 我坚持了三个月终于有了结果 | I stuck with it for three months and it finally paid off. |
| 自豪 | 我在压力下守住了底线 | I held my line under pressure. |
| 自豪 | 我修好了别人都放弃的东西 | I fixed something everyone else had given up on. |

### 8.2 空状态引导
> **zh**：写下来就好——这里不评判对错，只帮你看清它。
> **en**：Just write it down—no judgment here, only clarity.

### 8.3 按分支的轻量人格化配色（不上插画/真人）
- 忏悔分支 → **冷灰蓝**（`#3F5872` 系）
- 自豪分支 → **暖金**（`#B8892B` 系，低饱和）
- 中性 → 沿用现有灰蓝
- 仅变更：身份 pill 边框/文字色、assistant 气泡左侧描边、示例卡悬停色。**不改变布局**。

### 8.4 布局增量（在 V1 基础上）
```
┌ 左：标题 + 身份 pill + 副标题        右：EN/ZH 按钮
│                                        └ 有邀请码？（小 expander，收起态）   ← 新增（Q16）
├────────────────────────────────────────────────
│ 对话流（空时：示例卡 + 空状态引导）                                ← 新增
│ … 回复后：折叠区"透明度"（V1 保留）
│ 命中上限时：末轮回复下方追加限额提示                              ← 新增
├────────────────────────────────────────────────
│ 输入框
└ 页脚：双语免责声明 + 危机求助资源                                ← 新增
```

---

## 9. 观测与日志字段（Q15=B）

每次交互记一条结构化日志（**不含原文**）：

```json
{
  "ts": "2026-12-03T21:04:11+08:00",
  "visitor_key": "a1b2c3d4e5f6a7b8",     // 已哈希，非明文 IP
  "lang": "zh",
  "branch": "confession",
  "allowed": true,
  "invited": false,
  "daily_used": 3,
  "daily_cap": 3,
  "latency_ms": 5120,
  "latency_analyze_ms": 1180,            // 进程1
  "latency_respond_ms": 3810,            // 进程2
  "tokens": {"prompt": 420, "completion": 510},
  "model": "deepseek-chat",
  "error": null
}
```

- 中间件：`logging` 输出到 stdout（Cloud 平台可在日志面板查看）。
- 计数：Redis 的 `alet:q:*` / `alet:g:*` 即用量面板数据源。

---

## 10. 配置与密钥

### 10.1 secrets / .env 结构
```toml
# ---- LLM ----
DEEPSEEK_API_KEY = "..."
DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
QWEN_API_KEY = "..."
# ---- 配额存储 ----
UPSTASH_REDIS_REST_URL = "https://xxxx.upstash.io"
UPSTASH_REDIS_REST_TOKEN = "..."
# ---- V2 业务 ----
ALETHEIA_ADMIN_PASSWORD = "..."
ALETHEIA_SEED_INVITES = "Father01,Father02,Father03"
ALETHEIA_IP_SALT = "<随机盐>"
ALETHEIA_FREE_DAILY = "3"
ALETHEIA_INVITE_DAILY = "20"
ALETHEIA_GLOBAL_DAILY_MAX = "200"
```

### 10.2 读取优先级（保持 core 框架无关）
`core/config.py` 增加 **secrets 注入**，读取顺序：**注入的 secrets → 环境变量 → 默认值**。

```python
_SECRETS: dict[str, str] = {}

def register_secrets(mapping) -> None:      # Web 层启动时注入 st.secrets
    _SECRETS.update({k: str(v) for k, v in mapping.items()})

def _env(name: str, default: str = "") -> str:
    return _SECRETS.get(name) or os.environ.get(name, default).strip()
```

- `core/` **仍不 import streamlit**（框架无关内核原则不破）。
- `load_env()` 由"找不到 `.env` 即报错"改为**软失败**（Cloud 上无 `.env`，靠 secrets 注入）；真正缺 Key 时由 `get_settings()` 精确报"缺哪个变量"。

---

## 11. 目录结构增量

```
Week15/AI-Aletheia-Philip/
├── PRD.md                     # V1
├── PRD_V2.md                  # 本文档
├── requirements.txt           # + requests（Upstash REST）；建议锁版本
├── core/
│   ├── config.py              # +register_secrets() / 软失败 load_env() / 业务阈值
│   ├── quota.py               # 【新增】访客身份解析 + Redis 计数 + 限额判定
│   ├── redis_client.py        # 【新增】Upstash REST 轻封装（INCR/EXPIRE/SADD/SISMEMBER/...）
│   └── ...（V1 unchanged）
├── app/
│   ├── streamlit_app.py       # +示例卡/空状态/分支配色/邀请码入口/限额提示/页脚
│   ├── admin.py               # 【新增】管理员页（?admin=1 + 口令；生成/列出/吊销邀请码）
│   └── config.toml            # 【可选】.streamlit/config.toml 主题与基础设置
└── tests/
    ├── test_routing.py        # V1
    └── test_quota.py          # 【新增】限额判定（mock Redis；跨日/降级/邀请码用例）
```

---

## 12. 部署步骤（Streamlit Community Cloud）

1. 代码推送到 GitHub（V1 已完成 `main` 分支 + `.gitignore`）。
2. share.streamlit.io → New app → 选仓库与 `app/streamlit_app.py`。
3. 在 **App settings → Secrets** 粘贴 §10.1 的 TOML。
4. 在供应商控制台设置**账户额度上限**（Q2 硬熔断）。
5. Upstash 控制台建库 → 取 REST URL 与 Token → 填入 secrets。
6. 部署后按 §13.2 手工验收。
7. （可选）后续接 Cloudflare Turnstile（F3）。

---

## 13. 测试与验收

### 13.1 自动化测试（新增 `tests/test_quota.py`，mock Redis）
- 免费额度：第 4 次被拦，第 1–3 次放行。
- 每日重置：`YYYYMMDD` 跨日后计数从 0 起。
- 邀请码：无效码不解锁；种子码/生成码可解锁至 20 次/日。
- 降级：IP 不可得 → 回退会话键；Redis 故障 → fail-open（放行）。
- 全局熔断：`gused ≥ GLOBAL_DAILY_MAX` → 全员拦截。

### 13.2 手工验收清单
- [ ] 公网链接可访问；中/英切换正常。
- [ ] 空状态显示示例卡，点击即填入输入框。
- [ ] 连续交互第 3 次后（达上限），**末轮回复下方**出现邀请码提示；右上角入口高亮。
- [ ] 第 4 次提交被拦截，提示"明日 00:00 恢复"。
- [ ] 输入 `Father01` 解锁后，可继续交互至 20 次/日。
- [ ] 管理页需 `?admin=1` + 口令；可生成新码并在用户侧验证可用。
- [ ] 页脚显示双语免责声明 + 危机求助资源。
- [ ] 日志中**无用户原文**、无明文 IP、无 Key。
- [ ] 供应商控制台额度上限生效（人为调低以验证硬熔断）。

---

## 14. 里程碑（Gate）

| Gate | 内容 | 状态 |
|---|---|---|
| V2-G0 | V2 需求对齐（本轮 Grill-Me，R1–R3） | ✅ |
| V2-G1 | V2 PRD 产出（本文档） | ✅ |
| V2-G2 | `core/quota.py` + `core/redis_client.py` + 配置注入 | ✅ |
| V2-G3 | 前端：邀请码入口 / 限额提示 / 示例卡 / 空状态 / 分支配色 / 页脚 | ✅ |
| V2-G4 | 管理员页（生成/列出/吊销） | ✅ |
| V2-G5 | 依赖锁定 + 测试（`test_quota.py`） | ✅ |
| V2-G6 | 部署到 Community Cloud + 手工验收 | ✅ |
| V2-G7 | （长期）作业2：LangGraph 版 | ⬜ |

---

## 15. 范围外 / 后续

- **作业2**：LangGraph 版（共用 `core/` 内核；节点=进程1 / 路由条件边 / 进程2）。
- **V3 候选**：Cloudflare Turnstile 反机器人、真实多轮记忆、用户账号与额度绑定、更细的角色 RBAC、结构化用量看板。
- **暂不做**：支付、多租户、跨模态。

---

## 16. 决策记录（V2 追加，Round 1–3）

| # | 决策 | 结论 |
|---|---|---|
| V2-R1-Q1 | 托管 | Streamlit Community Cloud（免费版） |
| V2-R1-Q2 | 成本兜底 | 供应商账户额度上限（硬熔断） |
| V2-R1-Q3/Q4 | 配额 | 匿名免费 3 次 + 邀请码解锁 |
| V2-R1-Q5 | 会话 | 单轮无状态，不做流式 |
| V2-R1-Q6/Q7 | UI | 示例卡 + 空状态 + 分支轻量配色 |
| V2-R1-Q8 | 合规 | 页脚免责 + 危机资源；不存原文 |
| V2-R1-Q9 | 观测 | 日志 + 用量计数 |
| V2-R2-Q10 | 限流 | 会话为主 + XFF 尽力 IP 辅助（降级） |
| V2-R2-Q11/Q17 | 邀请码 | 多静态码 `Father01/02/03`（可扩充） |
| V2-R2-Q12 | 额度语义 | 每日重置（次日恢复） |
| V2-R2-Q13/R3-Q18 | 存储 | **Upstash Redis**（取代内存） |
| V2-R2-Q14 | 文案 | 忏悔示例改主题；中英双语 |
| V2-R2-Q15 | 日志 | 含分阶段耗时 |
| V2-R3-Q16 | 生成入口 | 应用内管理员页（口令 + Redis） |
| V2-R3-Q18 | 每日重置 | 日期 key 前缀 + TTL，无 cron |
