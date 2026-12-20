"""FlamingSkyFPV 联网后端（第一期：账户 + 异步榜单赛事）。

技术栈：FastAPI（HTTP 层）+ SQLite / CloudBase PostgreSQL HTTP API（持久化）
+ hashlib PBKDF2（密码）。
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

数据库后端（DB_BACKEND，默认 sqlite）：
- sqlite：本地开发/联调，文件 server/data.db，不入库。
- cloudbase：腾讯云开发 PG 模式的 PostgreSQL，走 PostgREST HTTP API。
  环境变量：
    CLOUDBASE_ENV_ID  环境 ID（如 flamingsky-d2gtib94a51d22307）
    CLOUDBASE_API_KEY 服务端 API Key（管理员级，Bearer 传入）
    CLOUDBASE_BASE_URL 可选，覆盖默认 https://<envId>.api.tcloudbasegateway.com/v1/rdb/rest
  为什么走 HTTP API 而不是 psycopg 直连：体验版控制台不提供标准连接串，
  且平台设计为 SDK/API 代理访问；HTTP API 只需 env ID + API Key，最稳。
  注意：REST API 无法执行 DDL，表需在控制台 SQL 编辑器建好（见 schema.sql）。

安全约束：
- 密码 PBKDF2-HMAC-SHA256 加盐（12 万次迭代），明文不落库、不进日志。
- token secrets.token_urlsafe(32)，仅存 sessions 表；日志不打印 token / API Key。
- 成绩校验：total_time > 0、lap_times 为数字列表；反作弊（replay_hash）
  属第二期，服务端当前仅做基本合理性检查，README 已注明客户端数据不可信。
"""
import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
import time
from typing import Any, Optional
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

log = logging.getLogger(__name__)

# ---- 路径与常量 ----
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data.db")
PBKDF2_ROUNDS = 120_000

# 数据库后端：默认 sqlite（本地开发/联调）；DB_BACKEND=cloudbase 走云端 HTTP API。
DB_BACKEND = os.environ.get("DB_BACKEND", "sqlite").strip().lower()
IS_CLOUDBASE = DB_BACKEND in ("cloudbase", "http", "httpapi", "rest")

# CloudBase 连接配置
CLOUDBASE_ENV_ID = os.environ.get("CLOUDBASE_ENV_ID", "").strip()
CLOUDBASE_API_KEY = os.environ.get("CLOUDBASE_API_KEY", "").strip()
CLOUDBASE_BASE_URL = os.environ.get("CLOUDBASE_BASE_URL", "").strip().rstrip("/")
REST_BASE = (CLOUDBASE_BASE_URL
             or f"https://{CLOUDBASE_ENV_ID}.api.tcloudbasegateway.com/v1/rdb/rest")

app = FastAPI(title="FlamingSkyFPV Backend", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 桌面 exe 不走浏览器同源策略；放开便于本地联调
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---- 本地 SQLite 建表 ----
SCHEMA_SQLITE = """
CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    username    TEXT NOT NULL UNIQUE,
    password    TEXT NOT NULL,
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
    lap_times     TEXT NOT NULL,
    drone_preset  TEXT NOT NULL DEFAULT '',
    submitted_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entries_tid ON entries(tournament_id);
""".strip()

DEMO_TOURNAMENTS = [
    ("demo-spring", "春季花飞公开赛", "", "任意赛道", 3, "ongoing",
     "演示赛事：任意赛道上传成绩即可上榜。", -86400, 7 * 86400),
    ("demo-timing", "计时挑战赛", "", "任意赛道", 1, "upcoming",
     "演示赛事：单圈计时。", 3 * 86400, 10 * 86400),
]


# ================= 数据访问层（Store）=================
# 两个后端实现同一组方法；业务 API 只依赖这些方法，不碰 SQL/HTTP 细节。

class SqliteStore:
    """本地 SQLite 实现。"""

    def __init__(self):
        con = sqlite3.connect(DB_PATH)
        try:
            for stmt in SCHEMA_SQLITE.split(";"):
                stmt = stmt.strip()
                if stmt:
                    con.execute(stmt)
            now = time.time()
            con.executemany(
                "INSERT OR IGNORE INTO tournaments "
                "(id,name,track_id,track_name,laps,status,start_at,end_at,description) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                [(tid, name, track, tname, laps, status, now + s, now + e, desc)
                 for (tid, name, track, tname, laps, status, desc, s, e)
                 in DEMO_TOURNAMENTS])
            con.commit()
        finally:
            con.close()

    def _connect(self):
        con = sqlite3.connect(DB_PATH)
        con.row_factory = sqlite3.Row
        return con

    def _one(self, sql, params=()):
        con = self._connect()
        try:
            row = con.execute(sql, params).fetchone()
            return dict(row) if row else None
        finally:
            con.close()

    def _all(self, sql, params=()):
        con = self._connect()
        try:
            return [dict(r) for r in con.execute(sql, params).fetchall()]
        finally:
            con.close()

    def _exec(self, sql, params=()):
        con = self._connect()
        try:
            con.execute(sql, params)
            con.commit()
        finally:
            con.close()

    def get_user_by_username(self, username):
        return self._one("SELECT * FROM users WHERE username=?", (username,))

    def get_user_by_id(self, uid):
        return self._one("SELECT * FROM users WHERE id=?", (uid,))

    def create_user(self, uid, username, password, nickname, created_at):
        self._exec(
            "INSERT INTO users (id,username,password,nickname,created_at) "
            "VALUES (?,?,?,?,?)", (uid, username, password, nickname, created_at))

    def create_session(self, token, user_id, created_at):
        self._exec(
            "INSERT INTO sessions (token,user_id,created_at) VALUES (?,?,?)",
            (token, user_id, created_at))

    def get_user_by_token(self, token):
        if not token:
            return None
        return self._one(
            "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id "
            "WHERE s.token=?", (token,))

    def delete_session(self, token):
        self._exec("DELETE FROM sessions WHERE token=?", (token,))

    def list_tournaments(self):
        return self._all(
            "SELECT id,name,track_id,track_name,laps,status,start_at,end_at,description "
            "FROM tournaments ORDER BY start_at")

    def get_tournament(self, tid):
        return self._one("SELECT 1 AS ok FROM tournaments WHERE id=?", (tid,))

    def list_entries(self, tid):
        return self._all(
            "SELECT user_id,username,nickname,total_time,lap_times,submitted_at "
            "FROM entries WHERE tournament_id=? ORDER BY total_time ASC", (tid,))

    def create_entry(self, tid, user, total, laps_json, drone, submitted_at):
        self._exec(
            "INSERT INTO entries (tournament_id,user_id,username,nickname,"
            "total_time,lap_times,drone_preset,submitted_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (tid, user["id"], user["username"], user["nickname"], total,
             laps_json, drone, submitted_at))


class CloudBaseStore:
    """腾讯云开发 PG 模式 PostgreSQL 的 PostgREST HTTP API 实现。"""

    SELECT_USER = "select=id,username,password,nickname,created_at"
    SELECT_PUB_USER = "select=id,username,nickname,created_at"
    SELECT_TOURNAMENT = ("select=id,name,track_id,track_name,laps,status,"
                         "start_at,end_at,description")
    SELECT_ENTRY = ("select=user_id,username,nickname,total_time,lap_times,submitted_at")
    TIMEOUT = 12

    def __init__(self):
        if not CLOUDBASE_ENV_ID and not CLOUDBASE_BASE_URL:
            raise RuntimeError(
                "DB_BACKEND=cloudbase 需要 CLOUDBASE_ENV_ID 或 CLOUDBASE_BASE_URL")
        if not CLOUDBASE_API_KEY:
            raise RuntimeError("DB_BACKEND=cloudbase 需要 CLOUDBASE_API_KEY")
        # 连通性探测：表不存在时给出明确提示，但不阻止容器启动（否则平台反复重启）
        try:
            self.request("GET", "tournaments", "select=id&limit=1")
        except Exception as e:  # noqa: BLE001
            log.warning("CloudBase 数据库探测失败，请确认已在 SQL 编辑器执行建表脚本: %s", e)

    def request(self, method, table, query="", body=None, prefer=None):
        url = f"{REST_BASE}/{table}"
        if query:
            url += "?" + query
        headers = {
            "Authorization": "Bearer " + CLOUDBASE_API_KEY,
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urlrequest.Request(url, data=data, headers=headers, method=method)
        try:
            # 绕过 HTTP_PROXY/HTTPS_PROXY：某些部署或本地代理会改写 Authorization 头，
            # 导致 API Key 被判为 INVALID_CREDENTIALS（401）。云托管容器通常无代理，
            # 显式禁用可保证各环境行为一致。
            opener = urlrequest.build_opener(urlrequest.ProxyHandler({}))
            with opener.open(req, timeout=self.TIMEOUT) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else []
        except urlerror.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            raise RuntimeError("CloudBase HTTP %s: %s" % (e.code, detail)) from e
        except urlerror.URLError as e:
            raise RuntimeError("CloudBase 网络错误: %s" % e.reason) from e

    @staticmethod
    def _eq(col, value):
        return "%s=eq.%s" % (col, urlparse.quote(str(value), safe=""))

    def get_user_by_username(self, username):
        q = self.SELECT_USER + "&" + self._eq("username", username) + "&limit=1"
        rows = self.request("GET", "users", q)
        return rows[0] if rows else None

    def get_user_by_id(self, uid):
        q = self.SELECT_USER + "&" + self._eq("id", uid) + "&limit=1"
        rows = self.request("GET", "users", q)
        return rows[0] if rows else None

    def create_user(self, uid, username, password, nickname, created_at):
        self.request("POST", "users", body={
            "id": uid, "username": username, "password": password,
            "nickname": nickname, "created_at": created_at,
        })

    def create_session(self, token, user_id, created_at):
        self.request("POST", "sessions", body={
            "token": token, "user_id": user_id, "created_at": created_at,
        })

    def get_user_by_token(self, token):
        if not token:
            return None
        q = "select=user_id&" + self._eq("token", token) + "&limit=1"
        rows = self.request("GET", "sessions", q)
        if not rows:
            return None
        return self.get_user_by_id(rows[0]["user_id"])

    def delete_session(self, token):
        self.request("DELETE", "sessions", self._eq("token", token))

    def list_tournaments(self):
        q = self.SELECT_TOURNAMENT + "&order=start_at.asc"
        return self.request("GET", "tournaments", q)

    def get_tournament(self, tid):
        q = "select=id&" + self._eq("id", tid) + "&limit=1"
        rows = self.request("GET", "tournaments", q)
        return rows[0] if rows else None

    def list_entries(self, tid):
        q = self.SELECT_ENTRY + "&" + self._eq("tournament_id", tid) + "&order=total_time.asc"
        return self.request("GET", "entries", q)

    def create_entry(self, tid, user, total, laps_json, drone, submitted_at):
        self.request("POST", "entries", body={
            "tournament_id": tid, "user_id": user["id"],
            "username": user["username"], "nickname": user["nickname"],
            "total_time": total, "lap_times": laps_json,
            "drone_preset": drone, "submitted_at": submitted_at,
        })


# 单例 Store：模块加载时初始化一次（SQLite 在建表，CloudBase 在探测连通性）
store = CloudBaseStore() if IS_CLOUDBASE else SqliteStore()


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
def new_token(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    store.create_session(token, user_id, time.time())
    return token


def user_dict(row: Any) -> dict:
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


def require_user(authorization: Optional[str]) -> Any:
    row = store.get_user_by_token(bearer(authorization))
    if row is None:
        raise HTTPException(status_code=401, detail="请先登录后再操作")
    return row


# ---- 请求体解析 ----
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
    if store.get_user_by_username(username):
        raise HTTPException(status_code=409, detail="用户名已存在")
    uid = "u_" + secrets.token_hex(8)
    store.create_user(uid, username, hash_password(password), nickname, time.time())
    token = new_token(uid)
    return {"token": token, "user": user_dict(store.get_user_by_id(uid))}


@app.post("/auth/login")
async def login(request: Request):
    data = await body_json(request)
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    row = store.get_user_by_username(username)
    if row is None or not verify_password(password, row["password"]):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    token = new_token(row["id"])
    return {"token": token, "user": user_dict(row)}


@app.post("/auth/logout")
async def logout(authorization: Optional[str] = Header(None)):
    token = bearer(authorization)
    if token:
        store.delete_session(token)
    return {}


@app.get("/account")
async def account(authorization: Optional[str] = Header(None)):
    return {"user": user_dict(require_user(authorization))}


@app.get("/tournaments")
async def tournaments():
    return {"tournaments": store.list_tournaments()}


@app.get("/tournaments/{tid}/leaderboard")
async def leaderboard(tid: str):
    entries = []
    for i, r in enumerate(store.list_entries(tid), 1):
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
    user = require_user(authorization)
    if not store.get_tournament(tid):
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
    store.create_entry(tid, user, total, json.dumps(laps),
                       str(sub.get("drone_preset", "")), time.time())
    return {"entry": sub, "msg": "成绩已提交"}


@app.get("/health")
async def health():
    return {"ok": True, "ts": time.time(), "backend": DB_BACKEND}
