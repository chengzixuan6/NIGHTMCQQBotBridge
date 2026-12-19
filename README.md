# NIGHTMCQQBotBridge

> ⚠️重要提示：本项目完全由人工智能生成。没有一字节的代码、文档或配置是由人类编写的。

> QQ 官方机器人（QQ 开放平台 API v2）× OneBot v11 桥接与真实 ID 服务（Windows + WebUI）

## ⚠️ 使用前必读：两个硬性前提

1. **必须搭配野生机器人（OneBot v11 协议端）一起使用**，例如 NapCat、Lagrange 等。
   QQ 官方机器人接口只提供 `openid`，本身拿不到真实 QQ 号 / 真实群号；本程序里的真实 QQ 号、真实群号、群名、群成员、群名片、角色、好友等信息，全部来自野机通过 OneBot v11 上联采集的数据。
   只配置官方机器人、不接野机也能跑起来，但下游看到的群号和 QQ 号会是 `20000000000` / `21000000000` 这类虚拟 ID，群管理、自动配对、改名片、改群昵称等功能也无法使用。
2. **官方机器人和野生机器人必须在同一个群聊里**，否则桥接不生效。
   - 官方机器人要被拉进该群（群主/管理员在群机器人里添加），并在群里 @ 它，本程序才能收到这个群的消息；
   - 野机登录的那个真实 QQ 号也要在这个群里（这样野机才能看到这个群的真实群号、群成员和群名片）；
   - 只有两边都在同一个群，身份码绑定、自动配对、真实 ID 替换、群管理等才能对上号。单聊同理：用户要先添加官方机器人为好友并在 QQ 里给它发消息。

---

NIGHTMCQQBotBridge 把 **QQ 官方机器人**（WebSocket 出站长连接，无需公网 IP）与 **野机协议端**（NapCat / Lagrange 等 OneBot v11 实现）桥接在一起：

- 用野机采集 **真实 QQ 号、真实群号、群名、群成员、群名片、角色、好友**，解决官方 API 只有 `openid`、拿不到真实号码的问题；
- 对外提供一个 **OneBot v11 正向 WebSocket 服务**（默认只读），其他程序连上来即可收到带真实 ID 的事件与查询结果；
- 默认 **只读**：只推送事件、只响应查询动作，所有 `send_*` 返回失败；面板可打开「允许下游发送消息（由官方机器人代发）」并由官方机器人（或回退野机）发送；
- 官方机器人或野机掉线时，自动按面板配置的文案/渠道/冷却发送错误提示；
- 内置中文 WebUI（13 个页面），所有开关、文案、阈值、端口、超时都可在面板配置；
- **在线对话**：面板里的「在线对话」页可以像聊天软件一样按群 / 私聊查看并发送消息（实时收消息、@成员、图片、Markdown、按钮、常用语），并管理群（群资料 / 成员 / 公告 / 禁言 / 踢人 / 改名片）；
- **在线更新**：在「系统」页上传更新包（zip）、填写更新包直链或清单（manifest）链接，自动校验 → 备份当前版本 → 覆盖安装 → 安装依赖 → 重启生效，并支持一键回滚。

---

## ⚠️ 注意事项

- **官方 `openid` 不是 QQ 号，`group_openid` 也不是群号**。同一个用户在不同机器人下的 openid 不同；群内是 `member_openid`、单聊是 `user_openid`，两者不互通。真实号码只能来自野机或人工绑定，不要试图从官方接口推导。
- **默认只读**。下联 OneBot 只推送事件、只响应查询；所有 `send_*` 默认返回失败（retcode 1403）。要允许下游程序发消息，需要在「OneBot 下联」页同时关闭「只读模式」并打开「允许下游发送消息」，只对接可信的下游程序。
- **想收到群里所有消息，需要群主开启「接收全部群消息」**：在手机 QQ 的群机器人设置里打开，并保持「官方机器人」页的「接收并转发群全量消息」开启。否则官方只推送 @机器人 的消息（野机在线时野机入站事件可以补齐）。官方没有历史消息查询接口，「在线对话」里只能看到程序运行期间实际收过的消息。
- **官方发送有频控与次数限制**：被动回复 60 分钟内有效，每条消息群聊最多 5 次（机器人是群主/管理员时 50 次），单聊最多 4 次；超出后只能走主动消息，主动消息有频控（未认证机器人更严格），群内主动推送默认关闭（需群主在手机 QQ 里打开），用户也可以在客户端关闭「允许主动发送」。
- **群管理官方接口有权限要求**：撤回只能撤 2 分钟内的消息（机器人是群管理员才能撤普通成员的消息）；禁言 / 踢人 / 入群申请审批 / 查禁言状态要求机器人是群管理员，部分接口（群资料、群公告等）还需要白名单；改群名片官方没有接口，只能经野机。失败时面板会显示官方错误码的中文解释，能回退野机的会自动回退。
- **野机有封号风险**：NapCat / Lagrange 需要登录真实 QQ 号，违反平台协议，请自行评估并使用小号；不要用于群发、营销、骚扰或绕过平台频控，遵守官方接口频控与权限，不要伪造 openid 或绕过鉴权。
- **数据与密钥都在本地**：`data/` 里有 `config.json`（AppID/AppSecret/access_token）、`app.db`（映射、消息记录）、`auth.json`（管理员密码哈希）、`secret.key`。不要把这些文件发给别人或提交到公开仓库；在线更新不会改动 `data/` 与 `logs/`。
- **默认只监听 `127.0.0.1`**，端口：面板 18765、下联 OneBot WS 5702、上联反向 WS 5701、下联 HTTP API 5703（默认关闭）。如果把面板暴露到公网，请自行加 HTTPS / 反向代理 / 访问控制，并先改掉管理员密码。
- **首次配置顺序**：设置管理员密码 → 官方机器人（AppID/AppSecret，连接）→ OneBot 上联（野机地址，连接）→ 映射（身份码 / 手动 / 自动配对）→ 下联（下游连接）→ 掉线提示。顺序反了也不会坏，哪一步没配好，面板的「配置 / 诊断」页会给出提示和中文建议。
- **只配置官方机器人、没有野机时的表现**：下游能收到事件，但 ID 是 2 开头的虚拟 ID；「在线对话」的成员 / 公告 / 入群申请依赖官方接口（需要机器人是管理员），群名片、改名片等野机功能不可用；野机掉线场景的提示也发不出去。
- **绿色便携版**不需要安装 Python / Node，解压双击 `start.bat` 即可；源码版需要 Python 3.11/3.12。面板默认端口是 18765（旧版本遗留的 8080 配置会在启动时自动迁移一次）。

---

## 1. 架构与数据流

```
野机(NapCat / Lagrange) ──OneBot v11──► [上联：正向 WS / 反向 WS / HTTP] ──► 事件/资料采集
                                                                              │
QQ 官方开放平台 ◄──WS 网关 / REST──► [官机适配器] ──► 收发消息              ▼
                                              │                 ID 映射 + 去重 + 回环 + 健康检查
                                              ▼                            │
下游程序 ──正向 WS OneBot v11──► [下联，默认只读] ◄──── 真实 ID 事件 / 查询 ─┘
下游(仅当打开「允许发送」开关) ──send_*──► 官机代发（被动优先 → 主动 → 可选回退野机）
```

单进程 FastAPI 应用：`lifespan` 启动后台服务（官方网关、上联、下联、健康检查、清理任务），一个进程内事件总线串起官方入站、野机入站、下游动作、日志与 WebSocket 推送。

**默认端口**（全部可配，默认只监听 `127.0.0.1`）：

| 服务 | 默认地址 |
|---|---|
| WebUI 管理面板 | http://127.0.0.1:18765 |
| 上联 · 反向 WebSocket 监听（仅反向模式） | ws://127.0.0.1:5701/onebot/v11/ws |
| 下联 · 正向 WebSocket（下游连这里） | ws://127.0.0.1:5702/ |
| 下联 · HTTP API（默认关闭） | http://127.0.0.1:5703/{action} |

---

## 2. 目录结构

```
NIGHTMCQQBotBridge/
├─ app/
│  ├─ main.py              FastAPI 入口、API 路由、静态托管、lifespan 启停
│  ├─ updater.py           在线更新：zip 校验、安全解包、备份、覆盖安装、依赖安装、回滚
│  ├─ run.py               启动入口（python -m app.run [--reload]）
│  ├─ config.py            配置模型与 data/config.json 持久化（密钥掩码）
│  ├─ db.py / models.py    SQLAlchemy + SQLite(WAL) 与全部表
│  ├─ security.py          管理员密码(bcrypt)、会话 Cookie、CSRF、登录限速
│  ├─ logging_setup.py     轮转日志 + 内存环 + 实时订阅 + 脱敏
│  ├─ runtime.py / paths.py / util.py
│  ├─ official/            官方 API v2：auth.py（token）、gateway.py（WS 网关）、sender.py（发送/资料）、models.py（易变字段与错误码）
│  ├─ onebot/              uplink_client.py（上联连接）、downlink.py（下联）、actions.py（动作）、events.py（事件构造）、segments.py（消息段/CQ 码）
│  ├─ bridge/              router.py（核心路由）、mapping.py、matcher.py、bindcode.py、dedupe.py、health.py、offline_notice.py、ratelimit.py
│  └─ api/                 auth / config / dashboard / mappings / bindcodes / logs / official / test / system / update / chat / ws
├─ tools/mock_onebot.py    模拟野机的 OneBot v11 实现（WS + HTTP + 控制口）
├─ tests/                  pytest（126 个用例）
├─ web/                    Vue3 + Vite + TS + Element Plus + Pinia + Router + ECharts
│  └─ dist/                构建产物（FastAPI 静态托管，离线可用，不依赖外网 CDN/字体）
├─ data/                   运行时生成：config.json、app.db、auth.json、secret.key、backups/
├─ logs/                   app.log（轮转 5MB×5，已脱敏）
├─ requirements.txt
├─ start.bat               一键启动（创建/复用 venv、装依赖、启动、自动开浏览器）
├─ dev.bat                 开发模式（后端 --reload；`dev.bat web` 同时启动 Vite）
├─ build_web.bat           重新构建前端（需要 bun 或 npm）
├─ pytest.ini
└─ README.md
```

---

## 3. 环境要求

- Windows 10 / 11 x64
- Python 3.11 或 3.12（`start.bat` 会自动创建 `.venv`；检测顺序：`py -3.12` → `py -3` → `python` → `uv`）
- 运行时 **不需要** Node.js / Docker / 公网 IP
- 仅当你想修改并重新构建 WebUI 时需要 Node.js 18+ 或 bun（`web/dist` 已预构建）
- 依赖：fastapi、uvicorn、sqlalchemy、httpx、websockets（固定 12.x，使用 legacy 连接 API）、pydantic v2、bcrypt、Pillow、psutil、python-multipart、pytest、pytest-asyncio

---

## 4. 安装与启动

### 4.1 一键启动（推荐）

双击 **`start.bat`**。脚本会：

0. 如果目录里存在 `runtime\python\python.exe`（**绿色便携版**：已自带 Python 3.12 运行时与全部依赖），直接使用它，不创建 `.venv`、不联网装依赖，**新电脑解压即用**；否则走下面的源码方式；
1. `chcp 65001` 切 UTF-8；创建/复用 `.venv`；
2. 首次启动安装 `requirements.txt`（已安装则跳过）；
3. 读取 `data/config.json` 的 `server.host/port`（首次自动生成默认配置）；
4. 启动 `python -m app.run`，3 秒后自动打开浏览器 `http://127.0.0.1:18765`。

关闭黑色命令行窗口即停止服务。

> **绿色便携版**：GitHub Releases 里的 `NIGHTMCQQBotBridge-v1.0.7-portable.zip` 解压后就是完整程序（自带 `runtime/python`，约 27 MB 压缩包），Windows 10/11 x64 上不需要安装 Python 和 Node.js，双击 `start.bat` 即可；不含 README。

> 面板默认端口已改为 **18765**（旧版默认是 8080，容易与其他程序冲突）。如果旧版遗留的 `data/config.json` 里 `server.port` 仍写着 8080，启动时会**自动迁移一次**到 18765 并在日志中提示；之后如需固定端口，直接修改 `data/config.json` 的 `server.port`（或启动时加 `--port 端口`）即可。

### 4.2 手动启动

```bat
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m app.run
```

### 4.3 开发模式

- `dev.bat`：后端热重载（`uvicorn --reload`，仅监听 `app/`），WebUI 使用已构建的 `web/dist`；
- `dev.bat web`：同时启动前端 Vite 开发服务器（需要 bun 或 npm，访问 http://127.0.0.1:5173 ，已配置 `/api` 与 WebSocket 代理到 18765）；
- 修改前端后重新构建：`build_web.bat`（或 `cd web && bun install && bun run build` / `npm install && npm run build`）。

### 4.4 运行测试

```bat
.venv\Scripts\python.exe -m pytest
```

覆盖：映射换向与虚拟 ID、消息段 / CQ 码转换、去重指纹与优先级、回环防护、被动回复次数 / 窗口 / 管理员 50 次 / 单聊 4 次、掉线提示三场景与冷却、只读动作、代发与回退、绑定码消费、自动配对打分、健康判定阈值、认证与 CSRF / 登录限速。

---

## 5. 首次配置流程

1. 双击 `start.bat`，浏览器打开 `http://127.0.0.1:18765`；
2. **首次进入设置管理员密码**（至少 6 位，bcrypt 存储；会话 Cookie HttpOnly + SameSite=Lax，写操作 CSRF 校验，登录失败 5 次/分钟限速）；
3. **「官方机器人」页**：填写 AppID、AppSecret（掩码显示，日志永不出现）→ 保存并连接；页面显示 token 剩余时间、网关状态、机器人自身信息（`/users/@me`）。Intents 默认 `群聊+单聊 (1<<25) + 互动 (1<<26) = 100663296`，频道相关位可展开高级项开启；
4. **「OneBot 上联」页**：选择正向 / 反向 / HTTP，填写野机地址或监听端口与 access_token → 保存；连接成功后自动 `get_login_info / get_group_list / get_group_member_list / get_friend_list` 并显示 self_id、昵称、心跳与拉取摘要；
5. **「OneBot 下联」页**：确认正向 WS 端口（默认 5702）与 access_token；默认只读、默认不允许下游发送；
6. **建立映射**（三种方式任选）：
   - 在官方群 `@机器人` 发送 `/绑定` → 机器人回复一次性身份码（未绑定群为群码，已绑定群为个人码）→ 把码发到野机所在的群 / 私聊 → 自动绑定真实群号 / QQ 号，可选在官方群回执「绑定成功」；
   - 「映射管理」手动绑定 / 改绑 / 解绑 / CSV 导入导出 / 批量操作；
   - 点「从野机拉取群列表并扫描」运行自动配对，结果进入「候选待确认」；
7. **「掉线提示」页**：按需修改三个场景的文案、开关、渠道、冷却时间（保存立即生效）；
8. 用下游 OneBot 客户端连 `ws://127.0.0.1:5702/`（带 token），即可收到真实 ID 事件。

---

## 6. 官方机器人 API v2 说明（实现要点）

- 基础域名默认 `https://api.bot.qq.com`（沙箱开关切到 `https://sandbox.api.sgroup.qq.com`，可在「高级：自定义 API 域名」修改）。
- 取 token：`POST /app/getAppAccessToken`，body `{"appId":"...","clientSecret":"..."}`，提前 60 秒刷新（可配）。OpenAPI 请求头 `Authorization: QQBot {access_token}`。
  **HTTP 200 也会返回业务错误码**，统一判断响应体 `code`：`100001` 频控、`100016` 凭证错误、`11253` 无接口权限、`40034100` 主动消息超频、`40054005` 消息被去重、`304003` 参数错误等，并翻译为中文写入日志与消息记录（错误码表在 `app/official/models.py`，未知错误码原样展示 code + message）。
- 网关：`GET /gateway` → 连接 → `op 10 Hello` → `op 2 Identify {token:"QQBot ...", intents, shard:[0,1]}` → `READY` → 定时 `op 1` 心跳 / `op 11` ACK；断线 `op 6 Resume`，`op 9` 无效会话重新 Identify，`op 7` 要求重连。断线指数由 `official.reconnect_interval` 控制。
- 处理事件：`GROUP_AT_MESSAGE_CREATE`、`GROUP_MESSAGE_CREATE`、`C2C_MESSAGE_CREATE`、`INTERACTION_CREATE`，以及 `GROUP_ADD_ROBOT / GROUP_DEL_ROBOT / GROUP_MSG_REJECT / GROUP_MSG_RECEIVE / C2C_MSG_REJECT / C2C_MSG_RECEIVE / FRIEND_ADD / FRIEND_DEL / GROUP_JOIN_REQUEST / GROUP_APPLY_JOIN / GROUP_BOT_PROACTIVE_MSG_CHANGE / GROUP_BOT_RECV_SCOPE_CHANGE / GROUP_MEMBER_ROLE_CHANGE / GROUP_BOT_PERMISSION_CHANGE`。
  未知事件 / 未知字段：只记录原始 JSON（截断），不崩溃。解析逻辑集中在 `app/official/models.py`。
- 发送消息：`POST /v2/groups/{group_openid}/messages` 与 `POST /v2/users/{user_openid}/messages`，支持 `msg_type`（0 文本）、`content`、`markdown`、`keyboard`、`msg_id`、`msg_seq`、`event_id`、`media`。
- **被动回复**：有效期 60 分钟；群聊每条消息最多 5 次（机器人是群主/管理员时 50 次），单聊最多 4 次；同一 `msg_id` 多次回复 `msg_seq` 递增；群消息的 `msg_id` 也可用于私聊被动回复。超窗 / 超次数后按策略走主动消息。
- **主动消息**：受官方频控（未认证机器人更严格）、单关系 20 qpm、每日 1000 条/群、1000 条/用户等限制；群内主动推送默认关闭，需要群主在手机 QQ 机器人设置里打开；用户可在客户端关闭「允许主动发送」。
- **富媒体 / Markdown**：官方群聊 Markdown 能发不能收；`<qqbot-at-everyone />` 为 @全体成员（要求机器人管理员且每群每天 1 次）；上传接口群聊/单聊不互通，`file_info` 会过期。
  发送图片/视频/语音/文件需要先调用 `POST /v2/groups/{group_openid}/files` 或 `POST /v2/users/{user_openid}/files`（`file_type`：1 图片 / 2 视频 / 3 语音 / 4 文件；`url` 让官方下载转存，或 `file_data` 直接上传二进制，直传限制 5MB；`srv_send_msg=false` 只返回 `file_info` 与 `ttl`），再以 `msg_type=7` + `media`（`file_info` 字段）发送消息。**本服务已实现完整的图片等富媒体出站发送**（见 8.3 节）。
- **群资料**：`GET /v2/groups/{group_openid}/info`、`/bot_state`（入群时间、是否管理员、`admin_permissions`），`GET /v2/users/{user_openid}/info`、`GET /v2/groups/{group_openid}/announces`，`GET /users/@me`。字段名做容错提取。
- **关键事实**：官方 `openid` 与真实 QQ 号无关，同一用户在不同机器人下 `openid` 不同；群内是 `member_openid`、单聊是 `user_openid`、两者不互通；`group_openid` 不是群号。真实号码只能来自野机或人工绑定。

---

## 7. 接入野机（上联）

面板「OneBot 上联」支持三种模式，保存后自动重连：

### 7.1 正向 WebSocket（我方作为客户端，默认）

填写野机的 ws 地址（可填多个，按顺序尝试、失败自动轮询下一个）：

```
ws://127.0.0.1:3001
```

access_token 同时通过 `Authorization: Bearer <token>` 请求头与 `?access_token=<token>` 查询参数发送，兼容常见实现。

**NapCat 示例**（在 napcat 的 onebot11 配置或 WebUI 中）：

- 开启正向 WebSocket 服务端，主机 `127.0.0.1`、端口 `3001`；
- 若设置了 token，请与 NIGHTMCQQBotBridge 上联的 access_token 保持一致。

**Lagrange 示例**（`appsettings.json` 的 `Implementations`）：

```json
{
  "Type": "ForwardWebSocket",
  "Host": "127.0.0.1",
  "Port": 3001,
  "AccessToken": "可选，与面板一致"
}
```

### 7.2 反向 WebSocket（我方监听，野机连进来）

NIGHTMCQQBotBridge 在 `uplink.reverse_host : reverse_port` 上监听 `reverse_path`（默认 `ws://127.0.0.1:5701/onebot/v11/ws`），校验路径、access_token（Header `Authorization: Bearer/Token` 或 `?access_token=`），并记录野机带来的 `X-Self-ID`、`X-Client-Role` 握手头。

**NapCat / Lagrange 配置**（把反向地址指向 NIGHTMCQQBotBridge）：

```json
{
  "Type": "ReverseWebSocket",
  "Url": "ws://127.0.0.1:5701/onebot/v11/ws",
  "AccessToken": "与 NIGHTMCQQBotBridge 上联 access_token 一致（如设置）",
  "SelfId": 10001
}
```

### 7.3 HTTP 查询（可选）

只调用动作（`POST {http_url}/{action}` JSON body），不接收事件，在线状态由 `get_status` 轮询判断。适合只做资料查询的场景。

### 7.4 会调用的上联动作

`get_login_info`、`get_status`、`get_group_list`、`get_group_info`、`get_group_member_list`、`get_group_member_info`、`get_friend_list`、`get_stranger_info`、`get_msg`、`send_group_msg`、`send_private_msg`（后两个只用于失败回退、掉线提示、回执）。带 `echo` 关联响应，超时可配并有重试。

### 7.5 采集的数据

- 真实群号、群名、人数、群主（`onebot_groups` 表 + `group_map.meta.wild`）；
- 群成员真实 QQ 号、群名片、昵称、角色、入群时间（`onebot_groups.members` JSON，用于查询动作与自动配对）；
- 好友列表（`onebot_friends` 表）；
- 在线状态、最近心跳时间、握手 self_id（面板实时显示）。

拉取时机：连接成功后自动拉取一次；`uplink.pull_interval` 定时拉取（默认 300 秒，0 关闭）；面板「拉取群列表 / 成员」「从野机拉取群列表并扫描」手动触发。自动学习 `self_id` 会加入 `ignore_sender_ids`（防回环、防把机器人自己绑成用户）。

### 7.6 无真实环境的联调：`tools/mock_onebot.py`

```bat
.venv\Scripts\python.exe tools\mock_onebot.py
```

默认启动：正向 WS 服务端 `ws://127.0.0.1:3001`、HTTP 动作 API `http://127.0.0.1:3002`、控制口 `http://127.0.0.1:3009`。模拟野机 self_id=`10001`，群 `100200300`（测试群（Mock），4 名成员：10001~10004），好友 10002/10003。

```bat
:: 注入一条野机群消息（NIGHTMCQQBotBridge 下游应收到 group_id=100200300, user_id=10002）
curl -X POST http://127.0.0.1:3009/control/inject_group -H "Content-Type: application/json" -d "{\"group_id\":100200300,\"user_id\":10002,\"text\":\"你好\"}"

:: 注入私聊消息
curl -X POST http://127.0.0.1:3009/control/inject_private -H "Content-Type: application/json" -d "{\"user_id\":10002,\"text\":\"私聊你好\"}"

:: 查看野机收到的 send_group_msg / send_private_msg（掉线提示、回退发送、绑定回执）
curl http://127.0.0.1:3009/control/sent

:: 反向模式：模拟野机主动连入 NIGHTMCQQBotBridge 的 5701 端口
.venv\Scripts\python.exe tools\mock_onebot.py --mode reverse --reverse-url ws://127.0.0.1:5701/onebot/v11/ws
```

---

## 8. 下游接入（下联 OneBot v11）

### 8.1 正向 WebSocket（默认开启）

- 地址：`ws://127.0.0.1:5702/`（端口、路径可配）
- 鉴权：`Authorization: Bearer <access_token>`（也接受 `Token <token>`）或 `?access_token=<token>`
- 连接成功后下发 `meta_event.lifecycle(connect)`，之后每 `heartbeat_interval` 秒下发 `meta_event.heartbeat`
- 支持动作请求：客户端发送 `{"action":"get_login_info","params":{},"echo":"1"}`，响应带相同 `echo`

**Python 下游示例：**

```python
import asyncio, json
import websockets  # pip install websockets

async def main():
    uri = "ws://127.0.0.1:5702/?access_token=你的token"   # 或传 extra_headers={"Authorization": "Bearer ..."}
    async with websockets.connect(uri) as ws:
        async for raw in ws:
            evt = json.loads(raw)
            if evt.get("post_type") == "message":
                print(evt["message_type"], evt.get("group_id"), evt["user_id"], evt["sender"], evt["raw_message"])
                print("x_bridge:", evt.get("x_bridge"))
                # 查询动作
                await ws.send(json.dumps({"action": "get_group_list", "params": {}, "echo": "q1"}))
            elif evt.get("echo") == "q1":
                print("群列表:", evt["data"])

asyncio.run(main())
```

### 8.2 事件格式（严格 OneBot v11 + 非破坏性 `x_bridge`）

```json
{
  "time": 1760000000,
  "self_id": 10001,
  "post_type": "message",
  "message_type": "group",
  "sub_type": "normal",
  "message_id": 100000001,
  "group_id": 100200300,
  "user_id": 10002,
  "message": [{"type": "at", "data": {"qq": "10001"}}, {"type": "text", "data": {"text": " 你好"}}],
  "raw_message": "[CQ:at,qq=10001] 你好",
  "font": 0,
  "sender": {"user_id": 10002, "nickname": "张三", "card": "三哥", "role": "member", "title": ""},
  "x_bridge": {
    "source": "official",
    "official_msg_id": "ROBOT1.0_xxx",
    "openid": "MEMBER_OPENID",
    "openid_type": "member_openid",
    "mapped": true,
    "group_openid": "GROUP_OPENID",
    "group_mapped": true,
    "event_type": "GROUP_AT_MESSAGE_CREATE"
  }
}
```

- `group_id` / `user_id` / `sender.nickname` / `sender.card` / `sender.role` 全部使用映射后的 **真实值**；映射不到时使用稳定虚拟 ID，并在 `x_bridge` 标 `mapped=false`。
- `self_id`：优先 `downlink.self_id`，否则野机登录 QQ 号（`uplink.last_self_id`），最后回退 10000，保证下游所有事件一致。
- **消息 ID**：官方 `msg_id` 是字符串（`ROBOT1.0_...`），服务为每条消息分配稳定的正 int32 数字 ID 并持久化到 `msg_id_map`（默认保留 72 小时），支持 `get_msg` 反查。消息 ID 从 `100000001` 起，**不与虚拟 ID 号段重叠**；重启后旧 ID 允许过期失效（`policy.msg_id_retention_hours` 可配，最小 24 小时）。
- 内容转换：官方 `content` 里的 `<@openid>` → `at` 段（`qq` = 映射后的真实 QQ 号，否则虚拟 ID）；`<@all>` / `<@everyone>` → `at qq="all"`；附件 → `image / record / video / file` 段。官方没有的引用回复（`reply`）在代发时丢弃并记日志；合并转发、表情包、小程序卡片等官方不支持的降级为文本 + 警告日志，不抛异常。
- 官方入口事件映射：`GROUP_ADD_ROBOT` → `notice(notify/group_add_robot)`、`GROUP_DEL_ROBOT`、`GROUP_MSG_REJECT/RECEIVE`、`C2C_MSG_REJECT/RECEIVE`、`FRIEND_ADD` → `notice(friend_add)`、`GROUP_MEMBER_ROLE_CHANGE`、`GROUP_BOT_*` 等以 `notice(notify/...)` 下发；入群申请类事件 → `request(group/add)`。

### 8.3 支持的动作

查询类（只读模式下也可用，返回真实 QQ 号/群号/昵称/群名片/角色，来自映射 + 野机目录 + 缓存）：

`get_login_info`、`get_status`、`get_version_info`、`get_group_list`、`get_group_info`、`get_group_member_list`、`get_group_member_info`、`get_friend_list`、`get_stranger_info`、`get_msg`、`get_image`、`can_send_image`、`can_send_record`、`get_cookies`、`get_csrf_token`

发送类（需要**同时**关闭 `readonly` 且打开 `allow_downstream_send`）：`send_group_msg`、`send_private_msg`、`send_msg`；其他 `send_*` / `set_*` / `delete_msg` 等返回 1403 或「不支持代发」。

**图片 / 富媒体发送**（`image`、`record`、`video`、`file` 段）不再把 URL/base64 当文本发出去，而是走官方富媒体接口：
- 支持的消息段写法：`{"type":"image","data":{"url":"https://..."}}`、`{"type":"image","data":{"file":"base64://..."}}`（也兼容 `data:image/png;base64,...`、裸 base64、`file:///本地路径`、服务器本地文件路径，以及入站图片缓存里的 `file` 名 → url）；
- 官方上传：先 `POST /v2/groups/{group_openid}/files`（单聊为 `/v2/users/{openid}/files`），`file_type` 1/2/3/4 对应图片/视频/语音/文件，URL 上传失败（如内网地址官方下载不到）时会自动下载到本地改用 `file_data` 二进制直传重试一次（≤5MB）；
- 上传拿到 `file_info` 后以 `msg_type=7` + `media={"file_info": ...}` 发送，按 目标 openid + 类型 + 资源 sha256 缓存 `file_info` 直到 TTL 过期；
- 文本 + 图片混合消息会拆成「先文本、后每张图片/媒体」多条消息发送：被动回复时共用同一个 `msg_id`，`msg_seq` 依次递增（`text`=1、`image`=2…），每条都计入被动回复次数；被动次数不足时按策略把后面的分段改为主动消息（`mode=mixed`）；
- 任何一张图上传失败都会在发送前返回错误（不会只发出一半）；若发送中途失败且已有分段发出（`partial=true`），不会整体回退野机以免重复；
- 官方失败且 `fallback_to_onebot=true` 时，回退野机发送的是**完整的 OneBot 消息段**（含 image/at 等原始结构），不是文本摘要；
- 常见上传错误码：850019 不支持的文件格式、850026 官方下载原始文件失败、850031 超过大小限制、850018 群/机器人被禁言、40093002 超过今天发送文件容量上限——都会翻译成中文写入日志与动作 `wording`。

**markdown / keyboard 透传（QQ 官方扩展，可选；OneBot v11 标准没有这两个字段）**

`send_group_msg`、`send_private_msg`、`send_msg` 额外支持两个可选参数（由下游插件透传给官方机器人，形态与 QQ 官方消息接口一致）：

| 参数 | 类型 | 说明 |
|---|---|---|
| `keyboard` | JSON 对象 | 按钮键盘（`{"content":{"rows":[{"buttons":[...]}]}}`）；不是对象 → `retcode=1400`，`wording="keyboard 必须为 JSON 对象"` |
| `markdown` | 字符串或对象 | 字符串会包装成 `{"content": "..."}`；不是字符串/对象 → `retcode=1400`，`wording="markdown 必须为字符串或对象"` |

行为：
- 不带 `markdown` / `keyboard` 时与原来完全一致（`msg_type=0` + `content`）；
- 带 `markdown` 时，官方请求以 `msg_type=2` 发送 `markdown`，**不传 `content`**（官方要求 markdown 与 content/ark 互斥）；`keyboard` 同时随该消息一起发送；
- 只带 `keyboard`（无 `markdown`）时，仍为 `msg_type=0` + `content` + `keyboard`；
- `message` 字段（纯文本）照常解析并作为日志摘要 / 回退野机内容使用；若消息只有图片等媒体段但带了 `markdown`，会自动补一个文本分段承载 markdown / 按钮；
- 被动回复（`msg_id` + 递增 `msg_seq`）与「被动失败转主动重试」两次调用都会带上 `markdown` / `keyboard`；
- 官方失败回退野机（`fallback_to_onebot`）时保持原样：只发纯文本消息段，**不带键盘**；
- 官方发送失败时沿用原有的错误处理、日志（`send` 分类，预览会标注 `（Markdown）` / `（按钮）`）与消息记录。

下游契约示例（审核插件发送带按钮的群消息）：

```json
{"action":"send_group_msg","params":{
  "group_id":123456789,
  "message":"纯文本内容（作为摘要/兜底，照常解析）",
  "markdown":{"content":"# 标题\n..."},
  "keyboard":{"content":{"rows":[{"buttons":[
     {"id":"approve_12","render_data":{"label":"同意","visited_label":"已同意","style":1},
      "action":{"type":2,"permission":{"type":2},"data":"/approve 12 ","enter":false,"unsupport_tips":"..."}},
     {"id":"reject_12","render_data":{"label":"拒绝","visited_label":"已拒绝","style":0},
      "action":{"type":2,"permission":{"type":2},"data":"/reject 12 ","enter":false,"unsupport_tips":"..."}}
  ]}]}},
  "echo":"appeal-qq-1"
}}
```

按钮为「指令按钮」（`action.type=2`）：点击后客户端输入框自动插入「@机器人 <data>」，管理员补上理由发送，会以 `GROUP_AT_MESSAGE_CREATE` 到达桥接并按普通群消息转发给下游；无需处理 `INTERACTION_CREATE`。

- 只读默认响应：`{"status":"failed","retcode":1403,"data":null,"message":"本接口为只读，发送已禁用","wording":"本接口为只读，发送已禁用"}`（文案 `downlink.readonly_wording` 可配）。
- 未绑定目标：`retcode=1404`，提示「未绑定」。
- 发送流程：解析目标（先按真实号查 `group_map.group_id / user_map.qq_id`，再按虚拟 ID 查 `virtual_id`）→ 白/黑名单 → 每群每分钟自动回复上限 → 官方发送（**被动回复优先**，`msg_id + 递增 msg_seq`；超窗/超次数则主动消息）→ 失败且 `fallback_to_onebot=true` 时用野机 `send_group_msg / send_private_msg` → 全部失败返回失败。每次结果写 `messages` 表（`extra.mode` = `passive / proactive / fallback`、错误码、耗时标签）。
- 防循环：野机 `sender == self_id` 丢弃；`ignore_sender_ids` 丢弃；内容指纹窗口（`echo_guard_seconds` 默认 10 秒）丢弃自己发出的消息；野机 `message_sent` 回显不当作入站。

### 8.4 HTTP API（默认关闭）

在面板打开后监听 `downlink.http_host:http_port`：

```
POST/GET http://127.0.0.1:5703/get_group_list
Header: Authorization: Bearer <token>   （或 ?access_token=）
响应：{"status":"ok","retcode":0,"data":[...]}
```

### 8.5 反向 WS 与 HTTP POST 上报（默认关闭）

- `downlink.reverse_targets`：服务作为 WS 客户端连接目标，推送事件并接收动作请求（带 echo 响应）；
- `downlink.http_post_targets` + `http_post_secret`：每个事件 POST JSON，请求头 `X-Self-ID`、`X-Signature: sha1=HMAC-SHA1(secret, body)`。

---

## 9. ID 映射（真实 ID 的唯一来源）

### 9.1 虚拟 ID 号段

| 类型 | 号段 | 说明 |
|---|---|---|
| 群虚拟 ID | `20000000000` 起递增（11 位） | 未绑定真实群号的官方群 |
| 用户虚拟 ID | `21000000000` 起递增（11 位） | 未绑定真实 QQ 的用户 |
| 旧版虚拟 ID（兼容保留） | `2000000000` / `2100000000` 起（旧版本已落库的别名） | 继续有效、可被解析与反查，不再用于新分配 |
| 消息数字 ID | `100000001` 起递增 | 与虚拟 ID 号段不重叠 |

- **为什么新号段改成 11 位**：真实 QQ 号最多 10 位，数值可达 42.9 亿（例如 `2345678901`），真实群号也可能是 10 位；旧虚拟号段 `2000000000 / 2100000000` 与真实号码重叠，会导致 10 位真实 QQ 被当成「虚拟号段」而无法绑定（v1.0.4 修复）。新号段（`20000000000` / `21000000000` 起）大于所有 10 位真实号码（≤ `9999999999`），不会再冲突；
- 真实 QQ 号 / 群号现在接受任意 10 位以内的正整数（如 `2345678901`、`123456789`）；仅当该号码恰好等于**另一位用户/群尚未绑定的虚拟别名**时才会拒绝并提示冲突（极端情况，避免下游两个不同对象共用一个 ID），同一用户绑定恰好等于自己虚拟别名的号码是允许的；
- 虚拟 ID 落库（`virtual_ids` 表），同一 openid 永久稳定；绑定真实号码后虚拟 ID **作为别名保留**（`group_map.virtual_id` / `user_map.virtual_id`），下游用真实号或虚拟号都能反查到同一个 openid，避免会话分裂；
- 旧版本升级后，已分配的旧号段虚拟 ID 继续保留为别名（无需迁移）；新用户/新群从 11 位新号段开始分配；
- WebUI 中标注「已确认 / 候选 / 虚拟（未绑定）」。

### 9.2 三种绑定方式

1. **指令身份码**
   - 官方群 `@机器人` 发送 `/绑定`（`security.bind_command` 可配；也可 `/绑定 群`、`/绑定 我` 强制类型；单聊直接发 `/绑定` 得个人码）；
   - 未绑定群 → 群身份码（绑定 `group_openid`），已绑定群 → 个人身份码（绑定发送者的 `member_openid`）；
   - 一次性、默认 15 分钟有效（`security.bind_code_ttl`）；在野机所在群（群码）或任意会话（个人码）发送该码即可；
   - 野机事件带真实群号/真实 QQ 号 → 写入映射（`source=token`，`status=confirmed`）；可选在官方群回执「绑定成功」（`security.bind_success_reply/text`）；
   - `ignore_sender_ids`（自动学习 self_id + 手动追加）防止把机器人自己绑成用户；
   - 面板「绑定码管理」可查看待使用码、剩余时间、撤销、手动生成。
2. **WebUI 手动绑定 / 解绑 / 改真实 ID**
   - 映射管理三 Tab（群映射 / 用户映射 / 候选待确认）：搜索、状态筛选、排序、服务端分页、批量解绑/确认/拒绝；
   - CSV 导入导出（列：`openid, real_id, type, status, source, name, confidence, virtual_id, updated_at`，至少需要 `openid` 与 `real_id`）。
3. **自动配对**（`bridge/matcher.py`）
   - 群：群名相似度（0.55）+ 人数接近度（0.25）+ 机器人管理员身份一致性（0.20），默认阈值 `0.8`；
   - 用户：在同一已确认群内比较 昵称/群名片相似度（0.55）+ 角色（0.15）+ 头像 dHash 相似度（0.30，可关闭）。官方头像 `https://q.qlogo.cn/qqapp/{appid}/{openid}/100`，QQ 头像 `https://q1.qlogo.cn/g?b=qq&nk={qq}&s=100`；
   - **好友备注名（remark）不参与用户评分**（备注是号主自己起的名字，往往和对方昵称/群名片无关，带进去只会拉低准确率）；只用成员昵称、群名片、角色、头像；
   - **一键自动配对所有人**：映射管理页右上角按钮「一键自动配对所有人」→ 拉取野机目录 → 按阈值自动配对群和用户并直接确认（包括已有候选）；只处理未绑定的虚拟群 / 虚拟用户，不覆盖已确认映射；低于阈值 70% 的不配对。对应接口 `POST /api/mappings/auto_match`；
   - 群：达到阈值且 `auto_confirm_group=true` 自动确认；否则进入候选；**绝不覆盖已 confirmed**；
   - 用户：默认只进候选（`auto_confirm_user=false`），需人工确认；拒绝的候选号会进入拒绝列表不再重复提议。

### 9.3 运行时转换规则

- 官方入站 → OneBot：`group_id = group_map.group_id`（confirmed）否则 `virtual_id`；`user_id = user_map.qq_id`（confirmed）否则 `virtual_id`；昵称/群名片/角色来自 `user_map`（随官方事件持续更新）；
- 下游动作 → 官方：先按真实号查 openid，再按虚拟 ID 查；查不到返回失败并提示「未绑定」；
- 所有 openid 一律按字符串处理（`group_openid`、`member_openid`、`user_openid` 均可能很长且包含特殊字符）。

---

## 10. 消息路由、去重与回环

- **入站模式**：`policy.inbound_mode` 默认 `merge`；可按群覆盖 `policy.per_group_overrides`（键为 `group_openid`、真实群号字符串或 `user:{openid}`），值 `official_only / onebot_only / merge`。
  - `merge`：两端都收到同一条群消息时，用「统一群号 + 统一发送者 ID + 规范化文本」计算指纹，窗口默认 1.5 秒；
  - 优先级 `policy.inbound_preference`：`first_arrival`（默认，先到者推下游，后到者丢弃并写 `dedupe` 日志）；`prefer_onebot` / `prefer_official`（非优先来源先到时先等待窗口，优先来源到达则采用优先来源并取消延迟推送，否则窗口结束后推送先到者）；
  - **未绑定时的弱指纹（避免同一条消息出现「真实 QQ + 虚拟 ID」两份）**：官方事件与野机事件按映射情况自动选指纹级别——
    ① 群和用户都已确认映射：强指纹（openid 级），按 `inbound_preference` 配置；
    ② 群已映射但用户未绑定（下游只能看到虚拟 ID）：弱指纹（忽略用户，键为 `G|群openid|U|?|文本`），并且**固定 prefer_onebot**——若野机在线，官方消息先到会先等待去重窗口，窗口内野机同一消息（带真实 QQ/真实群号）到达则只推送野机事件并取消官方副本；窗口内野机没有副本再推送官方事件（野机离线时不等，直接推送）；
    ③ 群也未映射：更弱的指纹（`G|?|U|?|文本`），同样 prefer_onebot，最终下游拿到带真实群号与真实 QQ 的野机事件；
  - 同一官方消息同时触发 `GROUP_AT_MESSAGE_CREATE` 与 `GROUP_MESSAGE_CREATE`（群主开启了接收全部群消息时可能出现）也会被去重，只推一次；
  - 想要在**官方侧**就带真实 ID（官方单聊/官方独有的消息也能显示真实号码），请绑定对应用户（身份码 `/绑定` 或映射管理手动绑定）。弱指纹去重命中时会写 `dedupe` 日志（含「按优先级采用 onebot」提示）；
  - 指纹文本只取文本段与媒体占位符（`[图片]` 等），忽略 at/reply，因此官方 `@` 与野机 `[CQ:at]` 不影响匹配；小写化 + 空白折叠。
- **回环防护**：(a) 野机 `sender_id == 野机 self_id` 丢弃；(b) `ignore_sender_ids` 丢弃；(c) 内容指纹窗口默认 10 秒；(d) 服务自己发出的消息记录 trace 指纹，短时间内同内容不当作新入站。所有丢弃均写日志（去重/回环分类），不刷屏。
- **官方机器人自己发的消息**：`author_openid == READY.user.id` 时丢弃。
- **官方全量群消息**：`official.forward_group_all_messages`（默认 true）控制是否转发 `GROUP_MESSAGE_CREATE`；平台只会把该事件推给已由群主在手机 QQ 开启「接收全部群消息」的群。未收到时日志/诊断会给出明确中文提示。
- **入站消息** 在通过上述检查后统一分配消息 ID、写 `messages` 表并推给下游；绑定指令不推下游。

---

## 11. 掉线检测与错误提示

### 11.1 在线判定

- `official_online` = 网关已连接 **且** 心跳正常（收到 ACK）**且** access_token 有效；断开后默认 5 秒宽限期（`health.official_offline_after`）。
- `onebot_online` = 上联已连接 **且** 最近心跳在阈值内（`health.onebot_heartbeat_timeout` 默认 20 秒，与 `uplink.heartbeat_timeout` 取较小值）；断开宽限默认 5 秒（`health.onebot_offline_after`）；HTTP 上联模式按 `get_status` 轮询结果判定。
- 状态变化：写日志（`health` 分类）、面板右下角弹通知、总览/顶栏状态徽标实时更新；恢复时可选向下游推送 `notice(notify/bridge_recovery)`（默认关）。

### 11.2 三个场景（面板「掉线提示」页可配，保存立即生效）

| 场景 | 触发 | 默认渠道 | 默认文案 | 默认冷却 |
|---|---|---|---|---|
| `official_down` 官方掉线 · 野机在线 | 有需要处理的入站消息 | `onebot`（用野机 `send_group_msg / send_private_msg` 在收到消息的群/私聊回复） | `出现错误，请联系管理员（官方机器人已掉线）` | 60 秒 |
| `onebot_down` 野机掉线 · 官方在线 | 同上 | `official`（用该消息 `msg_id` 发被动回复；超窗/超次数则主动消息；失败记日志） | `出现错误，请联系管理员（OneBot 已掉线）` | 60 秒 |
| `both_down` 两者都掉线 | 同上 | `none`（只写日志 + 面板告警） | `出现错误，请联系管理员（官方机器人与 OneBot 均已掉线）` | 60 秒 |

- 每个场景可单独配置：`enabled` 开关、`text` 文案模板、`channel`（`official / onebot / none`）、`cooldown_seconds`（同一群/同一用户冷却，防刷屏）；
- 文案变量：`{component}` → 官方机器人 / OneBot / 官方机器人与 OneBot；`{time}` → 当前时间；
- 通过野机发送需要该群/用户已绑定真实群号/QQ 号；通过官方发送需要该消息的 `msg_id` 与可用被动次数；
- 官方机器人未配置凭证时，`official_down / both_down` 场景自动跳过（不打扰仅用野机做映射的用户）；
- 「掉线提示」页每个场景都有「测试发送」按钮（忽略在线状态与冷却，按配置渠道/文案实际尝试发送一次，显示发送结果与文案）；
- **场景二**：下游调用动作需要组件在线而组件掉线时（如代发），返回 `offline_notice.action_fail_retcode`（默认 1404）并在 `message / wording` 带上 `action_fail_wording`（支持 `{component}`、`{time}`）；
- **场景三**：未开启全量群消息、群未绑定、未开启主动消息、机器人权限不足、用户拒收等，都会在日志对应分类给出中文提示；「配置 / 诊断」页一键自检列出结果与处理建议；
- 掉线期间下游 OneBot 连接不会断开、不丢会话；恢复后自动重连并写日志。

---

## 12. 配置项参考（全部可在面板修改，`data/config.json`）

| 分组 | 键 | 默认 | 说明 |
|---|---|---|---|
| server | host / port | 127.0.0.1 / 18765 | 面板监听（修改后重启生效；旧版默认 8080，启动时会自动迁移一次） |
| official | app_id / app_secret | 空 | 官方机器人凭证（密钥掩码） |
| official | sandbox / api_base / sandbox_api_base | false / https://api.bot.qq.com / https://sandbox.api.sgroup.qq.com | 环境与域名 |
| official | intents | 100663296 | 群聊+单聊 (1<<25) + 互动 (1<<26)；频道位可另开 |
| official | intents_guilds / intents_direct_message / intents_public_guild_messages | false | 1<<0 / 1<<12 / 1<<30 |
| official | token_refresh_ahead / connect_timeout / reconnect_interval / heartbeat_timeout / request_timeout | 60 / 20 / 5 / 60 / 15 | 秒 |
| official | forward_group_all_messages / auto_fetch_group_info / auto_fetch_bot_me | true | 行为开关 |
| uplink | mode | forward | forward / reverse / http |
| uplink | urls / http_url | [] / "" | 正向地址列表 / HTTP 地址 |
| uplink | reverse_host / reverse_port / reverse_path | 127.0.0.1 / 5701 / /onebot/v11/ws | 反向监听 |
| uplink | access_token | "" | 与野机约定的 token |
| uplink | reconnect_interval / heartbeat_timeout / action_timeout / pull_interval | 5 / 20 / 10 / 300 | 秒 |
| uplink | ignore_sender_ids / auto_learn_self_id | [] / true | 回环与防自绑 |
| downlink | ws_host / ws_port / ws_path | 127.0.0.1 / 5702 / / | 正向 WS 监听 |
| downlink | access_token | "" | 下游鉴权 token |
| downlink | http_enabled / http_host / http_port | false / 127.0.0.1 / 5703 | HTTP API |
| downlink | reverse_targets / http_post_targets / http_post_secret | [] / [] / "" | 可选上报 |
| downlink | self_id | 0 | 0=自动（野机登录 QQ） |
| downlink | readonly | true | 只读模式 |
| downlink | allow_downstream_send | false | 允许下游发送（需同时关闭 readonly） |
| downlink | readonly_wording | 本接口为只读，发送已禁用 | 拒绝提示文案 |
| downlink | heartbeat_interval | 30 | 心跳事件间隔（秒） |
| policy | inbound_mode / inbound_preference | merge / first_arrival | 入站模式 / 去重优先级 |
| policy | dedupe_window / echo_guard_seconds | 1.5 / 10 | 秒 |
| policy | passive_window_seconds / max_passive_replies / max_passive_replies_admin / max_passive_replies_c2c | 3600 / 5 / 50 / 4 | 被动回复策略 |
| policy | allow_proactive / proactive_group_enabled | true | 主动消息 |
| policy | fallback_to_onebot | false | 官方失败回退野机 |
| policy | per_group_overrides / whitelist / blacklist | {} / [] / [] | 每群覆盖、白/黑名单（真实或虚拟群号） |
| policy | auto_reply_limit | 30 | 每群每分钟自动回复上限（0 不限） |
| policy | message_retention_days / log_retention_days / msg_id_retention_hours | 7 / 7 / 72 | 保留策略 |
| offline_notice | official_down / onebot_down / both_down | 见上表 | enabled / text / channel / cooldown_seconds |
| offline_notice | action_fail_retcode / action_fail_wording | 1404 / 出现错误，请联系管理员（{component} 已掉线） | 场景二 |
| health | official_offline_after / onebot_heartbeat_timeout / onebot_offline_after | 5 / 20 / 5 | 秒 |
| health | notify_on_recovery / recovery_text | false / 桥接服务已恢复 | 恢复通知 |
| security | bind_command / bind_code_ttl / bind_reply_text / bind_success_reply / bind_success_text | /绑定 / 900 / … | 绑定码 |
| security | login_max_failures / login_window_seconds / session_ttl_hours | 5 / 60 / 72 | 登录安全 |
| matching | group_threshold / user_threshold / auto_confirm_group / auto_confirm_user / enable_avatar_hash | 0.8 / 0.8 / true / false / true | 自动配对 |
| logging | level | INFO | DEBUG/INFO/WARNING/ERROR |
| dev | enable_fake_event_injection | false | 测试工具伪造事件注入 |
| update | enabled | true | 在线更新总开关（关闭后更新相关接口返回 403） |
| update | manifest_url | "" | 更新清单（manifest）链接，用于「检查更新」 |
| update | timeout | 60 | 下载/请求超时（秒） |
| update | max_size_mb | 200 | 更新包大小上限（MB） |
| update | backup_before_update | true | 安装前自动备份当前版本到 `data/updates/backups/` |
| update | install_requirements | true | requirements.txt 有变化时自动执行 pip/uv 安装 |
| update | keep_backups | 5 | 保留的更新前备份数量（超出后自动清理最旧的） |

---

## 13. 数据库表（`data/app.db`，SQLite WAL）

| 表 | 用途 |
|---|---|
| `group_map` | `group_openid`(唯一)、`group_id`(可空)、`group_name`、`member_count`、`source`(manual/token/auto)、`confidence`、`status`(confirmed/candidate/virtual)、`meta`(JSON：官方群名/人数/入群时间/是否管理员/野机群名/群主/union_group_openid/候选详情)、`virtual_id` |
| `user_map` | `openid`(唯一)、`openid_type`(user_openid/member_openid/unknown)、`qq_id`、`nickname`、`card`、`role`、`avatar_url`、`source`、`confidence`、`status`、`meta`(seen_groups/union_openid/wild/candidate)、`virtual_id`、`last_seen_at` |
| `virtual_ids` | 虚拟 ID 分配记录（kind, ref_openid, virtual_id） |
| `messages` | 消息记录：direction(inbound/outbound/notice)、source、status(pushed/dedup/dropped/bind_command/sent/failed)、error、official_msg_id、onebot_message_id、group_openid、group_id、sender_openid、user_id、text_summary、extra、created_at |
| `bind_codes` | 身份码：code、kind(group/user)、openid、openid_type、group_openid、expires_at、used_at、used_by、revoked |
| `msg_id_map` | 官方字符串 msg_id ↔ OneBot 数字 ID（payload 用于 `get_msg`、过期时间） |
| `onebot_groups` / `onebot_friends` | 从野机采集的目录（群、成员 JSON、好友） |
| `onebot_clients` | 下游客户端记录（表结构预留） |
| `meta_kv` | 内部元数据预留 |

---

## 14. 内部 REST API（`/api`）

除 `/api/auth/state|setup|login` 外都需要登录 Cookie；所有写操作需要请求头 `X-CSRF-Token`（登录后由 `/api/auth/state` 或登录响应返回）。统一错误格式：`{"ok":false,"error":{"code":401,"message":"..."}}`。

- 认证：`GET /auth/state`、`POST /auth/setup`、`POST /auth/login`、`POST /auth/logout`、`POST /auth/password`
- 配置：`GET /config`（密钥掩码）、`PUT /config`（`{patch:{...}}`，掩码值视为不修改）
- 状态：`GET /status`、`GET /dashboard`、`GET /diagnostics`
- 官方：`POST /official/connect`、`/official/disconnect`、`/official/refresh_token`、`/official/me`
- 映射：`GET/POST /groups`、`/groups/bind`、`/groups/unbind`、`GET /users`、`/users/bind`、`/users/unbind`、`GET /candidates?kind=`、`POST /candidates/confirm|reject`、`POST /mappings/batch`、`GET /mappings/export`、`POST /mappings/import`、`POST /mappings/scan`
- 绑定码：`GET /bindcodes`、`POST /bindcodes/revoke`、`POST /bindcodes/create`
- 日志：`GET /logs`（分页 + 过滤）、`GET /logs/export`、`POST /logs/clear`
- 测试：`POST /test/send`、`POST /test/official/query`、`POST /test/uplink`、`POST /test/pull_directory`、`POST /test/inject_event`（需开发开关）、`POST /test/offline_notice`
- 系统：`GET /system/info`、`POST /system/backup`、`GET /system/backups`、`GET /system/backup/download`、`POST /system/restore`、`GET /system/logs/download`、`POST /system/restart`
- 在线更新：`GET /system/update/info`、`POST /system/update/check`、`POST /system/update/install_from_url`、`POST /system/update/install_from_manifest`、`POST /system/update/upload`（multipart：`file`、`sha256`、`restart`）、`POST /system/update/rollback`、`POST /system/update/delete_package`
- 在线对话：`GET /chat/conversations`、`GET /chat/history?chat_type=&target_id=&limit=&before_id=&q=`（`q` 关键字搜索）、`GET /chat/export?chat_type=&target_id=`（导出 txt）、`POST /chat/send`、`POST /chat/recall`（撤回）、`GET /chat/group/detail?group_id=`、`POST /chat/group/refresh`、`GET /chat/group/announces?group_id=&cursor=&limit=`、`POST /chat/group/member_action`（官方优先 → 野机回退）、`GET /chat/group/mute_state?group_id=`（查询禁言状态）、`GET /chat/group/join_requests?group_id=`、`POST /chat/group/join_request_action`（入群申请 通过/拒绝）、`GET /chat/private/detail?qq_id=`、`POST /chat/private/user_info`（官方用户信息）、`GET/POST /chat/pins`（会话置顶）
- 官方 API 工具箱：`GET /official/endpoints`（全部已适配官方接口目录）、`POST /official/call`（通用调用）、`POST /official/share_link`（生成机器人分享链接）
- 映射：`POST /mappings/auto_match`（一键自动配对所有人）
- 实时推送：`WS /api/ws`（状态、日志尾随、通知、映射变更、`chat_message` 在线对话新消息、`chat_recalled` 消息被撤回）

---

## 15. WebUI 页面（中文）

1. **登录页**：首次启动设管理员密码；之后密码登录；bcrypt；Cookie HttpOnly SameSite=Lax；登录失败限速。
2. **总览**：官方机器人 / 野机 / 下游客户端状态卡、今日入站/去重/推送/失败/掉线提示/代发统计、最近 24 小时 ECharts 折线图、最近错误、配置摘要、快捷入口（含「在线对话」）。
2.5 **在线对话**（`/chat`）：见下方「15.1 在线对话与群管理」。
3. **官方机器人**：AppID/AppSecret（掩码 + 显示切换）、沙箱、intents 高级项、超时、连接/断开/刷新 token、token 倒计时、机器人自身信息。
4. **OneBot 上联**：连接方式（正向/反向/HTTP）、地址列表或监听端口、token（可随机生成）、重连/心跳/动作超时/拉取间隔、忽略名单、状态、测试连接、拉取群列表/成员。
5. **OneBot 下联**：正向 WS 端口/路径/token、HTTP API、反向 WS、HTTP POST 上报 + secret、self_id、只读开关、允许下游发送（打开前弹出风险确认并要求确认）、下游客户端列表、连接示例。
6. **映射管理**：群映射 / 用户映射 / 候选待确认 三 Tab；搜索防抖、筛选、排序、服务端分页、绑定/解绑/确认/拒绝、批量、CSV 导入导出、从野机拉取并扫描（生成候选）、**一键自动配对所有人**（自动确认群 + 用户）。
7. **绑定码管理**：指令名、有效期、回复文案、回执、待使用码列表、撤销、手动生成、登录安全设置、流程图。
8. **消息与日志**：WebSocket 实时尾随、筛选（关键字/级别/分类）、暂停/继续、导出、清空、最多渲染最近 500 条。
9. **掉线提示**：掉线阈值、三个场景文案/开关/渠道/冷却/变量、场景二 retcode 与文案、按场景测试发送。
10. **配置 / 诊断**：一键自检（token、网关、野机、映射、群权限、全量消息、主动消息、发送开关、掉线提示、端口…）+ 处理建议 + 常见问题速查。
11. **测试工具**：测试发送（仅允许发送时可用）、官方 `/info` `/bot_state` `/announces` `/users/@me` 查询、野机动作查询、拉取目录并自动配对、开发模式伪造事件注入（默认关，可在页面开启），以及**官方 API 工具箱**：已适配的 36 个 QQ 官方 OpenAPI 接口（消息、撤回、群成员、入群申请、群黑名单、群禁言、富媒体上传、自定义菜单、分享链接等），选择接口 → 填参数（可一键填入已绑定群的 group_openid / 已确认用户的 openid）→ 调用并显示 JSON 结果与中文错误解释。
12. **系统**：版本/路径/运行时长、数据目录、SQLite 在线备份/下载/恢复（恢复前自动备份当前库）、日志下载、修改密码、重启服务、退出登录，以及**在线更新**（检查更新、链接安装、上传 zip、更新记录与回滚、更新设置）。

### 15.1 在线对话与群管理（`/chat`）

左侧导航「在线对话」，三栏布局：**会话列表 | 聊天窗口 | 右侧面板（群信息 / 成员管理 / 群公告 / 入群申请 / 联系人，默认展开，可一键收起）**。

**会话列表**
- 列出所有**已确认映射**的群（真实群号）与私聊联系人（按真实 QQ 聚合，可能同时挂 `member_openid` 与 `user_openid`）；未绑定真实号码的不会出现（先去「映射管理」绑定）；
- **头像**：群显示群头像（`p.qlogo.cn/gh/<群号>/<群号>/100`），私聊显示 QQ 头像（`q1.qlogo.cn/g?b=qq&nk=<QQ>&s=100`），加载失败自动回退为彩色首字头像；
- 搜索（群名 / 群号 / 昵称 / QQ / openid）、按类型筛选（全部 / 群聊 / 私聊）、显示最后一条消息与时间、未读数（其它会话收到新消息时计未读，点开清零）、最近活跃排前；
- **置顶**：每个会话右侧有星标按钮（鼠标悬停显示），点击置顶 / 取消置顶；置顶会话始终排在最前（橙色底纹 + 实心星标），置顶列表保存在数据库 `meta_kv`（重启后保留，最多 50 个）；
- 支持 `/chat?key=g:<群号>` / `/chat?key=p:<QQ>` / `/chat?type=group&id=123` 直达会话。

**聊天窗口**
- 历史消息来自 `messages` 表（最近 `policy.message_retention_days` 天，向上滚动/「加载更早的消息」分页每次 50 条）；新消息通过 WebSocket 实时追加并自动滚到底部；
- **头像**：入站消息显示发言人 QQ 头像 + 名字（群名片优先）/ 真实 QQ / 群主·管理员标签 / 来源（官方/野机）；出站消息显示机器人头像（self_id 的 QQ 头像）+ 模式标签（被动回复 / 主动消息 / 回退野机 / 被动+主动 / 经野机 / 未发送）、失败状态与中文错误；
- 消息内容按 OneBot 消息段渲染：文本、`@`（显示成员名片）、图片（可点击放大预览）、表情/语音/视频/文件、链接；老记录没有消息段时按文本摘要显示；掉线提示等 `notice` 记录以居中系统行显示；
- **回复（带引用显示）**：入站消息点「回复」→ 输入区出现「回复 @某某：内容摘要」标签，发送时把该官方消息的 `msg_id` 作为 `message_reference.message_id` 传给官方（官方不支持/消息过期时自动去掉引用重发一次保证送达）；发送出的气泡顶部会显示「↩ 回复 @某某：…」引用行（`extra.reply_to` 落库，刷新历史后仍在）；点「引用」= 把原消息文本以「引用：…」的形式带进输入框（「回复」与「引用」互斥，点一个会清掉另一个）；
- **撤回**：消息时间旁有「撤回」按钮（有官方 msg_id 或野机消息 ID 的消息都有）：优先调官方 `DELETE /v2/groups/{openid}/messages/{msg_id}`（单聊 `DELETE /v2/users/{openid}/messages/{msg_id}`），官方失败（超过 2 分钟 40064004、无权限 40062003、机器人不在线等）时回退野机 `delete_msg`；成功后气泡变为虚线「该消息已撤回」并标注已撤回（其它打开着的面板通过 WebSocket `chat_recalled` 同步）；官方限制：2 分钟内，普通成员机器人只能撤回自己的消息，机器人是群管理员时才能撤回普通群成员的消息；
- **搜索聊天记录**：标题栏放大镜按钮打开搜索条，输入关键字（防抖自动搜索，服务端 `ilike` 匹配文本摘要），只显示命中的记录，清空即恢复；有更多时继续显示「加载更早的消息」；
- **导出聊天记录**：右上角菜单「导出聊天记录（txt）」下载当前群/私聊全部记录（`[时间] 发言人: 内容`，已撤回的会标注）；
- **消息记录来源说明**：官方 QQ 机器人 API **没有历史消息查询接口**，本页显示的只是 NIGHTMCQQBotBridge 运行期间机器人**实际收到过**并写入 `messages` 表的记录（`GROUP_AT_MESSAGE_CREATE`、开启全量消息后的 `GROUP_MESSAGE_CREATE`、野机 `message` 事件、以及管理员/下游发出去的消息）。机器人离线期间、服务未启动之前、或群主未开启「接收全部群消息」时群里没 @ 机器人的消息都不会有记录——这段时间只能靠野机在线时的野机入站事件补齐；开启全量消息后请重启或等群内再发消息即可看到新记录；
- 日期分隔（今天 / 昨天 / 日期）、消息时间、消息编号 `#id`；每条消息可「引用」或「复制 QQ」。

**输入区（发送）**
- 文本（Enter 发送，Shift+Enter 换行，自动换行高度）、**@成员**（成员选择弹窗：带头像、搜索 / @全体成员）、**图片**（选择文件 / **Ctrl+V 直接粘贴剪贴板图片** / 图片 URL；本地图片以 data URL 上传，>5MB 会提示，一次最多 9 张）、表情、**常用语**（保存在浏览器 localStorage，可增删，点击插入）、引用、回复；
- **高级**：发送渠道（`自动`：官方优先 → 被动回复 → 主动消息 → 按配置回退野机；或 `仅经野机` 直接走 OneBot `send_group_msg / send_private_msg`）、**以 Markdown 发送**（官方群聊 `msg_type=2`，正文即 Markdown；单聊不可用）、**按钮 keyboard**（JSON 对象，随文本消息一起发送，指令按钮 `action.type=2` 点击后客户端输入「@机器人 data」，管理员补全后以 `GROUP_AT_MESSAGE_CREATE` 回到桥接并转发下游）；
- 发送成功后清空输入并刷新历史；失败会弹出中文原因（未绑定、只读、频控、被动超限、富媒体上传失败等），失败记录也会显示在气泡里（红色 + 错误信息）；
- 管理员在面板发消息**不受「只读模式 / 允许下游发送」开关限制**（那是给下游 OneBot 客户端的）；仍遵守白/黑名单、每群每分钟自动回复上限、被动→主动→回退策略；
- 发送消息写入 `messages` 表（`direction=outbound`，`extra.mode`、`extra.segments`、`extra.sender`、`extra.reply_to`、`extra.wild_message_id`），同时写入日志分类 `chat` / `send`。

**右侧面板（群聊默认展开，点标题栏「群信息 / 联系人」按钮或面板右上角箭头收起 / 展开）**
- **成员**（默认 Tab）：带 QQ 头像的成员列表（群主 → 管理员 → 成员排序）、搜索；角色标签、是否已绑定官方映射；每行「⋮」菜单：禁言 10 分钟 / 1 小时 / 1 天、解除禁言、设置群名片…（仅野机）、复制 QQ、复制 openid、移出本群…（二次确认）；工具栏「刷新」从野机 `get_group_member_list` + `get_group_info` 拉取并落库（只更新该群）；工具栏「🔒 查询禁言状态」显示当前禁言中的成员数（成员行打「禁言中」标签）与全员禁言模式：
  - 禁言 / 解禁：**优先官方接口** `POST /v2/groups/{openid}/restrict_chat_setting`（`op: add/del`、`mute_expire_at` RFC3339，最长 30 天，需要机器人是群管理员且该成员有 `member_openid` 映射），失败自动回退野机 `set_group_ban`；
  - 移出：**优先官方** `POST /v2/groups/{openid}/batch_remove_members`，失败回退野机 `set_group_kick`；
  - 改群名片：官方没有对应接口，仅野机 `set_group_card`（野机离线时提示）；
  - 查询禁言状态：优先官方 `GET /v2/groups/{openid}/restrict_chat_setting`（`global_rule` + 正在禁言的成员列表），失败回退野机 `get_group_shut_list`；返回结果会标明来源（官方接口 / 野机）；
- **资料**：真实群号、官方群 openid、映射状态/来源/置信度/虚拟别名、官方 `/info` 与 `/bot_state`（群名、人数、入群时间、机器人是否管理员、管理员权限）、野机目录（群名、人数、群主 QQ、更新时间）；「刷新官方资料 + 野机成员」按钮；
- **公告**（不再是 JSON 代码块）：调官方 `/v2/groups/{openid}/announces` 后**整齐排版**为卡片列表——类型标签（群公告 / 入群须知）、置顶标签、发布时间、阅读数、正文（保留换行）、图片缩略图（可点击放大预览）、发布人；支持游标分页「加载更多公告」；无权限 / 无公告给出明确提示；
- **入群申请**：调官方 `/v2/groups/{openid}/join_request_list` 列出待处理申请（头像、昵称、member_openid、申请 ID、验证信息 / 风险提示），每条有「通过」「拒绝」按钮（拒绝可填理由）→ 官方 `/v2/groups/{openid}/approval_join_request/{member_openid}`；需要机器人是群管理员；
- **联系人（私聊）**：头像、QQ 号、是否好友（野机好友列表 + 备注）、是否有 `user_openid` 映射、**「拉取官方用户信息」按钮**（调 `/v2/users/{user_openid}/info`，显示官方昵称、头像、是否允许主动消息 `allow_proactive_msg`、union_openid，并写回映射）、全部 openid 映射、出现过的群（点已绑定的群直接切换）；
- 标题栏「刷新」按钮：群聊 = 刷新官方资料 + 野机成员 + 会话列表；私聊 = 刷新联系人资料；下拉菜单：复制群号 / QQ、复制 openid、导出聊天记录、重新加载历史消息、去映射管理。

> 依赖：官方资料 / 公告 / 入群申请 / 官方用户信息 / 禁言查询（官方通道）需要官方机器人在线且机器人是群管理员或接口已开通；野机目录 / 野机通道（禁言、改名片、踢人回退、`get_group_shut_list`）需要野机在线。没有野机目录时成员列表会回退成「在该群出现过的已确认用户」。

界面支持深色/浅色主题切换（跟随首次系统偏好并记忆），左侧导航可折叠，顶部状态栏实时徽标（官方/野机/下游数/CPU/内存/运行时长），统一 8px 间距与圆角卡片，1366×768 与 1920×1080 布局正常；无浏览器原生 `alert/confirm`；前端完全离线（Element Plus、图标、ECharts 均打包进 `web/dist`，无外网 CDN 与在线字体）。

---

## 16. 验收对照

| # | 操作 | 预期 |
|---|---|---|
| 1 | 双击 `start.bat` | 自动创建 venv/装依赖/启动，浏览器打开 `http://127.0.0.1:18765`；首次要求设置管理员密码；登录进入总览 |
| 2 | 填 AppID/AppSecret 并保存 | 官方网关自动连接；总览/顶栏「官方机器人」在线，token 倒计时；配置野机（正向或反向）后「野机」在线并显示 self_id/昵称 |
| 3 | 下游连 `ws://127.0.0.1:5702/`；在官方群 @机器人（或 mock 注入 / 伪造事件） | 下游收到 `post_type=message` 事件；已映射时 `group_id / user_id / sender.nickname / sender.card / sender.role` 为真实值，`x_bridge.mapped=true`；未映射时为稳定的 2 开头虚拟 ID 且 `mapped=false` |
| 4 | 下游调 `send_group_msg` | 默认返回 `status=failed, retcode=1403, wording=本接口为只读，发送已禁用`；面板打开「允许下游发送」（并关闭只读）后，由官方机器人发出，`messages.extra.mode` 与日志显示 `passive` / `proactive` / `fallback` |
| 5 | 关掉野机，再发一条群 @机器人 消息；再模拟官方掉线 | 野机掉线：官方机器人用该消息 `msg_id` 被动回复面板配置的「OneBot 已掉线」文案；野机恢复后不再提示。官方掉线（或填错 Secret）：野机 `send_group_msg` 发送「官方机器人已掉线」文案（需开启该场景）；两者都掉线只记日志并告警。文案与冷却在面板修改后立即生效 |
| 6 | 同一条群消息两端都收到 | 下游只收到一次，`messages` 中另一条 `status=dedup`，日志 `dedupe` 分类有记录；机器人自己发出的消息/回显不会成为新入站 |
| 7 | 重启服务（`start.bat` 或系统页重启） | `data/config.json`、`app.db`（映射、虚拟 ID、消息 ID 映射、候选、绑定码）保留；日志与接口中没有任何密钥明文（仅掩码） |
| 8 | `.venv\Scripts\python.exe -m pytest`；WebUI 在 1366×768 / 1920×1080 | 126 个用例全绿；布局正常、无横向滚动条错乱 |
| 9 | 系统 → 在线更新：填写清单链接点「检查更新」，或填更新包直链 / 上传 zip → 安装 | 发现新版本后确认安装：自动下载/校验 SHA-256 与 zip 结构 → 备份当前版本 → 覆盖 app/ 与 web/dist/（data/、logs/ 不受影响）→ 依赖有变化时自动安装 → 自动重启；更新记录里可查看并「回滚到此前版本」 |
| 13 | 在线对话：对一条入站消息点「回复」并发出去；点某条消息的「撤回」；点会话星标置顶；点「群信息」收起 / 展开右侧面板；打开「公告」「入群申请」；点「查询禁言状态」；对成员执行禁言 | 发送后的气泡顶部显示「↩ 回复 @某某：…」；「回复」与「引用」标签互斥；撤回成功后气泡显示「该消息已撤回」；置顶会话排在最前且重启后保留；右侧面板默认展开可收起；群公告以卡片（正文/时间/阅读数/图片/发布人）展示；入群申请可通过 / 拒绝；禁言状态显示禁言中成员；禁言优先官方接口失败回退野机 |
| 14 | 映射管理点「一键自动配对所有人」；测试工具打开「官方 API 工具箱」调用一个接口 | 返回自动配对结果（群 / 用户数量）且不再用好友备注名参与打分；工具箱列出全部接口、调用后返回 JSON 结果 |
| 10 | 映射管理绑定 10 位真实 QQ（如 2345678901），以及真实群号（如 123456789） | 保存成功，不再提示「QQ 号不能使用虚拟号段」；下游事件 / `get_*` 返回真实 QQ 号；未绑定用户/群的新虚拟 ID 为 11 位（群 20000000000+、用户 21000000000+），旧虚拟 ID 别名继续可解析 |
| 11 | 下游调用 `send_group_msg` 带 `markdown` + `keyboard`（附 echo） | 官方接口收到 `msg_type=2` + `markdown` + `keyboard` 且不含 `content`；不带这两个参数时与原来完全一致；被动失败转主动重试两次都带；回退野机时只发纯文本、不带键盘；`keyboard` 非对象或 `markdown` 非字符串/对象返回 `retcode=1400` 及对应中文提示 |
| 12 | 左侧「在线对话」：选择已绑定群 → 看到历史入站/出站/掉线提示消息；发文本 / @成员 / 粘贴图片；对一条官方入站消息点「回复」；另开程序在群里发消息 | 聊天窗口实时出现新消息并自动滚动；发出的消息出现在气泡里并标注模式（被动回复 / 主动消息 / 回退野机 / 经野机）；「回复」向官方接口带 `message_reference`（失败自动去掉引用重发）；「成员」抽屉可看群成员并（野机在线时）禁言 / 改名片 / 踢人；「群公告」可获取公告；私聊会话可看到 openid 映射与共同群 |

> 验收 3/4 可以完全用 `tools/mock_onebot.py` + 「测试工具 → 伪造事件注入」在没有真实官方机器人与真实野机的情况下走通。

---

## 17. 在线更新（上传 / 链接 / 清单）

入口：**系统 → 在线更新**。支持三种方式，全部需要管理员登录 + CSRF，默认仅监听 127.0.0.1。

### 17.1 三种更新入口

1. **检查更新（清单 / manifest）**
   - 填写更新清单链接（`update.manifest_url`，如 `https://example.com/qqbridge/latest.json`），点「检查更新」；
   - 清单格式（`url` 可为绝对地址或相对清单地址的路径）：

     ```json
     {
       "version": "1.1.0",
       "url": "qqbridge-1.1.0.zip",
       "sha256": "更新包 zip 的 SHA-256（可选但强烈建议）",
       "notes": "更新说明（支持换行）",
       "published_at": "2026-12-01T10:00:00Z"
     }
     ```

   - 版本比较按数字分段（`1.10.0 > 1.9.9`；`v` 前缀自动忽略）；有更新时显示版本、更新说明与 SHA-256，点「立即更新到 vX」即可。
2. **通过链接安装更新包**：直接填写 zip 直链（http/https）+ 可选 SHA-256，点「下载并安装更新」。
3. **上传更新包**：选择本地 `.zip`（可选 SHA-256），点「上传并安装更新」。

安装完成且 `restart=true`（默认）时，服务约 1 秒后自动重启（`os.execv(..., -m app.run)`），前端会等待服务恢复并刷新页面；重启后内存会话失效，需要重新输入管理员密码登录（数据、映射、配置、更新记录均保留）。

### 17.2 更新包约定

- zip 内可直接是项目根目录内容（`app/`、`web/dist/`、`tools/`、`tests/`、`requirements.txt`、`README.md`、`start.bat`、`dev.bat`、`build_web.bat`、`pytest.ini`），**也可以**全部放在单层顶层文件夹里（例如 `NIGHTMCQQBotBridge-1.1.0/app/main.py`，自动识别前缀）；
- 必须包含 `app/main.py`；新版本号从包内 `app/__init__.py` 的 `__version__` 读取；
- **只会安装白名单内容**：`app/**`、`web/dist/**`、`tools/**`、`tests/**` 与上述根级文件；
  `data/`、`logs/`、`.venv/`、`web/src/`、`web/node_modules/`、`__pycache__/`、`.git/` 永远不会被更新包覆盖（更新包里夹带这些路径会被跳过并计数）；
- 更新包中即使包含 `requirements.txt` 变化，也只在安装完成时自动执行依赖安装（优先 `python -m pip install -r requirements.txt`，当前解释器没有 pip 时回退 `uv pip install --python ... -r requirements.txt`）；可在更新设置中关闭「自动安装依赖」；
- `app/` 与 `web/dist/` 采用**整体替换**（先改名旧目录再复制新目录，复制失败会尝试恢复旧目录），`tools/`、`tests/` 为合并复制；根级文件直接覆盖。

### 17.3 安装流程与安全

1. 校验：下载/上传后检查 zip 结构（拒绝绝对路径、`..` 路径穿越、符号链接、空包、超过 `max_size_mb` 的包、解压后超过 512MB 或超过 20000 个条目的包）；填写了 SHA-256 时严格校验；
2. 解包到 `data/updates/staging-<随机>/`（仅白名单条目）；
3. 若 `update.backup_before_update=true`：把当前 `app/`、`web/dist/`、`tools/`、`tests/` 与根级文件打包备份到 `data/updates/backups/pre-update-<旧版本>-<时间>.zip`；
4. 覆盖安装 → 清理 `app/**/__pycache__` → 按需安装依赖；
5. 追加一条历史记录到 `data/updates/history.json`（时间、从/到版本、来源 `upload/url/manifest`、包名、备份名、文件数、依赖是否变化/安装成功），超出 `keep_backups` 的旧备份自动清理；
6. 默认自动重启服务；任何一步失败都会返回中文错误并在日志分类 `update` 中记录，**不会在失败时改动正在使用的文件**（校验/解包阶段失败直接中止）。

### 17.4 回滚

「更新记录与回滚」表格里每条带备份的记录都有「回滚到此前版本」按钮（也可调用 `POST /api/system/update/rollback {backup, restart}`）：把当前 `app/`、`web/dist/`、`tools/`、`tests/` 与根级文件恢复到该备份的内容，不改动 `data/` 与 `logs/`，随后自动重启。回滚同样会写入记录（`action=rollback`）。

### 17.5 更新设置（面板可改，保存在 `config.json` 的 `update` 分组）

| 键 | 默认 | 说明 |
|---|---|---|
| `enabled` | true | 在线更新总开关；关闭后所有更新接口返回 403 |
| `manifest_url` | "" | 清单链接（检查更新 / 立即更新使用） |
| `timeout` | 60 | 下载与请求超时（秒） |
| `max_size_mb` | 200 | 更新包大小上限（MB） |
| `backup_before_update` | true | 安装前自动备份当前版本 |
| `install_requirements` | true | requirements.txt 有变化时自动安装依赖 |
| `keep_backups` | 5 | 保留的更新前备份数量 |

### 17.6 自己制作更新包

在项目根目录把需要发布的内容打包为 zip（注意 `web/dist` 需要先 `build_web.bat` 构建）：

```powershell
# 例：用 PowerShell 打包（排除数据、日志、虚拟环境、前端源码与依赖）
Compress-Archive -Path app,web\dist,tools,tests,requirements.txt,README.md,start.bat,dev.bat,build_web.bat,pytest.ini -DestinationPath qqbridge-1.1.0.zip -Force
# 计算 SHA-256，写入 latest.json 的 sha256 字段
(Get-FileHash qqbridge-1.1.0.zip -Algorithm SHA256).Hash
```

也可以直接用内置打包脚本（会校验包结构并生成 zip、`latest.json` 与 `.sha256`）：

```bat
.venv\Scripts\python.exe tools\make_update_package.py --notes "修复若干问题"
:: 可选：--base-url https://example.com/qqbridge  （清单里写绝对下载地址）
```

发布前把 `app/__init__.py` 的 `__version__` 改成新版本号；把 `qqbridge-<version>.zip` 与 `latest.json` 放到任意可访问的 HTTP(S) 位置即可。
本仓库 `release/` 目录已附带最新更新包（`NIGHTMCQQBotBridge-1.0.8.zip` + `latest.json` + `.sha256`）；GitHub Releases（标签 `v1.0.8`）附带：

| 资产 | 说明 |
|---|---|
| `NIGHTMCQQBotBridge-v1.0.8-portable.zip` | 绿色便携版：自带 Python 3.12 运行时与全部依赖，解压即用（不含 README） |
| `NIGHTMCQQBotBridge-1.0.8.zip` | 在线更新包（在「系统 → 在线更新」上传安装，或上传到自己的服务器后配 `latest.json` 使用） |
| `latest.json` | 更新清单（version / url / sha256 / notes） |
| Source code (zip/tar.gz) | 源代码（GitHub 自动生成） |

版本历史：v1.0.1 默认端口 18765 + 在线更新；v1.0.2 修复重复消息与图片发送；v1.0.4 修复 10 位真实 QQ/群号绑定 + 下联 markdown/keyboard 透传；v1.0.5 新增「在线对话」页面；v1.0.6 在线对话支持「回复」（引用官方消息 `message_reference`，失败自动去掉引用重发）并把掉线提示 `notice` 以系统行显示；v1.0.7 更名 NIGHTMCQQBotBridge、新增绿色便携版（自带运行时）；v1.0.8 在线对话大升级（回复引用显示、撤回、搜索、导出、置顶、头像、右侧常驻可收起面板、群公告卡片化、入群申请、禁言查询、官方优先的群管理）、一键自动配对所有人（不用好友备注名）、官方 API 工具箱（36 个接口）。

自己打包绿色便携版：`python tools\build_portable.py`（会下载 Python 3.12 embeddable 运行时，复制当前 `.venv` 的 site-packages，输出到系统临时目录 `nightmc_build\`）。

## 18. 常见问题（FAQ）

**Q：只收到 @机器人 的消息，普通群消息收不到？**
A：官方平台默认只推送 @机器人 的消息。要让机器人收到群里全部消息，需要群主在手机 QQ 的群机器人设置里开启「接收全部群消息」，并保持「官方机器人」页「接收并转发群全量消息」开关为开启。日志 `official` / `official_event` 与诊断页会给出提示。

**Q：下游事件里的群号 / QQ 号是 2000… / 2100…？**
A：这是未绑定的虚拟 ID（新号段：群 20000000000+、用户 21000000000+，共 11 位；旧版本已分配的 2000000000+/2100000000+ 仍保留为别名）。按「映射管理」或身份码流程绑定真实号码即可；绑定后虚拟 ID 仍保留为别名。若同一条消息同时经官方与野机到达，去重会优先采用带真实 QQ 的野机事件（见第 10 节弱指纹规则），不会再向下游推送「真实 ID + 虚拟 ID」两份；官方独有的消息（例如官方单聊）在下游仍显示虚拟 ID，绑定后才会变成真实 QQ。

**Q：绑定真实 QQ 时提示「QQ 号不能使用虚拟号段（2000000000+）」，可我的 QQ（如 2345678901）是真实号码？**
A：这是 v1.0.4 之前的问题：旧虚拟号段取了 2000000000+/2100000000+，而真实 QQ 号最多 10 位、数值可达 42.9 亿（超过 2,000,000,000），被校验误判成虚拟号段。v1.0.4 起：真实 QQ / 群号接受任意 10 位以内正整数（≤ 9999999999）；新虚拟 ID 号段改为 11 位（群 20000000000+、用户 21000000000+），旧号段别名继续兼容。只有当你填的号码恰好等于另一位未绑定用户的虚拟别名时才会提示冲突。升级后重新在映射管理里保存绑定即可。

**Q：野机明明连着、能拉群列表，面板却显示「心跳超时」离线（上联页把心跳超时改成 30 秒也没用）？**
A：野机心跳的掉线判定阈值取「OneBot 上联 → 心跳超时」与「掉线提示 → 野机心跳超时」两者的**较小值**：上联页改成 30 秒但掉线提示页仍是默认 20 秒时，实际阈值还是 20 秒。把**掉线提示页的「野机心跳超时」也改成 30 秒**（两处一致或都 ≥ 野机心跳间隔）后保存即可；如果野机心跳间隔是 30 秒，建议把两处都调到比间隔更大的值（例如 60~90 秒）避免边界抖动。另外只有野机会主动发送 `meta_event.heartbeat` 且间隔小于阈值时，面板「最近心跳」才会持续刷新。

**Q：下游发送图片没显示成图片 / 显示成一长串 base64？**
A：v1.0.2 之前的版本会把 `image` 段的 url/`base64://` 当作文本拼进消息内容。升级到 v1.0.2 后，`send_group_msg / send_private_msg / send_msg` 里的 `image/record/video/file` 段会走官方富媒体上传接口并以 `msg_type=7` 发送；`base64://`、`data:image/...;base64,`、http(s) URL、本地文件路径都支持，直传上限 5MB。若官方上传失败，动作会返回中文错误（如 850019 格式不支持、850026 URL 下载失败、850031 过大），日志分类 `send` 也有记录。

**Q：在线对话能看到「官方机器人每个群的消息记录」吗？能回复吗？**
A：能看、能回复，但要明白数据来源：**QQ 官方机器人 API 没有「拉取历史消息」的接口**，官方只会通过 WebSocket 把实时事件推给机器人。所以「在线对话」页显示的是 NIGHTMCQQBotBridge 运行期间**机器人实际收到过**、写入本地 `data/app.db` 的 `messages` 表的记录：
  - 群里 `@机器人` 的消息（`GROUP_AT_MESSAGE_CREATE`）；
  - 群主在手机 QQ 群机器人设置里开启「接收全部群消息」后，群里的普通消息（`GROUP_MESSAGE_CREATE`，还要在「官方机器人」页保持「接收并转发群全量消息」开启）；
  - 单聊消息（`C2C_MESSAGE_CREATE`）；
  - 野机在线时的野机入站消息（OneBot `message` 事件，和官方同一条消息会去重只留一条）；
  - 管理员在面板/测试工具发出的、下游 `send_*` 代发的、掉线提示发出的（`outbound` / `notice`）。
  机器人离线期间、服务启动之前、或群主没开全量消息时群里没 @ 机器人的消息**不会有记录**（官方没给，谁都拿不到；只有野机在线时的消息能补上）。要尽量完整：保持野机在线 + 让群主开启「接收全部群消息」。本页记录默认保留 `policy.message_retention_days` 天（7 天，可改）。
  回复：在任意消息上点「回复」= 引用回复该官方消息（`message_reference.message_id` = 该消息的官方 `msg_id`，官方不支持/过期会自动去掉引用重发）；点「引用」= 把原消息文本带进输入框；也可以直接 @成员、发图片/Markdown/按钮、禁言/改名片/踢人（经野机）、看群资料和群公告。

**Q：撤回消息、禁言、入群申请这些为什么有时候失败？**
A：这些是 QQ 官方接口的硬限制：① 撤回只能撤 2 分钟内的消息，普通成员机器人只能撤自己发的消息，机器人是群管理员才能撤普通群成员的消息（超时错误码 40064004、无权限 40062003，面板会显示中文提示）；② 设置禁言 / 查询禁言状态 / 入群申请列表与审批 / 批量移除成员都要求机器人是群管理员（有的还需要接口白名单），没有 `member_openid` 映射的成员官方接口无法操作，禁言 / 踢人会回退野机；③ 改群名片官方没有接口，只能经野机；④ 群公告 / 群资料接口只对白名单机器人开放（错误码 11253）。官方接口失败时面板提示里会带官方错误码的中文解释。

**Q：回复（引用）消息为什么对方看到的是引用而不是普通回复？**
A：点「回复」后气泡顶部会显示「↩ 回复 @某某：…」，发送时会把该官方消息的 `msg_id` 放进 `message_reference.message_id`（官方引用回复）；如果官方拒绝（消息过期、不支持引用）会自动去掉引用重新发送，保证消息送达，此时气泡仍保留「回复 …」标记。点「引用」则是把原消息文本以「引用：…」的形式带进输入框（普通消息）。

**Q：官方 API 工具箱能做什么？**
A：「测试工具 → 官方 API 工具箱」里列出了已适配的 36 个 QQ 官方 OpenAPI 接口（发送/撤回群聊与单聊消息、富媒体上传与分片上传、群信息、群公告、机器人状态、群成员列表/信息、批量移除成员、入群申请列表/审批/自动审批策略、群黑名单、群禁言查询/设置、机器人详情、频道列表、网关、分享链接、自定义菜单）。选接口 → 填参数（可一键填入已绑定的群 openid / 已确认用户 openid）→ 调用，直接返回 JSON 与中文错误解释。带「请求体·json」的参数会把 JSON 对象合并进请求体；`body` 参数用于填写完整请求体。

**Q：为什么升级/更新后需要重新登录？**
A：管理员会话保存在内存中，服务重启（包括在线更新后的自动重启）后需要重新输入管理员密码登录；配置、映射、虚拟 ID、消息 ID 映射等都在 `data/app.db` 与 `data/config.json` 中，不受影响。

**Q：官方主动消息发送失败？**
A：优先使用被动回复（60 分钟内群 5 次 / 管理员 50 次 / 单聊 4 次）；主动消息有频控（未认证机器人更严格，每日 1000 条/群、1000 条/用户），群内默认关闭，需群主开启；用户也可能关闭允许主动发送。失败原因会写入日志与消息记录（中文错误码解释）。

**Q：野机连不上？**
A：正向：确认野机已开启 WebSocket 服务端、地址/端口/token 正确（NapCat 默认 3000/3001，Lagrange 看配置）；反向：确认 NIGHTMCQQBotBridge 已选反向模式并保存，野机反向地址填 `ws://127.0.0.1:5701/onebot/v11/ws`（如改过 token 需一致）；HTTP 模式不收事件。可先用 `tools/mock_onebot.py` 验证。

**Q：掉线提示没发出来？**
A：看场景与渠道是否匹配（官方掉线场景默认渠道是野机，需要真实群号/QQ 已绑定；野机掉线场景默认渠道是官方，需要该消息 `msg_id` 在窗口内且被动次数未用尽）；官方未配置凭证时会跳过官方掉线提示；两者都掉线时只能记录日志与告警。用「掉线提示 → 测试发送」验证。

**Q：如何修改端口？**
A：WebUI 端口在 `data/config.json` 的 `server.port`（修改后重启服务）；上联反向端口、下联 WS/HTTP 端口都在面板可改（保存后自动重启对应监听）。

**Q：修改了配置什么时候生效？**
A：配置保存时立即生效；涉及连接的配置（官方连接参数、上联模式/地址/端口/token、下联监听参数）会自动重连/重启对应组件并在保存提示里说明；`server.host/port` 需要重启进程。

**Q：加密钥/安全？**
A：AppSecret、access_token、HTTP POST secret 在接口与界面中掩码显示，日志经过脱敏过滤（已知密钥值、Bearer/QQBot 令牌、常见 `token/secret/password` 键值）；密码 bcrypt 存储；会话 Cookie HttpOnly SameSite=Lax；写操作 CSRF 校验；默认只监听 `127.0.0.1`。

**Q：官方字段/错误码变了怎么办？**
A：官方事件、字段提取、错误码翻译、intents 计算都集中在 `app/official/models.py`；未知事件与未知字段只记录原始 JSON，不会导致崩溃。

---

## 19. 已知限制与实现说明

- 富媒体出站发送已支持图片/视频/语音/文件（官方上传接口 + `msg_type=7`）：二进制直传受官方 5MB 限制，超过 5MB 请使用公网可访问的 http(s) URL 或分片上传（分片上传流程未实现）；URL 上传由官方服务器下载，内网/本地地址会失败并自动改走「本服务下载 → 二进制直传」（仍受 5MB 限制）；群聊与单聊上传接口不互通（各自缓存的 `file_info` 只用于对应目标）；`file_info` 按 TTL 缓存，过期后自动重新上传。入站附件仍只转发官方给的 URL（`data.url`，可能过期），`get_image` 仅能查询本次运行期间收到过的图片缓存。v1.0.4 起下游可通过 `send_group_msg / send_private_msg / send_msg` 的可选 `markdown` / `keyboard` 参数发送官方 Markdown 与按钮键盘（透传，`msg_type=2`）；WebUI 界面本身暂未提供 Markdown/按钮编辑器。
- 去重的弱指纹（用户/群未绑定时）基于「群 + 规范化文本」或「仅文本」匹配：极端情况下同一群里两个未绑定用户在同一去重窗口（默认 1.5 秒）发送完全相同的文本（如都发 `1`）可能被误判为同一条；绑定群/用户后即走 openid 级强指纹，不存在此问题。
- 官方事件没有引用回复（reply）字段，下游 `reply` 段在代发时会被丢弃并记日志；合并转发、小程序卡片、表情包等官方不支持的结构降级为文本 + 警告日志。
- 自动配对在服务进程内计算；头像 dHash 会外网请求 `q.qlogo.cn` / `q1.qlogo.cn`（可在配置关闭头像哈希）；头像或网络不可用时只用昵称/名片/角色打分。
- `websockets` 固定 `>=12,<13`（使用 legacy 连接 API 以兼容 Python 3.11/3.12 与 uvicorn）；升级到 14+ 需要调整 `uplink_client.py / downlink.py` 的连接参数名。
- 「重启服务」通过 `os.execv(sys.executable, [..., "-m", "app.run"])` 重启当前进程；开发模式 `uvicorn --reload` 下也可正常重启。
- 日志页的内存环保留最近 3000 条（文件日志轮转 5MB × 5），重启后内存环清空；磁盘文件保留在 `logs/app.log` 可下载。
- 下游 `delete_msg` 仅做反查，不会调用官方撤回（官方 v2 未提供对应接口）。
- 在线更新不会更新 `.venv` 本身，只会在 `requirements.txt` 变化时安装 Python 依赖；前端构建产物 `web/dist` 必须由更新包提供（运行时不会执行 Node/bun 构建）。更新后由于会话保存在内存中，需要重新登录 WebUI。
- 自动重启依赖当前启动方式（`python -m app.run` / `start.bat` / `dev.bat`）；若用其他方式（例如系统服务包装器）托管，请确认其支持进程退出后自动拉起或按需手动重启。

---

## 20. 合规与安全声明

- 本工具仅用于 **个人学习 / 自有群集成**。
- 野机（NapCat / Lagrange 等）需要登录真实 QQ 号，**违反平台协议且有封号风险**，请自行评估并承担风险。
- 请勿用于群发、营销、骚扰或绕过平台频控；遵守 QQ 开放平台的接口频控与权限规则。
- 不要伪造 `openid`、不要绕过鉴权；所有真实号码只能来自你自己的野机或人工确认。
- 服务默认仅监听 `127.0.0.1`。如需暴露到公网，请自行增加 HTTPS、反向代理与访问控制，并修改管理员密码与 `access_token`。
- 「允许下游发送消息」默认关闭；开启前请确认所有能连接下联端口的下游程序都是可信的。


---

## 21. 统计数据

下面的下载与访问数据由 GitHub Actions 每天自动从 GitHub API 拉取并更新（`.github/workflows/readme-stats.yml`），也可以手动运行 `python tools/update_readme_stats.py` 刷新。
口径：Release 资产下载次数为 GitHub 累计计数（同一人多次下载会重复计）；仓库访问量 / 独立访问者 / 克隆数来自 GitHub traffic 接口，只保留最近 14 天，「累计访问量」从本统计开始记录之日算起（历史数据无法补回）。

<!-- STATS:START -->
*自动更新于 2026-12-19 09:12 UTC，数据来自 GitHub API（Release 资产下载次数、仓库访问流量，流量只保留最近 14 天）。*

| 指标 | 数值 |
|---|---:|
| Release 资产下载合计 | 15 |
| 最近 14 天仓库访问量 | 33 |
| 最近 14 天独立访问者 | 1 |
| 最近 14 天克隆次数 | 252 |
| 最近 14 天独立克隆者 | 41 |
| 累计访问量（自 2026-12-05 起记录） | 33 |

| Release | 资产数 | 下载次数 |
|---|---:|---:|
| v1.0.8 | 5 | 8 |
| v1.0.7 | 5 | 7 |

| Release | 资产 | 下载次数 |
|---|---|---:|
| v1.0.8 | `latest.json` | 2 |
| v1.0.8 | `NIGHTMCQQBotBridge-1.0.8-source.zip` | 1 |
| v1.0.8 | `NIGHTMCQQBotBridge-1.0.8.zip` | 2 |
| v1.0.8 | `NIGHTMCQQBotBridge-v1.0.8-portable.zip` | 1 |
| v1.0.8 | `SHA256SUMS.txt` | 2 |
| v1.0.7 | `latest.json` | 1 |
| v1.0.7 | `NIGHTMCQQBotBridge-1.0.7-source.zip` | 1 |
| v1.0.7 | `NIGHTMCQQBotBridge-1.0.7.zip` | 2 |
| v1.0.7 | `NIGHTMCQQBotBridge-v1.0.7-portable.zip` | 2 |
| v1.0.7 | `SHA256SUMS.txt` | 1 |

<!-- STATS:END -->
