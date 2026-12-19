"""UI 逻辑层测试：不依赖 pygame / soup3D / OpenGL。

做法：把渲染层 imgui、事件层 pygame、缩放工具 ui_scale 换成可编程桩，
但网络层用真实的 NetClient + MockProvider（纯标准库）。因此这里测的是
「页面状态流转 → 发请求 → 后台线程 → drain 回调 → 页面状态更新」的完整链路，
只是不真正画出窗口。

运行：python test_ui_logic.py （项目根目录，Python 3.10+；不需要游戏依赖）
"""
import sys
import time
import types
import tempfile
from types import SimpleNamespace


# ============================================================ 渲染层桩
class FakeImGui(types.ModuleType):
    """记录本帧渲染过的 text / button；按钮点击由 clicks 集合驱动。

    clicks 支持两种写法：
      "登录"    —— 点所有同名按钮
      "登录#2"  —— 只点第 2 个同名按钮（页面上有两个同名按钮时精确区分）
    """

    def __init__(self):
        super().__init__("imgui")
        self.display_size = (1280, 720)
        self.clicks = set()
        self.buttons = []
        self.texts = []
        self.inputs = {}
        # 页面用到的全部 ImGui 常量
        self.WINDOW_NO_TITLE_BAR = 1
        self.WINDOW_NO_MOVE = 2
        self.INPUT_TEXT_PASSWORD = 4
        self.STYLE_ALPHA = 8

    def begin_frame(self):
        self.buttons.clear()
        self.texts.clear()

    def get_io(self):
        return SimpleNamespace(display_size=self.display_size)

    def set_next_window_position(self, *a):
        pass

    def set_next_window_size(self, *a):
        pass

    def begin(self, *a, **kw):
        pass

    def end(self):
        pass

    def separator(self):
        pass

    def spacing(self):
        pass

    def same_line(self):
        pass

    def push_style_var(self, *a):
        pass

    def pop_style_var(self):
        pass

    def columns(self, *a):
        pass

    def next_column(self):
        pass

    def text(self, s):
        self.texts.append(str(s))

    def text_wrapped(self, s):
        self.texts.append(str(s))

    def text_colored(self, text, r, g, b, a=1.0):
        # 严格匹配 pyimgui 2.0 真实签名 text_colored(text, r, g, b, a)，
        # 参数顺序写错会像真实 imgui 一样立刻抛错，避免桩掩盖渲染层 bug
        for v in (r, g, b, a):
            assert isinstance(v, (int, float)), "text_colored 颜色参数必须是数值"
        self.texts.append(str(text))

    def button(self, label, w=0, h=0):
        self.buttons.append(label)
        idx = self.buttons.count(label)
        return label in self.clicks or ("%s#%d" % (label, idx)) in self.clicks

    def selectable(self, label, sel):
        hit = label in self.clicks or any(
            c.startswith(label + "#") for c in self.clicks)
        return (hit, bool(sel))

    def input_text(self, label, value, max_len=0, flags=0):
        return (True, self.inputs.get(label, value))


class FakePygame(types.ModuleType):
    def __init__(self):
        super().__init__("pygame")
        self.KEYDOWN = 768
        self.K_ESCAPE = 27


imgui = FakeImGui()
pygame_stub = FakePygame()
ui_scale_stub = types.ModuleType("ui_scale")
ui_scale_stub.u = lambda x: x

# 桩必须在 import 两个 Screen 之前注入
sys.modules["imgui"] = imgui
sys.modules["pygame"] = pygame_stub
sys.modules["ui_scale"] = ui_scale_stub

from net import NetClient                      # noqa: E402
from net.models import Submission              # noqa: E402
from screens.account import AccountScreen      # noqa: E402
from screens.tournament import TournamentScreen  # noqa: E402


# ============================================================ 测试工具
class FakeApp:
    """只提供页面需要的三个接口：net / last_submission / switch。"""

    def __init__(self, net):
        self.net = net
        self.last_submission = None
        self.switched_to = None

    def switch(self, screen):
        self.switched_to = screen


def settle(net, timeout=5.0):
    """泵到请求/结果队列持续为空——保证所有异步回调都已回到主线程。"""
    t0 = time.time()
    stable = 0
    while time.time() - t0 < timeout:
        net.drain()
        idle = net._req_q.empty() and net._res_q.empty()
        stable = stable + 1 if idle else 0
        if stable >= 5:
            return True
        time.sleep(0.01)
    net.drain()
    return False


def click(*labels):
    """设置本帧要点击的按钮。"""
    imgui.clicks = set(labels)


# ============================================================ 场景 1
def test_account_screen():
    print("\n[1] 账户页：进入 → ESC 返回 → 注册 → 登出 → 错误密码")
    net = NetClient(tempfile.mkdtemp(prefix="flame_acc_"))
    app = FakeApp(net)
    scr = AccountScreen()
    scr.enter(app)

    assert scr.mode == "login" and not scr._busy
    assert not net.logged_in and "当前已登录" not in scr._msg

    # ESC 回主菜单
    scr.handle_event(SimpleNamespace(type=pygame_stub.KEYDOWN,
                                     key=pygame_stub.K_ESCAPE))
    assert app.switched_to is not None, "ESC 应切回主菜单"
    app.switched_to = None
    print("    ESC 返回：OK")

    # 点顶部切换按钮（第 1 个同名"登录"）→ 进入注册模式
    imgui.inputs.clear()
    click("登录#1")
    imgui.begin_frame()
    scr.render_ui()
    assert scr.mode == "register", "切换按钮应进入注册模式"
    print("    切换登录/注册：OK")

    # 填表，点提交按钮（第 2 个同名"注册"）
    imgui.inputs = {"用户名": "ace", "密码": "secret123", "昵称": "Ace Pilot"}
    click("注册#2")
    imgui.begin_frame()
    scr.render_ui()
    assert scr._busy is True, "提交后应进入 busy 态"
    assert settle(net), "注册请求未完成"
    assert scr._msg_ok and "注册成功" in scr._msg, scr._msg
    assert net.logged_in, "注册应自动登录"
    assert net.account.nickname == "Ace Pilot"
    assert scr._pwd == "" and scr._busy is False, "回调后应清空密码并解除 busy"
    print("    注册+自动登录：OK |", scr._msg, "| token:", net.account.token[:14] + "...")

    # 已登录态：登出
    click("登出")
    imgui.begin_frame()
    scr.render_ui()
    assert scr._busy is True
    assert settle(net), "登出请求未完成"
    assert not net.logged_in and scr._msg == "已登出", scr._msg
    assert scr._msg_ok
    print("    登出：OK |", scr._msg)

    # 错误密码路径
    click("注册#1")            # 切回 login 模式
    imgui.begin_frame()
    scr.render_ui()
    assert scr.mode == "login"
    imgui.inputs = {"用户名": "ace", "密码": "wrongpass"}
    click("登录#2")
    imgui.begin_frame()
    scr.render_ui()
    assert settle(net), "登录请求未完成"
    assert not scr._msg_ok and scr._msg == "用户名或密码错误", scr._msg
    assert not net.logged_in
    print("    错误密码：OK |", scr._msg)

    net.shutdown()


# ============================================================ 场景 2
def test_tournament_screen():
    print("\n[2] 赛事页：拉列表 → 自动选中 → 未登录拦截 → 上报 → 榜单刷新")
    net = NetClient(tempfile.mkdtemp(prefix="flame_tour_"))
    app = FakeApp(net)
    scr = TournamentScreen()
    scr.enter(app)                      # 内部发 fetch_tournaments
    assert settle(net), "赛事列表请求未完成"
    assert len(scr.tournaments) == 2, scr.tournaments
    assert scr.selected and scr.selected["id"] == "demo-spring", "应自动选中第一个"
    assert settle(net), "榜单请求未完成"
    names = [t["name"] for t in scr.tournaments]
    print("    赛事列表：OK |", names, "| 当前选中:", scr.selected["name"])

    # 构造一条本地完赛成绩（等价于 FlightScreen finish 事件产物）
    sub = Submission(track_id="demo-track", track_name="演示赛道",
                     total_time=42.4, lap_times=[14.1, 14.3, 14.0],
                     drone_preset="virtual_FC")
    app.last_submission = sub

    # 未登录：不能提交，页面提示先登录
    assert not scr._can_submit(), "未登录时不应允许上报"
    click()
    imgui.begin_frame()
    scr.render_ui()
    assert any("请先登录账户" in t for t in imgui.texts), imgui.texts
    assert any("待上报：42.40s" in t for t in imgui.texts), imgui.texts
    print("    未登录拦截：OK | 页面显示待上报成绩与登录提示")

    # 未登录直接调上报 → 服务端拒绝，回调应显示错误且不清空本地成绩
    net.submit_result(sub, scr._on_submit)
    assert settle(net), "拒绝上报的请求未完成"
    assert not scr._msg_ok and "请先登录" in scr._msg, scr._msg
    assert app.last_submission is not None, "失败不应清空待上报成绩"
    print("    服务端拒绝：OK |", scr._msg)

    # 注册登录（真实链路）
    net.register("ace", "secret123", "Ace", lambda *a: None)
    assert settle(net) and net.logged_in
    assert scr._can_submit(), "登录后应满足上报条件"
    print("    登录：OK |", net.account.nickname)

    # 点击上报按钮 → 写入 tournament_id → 异步提交
    click("上报成绩到本赛事")
    imgui.begin_frame()
    scr.render_ui()
    assert scr._busy is True
    assert sub.tournament_id == "demo-spring", "上报前应绑定当前赛事 id"
    assert settle(net), "上报请求未完成"
    assert settle(net), "上报后的榜单刷新未完成"

    assert scr._msg_ok and scr._msg == "成绩已提交", scr._msg
    assert len(scr.entries) >= 1, "上报后榜单应刷新出成绩"
    top = scr.entries[0]
    assert top["total_time"] == 42.4 and top["rank"] == 1, top
    assert top["lap_times"] == [14.1, 14.3, 14.0], top
    assert app.last_submission is None, "上报成功必须清空待上报，防重复提交"
    print("    上报+榜单刷新：OK | 第 1 名", top["nickname"],
          top["total_time"], "s | 圈速", top["lap_times"])

    # 已清空后再渲染：应显示提示，不再有上报按钮
    click()
    imgui.begin_frame()
    scr.render_ui()
    assert any("完成一场竞速后" in t for t in imgui.texts)
    assert "上报成绩到本赛事" not in imgui.buttons
    print("    防重复提交：OK | 按钮消失，显示提示")

    # 切换赛事 → 重新拉该赛事榜单（空榜）
    t2 = [t for t in scr.tournaments if t["id"] == "demo-timing"][0]
    scr._select(t2)
    assert settle(net), "切换赛事的榜单请求未完成"
    assert scr.selected["id"] == "demo-timing" and scr.entries == []
    print("    切换赛事：OK |", t2["name"], "（空榜）")

    net.shutdown()


# ============================================================ 场景 3
def test_token_persistence():
    print("\n[3] token 持久化：重启后仍保持登录态")
    d = tempfile.mkdtemp(prefix="flame_persist_")
    net1 = NetClient(d)
    net1.register("ace", "secret123", "Ace", lambda *a: None)
    assert settle(net1) and net1.logged_in
    app = FakeApp(net1)
    scr = AccountScreen()
    scr.enter(app)
    assert scr._msg == "当前已登录", scr._msg
    print("    进页识别已登录：OK |", scr._msg)
    net1.shutdown()

    net2 = NetClient(d)                  # 模拟重启：同配置目录重建
    assert net2.logged_in, "token 应从 account.json 恢复"
    assert net2.account.nickname == "Ace"
    print("    重启恢复登录：OK |", net2.account.nickname)
    net2.shutdown()


def main():
    print("=" * 64)
    print("FlamingSkyFPV 联网骨架 · UI 逻辑层测试（无 pygame / 无 OpenGL）")
    print("=" * 64)
    test_account_screen()
    test_tournament_screen()
    test_token_persistence()
    print("\n" + "=" * 64)
    print("全部通过：3 个场景，覆盖账户页 / 赛事页 / 持久化")
    print("=" * 64)


if __name__ == "__main__":
    main()
