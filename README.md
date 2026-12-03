# Corleone — AI 谘议系统

> **作业1 · openai-agents 版**
> 一套"情感感知型谘议系统"：接收一段文字，先识别情绪（**忏悔/自责** 或 **自豪/成就感**），
> 再以一位**拒绝灌迷汤、逼你直面真相**的权威身份，给出**问责式**或**冷静献策式**的回应。

> **当前版本：V2（公网版）** — 在 V1 本地可运行的基础上，叠加**每日配额 / 邀请码 / 管理员页 / 公网部署**。
> 公网地址由 Streamlit Community Cloud 提供（`<subdomain>.streamlit.app`）。

- V1 完整需求与决策记录见 [`PRD.md`](./PRD.md)
- **V2 增量规格与决策**见 [`PRD_V2.md`](./PRD_V2.md)
- **V2 部署步骤**见 [`DEPLOY_V2.md`](./DEPLOY_V2.md)
- **V2 项目复盘**见 [`RETROSPECTIVE_V2.md`](./RETROSPECTIVE_V2.md)
- 技术决策、复用范式见 [`设计.md`](./设计.md)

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
| **访客识别** | X-Forwarded-For 首跳 → `st.context.ip_address` → 会话 UUID；**只存加盐哈希，不落明文 IP** |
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
`X-Forwarded-For 首跳 → st.context.ip_address → 会话 UUID`。IP 只存加盐 SHA256 哈希，不落明文。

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
    │
    ▼
┌─────────────────────────────────────────────┐
│ [进程1] SentimentAnalyst                     │  deepseek-v4-flash
│   Agent(output_type=EmotionResult)           │  结构化输出
└─────────────────────────────────────────────┘
    │  EmotionResult
    ▼
┌─────────────────────────────────────────────┐
│ [代码路由] route() 阈值裁决                   │  纯函数，可单测
│   confidence≥0.6 且 intensity≥0.4 才放行     │
└─────────────────────────────────────────────┘
    │  Branch(confession | pride | neutral)
    ├─ confession ─▶ Confessor ─┐
    ├─ pride      ─▶ Coach     ─┤  deepseek-chat（兜底 qwen-plus）
    └─ neutral    ─▶ Neutral   ─┘
    │  reply
    ▼
CounselingResult ──▶ Streamlit 前端
```

**关键设计：路由由代码裁决，不由 LLM 直接决定分支** —— 保证可单测、可复现、可解释。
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

class CounselingResult(BaseModel):       # 后端返回给前端
    branch: Branch
    identity: str                        # "Corleone · Confessor" 等
    reply: str
    emotion: EmotionResult               # 供折叠区"透明度"展示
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
│   ├── config.py           # .env 查找、LLMSettings、路由阈值、配额配置、secrets 注入
│   ├── schema.py           # EmotionResult / Branch / CounselingResult
│   ├── prompts.py          # 四段 prompt 文案（进程1 + 三种人设）+ 金样例
│   ├── llm.py              # AsyncOpenAI + OpenAIChatCompletionsModel 工厂
│   ├── pipeline.py         # 纯函数：route() / identity_for()
│   ├── quota.py            # 【V2】访客身份解析 + 每日计数 + 限额判定 + 邀请码
│   └── redis_client.py     # 【V2】Upstash REST 轻封装（INCR/EXPIRE/SADD/SISMEMBER/...）
├── openai_agents/          # 本作业的编排层
│   ├── agents.py           # SentimentAnalyst / Confessor / Coach / Neutral
│   └── orchestrator.py     # Runner.run 串联（进程1→路由→进程2）+ 应用层兜底
├── app/
│   ├── streamlit_app.py    # 前端：双语 + 对话流 + 折叠透明度 + 配额门禁 + 邀请码 + 徽章
│   └── admin.py            # 【V2】管理员页（?admin=1 + 口令；生成/列出/吊销邀请码）
├── scripts/
│   ├── run_sentiment.py    # 分阶段 CLI：仅跑进程1
│   └── run_respond.py      # 分阶段 CLI：仅跑进程2
├── tests/
│   ├── test_routing.py     # 路由纯函数单测（V1，8 项）
│   └── test_quota.py       # 【V2】配额/邀请码单测（25 项，mock Redis）
├── screenshots/            # 演示截图（中/英）
├── .env.example            # 环境变量模板（含 V2 全部变量）
├── requirements.txt        # openai-agents / openai / pydantic / streamlit / requests / pytest
├── PRD.md / PRD_V2.md / 设计.md / README.md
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
| 自伤 / 伤害他人倾向 | prompt 内的**安全跳出**条款：跳出人设，劝其立刻求助 |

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
| `ALETHEIA_ADMIN_PASSWORD` | **V2** 管理员页口令 | 未配置则管理页不可用 |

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

- **V1**（`test_routing.py`，8 项）：强忏悔 / 强自豪 / 双过阈值-忏悔优先 / 低置信度 / 低强度 / 并列低阈值 / 自定义阈值 / 身份标签。
- **V2**（`test_quota.py`，25 项）：免费 3 次/第 4 次拦截、跨日自动重置、邀请码解锁 20 次、IP 优先与会话降级、Redis 未配置/故障 fail-open、全局熔断、邀请码校验/增删列。
- 全部**离线、毫秒级、不调用真实 LLM**（用内存 FakeRedis mock）。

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
