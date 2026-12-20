# 联网层（骨架期）

第一期范围：**账户管理 + 异步榜单赛事**。所有网络 I/O 在后台线程，
主线程每帧 `drain()` 取结果，不阻塞渲染帧。零第三方依赖（标准库 urllib）。

## 目录

- `models.py` — 数据模型（User / Tournament / LeaderboardEntry / Submission）
- `provider.py` — 后端适配器：`MockProvider`（离线默认）+ `RestProvider`（通用 REST）
- `client.py` — `NetClient` 主线程门面：请求队列 / 结果队列 / token 存储
- `README.md` — 本说明

## 默认运行：离线演示

`config/net.json` 不存在或 `base_url` 为空 → 使用 `MockProvider`。
账户、赛事、榜单都在进程内存，重启即失效，用于验证 UI 与上报链路。

玩法：主菜单 → 账户 → 注册（任意用户名/密码≥6位）→ 赛事 → 选赛事。
跑一场竞速完赛后回赛事页，点「上报成绩到本赛事」，再刷新榜单即可看到排名。

## 切换到真实 BaaS / 自建服务器

在**数据目录**（源码运行=仓库根；发行版=exe 同目录）建 `config/net.json`：

```json
{
  "base_url": "https://你的服务域名"
}
```

`RestProvider` 是 `base_url + path` 直接拼接（如 `/tournaments`），**不要带 `/api`
之类的后缀**，除非后端真的把接口挂在该前缀下。当前线上部署的地址见
`server/CLOUDBASE.md`。

填了 `base_url` 即自动改用 `RestProvider`，走标准库 HTTPS + Bearer token。

后端需实现以下路径（见 `provider.py` 顶部注释）：

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/auth/register` | `{username,password,nickname}` → `{token,user}` |
| POST | `/auth/login` | `{username,password}` → `{token,user}` |
| POST | `/auth/logout` | 退出（本地无条件清 token） |
| GET | `/account` | → `{user}` |
| GET | `/tournaments` | → `{tournaments:[...]}` |
| GET | `/tournaments/{id}/leaderboard` | → `{entries:[...]}` |
| POST | `/tournaments/{id}/entries` | `{submission}` → `{msg}` |

错误请返回 `{"message": "..."}` + 4xx/5xx，客户端会直显 message。

用 Supabase 等 BaaS 时，可在 `RestProvider` 与后端之间加一层轻量
BFF（把上面这套路径映射到 PostgREST / Auth API），客户端契约不用改。

## 安全说明

- token 存 `config/account.json`（`config/` 已在 `.gitignore`，不入库、不随发行包分发）。
- 日志不打印 token / 密码。
- 第一期不做服务端反作弊校验；`Submission.replay_hash` 为第二期预留字段。
  客户端上报的数据不可信，服务端必须独立复核成绩（圈速合理性、赛道匹配等）。

## 同步上游项目

本项目是上游 `OrenLiu/FlamingSkyFPV` 的功能分支。所有联网改动在
`feature/network` 分支，`fix/quality-look` 保持纯净用于跟踪上游。
上游更新时的同步步骤：

```bash
git fetch origin
git checkout fix/quality-look
git reset --hard origin/fix/quality-look   # 此分支无我方改动，安全
git checkout feature/network
git rebase fix/quality-look                # 冲突只会出现在我方钩子的几处
```

联网层以新增文件为主（`net/`、`screens/account.py`、`screens/tournament.py`），
仅改动 `app.py` / `main.py` / `screens/main_menu.py` / `screens/flight.py` 少量钩子，
冲突面很小。
