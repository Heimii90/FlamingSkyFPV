# 部署到腾讯云开发 CloudBase（云托管 + PostgreSQL）

本手册把 FlamingSkyFPV 后端部署到 **CloudBase 云托管（CloudBase Run）**，
数据存在 **云数据库 PostgreSQL**，持久化、可公网访问。客户端零改动，只改
`config/net.json` 的地址即可。

> 为什么用 PostgreSQL：CloudBase 免费体验版提供的是 PostgreSQL，不需要额外
> 付费开 MySQL。现有代码是 SQL（7 个 API + 4 张表），适配层已经内置 PG 分支，
> 业务 SQL 几乎原样，切换成本很低。
> 为什么不用云函数：云函数有冷启动 + 端口限制，云托管是常驻容器，
> 更贴近本地开发体验，内网连数据库也最稳。

---

## 架构与改造点

- 后端代码 `server/app.py` 内置**双数据库适配**：不配 `DB_BACKEND` 就是
  SQLite（本地继续用），配 `DB_BACKEND=postgres` 就通过环境变量连云数据库。
- 业务 SQL 统一写 `?`，适配层在 PG 分支自动转成 `%s`（psycopg3）；
  建表语句有两套（`SCHEMA_SQLITE` / `SCHEMA_POSTGRES`），启动时自动建表 +
  插入两个演示赛事。
- PG 分支用 `psycopg[binary]`（自带二进制 wheel，无需本地编译），结果行用
  `dict_row`，与 sqlite3.Row 用法一致。
- 容器监听 **8080**，由 `Dockerfile` 的 `CMD` 指定，云托管部署参数端口也填 8080。

---

## 步骤 1：开通 PostgreSQL 数据库

1. 打开 [CloudBase 控制台](https://console.cloud.tencent.com/tcb) → 进入环境 `flamingsky`。
2. 左侧菜单 **数据库 → PostgreSQL**，按提示开通（免费体验版通常已包含）。
3. 进入 **账号管理 / 数据库管理**，创建账号，记下 **用户名** 和 **密码**。
4. 记下 **连接地址**（内网地址优先）、**端口**（默认 `5432`）和 **数据库名**。
   - 云托管和数据库在同一环境内网，用内网地址最快最安全。
   - 如果控制台给的是完整连接串（如 `postgresql://user:pass@host:5432/db`），
     直接用 `DATABASE_URL` 最省事。

> 后面要填的两组变量（二选一）：
> - 连接串：`DATABASE_URL`
> - 或分项：`PG_HOST`、`PG_PORT`、`PG_USER`、`PG_PASSWORD`、`PG_DATABASE`、`PG_SSLMODE`

---

## 步骤 2：准备部署包

`server/` 目录就是部署根目录，含：`Dockerfile`、`requirements.txt`、`app.py`、
`.dockerignore`。`.dockerignore` 已排除本地 `data.db`，不会把本地数据带上线。

三种部署方式任选（推荐第 1 种，最简单）：

### 方式 A：控制台本地代码上传
1. 控制台 → **云托管** → **新建服务** → 服务名填 `flamingsky-backend`。
2. 部署方式选 **上传代码包** → 代码包类型选 **文件夹** → 选 `server/` 目录。
3. 端口填 **8080**。
4. 在「环境变量」里填入（见步骤 3）。
5. 点创建，等待构建完成。

### 方式 B：Git 仓库部署（推荐，方便后续更新）
1. 代码已推到你的 fork：`https://github.com/Heimii90/FlamingSkyFPV`，
   分支 `feature/network`，后端在 `server/` 子目录。
2. 云托管 → 新建服务 → 部署方式选 **Git 仓库** → 绑定 GitHub 授权 →
   选仓库 `Heimii90/FlamingSkyFPV`、分支 `feature/network`。
3. **目标目录**填 `server`（关键！Dockerfile 在该子目录），**端口**填 **8080**。
4. 填环境变量（见步骤 3）。
5. 以后 `git push` 即触发重新部署，最省事。

### 方式 C：CLI 部署（你装了 CloudBase CLI 时）
```bash
cd server
tcb cloudrun deploy --port 8080
```
按提示选环境和服务名，CLI 自动打包上传。

---

## 步骤 3：配置环境变量

在服务的「环境变量」配置里逐条添加（**不要加引号**）。

**方案一：用完整连接串（推荐）**

| 变量名 | 值 | 说明 |
|---|---|---|
| `DB_BACKEND` | `postgres` | 切到 PostgreSQL 适配层（不填就是本地 SQLite） |
| `DATABASE_URL` | `postgresql://用户:密码@内网地址:5432/数据库名` | 控制台给的完整连接串 |

**方案二：分项填写**

| 变量名 | 值 | 说明 |
|---|---|---|
| `DB_BACKEND` | `postgres` | 切到 PostgreSQL 适配层 |
| `PG_HOST` | `内网地址` | 步骤 1 拿到的内网地址 |
| `PG_PORT` | `5432` | PostgreSQL 默认端口 |
| `PG_USER` | `用户名` | 步骤 1 创建的账号 |
| `PG_PASSWORD` | `你的强密码` | 步骤 1 设的密码 |
| `PG_DATABASE` | `数据库名` | 例如 `flamingsky` |
| `PG_SSLMODE` | `prefer` | 可选；内网通常 prefer 即可，要求加密可填 `require` |

> 密码只存在云托管的环境变量里，不进代码库。

---

## 步骤 4：拿公网地址并验证

1. 部署成功后，云托管服务详情页会给出**公网访问地址**，形如：
   `https://flamingsky-backend-xxxx.ap-shanghai.app.tcloudbase.com`
   （也可能需要在「访问服务 / 域名」里开启公网访问，按页面提示操作）。
2. 浏览器打开 `<公网地址>/health`，返回 `{"ok":true,...}` 即成功。
3. 试拉赛事：打开 `<公网地址>/tournaments`，应返回两个演示赛事
   （`demo-spring` / `demo-timing`）。

若 `/health` 打不开：
- 看云托管**日志**：若报 `PostgreSQL 连接失败`，核对环境变量（尤其内网地址、
  账号密码、数据库名）和 PostgreSQL 是否已开通。
- 确认部署参数**端口是 8080**，与 Dockerfile 一致。
- 若报 SSL 相关错误，尝试把 `PG_SSLMODE` 改成 `disable`（内网）或 `require`。

---

## 步骤 5：客户端切换

在游戏数据目录建/改 `config/net.json`，填公网地址：

```json
{
  "base_url": "https://flamingsky-backend-xxxx.ap-shanghai.app.tcloudbase.com"
}
```

- 源码运行：数据目录 = 仓库根；发行版 exe：数据目录 = exe 同目录。
- 启动游戏，联网层自动切到 RestProvider 走真实 HTTP。
- 想回离线演示：删掉 `net.json` 即可。
- `config/` 已被 `.gitignore` 忽略，地址不会入库。

---

## 步骤 6：端到端验证

在本地跑联调脚本，指向云端地址：

```bash
FLAME_TEST_BASE=https://你的公网地址 .venv311/Scripts/python.exe server/e2e_test.py
```

8 步全绿（注册 / 账户 / 上报 / 榜单 / 登出 / token 持久化）即完整链路通过。

---

## 安全与运维提醒

- **HTTPS**：云托管公网地址自带 HTTPS，别用 http。
- **密码**：PBKDF2-HMAC-SHA256 加盐 12 万次，明文不落库；但仍建议云 PG 账号用强密码，
  并限制来源（内网访问）。
- **成绩可信度**：当前只做基本校验（total_time>0、圈速为数字）。客户端数据
  理论上可伪造，生产环境应加服务端反作弊（`Submission.replay_hash` 字段已预留）。
- **防重复提交**：`entries` 表暂无唯一约束，可在云 PG 控制台加
  `UNIQUE(tournament_id, user_id, submitted_at)` 之类的约束（按需）。
- **成本**：云托管和 PostgreSQL 都有免费额度，个人规模基本够用。
- **数据库初始化**：建表由代码启动时自动完成（`CREATE TABLE IF NOT EXISTS`），
  无需手动建表；演示赛事也是幂等插入（`ON CONFLICT DO NOTHING`），不会重复。
