"""后端适配器：统一 request(method, path, body, token) -> dict。

- MockProvider：内存模拟，零网络即可跑通账户/赛事/榜单全流程（骨架期默认）
- RestProvider：标准库 urllib 的 HTTPS 调用，Bearer token，接 BaaS / 自建服务

两个实现共享同一套路径约定（便于日后无痛切换）：
  POST   /auth/register      {username,password,nickname} -> {token,user}
  POST   /auth/login         {username,password}          -> {token,user}
  POST   /auth/logout        {}                           -> {}
  GET    /account            -> {user}
  GET    /tournaments        -> {tournaments:[...]}
  GET    /tournaments/{id}/leaderboard -> {entries:[...]}
  POST   /tournaments/{id}/entries     {submission}       -> {entry, msg}
"""
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request

from .models import LeaderboardEntry, Tournament, User

log = logging.getLogger(__name__)


class NetError(Exception):
    """网络/服务端错误：携带 HTTP 状态与服务端消息。"""
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status
        self.message = message


class _BaseProvider:
    def request(self, method: str, path: str, body: dict | None,
                token: str) -> dict:
        raise NotImplementedError


class RestProvider(_BaseProvider):
    """通用 REST 适配器（标准库 urllib，无第三方依赖）。

    base_url 来自 config/net.json 的 base_url；空则不应被实例化。
    超时与 HTTP 错误统一抛 NetError，由 NetClient 转成结果回主线程。
    """
    def __init__(self, base_url: str, timeout: float = 8.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def request(self, method: str, path: str, body: dict | None,
                token: str) -> dict:
        url = self.base_url + path
        data = None
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            # 服务端 message 优先，避免把整个 HTML 错误页弹给用户
            msg = self._http_message(e)
            raise NetError(msg, e.code) from None
        except urllib.error.URLError as e:
            raise NetError("无法连接服务器：%s" % getattr(e, "reason", e)) from None
        except TimeoutError:
            raise NetError("请求超时") from None
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            raise NetError("服务器返回格式错误") from None

    @staticmethod
    def _http_message(e: urllib.error.HTTPError) -> str:
        try:
            payload = json.loads(e.read().decode("utf-8"))
            m = payload.get("message") or payload.get("error")
            if m:
                return str(m)
        except Exception:
            pass
        return "服务器错误 (%s)" % e.code


class MockProvider(_BaseProvider):
    """内存模拟后端：骨架期默认。

    数据只在进程内存，退出即失——用于验证客户端 UI、线程模型、成绩上报链路
    全部打通。切真 BaaS 只需在 config/net.json 填 base_url。
    """
    def __init__(self):
        now = time.time()
        self._users = {}          # username -> {user, password}
        self._tokens = {}         # token -> username
        self._entries = {}        # tournament_id -> [dict]
        self._tournaments = {
            "demo-spring": Tournament(
                id="demo-spring", name="春季花飞公开赛",
                track_id="", track_name="任意赛道", laps=3,
                status="ongoing", start_at=now - 86400,
                end_at=now + 7 * 86400,
                description="演示赛事：任意赛道上传成绩即可上榜。"),
            "demo-timing": Tournament(
                id="demo-timing", name="计时挑战赛",
                track_id="", track_name="任意赛道", laps=1,
                status="upcoming", start_at=now + 3 * 86400,
                end_at=now + 10 * 86400,
                description="演示赛事：单圈计时。"),
        }

    def _auth(self, token: str) -> str | None:
        return self._tokens.get(token)

    def request(self, method: str, path: str, body: dict | None,
                token: str) -> dict:
        body = body or {}
        m, p = method.upper(), path

        if m == "POST" and p == "/auth/register":
            name = str(body.get("username", "")).strip()
            pwd = str(body.get("password", ""))
            if len(name) < 2:
                raise NetError("用户名至少 2 个字符")
            if len(pwd) < 6:
                raise NetError("密码至少 6 位")
            if name in self._users:
                raise NetError("用户名已存在")
            user = User(id="u_%d" % int(time.time() * 1000),
                        username=name,
                        nickname=str(body.get("nickname") or name),
                        created_at=time.time())
            self._users[name] = {"user": user, "password": pwd}
            tk = "mock_" + name + "_" + str(int(time.time()))
            self._tokens[tk] = name
            return {"token": tk, "user": user.__dict__}

        if m == "POST" and p == "/auth/login":
            name = str(body.get("username", "")).strip()
            rec = self._users.get(name)
            if rec is None or rec["password"] != str(body.get("password", "")):
                raise NetError("用户名或密码错误")
            tk = "mock_" + name + "_" + str(int(time.time()))
            self._tokens[tk] = name
            return {"token": tk, "user": rec["user"].__dict__}

        if m == "POST" and p == "/auth/logout":
            self._tokens.pop(token, None)
            return {}

        if m == "GET" and p == "/account":
            name = self._auth(token)
            if not name:
                raise NetError("登录已失效，请重新登录", 401)
            return {"user": self._users[name]["user"].__dict__}

        if m == "GET" and p == "/tournaments":
            # 未登录也可浏览赛事（榜单只读），符合「异步榜单」第一期
            return {"tournaments": [t.__dict__ for t in
                                    self._tournaments.values()]}

        if m.startswith("GET") and "/leaderboard" in p:
            tid = p.split("/")[2]
            entries = sorted(self._entries.get(tid, []),
                             key=lambda e: e["total_time"])
            out = []
            for i, e in enumerate(entries, 1):
                out.append(LeaderboardEntry(rank=i, **{
                    k: v for k, v in e.items() if k in
                    ("user_id", "username", "nickname", "total_time",
                     "lap_times", "submitted_at")}).__dict__)
            return {"entries": out}

        if m == "POST" and p.endswith("/entries"):
            name = self._auth(token)
            if not name:
                raise NetError("请先登录后再提交成绩", 401)
            tid = p.split("/")[2]
            if tid not in self._tournaments:
                raise NetError("赛事不存在")
            sub = body.get("submission") or {}
            tt = float(sub.get("total_time", 0))
            if tt <= 0:
                raise NetError("成绩无效")
            user = self._users[name]["user"]
            self._entries.setdefault(tid, []).append({
                "user_id": user.id, "username": user.username,
                "nickname": user.nickname, "total_time": tt,
                "lap_times": sub.get("lap_times", []),
                "submitted_at": time.time(),
            })
            return {"entry": sub, "msg": "成绩已提交"}

        raise NetError("未知接口：%s %s" % (m, p), 404)
