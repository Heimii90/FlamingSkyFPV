"""FlamingSkyFPV 联网后端（第一期：账户 + 异步榜单赛事）。

技术栈：FastAPI（HTTP 层）+ 标准库 sqlite3（持久化）+ hashlib PBKDF2（密码）。
为什么不用 WorkBuddy 云服务：那是给平台内 web/小程序用的，靠 publishableKey
+ 浏览器 Origin 校验；本项目是独立分发的桌面 exe，无 Origin，故自建轻量服务。

本机启动：
    python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
部署到云主机时把 host 改成 0.0.0.0 并套 HTTPS/Nginx，客户端 config/net.json
的 base_url 填对应地址即可，客户端契约完全不用改。

API 契约（与 net/provider.py 顶部注释一致）：
    POST /auth/register      {username,password,nickname} -> {token,user}
    POST /auth/login         {username,password}          -> {token,user}
    POST /auth/logout        {} (Bearer)                  -> {}
    GET  /account            (Bearer)                     -> {user}
    GET  /tournaments                                     -> {tournaments:[...]}
    GET  /tournaments/{id}/leaderboard                    -> {entries:[...]}
    POST /tournaments/{id}/entries {submission} (Bearer)  -> {entry,msg}

安全约束：
- 密码 PBKDF2-HMAC-SHA256 加盐（12 万次迭代），明文不落库、不进日志。
- token secrets.token_urlsafe(32)，仅存 sessions 表；日志不打印 token。
- 成绩校验：total_time > 0、lap_times 为数字列表；反作弊（replay_hash）
  属第二期，服务端当前仅做基本合理性检查，README 已注明客户端数据不可信。
- 数据库文件 server/data.db 由 .gitignore 排除，不入库。
"""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

# ---- 路径与常量 ----
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data.db")
PBKDF2_ROUNDS = 120_000

app = FastAPI(title="FlamingSkyFPV Backend", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 桌面 exe 不走浏览器同源策略；放开便于本地联调
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---- 数据库 ----
def init_db():
    con = sqlite3.connect(DB_PATH)
    try:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id          TEXT PRIMARY KEY,
            username    TEXT NOT NULL UNIQUE,
            password    TEXT NOT NULL,      -- "salt$hash" 十六进制
            nickname    TEXT NOT NULL,
            created_at  REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token       TEXT PRIMARY KEY,
            user_id     TEXT NOT NULL,
            created_at  REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tournaments (
            id          TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            track_id    TEXT NOT NULL DEFAULT '',
            track_name  TEXT NOT NULL DEFAULT '',
            laps        INTEGER NOT NULL DEFAULT 3,
            status      TEXT NOT NULL DEFAULT 'upcoming',
            start_at    REAL NOT NULL DEFAULT 0,
            end_at      REAL NOT NULL DEFAULT 0,
            description TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS entries (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            tournament_id TEXT NOT NULL,
            user_id       TEXT NOT NULL,
            username      TEXT NOT NULL,
            nickname      TEXT NOT NULL,
            total_time    REAL NOT NULL,
            lap_times     TEXT NOT NULL,     -- JSON 数组字符串
            drone_preset  TEXT NOT NULL DEFAULT '',
            submitted_at  REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_entries_tid ON entries(tournament_id);
        """)
        # 内置演示赛事（与 MockProvider 一致），幂等插入
        now = time.time()
        seed = [
            ("demo-spring", "春季花飞公开赛", "", "任意赛道", 3, "ongoing",
             now - 86400, now + 7 * 86400,
             "演示赛事：任意赛道上传成绩即可上榜。"),
            ("demo-timing", "计时挑战赛", "", "任意赛道", 1, "upcoming",
             now + 3 * 86400, now + 10 * 86400,
             "演示赛事：单圈计时。"),
        ]
        con.executemany(
            "INSERT OR IGNORE INTO tournaments "
            "(id,name,track_id,track_name,laps,status,start_at,end_at,description) "
            "VALUES (?,?,?,?,?,?,?,?,?)", seed)
        con.commit()
    finally:
        con.close()


@contextmanager
def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        yield con
    finally:
        con.close()


init_db()


# ---- 密码工具 ----
def hash_password(password: str, salt: bytes = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                             PBKDF2_ROUNDS)
    return "%s$%s" % (salt.hex(), dk.hex())


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, hash_hex = stored.split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expect = bytes.fromhex(hash_hex)
    except (ValueError, AttributeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                                 PBKDF2_ROUNDS)
    return hmac.compare_digest(actual, expect)


# ---- token / 用户 ----
def new_token(con: sqlite3.Connection, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO sessions (token,user_id,created_at) VALUES (?,?,?)",
                (token, user_id, time.time()))
    con.commit()
    return token


def user_from_token(con: sqlite3.Connection, token: str) -> Optional[sqlite3.Row]:
    if not token:
        return None
    row = con.execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id "
        "WHERE s.token=?", (token,)).fetchone()
    return row


def user_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "username": row["username"],
        "nickname": row["nickname"],
        "avatar_url": "",
        "created_at": row["created_at"],
    }


def bearer(authorization: Optional[str]) -> str:
    """从 Authorization: Bearer <token> 提取 token；非 Bearer 视为空。"""
    if not authorization:
        return ""
    parts = authorization.split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return ""


def require_user(con: sqlite3.Connection, authorization: Optional[str]) -> sqlite3.Row:
    row = user_from_token(con, bearer(authorization))
    if row is None:
        raise HTTPException(status_code=401, detail="请先登录后再操作")
    return row


# ---- 请求体解析（兼容 pydantic 缺失的极简场景，这里用 FastAPI 标准 Request）----
async def body_json(request: Request) -> dict:
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体不是合法 JSON")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    return data


# ================= 7 个 API =================
@app.post("/auth/register")
async def register(request: Request):
    data = await body_json(request)
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    nickname = str(data.get("nickname", "")).strip() or username
    if len(username) < 2:
        raise HTTPException(status_code=400, detail="用户名至少 2 个字符")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="密码至少 6 位")
    with db() as con:
        if con.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise HTTPException(status_code=409, detail="用户名已存在")
        uid = "u_" + secrets.token_hex(8)
        con.execute(
            "INSERT INTO users (id,username,password,nickname,created_at) "
            "VALUES (?,?,?,?,?)",
            (uid, username, hash_password(password), nickname, time.time()))
        con.commit()
        token = new_token(con, uid)
        row = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        return {"token": token, "user": user_dict(row)}


@app.post("/auth/login")
async def login(request: Request):
    data = await body_json(request)
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    with db() as con:
        row = con.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if row is None or not verify_password(password, row["password"]):
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        token = new_token(con, row["id"])
        return {"token": token, "user": user_dict(row)}


@app.post("/auth/logout")
async def logout(authorization: Optional[str] = Header(None)):
    with db() as con:
        token = bearer(authorization)
        if token:
            con.execute("DELETE FROM sessions WHERE token=?", (token,))
            con.commit()
    return {}


@app.get("/account")
async def account(authorization: Optional[str] = Header(None)):
    with db() as con:
        row = require_user(con, authorization)
        return {"user": user_dict(row)}


@app.get("/tournaments")
async def tournaments():
    with db() as con:
        rows = con.execute(
            "SELECT id,name,track_id,track_name,laps,status,start_at,end_at,description "
            "FROM tournaments ORDER BY start_at").fetchall()
        return {"tournaments": [dict(r) for r in rows]}


@app.get("/tournaments/{tid}/leaderboard")
async def leaderboard(tid: str):
    with db() as con:
        rows = con.execute(
            "SELECT user_id,username,nickname,total_time,lap_times,submitted_at "
            "FROM entries WHERE tournament_id=? ORDER BY total_time ASC", (tid,)
        ).fetchall()
        entries = []
        for i, r in enumerate(rows, 1):
            d = dict(r)
            try:
                d["lap_times"] = json.loads(d["lap_times"])
            except (ValueError, TypeError):
                d["lap_times"] = []
            d["rank"] = i
            entries.append(d)
        return {"entries": entries}


@app.post("/tournaments/{tid}/entries")
async def submit(tid: str, request: Request,
                 authorization: Optional[str] = Header(None)):
    with db() as con:
        user = require_user(con, authorization)
        if not con.execute("SELECT 1 FROM tournaments WHERE id=?", (tid,)).fetchone():
            raise HTTPException(status_code=404, detail="赛事不存在")
        data = await body_json(request)
        sub = data.get("submission") or {}
        try:
            total = float(sub.get("total_time", 0))
        except (ValueError, TypeError):
            raise HTTPException(status_code=400, detail="成绩格式无效")
        if total <= 0:
            raise HTTPException(status_code=400, detail="成绩无效")
        laps = sub.get("lap_times", [])
        if not isinstance(laps, list):
            raise HTTPException(status_code=400, detail="圈速格式无效")
        try:
            laps = [float(x) for x in laps]
        except (ValueError, TypeError):
            raise HTTPException(status_code=400, detail="圈速格式无效")
        con.execute(
            "INSERT INTO entries (tournament_id,user_id,username,nickname,"
            "total_time,lap_times,drone_preset,submitted_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (tid, user["id"], user["username"], user["nickname"], total,
             json.dumps(laps), str(sub.get("drone_preset", "")), time.time()))
        con.commit()
        return {"entry": sub, "msg": "成绩已提交"}


@app.get("/health")
async def health():
    return {"ok": True, "ts": time.time()}
