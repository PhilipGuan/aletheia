# Aletheia V2 · 部署指南（Streamlit Community Cloud）

面向**第一次**使用 Streamlit Community Cloud 的操作者。全程约 5 个阶段，按顺序做即可。

> 说明：本指南只写"怎么做"，不含任何真实密钥。所有密钥都从你本机
> `/Users/philipclaw/Downloads/padow-ai/.env` 复制。

---

## 阶段 0 · 先理清现状（已核实）

| 项 | 状态 |
|---|---|
| 代码仓库 | 本机 `Week15/AI-Aletheia-Philip`，分支 `main`，已有 1 次提交（V1） |
| 远程仓库 | ⚠️ **未配置**（`git remote -v` 为空）→ 必须先推到 GitHub |
| V2 改动 | 未提交（`core/quota.py`、`app/admin.py`、`tests/test_quota.py` 等） |
| 需要的账号 | GitHub、Upstash、Streamlit Community Cloud（用 GitHub 登录） |

**部署方式说明**：Streamlit Community Cloud 只能从 **GitHub 仓库** 拉代码，
不支持从本地上传。所以流程是：本地改完 → `git push` → Cloud 自动拉取并部署。

---

## 阶段 1 · 把代码推到 GitHub

### 1.1 在 GitHub 建一个空仓库
1. 打开 https://github.com/new
2. **Repository name**：填 `aletheia`（名字随意）
3. 可见性：Private / Public 都行（Community Cloud 两者都支持，Private 也免费）
4. **不要**勾选 "Add a README file" / ".gitignore" / "license"（勾了会导致推送冲突）
5. 点 **Create repository**，记下页面上的仓库地址，形如：
   `https://github.com/<你的用户名>/aletheia.git`

### 1.2 本地提交 V2 改动
在终端执行（**逐文件 add，不要用 `git add -A`**，避免把两个大 PNG 一起提交）：

```bash
cd /Users/philipclaw/Downloads/padow-ai/Week15/AI-Aletheia-Philip

git add app/streamlit_app.py app/admin.py \
        core/config.py core/quota.py core/redis_client.py \
        requirements.txt tests/test_quota.py PRD_V2.md .env.example

git commit -m "feat: Aletheia V2 — 每日配额 / 邀请码 / 管理员页"
```

### 1.3 关联远程并推送

```bash
git remote add origin https://github.com/<你的用户名>/aletheia.git
git branch -M main
git push -u origin main
```

- 首次推送会要求登录。**GitHub 已不接受账号密码**，请用下面任一方式：
  - **个人访问令牌（PAT）**：GitHub → Settings → Developer settings →
    Personal access tokens → 生成一个（勾 `repo` 权限），推送时"用户名"填 GitHub 用户名，
    "密码"处粘贴令牌；
  - 或安装 GitHub CLI（`gh auth login`）后再推；
  - 或用 GitHub Desktop 图形界面推送。
- 推送成功后，刷新 GitHub 页面应能看到 `app/`、`core/`、`requirements.txt` 等文件。

---

## 阶段 2 · 创建 Upstash Redis（配额存储，免费）

> 没有它应用也能跑，但会进入 **fail-open**：不限额、放行所有人（并打降级日志）。
> 要真正生效"每日 3 次 / 邀请码 20 次"，必须有这一步。

1. 打开 https://upstash.com → **Sign up**（可用 Google / GitHub 一键注册）
2. 进控制台 → **Create Database**
   - **Name**：`aletheia`
   - **Type**：Redis
   - **Region**：选离你用户近的（如 `Singapore` 或 `US-East-1`）
   - TLS 保持默认开启
3. 创建后进入该数据库，找到 **REST API** 区域，复制两项：
   - `UPSTASH_REDIS_REST_URL`（形如 `https://xxx-yyy.upstash.io`）
   - `UPSTASH_REDIS_REST_TOKEN`（一长串，形如 `AX...`）
   - ⚠️ 注意要 **REST** 的 URL/Token，不是 Redis 协议那组（`redis://...`）

---

## 阶段 3 · 在 Streamlit Community Cloud 部署

1. 打开 https://share.streamlit.io → **Sign in with GitHub** → 授权
2. 右上角 **Create app** → 选 **Deploy a public app from GitHub**
3. 填写部署表单：

   | 字段 | 填什么 |
   |---|---|
   | **Repository** | `<你的用户名>/aletheia` |
   | **Branch** | `main` |
   | **Main file path** | `app/streamlit_app.py` |
   | **App URL** | 自定义子域名，如 `aletheia-philip`（决定公网地址 `https://aletheia-philip.streamlit.app`） |

4. **Python version**：展开 **Advanced settings**，选 **3.12**（与本地 venv 一致）
5. 在同一个 **Advanced settings** 里，把阶段 4 的 **Secrets（TOML）** 粘进 "Secrets" 输入框
   （若该版本 UI 没有此项，就先点 Deploy，之后在 App → **Settings → Secrets** 里补）
6. 点 **Deploy!**（首次构建需几分钟，页面会显示安装依赖日志）

> 之后每次 `git push` 到 `main`，Cloud 会自动重新部署，无需手动操作。

---

## 阶段 4 · Secrets（TOML）— 直接复制替换

把下面整段粘贴到 **Secrets** 框，**把引号里的值替换成你自己的**：

```toml
# ---------- 模型 Key（从本机 .env 复制对应值）----------
DEEPSEEK_API_KEY = "你的 DeepSeek Key"
DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
QWEN_API_KEY = "你的 Qwen Key"
QWEN_BASE_URL = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"

# ---------- 模型分工 ----------
ALETHEIA_SENTIMENT_PROVIDER = "deepseek"
ALETHEIA_SENTIMENT_MODEL = "deepseek-v4-flash"
ALETHEIA_WRITER_PROVIDER = "deepseek"
ALETHEIA_WRITER_MODEL = "deepseek-chat"
ALETHEIA_FALLBACK_PROVIDER = "qwen"
ALETHEIA_FALLBACK_MODEL = "qwen-plus"

# ---------- Upstash Redis（阶段 2 复制的两项）----------
UPSTASH_REDIS_REST_URL = "https://xxx-yyy.upstash.io"
UPSTASH_REDIS_REST_TOKEN = "AX..."

# ---------- 每日配额 ----------
ALETHEIA_FREE_DAILY = 3
ALETHEIA_INVITE_DAILY = 20
ALETHEIA_GLOBAL_DAILY_MAX = 200

# ---------- 邀请码（种子码，逗号分隔；始终有效）----------
ALETHEIA_SEED_INVITES = "Father01,Father02,Father03"

# ---------- 访客哈希盐（改成一串随机字符）----------
ALETHEIA_IP_SALT = "换成一串随机字符比如 a8f3k2..."

# ---------- 管理员页口令（访问 ?admin=1 时输入）----------
ALETHEIA_ADMIN_PASSWORD = "你自己设的管理员口令"
```

**注意事项**
- 保持 **平铺结构**（不要用 `[section]` 子表），与代码读取方式一致。
- `ALETHEIA_IP_SALT`、`ALETHEIA_ADMIN_PASSWORD` 请务必改掉示例值。
- 改完 Secrets 后 Cloud 会提示重启，点 **Reboot** 生效。

---

## 阶段 5 · 部署后验收清单

在公网地址上逐条确认（对应 PRD_V2 §13.2）：

- [ ] 页面能打开，中/英切换按钮正常（右上角蓝色按钮）
- [ ] 空状态显示 6 张示例卡，点一张能自动填入并发送
- [ ] 连续交互 **3 次**后，末轮回复下方出现"额度已用完"提示，右上角邀请码入口自动展开
- [ ] **第 4 次**提交被拦截，提示"明日 00:00（UTC+8）恢复"
- [ ] 输入 `Father01` 解锁，可继续交互至 20 次/日
- [ ] 访问 `<你的地址>/?admin=1`，需输入管理员口令；能生成/列出/吊销邀请码
- [ ] 页脚显示双语免责声明
- [ ] 查看日志：App 右下角 **⋮ → Manage app → Logs**，确认无报错、**无用户原文、无明文 IP、无 Key**

---

## 阶段 6 · 常见问题排查

| 现象 | 原因 / 处理 |
|---|---|
| 页面报 `ModuleNotFoundError: core` | 确认 **Main file path** 填的是 `app/streamlit_app.py`（脚本内已自动补 `sys.path`，一般不会） |
| 应用能跑但**不限额** | Upstash 变量名/值不对 → 日志里会出现 `degraded: true`；核对 `UPSTASH_REDIS_REST_URL/TOKEN` |
| 邀请码输入无效 | 该码不在 Redis 集合、也不是种子码；到 `?admin=1` 生成新码再试 |
| 首次打开很慢 | 免费版约 12 小时无访问会休眠，首次访问需冷启动（约几十秒） |
| 改了密钥不生效 | Settings → Secrets 修改后需 **Reboot** |
| 想更新代码 | 本地 `git push` 到 `main`，Cloud 自动重新部署 |
| 构建失败看日志 | Manage app → Logs，按报错补 `requirements.txt` |

---

## 附：整体流程图

```
本机改代码 → git commit → git push → GitHub(a/branch=main)
                                        │
                   Streamlit Cloud 自动拉取 ──→ 读取 requirements.txt 装依赖
                                        │
                                   注入 Secrets
                                        │
                        启动 app/streamlit_app.py ──→ 公网 URL 可访问
                                        │
                              Upstash Redis 存每日计数
```
