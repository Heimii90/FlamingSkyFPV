"""端到端联调：真实 NetClient + RestProvider 打真实后端 HTTP。

前置：先启动服务
    python -m uvicorn server.app:app --host 127.0.0.1 --port 8000

运行：
    python server/e2e_test.py

验证：注册 -> token 落盘 -> 账户 -> 上报成绩 -> 榜单 -> 登出，
确认从 MockProvider 切到 RestProvider 后整条链路走真实 HTTP 无误。
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from net import NetClient
from net.models import Submission

BASE = os.environ.get("FLAME_TEST_BASE", "http://127.0.0.1:8000")


def settle(net, cond=lambda: True, timeout=8.0):
    """泵事件循环直到 cond() 成立（回调已触发）。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        net.drain()
        if cond():
            return True
        time.sleep(0.02)
    net.drain()
    return bool(cond())


def main():
    print("=" * 60)
    print("真实 REST 端到端联调 ->", BASE)
    print("=" * 60)
    cfg = tempfile.mkdtemp(prefix="flame_rest_")
    # 写 net.json 让 NetClient 自动选 RestProvider
    with open(os.path.join(cfg, "net.json"), "w", encoding="utf-8") as f:
        import json
        json.dump({"base_url": BASE}, f)

    net = NetClient(cfg)
    assert not net.is_mock, "配置 base_url 后应切到 RestProvider"
    print("[1] RestProvider 已启用（非 mock）")

    username = "e2e_" + str(int(time.time()))
    got = {}
    net.register(username, "secret123", "联调玩家",
                 lambda ok, data, err: got.update(ok=ok, data=data, err=err))
    assert settle(net, lambda: bool(got)), "注册请求超时"
    assert got["ok"], "注册失败: %s" % got.get("err")
    assert net.logged_in and net.account.nickname == "联调玩家"
    token_file = os.path.join(cfg, "account.json")
    assert os.path.exists(token_file), "token 应落盘"
    print("[2] 注册 OK | token 已落盘 | 昵称:", net.account.nickname)

    # NetClient 无公开的 GET /account 方法，这里借 RestProvider 直连验证账户读取
    from net.provider import RestProvider
    provider = RestProvider(BASE)
    user = provider.request("GET", "/account", None, net.account.token)
    assert user["user"]["username"] == username, user
    print("[3] 账户读取 OK |", user["user"]["username"])

    sub = Submission(track_id="demo-track", track_name="演示赛道",
                     total_time=38.75, lap_times=[12.5, 13.0, 13.25],
                     drone_preset="virtual_FC", tournament_id="demo-spring")
    sub_result = {}
    net.submit_result(sub, lambda ok, data, err: sub_result.update(ok=ok, err=err))
    assert settle(net, lambda: bool(sub_result)), "上报请求超时"
    assert sub_result["ok"], "上报失败: %s" % sub_result.get("err")
    print("[4] 成绩上报 OK |", sub_result.get("err") or "200")

    lb = {}
    net.fetch_leaderboard("demo-spring",
                          lambda ok, data, err: lb.update(ok=ok, entries=(data or {}).get("entries", [])))
    assert settle(net, lambda: bool(lb)), "榜单请求超时"
    assert lb["ok"] and len(lb["entries"]) >= 1, lb
    mine = [e for e in lb["entries"] if e["username"] == username]
    assert mine and mine[0]["total_time"] == 38.75, lb["entries"]
    print("[5] 榜单读取 OK | 本轮成绩在榜, 排名:", mine[0]["rank"],
          "| 榜首:", lb["entries"][0]["nickname"], lb["entries"][0]["total_time"], "s")

    out = {}
    net.logout(lambda ok, data, err: out.update(ok=ok))
    assert settle(net, lambda: bool(out)) and not net.logged_in, "登出后应清除登录态"
    print("[6] 登出 OK")

    # 重启 NetClient：登出状态也应持久化（account.json 已清空 token）
    net.shutdown()
    net2 = NetClient(cfg)
    assert not net2.logged_in, "登出后重启应保持未登录"
    print("[7] 登出状态持久化 OK | 重启后未登录")

    # 再登录一次，验证 token 落盘后重启能恢复登录态
    again = {}
    net2.login(username, "secret123", lambda ok, data, err: again.update(ok=ok))
    assert settle(net2, lambda: bool(again)) and again["ok"], "再次登录失败"
    net2.shutdown()
    net3 = NetClient(cfg)
    assert net3.logged_in and net3.account.username == username
    print("[8] 登录态持久化 OK | 重启恢复:", net3.account.username)
    net3.shutdown()

    print("=" * 60)
    print("ALL OK：真实 REST 全链路通过（注册/账户/上报/榜单/登出/token 持久化）")
    print("=" * 60)


if __name__ == "__main__":
    main()
