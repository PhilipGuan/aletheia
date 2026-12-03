# Corleone V2 项目复盘报告

> 版本：V2.0（公网版）
> 日期：2026-12-03
> 基线：V1（本地可运行的 openai-agents 版）
> 目标：把 V1 发布到公网，以 MVP 最小成本跑通**成本守护 / 门槛控制 / 安全边界**三道防线

---

## 1. 一句话总结

V2 在 V1 功能不变的前提下，用 **Upstash Redis + 日期前缀 key** 实现了"每日自动重置"的配额系统，用 **邀请码 + 管理员页** 实现了门槛控制，用 **Streamlit Community Cloud + secrets 注入** 实现了零运维公网部署。从需求对齐到上线共经历 **3 轮 Grill-Me 需求对齐 → PRD → 编码 → 本地自测 → 部署 → 线上验收 → UI 迭代** 七个阶段。

---

## 2. 目标与约束

### 2.1 V2 目标
- 公网入口可访问（任何人拿到链接可用）
- **成本可控**：单次/单日/全局三层用量约束 + 供应商账户硬熔断兜底
- **门槛可控**：匿名免费 3 次/日；邀请码解锁 20 次/日；次日 00:00（UTC+8）自动恢复
- **安全边界清晰**：密钥不外泄、服务端不留存用户原文、有内容免责声明与求助资源
- **UI 升级**：示例卡、空状态引导、按分支配色、页脚声明

### 2.2 关键事实约束（经 WebSearch 核实）

| # | 事实 | 影响 |
|---|---|---|
| F1 | Streamlit Community Cloud 免费版不支持自定义域名 | Cloudflare 反代不可用 |
| F2 | Cloudflare 限流是边缘 HTTP 级，免费版仅 1 条规则 | 不能替代应用层配额 |
| F3 | Cloudflare Turnstile 可独立嵌入 | MVP 不启用，留作 V3 |
| F4 | `st.context.ip_address` 在代理后返回 None | "每 IP"限流天然脆弱，须降级 |
| F5 | Community Cloud 空闲 ~12h 休眠、重启内存清零 | 纯内存无法实现"次日恢复" |
| F6 | 供应商控制台可设账户额度上限 | 作为最外层硬熔断 |

---

## 3. 调用的工具与技术栈

| 类别 | 工具 | 版本 | 用途 |
|---|---|---|---|
| 托管 | Streamlit Community Cloud | 免费版 | 公网部署，从 GitHub `main` 分支自动拉取 |
| 配额存储 | Upstash Redis（HTTP REST） | 免费层 | 每日计数 + 邀请码集合，`requests` 调用 |
| Agent 框架 | openai-agents | 0.20.0 | 进程1 情感识别 + 进程2 人设写作 |
| LLM 接入 | openai | 2.46.0 | `AsyncOpenAI` 对接 DeepSeek/Qwen |
| 数据契约 | pydantic | 2.14.4 | `EmotionResult` / `CounselingResult` |
| 前端 | streamlit | 1.67.0 | 对话流、双语、折叠区、配额门禁 |
| HTTP 客户端 | requests | 2.34.2 | Upstash REST 调用 |
| 配置 | python-dotenv | 1.2.2 | `.env` 加载 |
| 测试 | pytest | 9.2.0 | 路由 + 配额单测（mock Redis） |
| 密钥管理 | Streamlit Secrets | — | 平台加密存储，运行时注入 |
| 版本控制 | git + GitHub | — | 代码推送触发自动部署 |

### 3.1 openai-agents 用到的 API

| API | 用途 |
|---|---|
| `Agent(output_type=EmotionResult)` | 进程1 结构化输出（strict JSON schema） |
| `Runner.run(agent, input)` | 异步执行单个 Agent |
| `result.final_output_as(EmotionResult)` | 取回强类型结果 |
| `OpenAIChatCompletionsModel(model, openai_client)` | 非 OpenAI 供应商接入 |
| `set_tracing_disabled(True)` | 关闭 trace 上传（非官方供应商） |

> ⚠️ 本环境没有 `Agent.with_fallbacks()`，跨供应商兜底在**应用层**用 try/except 实现。

---

## 4. 逐步实现过程

### 阶段 1 · 需求对齐（3 轮 Grill-Me）

用 Grilling 技能把"公网发布"拆解成决策树，每轮问当前 frontier 的全部问题：

- **R1**（9 问）：托管平台、成本熔断、配额模型、匿名策略、会话形态、引导 UI、人格化、合规、观测
- **R2**（6 问）：限流落点、邀请码形态、额度语义、计数存储、UI 文案、日志字段
- **R3**（3 问）：邀请码入口位置、邀请码内容、每日重置实现方式

**关键冲突与修正**：R2-Q12 要"每日重置"，R2-Q13 选了"内存计数"，但 F5（休眠清零）下二者矛盾。R3-Q18 修正为 **Upstash Redis**。

### 阶段 2 · PRD 产出

输出 `PRD_V2.md`，包含：目标/非目标、事实约束 F1–F6、决策总表 R1–R3、三大守护、配额与邀请码系统（核心）、安保、安全守护、UI/UX、日志字段、配置密钥、目录增量、部署步骤、测试验收、里程碑 G0–G7、决策记录。

**用户批准后才进入编码**。

### 阶段 3 · 编码实现

按依赖顺序自底向上实现，每一步编译验证：

```
3.1 core/config.py        — register_secrets() / 软失败 load_env() / QuotaConfig / Upstash & 邀请码配置
3.2 core/redis_client.py  — Upstash REST 轻封装（INCR/EXPIRE/SADD/SISMEMBER/SREM/SMEMBERS）
3.3 core/quota.py         — 访客身份解析 + 每日计数 + 限额判定 + 邀请码（框架无关，不 import streamlit）
3.4 app/streamlit_app.py  — 前端：配额门禁 + 邀请码入口 + 示例卡 + 分支配色 + 页脚
3.5 app/admin.py          — 管理员页：口令门禁 + 生成/列出/吊销
3.6 tests/test_quota.py   — 25 项单测（FakeRedis mock）
3.7 requirements.txt      — 锁定全部版本（修正 agents → openai-agents）
3.8 .env.example          — 补齐 V2 全部变量
```

**编码原则**：
- `core/` 框架无关，不 import streamlit / agents，供 LangGraph 版复用
- `quota.py` 的 `decide()` 是纯函数（传 client + vk + day + invited + cfg），可单测
- Redis 故障一律 fail-open，由供应商硬熔断兜底

### 阶段 4 · 本地自测

```bash
python -m pytest -q          # 33 passed
python -m py_compile ...     # 编译检查
streamlit run app/streamlit_app.py  # 本地跑通
```

### 阶段 5 · 部署到 Streamlit Community Cloud

1. GitHub 建空仓库 `aletheia`（不勾 README/.gitignore/license，避免推送冲突）
2. 本地提交 V2 改动 → `git remote add origin` → `git push`
3. Upstash 建库（Redis / Regional / Singapore），取 REST URL + Token
4. Cloud Create app：Repository=`PhilipGuan/aletheia`、Branch=`main`、Main file=`app/streamlit_app.py`、Python=3.12
5. 粘贴 Secrets TOML（平铺结构，18 个键）
6. Deploy → 自动构建

**部署中遇到的坑**：`requirements.txt` 写的是 `agents` 而非 `openai-agents`，导致云端 `from agents import Runner` 失败。修正包名 + 锁版本后推送，自动重新部署成功。

### 阶段 6 · 线上验收

按 PRD_V2 §13.2 逐条验收：配额触发、邀请码解锁、`?admin=1` 管理页、日志脱敏。全部通过。

### 阶段 7 · UI 迭代（线上体验驱动）

根据线上实操体验，做了三项优化并本地验证后再 push：

1. **额度提示内嵌邀请码框**：免费额度耗尽提示正下方渲染紧凑输入框，视线不用移到右上角
2. **解锁徽章**：标题区常驻 `🔓 已解锁 · 20次/日`，让用户感知额度提升
3. **自动滚到底**：`components.html` 注入 JS，每次渲染后 `scrollTo` 到页面底部

---

## 5. 核心实现详解

### 5.1 每日配额：日期前缀 key（无需定时任务）

```python
# key 里带日期，次日自然读到新键=0
def daily_key(vk, day):   return f"alet:q:{vk}:{day}"
def global_key(day):      return f"alet:g:{day}"

# 判定
def decide(client, vk, day, invited, cfg):
    cap = cfg.invite_daily if invited else cfg.free_daily
    if not client.enabled: return Decision(True, "ok", 0, cap, degraded=True)
    try:
        gused = client.get_int(global_key(day))      # 全局计数
        used  = client.get_int(daily_key(vk, day))    # 每访客计数
    except RedisError:
        return Decision(True, "ok", 0, cap, degraded=True)  # fail-open
    if gused >= cfg.global_daily_max: return Decision(False, "global", used, cap)
    if used  >= cap:                return Decision(False, "quota",  used, cap)
    return Decision(True, "ok", used, cap)

# 记录使用（一次 pipeline 提交 INCR + EXPIRE）
def register_use(client, vk, day, cfg):
    used = client.incr_with_ttl(daily_key(vk, day), cfg.count_ttl_seconds)
    client.incr_with_ttl(global_key(day), cfg.count_ttl_seconds)
    return used
```

**设计要点**：
- 判定在 **调用 LLM 之前**，不通过则不消耗 LLM 额度
- 计数在 **LLM 成功之后**，避免失败请求也扣额度
- `count_ttl_seconds=172800`（48h）仅用于清理过期键，不参与重置逻辑
- 中国时区用 `timezone(timedelta(hours=8))`，不依赖 tzdata

### 5.2 访客身份：三级降级

```
X-Forwarded-For 首跳 → st.context.ip_address → 会话 UUID（st.session_state.visitor_id）
visitor_key = sha256(f"{raw}|{ALETHEIA_IP_SALT}")[:16]
```

- IP 可得 → 跨会话稳定计数（真正的"每人每日"）
- IP 不可得（F4）→ 按会话计数，刷新即重置（可接受的退让）
- 明文 IP 不落库，只存加盐哈希

### 5.3 邀请码：双存储 + 管理员页

| 类型 | 存储 | 校验 |
|---|---|---|
| 种子码 | secrets `ALETHEIA_SEED_INVITES` | 始终有效，Redis 故障时兜底 |
| 动态码 | Redis 集合 `alet:invites` | `SISMEMBER` 校验 |

管理员页 `?admin=1` + `ALETHEIA_ADMIN_PASSWORD` 双重保护：
- 生成：`generate_code()` → `SADD`
- 列出：`SMEMBERS` ∪ 种子码
- 吊销：`SREM`（种子码受保护，只能改 secrets 移除）

### 5.4 前端配额交互（"末轮后提醒"）

```python
# 1. 调用前门禁
decision = quota.decide(...)
if not decision.allowed:
    messages.append({"role":"system","notice": notice})
    invite_highlight = True
    rerun()

# 2. LLM 成功后计数
used = quota.register_use(...)

# 3. 末轮后提醒（完成最后一轮交互，触发上限后才提示）
if used is not None and used >= decision.cap:
    messages.append({"role":"system","notice": notice})
    invite_highlight = True
    rerun()
```

**交互要点**：用户完成第 3 次交互后，回复正常显示，**之后**才出现额度提示 + 邀请码入口展开，而不是在第 3 次提交时就拦截。

### 5.5 secrets 注入（不改写 os.environ）

```python
# core/config.py
_SECRETS: dict[str, str] = {}
def register_secrets(mapping):
    _SECRETS.update({str(k): str(v) for k, v in dict(mapping).items()})
def _env(name, default=""):
    raw = _SECRETS.get(name)                      # 1. 注入的 secrets
    if raw is None: raw = os.environ.get(name, default)  # 2. 环境变量
    return str(raw).strip()                        # 3. 默认值

# app/streamlit_app.py
@st.cache_resource
def _bootstrap():
    register_secrets(dict(st.secrets))   # 平台 secrets 注入
    client = get_redis_client()
    quota.ensure_seed_invites(client, get_seed_invites())
    return client
```

云端无 `.env`，全靠 `st.secrets` 注入；本地有 `.env` 时也兼容。

---

## 6. 遇到的问题与解决

| 问题 | 根因 | 解决 |
|---|---|---|
| 云端 `from agents import Runner` 失败 | `requirements.txt` 写的是 `agents`，但 PyPI 包名是 `openai-agents` | 改为 `openai-agents==0.20.0` 并锁全部版本 |
| `set_tracing_disabled` 可能在不同版本不存在 | openai-agents 版本间 API 差异 | 包进 try/except，失败静默 |
| Streamlit Cloud 错误信息脱敏，看不到根因 | 平台安全策略 | 依赖本地复现 + 日志；锁版本后问题消失 |
| `st.context.ip_address` 在云端为 None | F4（代理后 Tornado 未开 xheaders） | 三级降级：XFF → ip_address → 会话 UUID |
| 内存计数无法"次日恢复" | F5（休眠清零） | 改用 Upstash Redis + 日期前缀 key |
| 新回复需要手动滚动 | Streamlit 默认追加到末尾 | `components.html` 注入 JS `scrollTo` |

---

## 7. 测试策略

**自动化测试**（33 项，全部离线）：
- `test_routing.py`（8 项）：路由纯函数，V1 已有
- `test_quota.py`（25 项）：用内存 `FakeRedis` mock，覆盖
  - 免费 3 次/第 4 次拦截
  - 跨日自动重置
  - 邀请码解锁 20 次
  - IP 优先与会话降级
  - Redis 未配置/故障 fail-open + degraded 标记
  - 全局熔断
  - 邀请码校验/增删列
  - `today_str()` 中国时区正确性

**手工验收**（PRD_V2 §13.2）：公网实测配额触发、邀请码解锁、管理页、日志脱敏。

---

## 8. 安全设计

| 维度 | 措施 |
|---|---|
| 密钥 | 仅走平台 secrets（加密存储）；`.gitignore` 兜住 `.env`/`secrets.toml`；代码不硬编码 |
| 用户原文 | 服务端**不记录**到日志；只存 visitor_key 哈希、branch、used、cap、latency_ms |
| IP | 只存加盐 SHA256 哈希，不落明文 |
| 内容 | 页脚双语免责声明 + 危机求助资源；prompt 内含自伤跳出条款 |
| 成本 | 三层配额（免费/邀请码/全局）+ 供应商账户硬熔断 |
| 管理页 | `?admin=1` 隐藏入口 + 口令门禁 + 种子码写保护 |

---

## 9. 里程碑完成情况

| Gate | 内容 | 状态 |
|---|---|---|
| V2-G0 | V2 需求对齐（3 轮 Grill-Me） | ✅ |
| V2-G1 | V2 PRD 产出 | ✅ |
| V2-G2 | `core/quota.py` + `redis_client.py` + 配置注入 | ✅ |
| V2-G3 | 前端：邀请码入口 / 限额提示 / 示例卡 / 空状态 / 分支配色 / 页脚 | ✅ |
| V2-G4 | 管理员页（生成/列出/吊销） | ✅ |
| V2-G5 | 依赖锁定 + 测试（`test_quota.py`） | ✅ |
| V2-G6 | 部署到 Community Cloud + 手工验收 | ✅ |
| V2-G7 | （长期）作业2：LangGraph 版 | ⬜ |

---

## 10. 经验与教训

### 10.1 做对的
- **事实先于决策**：用 WebSearch 核实 F1–F6，避免在不可行的路线上浪费时间（如 Cloudflare 反代）
- **Grill-Me 决策树**：把"公网发布"拆成 18 个问题逐个确认，没有 silently assumed 的决策
- **框架无关内核**：`core/` 不依赖 streamlit，配额逻辑可单测、可迁移到 LangGraph
- **fail-open + 硬熔断**：Redis 故障时放行而非拒绝，可用性优先，成本由供应商兜底
- **日期前缀 key**：零运维实现"每日重置"，比 cron 简单可靠
- **本地自测再 push**：UI 迭代先本地 streamlit run 验证，满意后再上线，避免线上翻车

### 10.2 踩过的坑
- **包名 vs import 名**：`openai-agents` 包名、`agents` import 名，`requirements.txt` 写错包名导致云端 ImportError。教训：锁版本时要核对 PyPI 实际包名。
- **Streamlit 错误脱敏**：云端报错只显示 "ImportError" 不显示根因，必须靠本地复现或看 Manage app 日志。
- **代理后 IP 不可靠**：`st.context.ip_address` 在云端为 None，必须设计降级链，不能假设 IP 一定可得。

### 10.3 可改进的（V3 候选）
- Cloudflare Turnstile 反机器人
- 真实多轮记忆（当前单轮无状态）
- 用户账号与额度绑定（当前匿名）
- 结构化用量看板（当前只有日志）
- 更细的 RBAC（当前管理员页单一口令）

---

## 11. 交付物清单

| 文件 | 说明 |
|---|---|
| `PRD_V2.md` | V2 完整规格与决策记录 |
| `DEPLOY_V2.md` | Streamlit Community Cloud 部署指南 |
| `RETROSPECTIVE_V2.md` | 本文：项目复盘 |
| `core/config.py` | 配置层（secrets 注入 + 配额配置） |
| `core/redis_client.py` | Upstash REST 轻封装 |
| `core/quota.py` | 配额与邀请码核心逻辑 |
| `app/streamlit_app.py` | 前端（V2 增量） |
| `app/admin.py` | 管理员页 |
| `tests/test_quota.py` | 配额单测 |
| `requirements.txt` | 锁定版本的依赖 |
| `.env.example` | V2 完整环境变量模板 |
