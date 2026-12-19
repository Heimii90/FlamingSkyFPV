"""NetClient：联网层主线程门面。

线程模型（照搬 msp/server.py 的 drain() 先例）：
- 主线程调 api_* 方法 → 构造 (method, path, body, callback) 入请求队列，立即返回
- 单后台 worker 线程取请求 → provider.request 阻塞式网络 I/O → 结果入队
- 主线程每帧 drain() → 取空结果队列 → 在主线程调 callback（安全碰 UI/App 状态）

好处：网络抖动/超时/慢服务器一律不卡渲染帧；callback 在主线程执行，无锁竞争。

账户 token 存 config/account.json（明文 token，仅本地；第一期骨架够用，
第二期可换系统钥匙串）。该文件加入 .gitignore，不随仓库分发。
"""
import json
import logging
import os
import queue
import threading
from dataclasses import dataclass

from .models import User
from .provider import MockProvider, NetError, RestProvider

log = logging.getLogger(__name__)


@dataclass
class AccountState:
    """本地账户会话。token 为空即未登录。"""
    token: str = ""
    user: dict | None = None

    @property
    def logged_in(self) -> bool:
        return bool(self.token)

    @property
    def username(self) -> str:
        return (self.user or {}).get("username", "")

    @property
    def nickname(self) -> str:
        return (self.user or {}).get("nickname", "") or self.username


def _load_account(config_dir: str) -> AccountState:
    path = os.path.join(config_dir, "account.json")
    if not os.path.exists(path):
        return AccountState()
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        return AccountState(token=str(d.get("token", "")), user=d.get("user"))
    except Exception:
        log.warning("account.json 损坏，按未登录处理")
        return AccountState()


def _save_account(config_dir: str, acc: AccountState) -> None:
    os.makedirs(config_dir, exist_ok=True)
    path = os.path.join(config_dir, "account.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"token": acc.token, "user": acc.user}, f,
                  ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _load_base_url(config_dir: str) -> str:
    path = os.path.join(config_dir, "net.json")
    if not os.path.exists(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return str(json.load(f).get("base_url", "")).strip()
    except Exception:
        return ""


class NetClient:
    """联网门面。生命周期：App.__init__ 构造 → run() 每帧 drain() → 退出 shutdown()。"""

    def __init__(self, config_dir: str = "config", provider=None):
        self.config_dir = config_dir
        self.account = _load_account(config_dir)
        base_url = _load_base_url(config_dir)
        if provider is not None:
            self.provider = provider
        elif base_url:
            self.provider = RestProvider(base_url)
            log.info("NetClient: REST provider -> %s", base_url)
        else:
            self.provider = MockProvider()
            log.info("NetClient: mock provider (offline skeleton)")
        self._req_q: queue.Queue = queue.Queue()
        self._res_q: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._worker,
                                        name="net-worker", daemon=True)
        self._thread.start()

    # ---- 后台线程 ----
    def _worker(self):
        while not self._stop.is_set():
            try:
                method, path, body, cb = self._req_q.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                data = self.provider.request(method, path, body,
                                             self.account.token)
                self._res_q.put((True, data, None, cb))
            except NetError as e:
                self._res_q.put((False, None, e.message, cb))
            except Exception as e:
                log.exception("net request failed: %s %s", method, path)
                self._res_q.put((False, None, "网络请求失败：%s" % e, cb))

    def drain(self):
        """主线程每帧调用：取空结果队列并在主线程执行 callback。未启动请求直接返回。"""
        while True:
            try:
                ok, data, err, cb = self._res_q.get_nowait()
            except queue.Empty:
                break
            if cb is not None:
                try:
                    cb(ok, data, err)
                except Exception:
                    log.exception("net callback error")

    def shutdown(self):
        """退出时停线程（daemon，join 短超时即返回）。"""
        self._stop.set()
        self._thread.join(timeout=0.5)

    # ---- 内部：入队 ----
    def _enqueue(self, method, path, body, cb):
        self._req_q.put((method, path, body, cb))

    def _auth_cb(self, cb):
        """登录/注册成功回主线程后写入 token 并落盘，再转交业务 callback。"""
        def wrapped(ok, data, err):
            if ok and data:
                self.account.token = str(data.get("token", ""))
                self.account.user = data.get("user")
                _save_account(self.config_dir, self.account)
            if cb:
                cb(ok, data, err)
        return wrapped

    # ---- 对外 API（全异步，callback(ok, data, err) 在主线程调用） ----
    def register(self, username, password, nickname, cb=None):
        self._enqueue("POST", "/auth/register",
                      {"username": username, "password": password,
                       "nickname": nickname}, self._auth_cb(cb))

    def login(self, username, password, cb=None):
        self._enqueue("POST", "/auth/login",
                      {"username": username, "password": password},
                      self._auth_cb(cb))

    def logout(self, cb=None):
        def wrapped(ok, data, err):
            self.account = AccountState()   # 无论服务端结果，本地一律登出
            _save_account(self.config_dir, self.account)
            if cb:
                cb(ok, data, err)
        self._enqueue("POST", "/auth/logout", {}, wrapped)

    def fetch_tournaments(self, cb=None):
        """赛事列表：未登录也可读。"""
        self._enqueue("GET", "/tournaments", None, cb)

    def fetch_leaderboard(self, tournament_id, cb=None):
        path = "/tournaments/%s/leaderboard" % tournament_id
        self._enqueue("GET", path, None, cb)

    def submit_result(self, submission, cb=None):
        """上报成绩。submission 为 models.Submission 实例。"""
        tid = submission.tournament_id or "demo-spring"
        path = "/tournaments/%s/entries" % tid
        self._enqueue("POST", path, {"submission": submission.to_dict()}, cb)

    # ---- 状态快照（供 UI 读取，主线程安全） ----
    @property
    def logged_in(self) -> bool:
        return self.account.logged_in

    @property
    def is_mock(self) -> bool:
        return isinstance(self.provider, MockProvider)
