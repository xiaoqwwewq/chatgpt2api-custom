# ChatGPT2API 定制版（v3.2.11-cred）需求与改动说明

本文记录本定制版的产生背景、原始问题、已完成需求、改动文件目录、接口契约、验证记录和已知限制。

- 上游主项目：`https://github.com/yukkcat/chatgpt2api`（版本 v3.2.11，AGPL-3.0-only）
- 桌面打包参考：`https://github.com/jiuyou-7411/chatgpt2api`（`launcher.py`、PyInstaller spec、Inno Setup 脚本）
- 本定制仓库：`https://github.com/xiaoqwwewq/chatgpt2api-custom`
- 外部协议登录组件：`https://github.com/xiaoqwwewq/gpt-auth-bridge`（独立运行，不合并进本项目）
- 定制版本号：`3.2.11-cred`

## 1. 为什么需要这个定制版

### 1.1 原始软件缺少“凭据档案”管理

上游 `yukkcat/chatgpt2api` 的「账号管理」管理的是 Upstream Account（号池账号）：主要保存 Access Token、Refresh Token、状态、额度、分组、代理等；它没有地方保存和批量维护注册邮箱、邮箱密码、2FA 密钥这些原始账号资料。

实际使用场景中有一批账号资料以文本形式存在，格式是：

```text
邮箱----密码----2FA密钥
```

文件可能是 `11.txt`（无空行）或 `12.txt`（条目之间有空行）。原软件无法：

- 批量导入、导出这种邮箱/密码/2FA 格式；
- 查看某个账号在原账号管理里是否已入池；
- 把邮箱凭据与号池账号的状态、AT/RT 到期时间关联起来；
- 按“未入池 / 已入池 / 正常 / 异常 / 限流 / 禁用 / AT 即将到期”筛选；
- 在保留凭据的前提下删除原账号，或只删除本地凭据。

因此产生了独立的「凭据管理」需求：凭据表与账号表分开存储，通过邮箱（不区分大小写，辅助账号 ID）关联，原账号刷新 AT 时不得修改或删除凭据记录。

### 1.2 原 AT 续期方式不覆盖“只有邮箱密码 2FA”的场景

上游账号刷新 AT 依赖账号里已有的 Refresh Token，使用固定的平台 OAuth 客户端 `app_2SKx67EdpoN0G6j64rFvigXD` 向 `https://auth.openai.com/oauth/token` 刷新。

当账号没有有效 RT、RT 失效，或只有邮箱/密码/2FA 时，原软件无法自动获得新的 ChatGPT Web Session Access Token。

经调研引入 `gpt-auth-bridge`：

- 它可以用 `workspaceMode: \"session\"` 通过邮箱 + 密码 + TOTP 完成 ChatGPT Web 协议登录，产出 `session_access_token` / `session_json`；
- 它返回的 Session JSON 结构与 `https://chatgpt.com/api/auth/session` 返回的对象同类（顶层包含 `accessToken`、`sessionToken`、`account`、`user`、`expires` 等）；
- 它的 `workspaceMode: \"all\"` 走 Codex OAuth，产出个人/工作区 RT，但 OAuth 客户端为 `app_EMoamEEZ73f0CkXaXp7hrann`，与本项目默认的 Web Session 使用场景不同；本定制默认只使用 `session` 模式刷新 Web Session AT。

因此产生第二个需求：在 ChatGPT2API 后端增加 gpt-auth-bridge 适配层，从「凭据管理」读取邮箱/密码/2FA，调用桥的 `POST /api/v2/accounts/protocol-login-pipeline`（`workspaceMode: session`），拿到新的 `session_access_token` 后写回原账号管理；凭据记录保持不变。

### 1.3 外部软件需要一个稳定接口

后续会有外部软件根据账号状态和 AT 到期时间，拉起对应账号的邮箱/密码/2FA 来刷新 AT。原软件只提供账号管理接口，无法按邮箱查询凭据与关联账号状态，也没有统一的刷新触发入口。

因此新增 `/api/credentials` 系列管理接口（管理员 Bearer Key），包括列表、筛选、按邮箱查询、导入、导出、删除、刷新 AT、刷新设置和桥状态查询。

### 1.4 原项目需要 Windows 桌面便携版

上游 `yukkcat/chatgpt2api` 仓库不包含 Windows 桌面入口和打包配置；`jiuyou-7411/chatgpt2api` 在其基础上增加了：

- `launcher.py`：后台线程启动 uvicorn，前台 pywebview 窗口，端口自动顺延，首次启动生成并保存管理密钥，WebView2 不可用时回退系统浏览器；
- `ChatGPT2API.spec`：PyInstaller onedir 配置；
- `installer/ChatGPT2API.iss`：Inno Setup 6 安装包脚本。

本定制版将这些文件合入，并补上了打包为 frozen exe 后必需的路径适配（`utils/app_paths.py`），避免冻结后 `data/`、`config.json`、`web_dist`、`VERSION` 定位到 `_internal` 导致数据库无法打开。

### 1.5 导入 Session JSON 后账号信息不完整

原始导入 Session JSON 时，前端只提取 `accessToken`，而 Session JSON 的邮箱在 `user.email`、套餐在 `account.planType` 或 JWT 的 `chatgpt_plan_type` 声明里，导致导入后账号显示邮箱为空、来源 Web / 套餐未知，无法与凭据按邮箱关联，也影响状态展示。

本次在账号规范化阶段统一修复：当账号顶层没有邮箱或套餐时，从 `user.email`、Access Token / ID Token 的 JWT profile、`account.planType`、JWT 的 `chatgpt_plan_type` 中补齐。

### 1.6 命令行刷新不友好

最初只提供接口，需要手动执行 curl；实际使用需要更傻瓜的操作方式，因此补充了：

- 凭据管理行内「刷新AT」按钮；
- 工具栏「刷新AT」批量菜单（已勾选 / 当前筛选 / 全部）；
- 「自动刷新设置」弹窗：查看桥状态、调度器上次结果、修改设置、立即执行一次自动刷新。

## 2. 已完成需求清单

### 2.1 凭据管理页面

- 导航新增「凭据管理」页面。
- 独立凭据表 `credential_records`，存邮箱、密码、2FA、备注、创建/更新时间、可选 `account_id` 提示。
- 按邮箱（不区分大小写）关联原账号管理，辅助使用账号 ID 提示；同一邮箱同时有 Web Session 与 Codex OAuth 账号时优先 Web Session（`source_type=web`）。
- 显示：号池状态（已入池 / 未入池）、原账号状态（正常 / 异常 / 限流 / 禁用）、AT/RT 到期时间、剩余时间、到期状态标签。
- 筛选：关键词、号池状态、账号状态、AT 到期筛选（已过期、1/6/12 小时、1/2/3/7 天、自定义小时/天数）。
- 手动新增、编辑凭据；密码和 2FA 页面默认打码，支持显示/隐藏和复制。
- 凭据页面显示统计摘要（总数、已入池、未入池、正常、限流、异常、禁用、已过期、24 小时内到期）。

### 2.2 导入与导出

- 导入 `11.txt` / `12.txt` 格式（`邮箱----密码----2FA`，忽略空行）。
- 导入完整版 `.jsonl`（每行一个 JSON，包含凭据与可选的 `account` 原账号完整导出信息）。
- 重复项处理可在导入时选择：默认跳过，可切换为更新/覆盖。
- 完整版导入时同时把 `account` 写入原账号管理；目标环境缺失的账号组/代理组自动降级并提示。
- 导出两种格式：
  - 凭据版 TXT：`邮箱----密码----2FA`；
  - 完整版 `.jsonl`：凭据 + 原账号完整导出信息（含 `account_projection` 状态/到期信息）。
- 导出范围：当前筛选结果、已勾选条目、全部记录。
- 导出与导入格式互相兼容。

### 2.3 删除

三种删除范围，均需确认：

1. 仅删除凭据记录（原账号不变）；
2. 仅删除原账号管理账号（凭据记录保留，号池状态变为未入池，原状态/到期显示 `—`）；
3. 两边都删除。

### 2.4 gpt-auth-bridge 协议刷新 AT

- 桥作为独立进程运行（默认 `http://127.0.0.1:4173`），本项目通过本机 HTTP 调用，不合并其代码。
- 默认 `session` 模式：`POST /api/v2/accounts/protocol-login-pipeline`，`workspaceMode: session`，提交 `browserState.accounts`（邮箱、密码、`two_factor_secret`）。
- 成功后只把新的 `session_access_token` 写回原账号管理；**绝不修改或删除凭据管理记录**。
- 刷新已有账号：更新其 `access_token`，保留原 `refresh_token` 等字段；若原账号不存在且 `auto_create=true`，自动新增一条原账号记录。
- 支持环境变量：
  - `GPT_AUTH_BRIDGE_URL`：桥地址，默认 `http://127.0.0.1:4173`；
  - `GPT_AUTH_BRIDGE_TOKEN`：可选，作为 `X-Bridge-Token` 头发送。
- 刷新失败返回桥的错误信息（含 validationFailure 的 code / stage / reason），不把密码、2FA 或 Token 写入响应/日志；每个刷新结果保留 gpt-auth-bridge 返回的逐条日志（最多 300 条，敏感值脱敏）。
- 单条、批量刷新和自动刷新都会返回逐条结果与日志；控制台「刷新AT」后显示「AT 刷新结果与日志」弹窗，自动刷新设置弹窗也可查看最近一次自动刷新的日志。

### 2.5 手动刷新 API 与页面按钮

- 单个刷新：`POST /api/credentials/{credential_id}/refresh-at`；
- 批量刷新：`POST /api/credentials/refresh-at`，支持 `scope=selected|filtered|all`、`ids`、筛选条件、`mode`、`auto_create`、`concurrency`；
- 页面行内「刷新AT」按钮，以及工具栏批量「刷新AT」菜单。

### 2.6 自动定时任务

- 默认开启：检查间隔 10 分钟、AT 提前量 24 小时（1440 分钟）、并发 1、`auto_create=true`、模式 `session`。
- 只处理已入池且（AT 剩余时间 ≤ 阈值（含已过期），或 AT 状态为失效）的凭据；AT 剩余时间未知且 AT 状态不是失效的凭据跳过。
- 失败账号在内存中冷却 30 分钟后才会再次自动尝试。
- 桥未运行或 `/api/ready` 未就绪时，本次记录为 `bridge_unavailable` 并跳过，不改动账号。
- 设置持久化在 `auth_bridge_state` 表；调度器线程随应用生命周期启动和停止。
- 接口：
  - `GET /api/credentials/refresh-settings` 查看设置、桥状态、调度器状态；
  - `POST /api/credentials/refresh-settings` 修改设置；
  - `GET /api/credentials/bridge/status` 实时检查桥 `/api/ready`；
  - `POST /api/credentials/refresh-scheduler/run` 立即执行一次扫描（`force=true` 忽略 enabled 开关）。
- 页面「自动刷新设置」弹窗可查看桥是否就绪、调度器最近结果，修改开关/间隔/提前量/并发/自动创建/模式，并可点击「立即执行一次自动刷新」。

### 2.7 外部软件接口

管理员 Bearer Key 鉴权，除原有列表/导入/导出/删除外，新增：

- `GET /api/credentials`：筛选列表（`keyword`、`pool_status`、`status`、`at_expiry`、`at_expiry_minutes`、`page`、`page_size`），返回凭据和关联账号状态/AT 到期；
- `GET /api/credentials/lookup?email=`：按邮箱查单条；
- `GET /api/credentials/{id}`：按凭据 ID 查单条；
- `POST /api/credentials/{id}/refresh-at`：单条刷新；
- `POST /api/credentials/refresh-at`：批量/按筛选刷新；
- `GET/POST /api/credentials/refresh-settings`；
- `GET /api/credentials/bridge/status`；
- `POST /api/credentials/refresh-scheduler/run`。

### 2.8 Windows 桌面打包

- 新增 `launcher.py`、`ChatGPT2API.spec`、`installer/ChatGPT2API.iss`、`installer/Languages/ChineseSimplified.isl`、`使用说明.txt`。
- 新增 `utils/app_paths.py` 冻结路径处理，并调整 `services/config.py`、`services/application_database.py`、`api/support.py`。
- 构建产物（位于 `build/release/`）：
  - `ChatGPT2API-v3.2.11-cred-win-x64-portable.zip`
  - `ChatGPT2API-3.2.11-cred-win-x64-setup.exe`

### 2.9 Session JSON 导入信息补齐

- 后端 `AccountService._normalize_account` 在缺少顶层邮箱/套餐时：
  - 邮箱从 `user.email`、Access Token JWT 的 `https://api.openai.com/profile.email`、JWT `email`、ID Token 中补齐；
  - 套餐从 `account.planType` / `account.plan_type` / JWT 的 `chatgpt_plan_type` 补齐；
  - `user_id` 缺失时从 Session JSON 的 `user.id`、JWT 的 `chatgpt_user_id` / `user_id` 补齐；
  - `account_id` 缺失时从 Session JSON 的 `account.id`、JWT 的 `chatgpt_account_id` 补齐。
- 导入前校验 access_token：JWT 形式必须是三段且 header / payload 可解码、`exp` 合法；格式损坏会返回 400 并附错误原因，不再把损坏 token 写入账号或同步为 401。
- 适用于 Session JSON、Access Token、CPA、Sub2API、完整备份等所有带 access_token 的导入路径。

## 3. 以前可能存在的问题（本次解决或记录）

1. **账号管理无法保存原始邮箱密码 2FA**：已通过独立「凭据管理」和凭据表解决。
2. **凭据与原账号关系不清晰**：通过邮箱关联 + 已入池/未入池 + 原状态投影解决（原账号归属不变）。
3. **只有邮箱密码 2FA 时无法续期 AT**：通过 gpt-auth-bridge session 协议登录刷新解决。
4. **原账号刷新 AT 可能影响凭据**：凭据表与原账号表物理分离，刷新只调用 `account_service.update_account` / `add_account_items`，不写凭据表。
5. **导入 Session JSON 后邮箱为空、套餐 Unknown**：已修复自动提取。
6. **Windows 打包后数据库打不开（路径错误）**：新增 `utils/app_paths.py` 及三处路径适配，打包 exe 实测通过。
7. **手动 curl 不友好**：已增加页面按钮、批量菜单和自动刷新设置弹窗。
8. **完整版导出/导入缺少分组代理时的兼容性**：缺失账号组/代理组自动降级为未分组/默认出口并在导入结果中提示。
9. **AT 到期时间观察**：AT 从 Access Token JWT 的 `exp` 解析；RT 到期时间：上游账号数据通常没有单独字段且 RT 常为不透明字符串，因此页面显示「未知」，除非账号记录字段或 RT 自身带可解析的 `exp`。
10. **已修复（2026-12-21）：损坏 Session JSON 被导入并导致 401。** 实测可复现一种损坏 token：源文件中的 `accessToken` 有 5 段 32 字符被同一占位串替换，仍为 2081 字符且 header 完整。现在导入接口在写入前校验 JWT 结构（三段、header/payload 可解码、exp 合法），拒绝此 token 并返回明确错误；账号加载路径仍保留已有异常记录用于查看，不会在启动时静默删除。Session JSON 的 `user.id` / `account.id` 也作为识别字段兜底。建议继续使用源文件或后端刷新，避免复制粘贴链路。
    - 删除异常旧账号后重新导入，或使用凭据管理的「刷新AT」由后端调用桥获取 token 并写回，是两种可行修复方式。
11. **Codex OAuth client_id 差异**：gpt-auth-bridge 的 `all` 模式使用 Codex 客户端 `app_EMoamEEZ73f0CkXaXp7hrann`，本项目原内置 RT 刷新使用平台客户端 `app_2SKx67EdpoN0G6j64rFvigXD`。当前默认只使用 `session` 模式刷新 Web Session AT，不依赖该 Codex RT；若未来启用 `all` 模式并希望用 RT 自动续期，需要按来源调整刷新用 client_id 并实测。

## 4. 代码与文件目录

### 4.1 后端

| 文件 | 说明 |
| --- | --- |
| `services/storage/credential_repository.py` | 凭据表 `credential_records` 的 SQLAlchemy 模型与事务/锁封装（SQLite `BEGIN IMMEDIATE` / PostgreSQL advisory lock） |
| `services/credential_service.py` | 凭据领域服务：CRUD、文本/完整版导入解析、导入冲突策略、导出、删除三种模式、与原账号关联投影（号池状态、状态、AT/RT 到期、到期筛选） |
| `api/credentials.py` | `/api/credentials*` 全部接口，管理员鉴权、Pydantic 请求模型、导出响应头 |
| `services/storage/auth_bridge_repository.py` | `auth_bridge_state` 表，持久化自动刷新设置 |
| `services/auth_bridge_service.py` | gpt-auth-bridge HTTP 客户端、协议登录刷新、token 写回原账号、失败冷却、后台调度器、设置校验、并发控制 |
| `services/credential_service.py` | 增补 `get_record` / `project_record` / `list_all_projections` / `linked_accounts` / `resolve_credential_ids` 等辅助接口 |
| `services/account_service.py` | `_normalize_account` 增加从 `user.email` / JWT profile / plan 声明提取邮箱、套餐、user_id |
| `api/app.py` | 注册凭据路由；lifespan 启动/停止 auth bridge 调度器 |
| `utils/app_paths.py` | 新增冻结路径解析（exe 同级 `data/`、`config.json`，内置资源 `_internal/`） |
| `services/config.py`、`services/application_database.py`、`api/support.py` | 改用 `utils.app_paths` 的路径解析 |

### 4.2 前端

| 文件 | 说明 |
| --- | --- |
| `web-vue/src/api/credentials.ts` | 凭据管理 API 适配、类型；含刷新设置/单条刷新/批量刷新/立即执行接口（长超时 60 分钟） |
| `web-vue/src/api/index.ts` | 导出凭据 API |
| `web-vue/src/views/Credentials.vue` | 「凭据管理」页面：列表、筛选、新增/编辑、导入、导出、删除、刷新AT按钮、批量刷新菜单、自动刷新设置弹窗 |
| `web-vue/src/router/routes.ts` | 新增 `credentials` 路由（`admin_console`、`management`） |
| `web-vue/src/layouts/AppShell.vue` | 导航项「凭据管理」、KeepAlive 缓存、标签标题、路由预加载 |

### 4.3 桌面打包与文档

| 文件 | 说明 |
| --- | --- |
| `launcher.py` | 桌面入口：后台 uvicorn + 前台 pywebview，端口顺延、首次密钥提示、WebView2 回退 |
| `ChatGPT2API.spec` | PyInstaller onedir 打包配置（入口 launcher.py，包含 web_dist、VERSION、tiktoken_cache、默认提示词库、LICENSE、NOTICE） |
| `installer/ChatGPT2API.iss` | Inno Setup 6 安装包脚本（版本 3.2.11-cred，发布者 xiaoqwwewq） |
| `installer/Languages/ChineseSimplified.isl` | 安装包简体中文语言文件（来自 jrsoftware/issrc unofficial） |
| `使用说明.txt` | 便携版/安装版使用说明，含凭据管理与协议刷新说明 |
| `README.md` | 增加凭据管理、gpt-auth-bridge、桌面版章节 |
| `CHANGELOG.md` | Unreleased 条目：全部需求的新增/优化/修复记录 |
| `CONTEXT.md` | 增加 Credential Record 领域术语及关系说明 |
| `docs/customization-v3.2.11-cred.md` | 本文件 |

### 4.4 外部组件（不在本仓库内）

- `D:\Programs\gpt-auth-bridge`：`https://github.com/xiaoqwwewq/gpt-auth-bridge`，独立 Node.js + Python + Playwright Chromium 服务。
- 默认监听 `127.0.0.1:4173`，服务端无状态，账号数据按请求通过 `browserState` 提交；无内置鉴权，不要暴露到公网/局域网。
- 本仓库仅通过 HTTP 调用其现有接口，未修改其核心代码。

## 5. 数据流（刷新 AT）

```text
控制台按钮 / 外部软件 API
        │  POST /api/credentials/{id}/refresh-at 或批量 / 到期自动任务
        ▼
ChatGPT2API（127.0.0.1:3000）
  - 凭据管理读取 邮箱/密码/2FA（credential_records）
  - 组装 browserState.accounts
        │  POST http://127.0.0.1:4173/api/v2/accounts/protocol-login-pipeline
        │  { ids, workspaceMode: "session", browserState: { accounts: [...] } }
        ▼
gpt-auth-bridge（127.0.0.1:4173）
  - Playwright + curl_cffi 完成 ChatGPT Web 协议登录
  - 返回 browserState.accounts[0].session_access_token
        ▼
ChatGPT2API 从响应中提取 session_access_token
  - 已入池：account_service.update_account(old, {access_token: new})
  - 未入池且 auto_create：account_service.add_account_items([...], restore=True)
  - 不修改凭据管理记录，不记录明文凭据日志
```

## 6. 自动刷新默认参数

| 设置项 | 默认值 | 说明 |
| --- | --- | --- |
| `enabled` | `true` | 自动任务开关 |
| `interval_minutes` | `10` | 检查间隔（1–10080） |
| `threshold_minutes` | `1440` | AT 提前量 24 小时（1–43200） |
| `concurrency` | `1` | 并发账号数（1–5；桥自身任务队列另有限制） |
| `auto_create` | `true` | 未入池凭据刷新成功后是否自动创建原账号 |
| `mode` | `session` | 刷新模式：`session`（ChatGPT Web Session AT）或 `all`（Codex OAuth 个人 RT/AT） |

失败冷却：内存中 30 分钟；应用重启后清空。

## 7. 验证记录

- 后端接口端到端测试（模拟 bridge HTTP 服务）：默认设置、单条/批量刷新、未入池自动创建、`auto_create=false` 跳过、已有账号更新且保留 refresh_token、完整版/凭据版导出、三种删除、筛选与到期判断、桥离线 503、失败信息脱敏、权限 401 均通过。
- 桥离线验证：`/api/credentials/bridge/status` 返回 `reachable=false` 与明确错误；`/api/credentials/refresh-at` 返回 503。
- Session JSON 邮箱/套餐补齐验证：导入 `chatgpt-session-router-bolder.json` 后显示邮箱 `router-bolder.5n+w52lwt@icloud.com`、套餐 `Free`、来源 `Web`。
- 前端 `npm run build` 通过；浏览器桌面视口验证「凭据管理」页面渲染、导入弹窗和导航入口正常。
- PyInstaller 打包后的 exe 启动验证：`/version` 返回 `3.2.11-cred`，`/api/credentials/refresh-settings` 可返回设置/桥状态/调度器状态；Inno Setup 安装包编译成功。
- 真实 gpt-auth-bridge 服务：`npm run check:runtime` 通过（Python 3.13.1、curl_cffi 0.17.0、Playwright Chromium），启动后 `/api/ready` 返回 `ok: true`；用户已用真实账号在桥网页完成协议登录（日志显示 ChatGPT Web Session 回调成功）。
- 2026-12-21 修复后验证：隔离的源码服务 + 复制的 Application Database 调用 `POST /api/credentials/{id}/refresh-at`，真实桥用真实账号执行 `session` 模式成功（`account_action=updated`，返回 32 条逐条日志，账号 access_token 已更新）；期间也观察到一次首次 Turnstile 超时失败，重试后成功。损坏 token 的 `POST /api/accounts` 导入返回 400。前端 `npm run build` 通过。
- 尚未验证：`all` 模式经真实桥的端到端刷新（需要真实账号与可用代理配合实测）；前端新弹窗的真实浏览器点击回归尚未执行（仅完成构建）。

## 8. Git 提交记录

| 提交 | 说明 |
| --- | --- |
| `d444b45` | `feat: add credential management page and Windows desktop packaging` |
| `f1cd325` | `feat: integrate gpt-auth-bridge for session AT refresh and scheduled renewal` |
| `75488ce` | `feat: add credential refresh UI and fix session import identity` |

## 9. 已知限制与后续事项

- `all` 模式目前只映射个人 `openai_access_token` / `openai_rt`，未把工作区凭据分别导入为独立账号。
- RT 到期时间上游通常不提供，页面显示未知属正常现象。
- 自动刷新每 10 分钟仅在 ChatGPT2API 进程存活时运行；关闭程序即停止。
- gpt-auth-bridge 需要另行安装、启动和维护（Node.js、Python venv、Playwright Chromium、代理 `.env`），未被打进本项目的便携版 zip。
- 桥无内置鉴权，务必只监听 `127.0.0.1`；如需对外暴露，应在反向代理层加认证，或在桥中增加 `X-Bridge-Token` 校验（本项目已支持发送该请求头）。
- 建议后续对异常 Session JSON 导入增加 token JWT 合法性校验（至少校验 header/payload 可 base64 解码且含 `exp`/`client_id`），在导入阶段直接拒绝被改坏的 token。 **（2026-12-21 已实现：见 2.9 与 3.10。）**
