# FlamingSkyFPV 联网后端

第一期后端的参考实现：FastAPI + SQLite，实现客户端 `net/provider.py` 约定的
7 个 REST 路径。主要用于本地联调与看到"真联网"效果；代码可直接部署到任意
Python 云主机，客户端无需改动。

## 为什么不用 WorkBuddy 云服务

WorkBuddy 云服务靠 `publishableKey` + 浏览器 Origin 校验，面向平台内 web /
小程序。FlamingSkyFPV 是独立分发的桌面 exe，没有浏览器 Origin，无法套用那套
鉴权，因此这里用自建轻量服务。

## 本地启动

```bash
# 在项目根目录，用带依赖的 Python 环境
python -m pip install -r server/requirements.txt
python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

看到 `Uvicorn running on http://127.0.0.1:8000` 即就绪。
`GET /health` 返回 `{"ok": true, ...}` 表示服务正常。

## 客户端切换

在数据目录（源码运行=仓库根；发行版=exe 同目录）建 `config/net.json`：

```json
{
  "base_url": "http://127.0.0.1:8000"
}
```

之后启动游戏，联网层自动从 MockProvider 切到 RestProvider，走真实 HTTP。
删除该文件（或 `base_url` 置空）即回到离线演示模式。

## 数据存储

- SQLite 文件 `server/data.db`，首次启动自动建表 + 插入两个演示赛事。
- 表：`users`（密码 PBKDF2 加盐）、`sessions`（token）、`tournaments`、`entries`。
- `data.db` 已加入 `.gitignore`，不会入库；删除它即清空所有账户与成绩。

## 部署到云

- **腾讯云 CloudBase（云托管 + PostgreSQL HTTP API）**：完整步骤见 [CLOUDBASE.md](CLOUDBASE.md)。
  代码已内置 HTTP API 数据层，配 `DB_BACKEND=cloudbase` + `CLOUDBASE_ENV_ID`
  + `CLOUDBASE_API_KEY` 即切换（无需 psycopg 或连接串）；表先按 `schema.sql`
  在控制台 SQL 编辑器建一次。`Dockerfile` 已备好。
- **通用云主机**：装 Python 3.10+，安装 requirements.txt，用
  `uvicorn --host 0.0.0.0 --port 8000` 启动，前面套 Nginx + HTTPS，
  客户端 `config/net.json` 的 `base_url` 改成 `https://你的域名`。
- 生产建议：给 `entries` 加唯一约束防重复提交、启用服务端反作弊
  （`Submission.replay_hash` 字段已预留）。

## 安全说明

- 密码 PBKDF2-HMAC-SHA256 加盐（12 万次迭代），明文不落库、不进日志。
- token 用 `secrets.token_urlsafe(32)`，只存 sessions 表；日志不打印 token。
- 当前只做基本成绩校验（total_time > 0、圈速为数字）。客户端上报数据不可信，
  生产环境必须在服务端独立复核成绩合理性——这是第二期工作。
