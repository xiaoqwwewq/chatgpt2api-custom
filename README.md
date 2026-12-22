<p align="center">
  <img src="web-vue/public/logo.svg" width="112" alt="ChatGPT2API logo" />
</p>

<h1 align="center">ChatGPT2API</h1>

<p align="center">将 ChatGPT 官网能力接入 OpenAI 兼容 API，并提供面向多账号、图片任务与自托管场景的管理控制台。</p>

<p align="center">
  <strong>简体中文</strong> · <a href="./README_EN.md">English</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-v3.2.3-111827" alt="Version v3.2.3" />
  <img src="https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/Vue-3-4FC08D?logo=vue.js&logoColor=white" alt="Vue 3" />
  <img src="https://img.shields.io/badge/PostgreSQL-18-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL 18" />
  <img src="https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white" alt="Docker ready" />
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue" alt="License AGPL-3.0" /></a>
</p>

<p align="center">
  <a href="https://github.com/yukkcat/chatgpt2api/releases/tag/v3.2.3">v3.2.3 Release</a>
  · <a href="./CHANGELOG.md">更新说明</a>
  · <a href="./docs/README.md">维护文档</a>
</p>

> [!IMPORTANT]
> `v3.0.0` 是新的发布起点。远程 `main` 历史已重新整理，旧版本源代码、Git 标签、Release 和容器镜像不再作为当前发布线维护。3.0 使用全新的 Application Database，不能直接读取 2.x 的分散存储数据；升级时请重新配置或导入账号。

> [!WARNING]
> 本项目通过逆向研究接入 ChatGPT 官网的文本、图片和文件生成能力，并非 OpenAI 官方服务。接口可能随上游变化失效，并可能导致账号受限、临时或永久封禁；请勿使用重要、常用或高价值账号。
>
> 使用者须自行了解技术、账号与合规风险，遵守 OpenAI 服务条款及当地法律法规。严禁用于批量滥用、恶意竞争、账号盗用、诈骗、骚扰，以及生成或传播违法、暴力、色情或涉及未成年人的内容；使用者自行承担全部风险与责任。

<p align="center">
  <a href="https://qm.qq.com/q/yegwCqJisS">QQ 交流群：1005859624</a>
  &nbsp;&nbsp;·&nbsp;&nbsp; <a href="https://pay.ldxp.cn/shop/yukkcat">购买生图账号</a>
  &nbsp;&nbsp;·&nbsp;&nbsp; <a href="https://api.klong.lat">生图 API：小量 ¥0.02/张 · 中转 ¥0.01/张 · 大量/企业 ¥0.009/张</a>
</p>

## 赞助商

<table width="100%">
  <tr>
    <td align="center" valign="middle">
      <a href="https://www.ipwo.net/?ref=githubchatgpt2api"><img src="docs/images/IPWO.png" width="100%" alt="IPWO住宅代理"></a>
    </td>
  </tr>
  <tr>
    <td valign="middle">
      &nbsp;<strong><a href="https://www.ipwo.net/?ref=githubchatgpt2api"><u>IPWO</u></a></strong>&nbsp;覆盖195+地区动态住宅代理、静态住宅代理和不限量住宅代理支持HTTP、HTTPS及SOCKS5协议，为AI应用、多账号管理、自动化及海外网络访问提供灵活的代理解决方案。优惠码：<strong>0205</strong>，即可减免10%。
    </td>
  </tr>
</table>

## 快速部署

### 一键安装

```bash
curl -fsSL https://raw.githubusercontent.com/yukkcat/chatgpt2api/main/deploy/install.sh | sudo bash
```

安装时可选择 SQLite、本地 PostgreSQL 18 容器或已有 PostgreSQL URL。SQLite 无需额外配置；本地 PostgreSQL 由 Compose 自动启动并持久化。

固定安装 `v3.2.3`：

```bash
curl -fsSL https://raw.githubusercontent.com/yukkcat/chatgpt2api/v3.2.3/deploy/install.sh | sudo bash -s -- --branch v3.2.3
```

### Docker Compose

默认使用 SQLite：

```bash
git clone https://github.com/yukkcat/chatgpt2api.git
cd chatgpt2api
cp .env.example .env
# 编辑 .env，为 CHATGPT2API_AUTH_KEY 设置私有密钥
test -f config.json || printf '{}\n' > config.json
docker compose up -d
```

| 入口            | 地址                       |
| :-------------- | :------------------------- |
| 管理控制台      | `http://localhost:3000`    |
| OpenAI 兼容 API | `http://localhost:3000/v1` |
| 数据目录        | `./data`                   |

`.env` 中的 `CHATGPT2API_AUTH_KEY` 优先于 `config.json` 的 `auth-key`。Compose 使用独立运行时卷支持控制台在线更新；控制台设置、账号、用户密钥、调用日志和指标写入 Application Database。不要提交本地 `.env`、`config.json` 或 `data/`。

### PostgreSQL 18

在 `.env` 中设置 `POSTGRES_PASSWORD`，再叠加 PostgreSQL Compose：

```bash
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d
```

该模式使用 `postgres:18-alpine` 和命名卷持久化数据，默认不暴露数据库端口。连接已有 PostgreSQL 时直接设置：

```env
DATABASE_URL=postgresql://user:password@host:5432/database
```

完整的升级、备份、PostgreSQL 和故障排查说明见 [部署文档](./docs/deployment.md)。

## 凭据管理（v3.2.11-cred 定制）

导航新增「凭据管理」页面，独立保存邮箱、密码和 2FA，并按邮箱（不区分大小写，辅助账号 ID）关联原账号管理：

- 号池状态：已入池 / 未入池；账号状态：正常 / 异常 / 限流 / 禁用。
- 显示 AT / RT 到期时间及剩余时间，支持已过期、1/6/12 小时、1/2/3/7 天和自定义时长筛选。
- 导入：`11.txt` / `12.txt`（`邮箱----密码----2FA`，忽略空行）与完整版 `.jsonl`；重复项可逐项选择跳过或更新，完整版导入会同时把 `account` 写入原账号管理，缺失分组/代理自动降级并提示。
- 导入 Session JSON 时，如果顶层没有邮箱/套餐，会自动从 `user.email`、Access Token 的 JWT profile 与 plan 声明补齐。
- 导出：凭据版 TXT（`邮箱----密码----2FA`）与完整版 `.jsonl`（凭据 + 原账号完整信息，每行一个 JSON 对象），范围支持当前筛选、已勾选和全部记录。
- 删除：仅删除凭据记录、仅删除原账号管理账号（凭据保留，状态变为未入池）、两边都删除。
- 原账号管理刷新 AT 不会修改或删除凭据记录。

外部软件读取凭据与关联状态（使用管理员 Bearer Key）：

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/credentials` | GET | 凭据列表，支持 `keyword`、`pool_status`、`status`、`at_expiry`、`at_expiry_minutes`、`page`、`page_size` |
| `/api/credentials/lookup` | GET | 按 `email` 查询单条凭据及关联账号状态 |
| `/api/credentials/{id}` | GET | 按凭据 ID 查询 |
| `/api/credentials` | POST | 手动新增凭据 |
| `/api/credentials/{id}` | POST | 编辑凭据 |
| `/api/credentials/import` | POST | 导入（`content`、`duplicate_action`、`account_action`） |
| `/api/credentials/export` | POST | 导出（`scope`、`variant`、`ids` / 筛选条件） |
| `/api/credentials/delete` | POST | 批量删除（`ids`、`mode=record|pool|both`） |

## gpt-auth-bridge 协议刷新（v3.2.11-cred 新增）

「凭据管理」支持通过独立的 [gpt-auth-bridge](https://github.com/xiaoqwwewq/gpt-auth-bridge) 协议登录刷新原账号的 Web Session AT（默认 `session` 模式，也支持 `all` 模式获取 Codex OAuth 的个人 RT/AT）。两个服务独立运行、通过本机 HTTP 配合，桥不需要合并进本项目。

- 桥服务默认地址：`http://127.0.0.1:4173`，可通过环境变量 `GPT_AUTH_BRIDGE_URL` 修改；可选 `GPT_AUTH_BRIDGE_TOKEN` 会以 `X-Bridge-Token` 请求头发送。
- 刷新时从「凭据管理」读取邮箱、密码、2FA 提交给桥的 `POST /api/v2/accounts/protocol-login-pipeline`（`workspaceMode: session`），成功后只把新的 `session_access_token` 写回原账号管理；**不会修改凭据管理的任何字段**。
- 未入池凭据默认自动创建一条原账号记录（可通过请求参数 `auto_create=false` 或设置项关闭）。
- 刷新失败会返回桥的错误信息（如需要邮箱验证），不会泄漏密码、2FA 或 Token。
- 凭据管理页面提供单条「刷新AT」按钮、批量「刷新AT」菜单（已勾选 / 当前筛选 / 全部）以及「自动刷新设置」弹窗（查看桥状态、修改设置、立即执行一次自动刷新），无需手动调用 API。
- 后台自动任务默认值：开启、检查间隔 10 分钟、AT 提前量 24 小时、并发 1、`auto_create=true`、模式 `session`。只处理已入池且 AT 剩余时间 ≤ 提前量（含已过期）或 AT 状态已失效的凭据，失败账号冷却 30 分钟后才会再次自动尝试。
- 设置持久化在 Application Database 的 `auth_bridge_state` 表中。
- 反向推送：gpt-auth-bridge 的「ChatGPT2API 推送」目标调用本项目的 `POST /api/credentials/import`（`duplicate_action=update`、`account_action=update`），同时更新凭据记录和原账号；只接收 Web Session（`session_access_token`），同一邮箱优先 Web Session 账号。可选择在导入成功后调用 `POST /api/accounts/sync` 进行同步验证。

管理接口（管理员 Bearer Key）：

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/credentials/refresh-settings` | GET | 查看自动刷新设置、桥状态和调度器最近运行结果 |
| `/api/credentials/refresh-settings` | POST | 修改设置：`enabled`、`interval_minutes`、`threshold_minutes`、`concurrency`、`auto_create`、`mode` |
| `/api/credentials/bridge/status` | GET | 实时检查 gpt-auth-bridge `/api/ready` 状态 |
| `/api/credentials/{id}/refresh-at` | POST | 手动刷新单个凭据，body 可选 `{ "mode": "session", "auto_create": true }` |
| `/api/credentials/refresh-at` | POST | 批量刷新，支持 `ids` 或 `scope=selected|filtered|all` 及筛选条件、`mode`、`auto_create`、`concurrency` |
| `/api/credentials/refresh-scheduler/run` | POST | 立即执行一次自动刷新扫描（`force=true` 时忽略 enabled 开关） |

手动刷新接口会等到桥完成登录后返回结果，单个账号可能需要数分钟，请把调用方超时设置得足够长。桥需要单独启动并配置代理：

```powershell
cd D:\Programs\gpt-auth-bridge
npm ci
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m playwright install chromium
Copy-Item config.example.env .env   # 配置 OPENAI_PROXY_URL 等
npm start
```

## 桌面版（Windows）

到 [Releases](https://github.com/xiaoqwwewq/chatgpt2api-custom/releases) 下载：

| 文件 | 说明 |
| --- | --- |
| `ChatGPT2API-v3.2.11-cred-win-x64-portable.zip` | 便携版，解压到任意目录，双击 `ChatGPT2API.exe` |
| `ChatGPT2API-v3.2.11-cred-win-x64-setup.exe` | 安装包，装到当前用户目录，无需管理员权限 |

首次启动会自动生成管理密钥并写入 `config.json` 与 `data/first-run-key.txt`；端口被占用时自动顺延。自己从源码打包：

```powershell
uv sync
cd web-vue && npm ci && npm run build && cd ..
# 构建产物复制到 web_dist，并准备 tiktoken_cache 后：
uv run pyinstaller ChatGPT2API.spec
```

安装包用 Inno Setup 6 编译 `installer/ChatGPT2API.iss`。桌面窗口已启用 WebView2 下载，导出会弹出系统“另存为”对话框；通过浏览器打开控制台时，导出文件保存在浏览器下载目录。

## 核心能力

通用 UI 组件、主题和基础交互来自 [yukkcat/nanocat-ui](https://github.com/yukkcat/nanocat-ui)；本项目负责业务页面、后端状态投影和产品流程。

|       | 领域       | 能力                                                                                                           |
| :---: | :--------- | :------------------------------------------------------------------------------------------------------------- |
|   🔌   | API 网关   | Chat Completions、Responses、Messages、搜索、图片生成、图片编辑、PPT / PSD 与统一可编辑文件任务                |
|   💬   | 对话画图   | 文本对话、联网搜索、文生图、图生图、多图参考、局部编辑、Markdown、代码高亮、引用来源和推理强度                 |
|   👥   | 账号管理   | 手动添加、OAuth、Access Token、Session JSON、CPA、远程 CPA、Sub2API 导入，以及搜索、筛选、分组、导出和批量处理 |
|   🔑   | 凭证与额度 | 独立展示 AT / RT 状态，支持 RT 刷新 AT、同步套餐与额度、指定账号文本/画图测试和异常账号处置                    |
|   ⚙️   | 调度与并发 | 多账号选择、账号处理并发、单账号图片并发、多图并行、失败换号、额度与限流状态管理                               |
|   🌐   | 代理出口   | 账号代理、账号组代理、多出口代理组、节点图片并发、轮换间隔、默认出口、备用出口和连通性检测                     |
|   📊   | 日志与监控 | 调用日志、活跃请求、最近完成、慢请求、账号切换、出口信息、图片阶段时间线和原始上游诊断                         |
|   🖼️   | 图片与文件 | 本地 / WebDAV 存储、图库、标签、缩略图、下载、ZIP、压缩、清理、PPT / PSD 产物和可选图片放大                    |
|   ✨   | 提示词库   | 本地提示词资产、云端来源同步、分类选择和更新状态管理                                                           |
|   💾   | 数据与备份 | SQLite、PostgreSQL 18、R2 备份、保留策略，以及调用趋势、成功率和模型统计                                       |
|   🖥️   | 管理控制台 | 概览、账号、代理、日志、实时监控、图片、对话画图和系统设置，适配桌面与移动端                                   |

## 架构

```mermaid
flowchart LR
  Client["兼容 API 客户端"] --> API["/v1 兼容 API"]
  User["管理员 / Web 用户"] --> Console["Vue 管理控制台"]
  API --> Services["业务服务"]
  Console --> AdminAPI["/api 管理接口"]
  AdminAPI --> Services
  Services --> Scheduler["账号调度与代理出口"]
  Scheduler --> Upstream["ChatGPT Web"]
  Services --> AppDB["Application Database<br/>SQLite / PostgreSQL 18"]
  Services --> Assets["图片与生成文件<br/>本地 / WebDAV"]
  Services --> Monitor["进程内实时监控"]
  Services --> Backup["R2 备份"]
```

Application Database 保存账号、用户密钥、设置、日志和指标；图片与生成文件使用独立文件存储。详见 [存储架构](./docs/storage-architecture.md)。

## API

所有 AI 接口使用 Bearer Key：

```http
Authorization: Bearer <auth-key>
```

| 接口                                | 方法         | 说明                                                 |
| :---------------------------------- | :----------- | :--------------------------------------------------- |
| `/v1/models`                        | `GET`        | 返回与控制台一致的模型目录，默认聊天模型为 `gpt-5.6`、`auto` |
| `/v1/chat/completions`              | `POST`       | 文本、搜索和图片场景的 Chat Completions 入口         |
| `/v1/responses`                     | `POST`       | 支持文本、搜索和图片工具调用的 Responses 入口        |
| `/v1/messages`                      | `POST`       | Anthropic Messages 兼容入口                          |
| `/v1/search`                        | `POST`       | 返回回答、引用来源和搜索结果                         |
| `/v1/images/generations`            | `POST`       | 图片生成，支持 `n=1..4`                              |
| `/v1/images/edits`                  | `POST`       | multipart、远程 URL、base64、data URL 和多参考图编辑 |
| `/v1/editable-file-tasks`           | `GET / POST` | 创建与查询 PPT / PSD 可编辑文件任务                  |
| `/v1/editable-file-tasks/{task_id}` | `DELETE`     | 删除当前密钥所属任务                                 |
| `/v1/ppt/generations`               | `POST`       | PPT 任务快捷入口                                     |
| `/v1/psd/generations`               | `POST`       | PSD 任务快捷入口                                     |
| `/files/{file_path}`                | `GET`        | 公开下载随机存储路径下的生成文件                     |

文件任务的创建、查询和删除按 API Key 隔离；任务返回的 `/files/...` 链接与生成图片一样无需鉴权，持有链接即可下载。公开下载会校验路径及文件类型，拒绝路径穿越。

<details>
<summary>Chat Completions 示例</summary>

```bash
curl http://localhost:3000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <auth-key>" \
  -d '{"model":"gpt-5","messages":[{"role":"user","content":"介绍一下这个项目"}],"stream":true}'
```

</details>

<details>
<summary>图片生成示例</summary>

```bash
curl http://localhost:3000/v1/images/generations \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <auth-key>" \
  -d '{"model":"gpt-image-2","prompt":"一只漂浮在太空里的猫，电影感光影","n":1,"response_format":"b64_json"}'
```

</details>

实际可用模型以上游账号和 `/v1/models` 返回值为准。

## 关键配置

| 配置                             | 默认值       | 用途                                                                                     |
| :------------------------------- | :----------- | :--------------------------------------------------------------------------------------- |
| `CHATGPT2API_AUTH_KEY`           | 必填         | 管理员和默认 API Key，环境变量优先于 `config.json`                                       |
| `DATABASE_URL`                   | SQLite       | Application Database 连接；未设置时使用 `data/chatgpt2api.db`                            |
| `CHATGPT2API_BASE_URL`           | 当前服务地址 | 生成对外可访问的图片和文件 URL                                                           |
| `CHATGPT2API_THREAD_TOKENS`      | `120`        | 后端同步工作线程并发容量，只要求正整数且不设固定最高值；账号、代理和上游仍有各自并发限制 |
| `account_processing_concurrency` | `30`         | 账号导入、刷新、同步和批量处理容量                                                       |
| `image_account_concurrency`      | `1`          | 单账号图片并发上限，可设置为 1–3                                                         |
| `image_stream_timeout_secs`      | `80`         | 图片上游 SSE / HTTP 流最长等待时间                                                       |
| `image_poll_timeout_secs`        | `60`         | 图片结果解析与轮询最长等待时间                                                           |
| `log_retention_hours`            | `24`         | 调用日志自动保留小时数                                                                   |

其余设置通过控制台维护。配置项的权威默认值与约束以当前接口投影为准。

## 效果展示

<table width="100%">
  <tr><td width="50%"><img src="docs/images/1.png" alt="控制台截图 1"></td><td width="50%"><img src="docs/images/2.png" alt="控制台截图 2"></td></tr>
  <tr><td width="50%"><img src="docs/images/3.png" alt="控制台截图 3"></td><td width="50%"><img src="docs/images/4.png" alt="控制台截图 4"></td></tr>
  <tr><td width="50%"><img src="docs/images/5.png" alt="控制台截图 5"></td><td width="50%"><img src="docs/images/6.png" alt="控制台截图 6"></td></tr>
</table>

## 本地开发

```bash
# 后端：Python 3.13 + uv
uv sync
uv run main.py

# 前端：Node.js + npm
cd web-vue
npm install
npm run dev
```

默认开发地址为 `http://localhost:5173`，后端接口由 Vite 开发代理转发。

## 文档

| 文档                                               | 内容                                 |
| :------------------------------------------------- | :----------------------------------- |
| [文档索引](./docs/README.md)                       | 当前架构与维护文档入口               |
| [部署与运维](./docs/deployment.md)                 | Docker、PostgreSQL、升级、备份与排障 |
| [定制版需求与改动说明](./docs/customization-v3.2.11-cred.md) | 凭据管理、协议刷新、桌面打包的定制背景与改动记录 |
| [存储架构](./docs/storage-architecture.md)         | Application Database 与文件存储边界  |
| [控制台架构](./docs/control-panel-architecture.md) | 前后端职责、业务投影与交互状态       |
| [图片失败处理](./docs/image-failure-handling.md)   | 图片失败分类、重试与账号处置         |
| [上游 SSE](./docs/upstream-sse-conversation.md)    | 会话与流式解析边界                   |

文档与实现冲突时，以当前代码、测试和公开接口契约为准。

## 许可证

本仓库当前版本以 [GNU Affero General Public License v3.0](./LICENSE)（`AGPL-3.0-only`）发布。修改后通过网络提供服务时，须按协议向服务用户提供对应源码。

源自 [basketikun/chatgpt2api](https://github.com/basketikun/chatgpt2api) 的代码继续保留原 MIT 版权与许可声明，详见 [NOTICE](./NOTICE)。此前已按 MIT 发布的版本仍适用其原许可证。

## 本项目贡献者

<a href="https://github.com/yukkcat/chatgpt2api/graphs/contributors">
  <img alt="ChatGPT2API Contributors" src="https://contrib.rocks/image?repo=yukkcat/chatgpt2api" />
</a>

## 原版项目与贡献者

本项目基于 [basketikun/chatgpt2api](https://github.com/basketikun/chatgpt2api) 演进。感谢原项目作者与所有贡献者：

<a href="https://github.com/basketikun/chatgpt2api/graphs/contributors">
  <img alt="Contributors" src="https://contrib.rocks/image?repo=basketikun/chatgpt2api" />
</a>

## 社区与友链

- QQ 交流群：[1005859624](https://qm.qq.com/q/yegwCqJisS)
- 社区：[Linux.do](https://linux.do)
