# 部署到腾讯云开发 CloudBase（云托管 + PostgreSQL HTTP API）

本手册把 FlamingSkyFPV 后端部署到 **CloudBase 云托管（CloudBase Run）**，
数据存在 **云数据库 PostgreSQL（PG 模式）**，通过 **PostgREST HTTP API** 访问。
客户端零改动，只改 `config/net.json` 的地址即可。

> 为什么走 HTTP API 而不是 psycopg 直连：CloudBase PG 模式体验版控制台不提供
> 标准 `postgresql://` 连接串，平台设计为 SDK/API 代理访问。HTTP API 只需
> **环境 ID + 服务端 API Key**，不用 host/port/账号密码，最稳也最省事。
> REST API 基于 PostgREST，只支持 `public` schema 下的表；DDL（建表）需在
> 控制台 SQL 编辑器手工执行一次，之后代码只做增删改查。

---

## 当前线上部署（已验证通过，2026-12-20）

| 项 | 值 |
|---|---|
| 环境名 / ID | `flamingsky` / `flamingsky-d2gtib94a51d22307` |
| 云托管服务 | `flamingsky-backend`（Git 仓库部署，分支 `feature/network`） |
| 公网地址 | `https://flamingsky-backend-369326-12-1566447923.sh.run.tcloudbase.com` |
| 构建配置 | 目标目录 `server`，Dockerfile `server/Dockerfile`，端口 80 → **8080** |
| 环境变量 | `DB_BACKEND=cloudbase`、`CLOUDBASE_ENV_ID`、`CLOUDBASE_API_KEY`（只存云端，不入库） |
| 验证 | `/health` 返回 `backend=cloudbase`；`/tournaments` 返回 2 条演示赛事；公网 e2e 8/8 全绿 |

**客户端直接填这个地址**即可联网（见步骤 6）。API Key 明文只在创建时显示一次，
当前未保存到任何文件；若遗失，去控制台「API Key 配置」重新创建并更新服务环境变量。
以后 `git push myfork feature/network` 会自动触发云托管重新构建部署。

---

## 架构与改造点

- 后端代码 `server/app.py` 内置**双数据访问层**：不配 `DB_BACKEND` 就是
  SQLite（本地继续用），配 `DB_BACKEND=cloudbase` 就走云端 HTTP API。
- 业务 API 只依赖统一的 Store 方法（get_user_by_username / create_entry 等），
  不碰 SQL 或 HTTP 细节；两种后端共用同一套 7 个 API 契约。
- HTTP API 用标准库 `urllib` 实现，零额外依赖（requirements 只有 fastapi + uvicorn）。
- 容器监听 **8080**，由 `Dockerfile` 的 `CMD` 指定，云托管部署参数端口也填 8080。

---

## 步骤 1：拿环境 ID 和 API Key

1. 打开 [CloudBase 控制台](https://console.cloud.tencent.com/tcb) → 进入环境 `flamingsky`。
2. 记下 **环境 ID**：`flamingsky-d2gtib94a51d22307`（概览页/环境设置都能看到）。
3. 左侧 **环境管理 → 环境配置 → API Key 配置 → 创建 API Key**（服务端 API Key）。
   - 填个名字，创建后**立即复制**，明文只显示一次。
   - API Key 是本环境的管理员级密钥，能读写数据库；不得写进前端/代码仓库。

---

## 步骤 2：建表（仅需一次）

1. 控制台左侧 **PostgreSQL → SQL 编辑器**。
2. 打开本目录的 [`schema.sql`](schema.sql)，把全部内容粘贴进去，点**执行**。
3. 脚本会建 4 张表（`users`/`sessions`/`tournaments`/`entries`）+ 索引，并幂等插入
   两个演示赛事。重复执行安全（`IF NOT EXISTS` + `ON CONFLICT DO NOTHING`）。
4. 表必须建在 **public schema**（REST API 只支持 public）。

> 验证：执行后在 SQL 编辑器跑 `SELECT * FROM tournaments;`，应看到 `demo-spring`
> 和 `demo-timing` 两行。

---

## 步骤 3：准备部署包

`server/` 目录就是部署根目录，含：`Dockerfile`、`requirements.txt`、`app.py`、
`.dockerignore`。`.dockerignore` 已排除本地 `data.db`，不会把本地数据带上线。

三种部署方式任选（推荐第 1 种）：

### 方式 A：控制台本地代码上传
1. 控制台 → **云托管** → **新建服务** → 服务名填 `flamingsky-backend`。
2. 部署方式选 **上传代码包** → 代码包类型选 **文件夹** → 选 `server/` 目录。
3. 端口填 **8080**。
4. 填环境变量（见步骤 4）。
5. 点创建，等待构建完成。

### 方式 B：Git 仓库部署（推荐，方便后续更新）
1. 代码在 fork：`https://github.com/Heimii90/FlamingSkyFPV`，分支 `feature/network`，
   后端在 `server/` 子目录。
2. 云托管 → 新建服务 → 部署方式选 **Git 仓库** → 绑定 GitHub 授权 →
   选仓库 `Heimii90/FlamingSkyFPV`、分支 `feature/network`。
3. **目标目录**填 `server`（关键！Dockerfile 在该子目录），**端口**填 **8080**。
4. 填环境变量（见步骤 4）。
5. 以后 `git push` 即触发重新部署，最省事。

### 方式 C：CLI 部署
```bash
cd server
tcb cloudrun deploy --port 8080
```

---

## 步骤 4：配置环境变量

在服务的「环境变量」配置里逐条添加（**不要加引号**）：

| 变量名 | 值 | 说明 |
|---|---|---|
| `DB_BACKEND` | `cloudbase` | 切到云端 HTTP API（不填就是本地 SQLite） |
| `CLOUDBASE_ENV_ID` | `flamingsky-d2gtib94a51d22307` | 步骤 1 的环境 ID |
| `CLOUDBASE_API_KEY` | `步骤 1 复制的 API Key` | 服务端管理员密钥 |

> 可选 `CLOUDBASE_BASE_URL`：覆盖默认的
> `https://<envId>.api.tcloudbasegateway.com/v1/rdb/rest`，一般不用填。
> API Key 只存在云托管的环境变量里，不进代码库。

---

## 步骤 5：拿公网地址并验证

1. 部署成功后，云托管服务详情页给出**公网访问地址**，形如：
   `https://flamingsky-backend-xxxx.ap-shanghai.app.tcloudbase.com`
   （若需开启公网访问，按页面提示操作）。
2. 浏览器打开 `<公网地址>/health`，返回 `{"ok":true,...,"backend":"cloudbase"}` 即成功。
3. 打开 `<公网地址>/tournaments`，应返回 `demo-spring` / `demo-timing` 两个赛事。

若报错：
- 看云托管**日志**：`CloudBase HTTP 401` → API Key 不对；
  `CloudBase HTTP 404` 且提示表不存在 → 步骤 2 没做或表建错 schema；
  `CLOUDBASE_* 需要...` → 环境变量没配全。
- 确认部署参数**端口是 8080**，与 Dockerfile 一致。

---

## 步骤 6：客户端切换

在游戏数据目录建/改 `config/net.json`，填公网地址：

```json
{
  "base_url": "https://flamingsky-backend-369326-12-1566447923.sh.run.tcloudbase.com"
}
```

- 源码运行：数据目录 = 仓库根；发行版 exe：数据目录 = exe 同目录。
- 启动游戏，联网层自动切到 RestProvider 走真实 HTTP。
- 想回离线演示：删掉 `net.json` 即可。
- `config/` 已被 `.gitignore` 忽略，地址不会入库。

---

## 步骤 7：端到端验证

```bash
FLAME_TEST_BASE=https://你的公网地址 .venv311/Scripts/python.exe server/e2e_test.py
```

8 步全绿（注册 / 账户 / 上报 / 榜单 / 登出 / token 持久化）即完整链路通过。

---

## HTTP API 请求映射（供排障参考）

Base：`https://<envId>.api.tcloudbasegateway.com/v1/rdb/rest/<table>`
请求头：`Authorization: Bearer <API Key>`、`Content-Type: application/json`

| 操作 | 方法 + 路径 |
|---|---|
| 查用户 | `GET /users?select=...&username=eq.<name>&limit=1` |
| 建用户 | `POST /users` + JSON body |
| 建会话 | `POST /sessions` + JSON body |
| token 查用户 | `GET /sessions?select=user_id&token=eq.<t>` → 再 `GET /users?id=eq.<uid>` |
| 删会话 | `DELETE /sessions?token=eq.<t>` |
| 赛事列表 | `GET /tournaments?select=...&order=start_at.asc` |
| 榜单 | `GET /entries?select=...&tournament_id=eq.<tid>&order=total_time.asc` |
| 上报成绩 | `POST /entries` + JSON body |

---

## 安全与运维提醒

- **HTTPS**：云托管公网地址自带 HTTPS，别用 http。
- **API Key**：管理员级密钥，只放服务端环境变量，定期轮换，单环境最多 5 个。
- **密码**：PBKDF2-HMAC-SHA256 加盐 12 万次，明文不落库；不进日志。
- **成绩可信度**：当前只做基本校验（total_time>0、圈速为数字）。客户端数据
  理论上可伪造，生产环境应加服务端反作弊（`Submission.replay_hash` 字段已预留）。
- **防重复提交**：`entries` 表暂无唯一约束，可在 SQL 编辑器加
  `UNIQUE(tournament_id, user_id, submitted_at)` 之类的约束（按需）。
- **成本**：体验版有免费额度，云托管 + 数据库个人规模基本够用。
- **数据库初始化**：表由 `schema.sql` 手动建一次；演示赛事幂等插入，不会重复。
