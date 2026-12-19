"""赛事页：赛事列表 + 榜单 + 上报本地完赛成绩。骨架期接 NetClient。

进页即拉赛事列表；选中赛事后拉该赛事榜单。上报成绩按钮仅在已登录且
本地有可上报成绩（FlightScreen 完赛时写入 app.last_submission）时可用。
"""
import imgui
import pygame

from ui_scale import u
from .base import Screen


def _main_menu():
    from .main_menu import MainMenuScreen
    return MainMenuScreen()


class TournamentScreen(Screen):
    def enter(self, app):
        self.app = app
        self.net = app.net
        self.tournaments = []
        self.entries = []
        self.selected = None          # Tournament dict
        self._msg = ""
        self._msg_ok = True
        self._busy = False
        self.net.fetch_tournaments(self._on_tournaments)

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.switch(_main_menu())

    # ---- 网络回调（主线程） ----
    def _on_tournaments(self, ok, data, err):
        if not ok:
            self._msg = err or "赛事列表加载失败"
            self._msg_ok = False
            return
        self.tournaments = (data or {}).get("tournaments", [])
        if self.tournaments and self.selected is None:
            self._select(self.tournaments[0])

    def _on_leaderboard(self, ok, data, err):
        if not ok:
            self._msg = err or "榜单加载失败"
            self._msg_ok = False
            return
        self.entries = (data or {}).get("entries", [])

    def _on_submit(self, ok, data, err):
        self._busy = False
        self._msg_ok = ok
        if ok:
            self._msg = (data or {}).get("msg") or "成绩已提交"
            tid = self.selected.get("id") if self.selected else None
            if tid:
                self.net.fetch_leaderboard(tid, self._on_leaderboard)
            # 上报成功即清掉本地待上报成绩，防重复提交
            if getattr(self.app, "last_submission", None) is not None:
                self.app.last_submission = None
        else:
            self._msg = err or "上报失败"

    def _select(self, t):
        self.selected = t
        self.entries = []
        self.net.fetch_leaderboard(t.get("id", ""), self._on_leaderboard)

    def _can_submit(self) -> bool:
        return (self.net.logged_in and self.selected is not None
                and getattr(self.app, "last_submission", None) is not None
                and not self._busy)

    def render_ui(self):
        io = imgui.get_io()
        imgui.set_next_window_position(0, 0)
        imgui.set_next_window_size(io.display_size[0], io.display_size[1])
        imgui.begin("##tournament",
                    flags=imgui.WINDOW_NO_TITLE_BAR | imgui.WINDOW_NO_MOVE)
        imgui.text("赛事")
        if self._msg:
            imgui.text_colored(self._msg, *self._tint())
        imgui.separator()

        imgui.columns(2, "赛事布局")
        # 左列：赛事列表
        for t in self.tournaments:
            label = "%s [%s]" % (t.get("name", "?"), t.get("status", "?"))
            sel = self.selected is not None and t.get("id") == self.selected.get("id")
            if imgui.selectable(label, sel)[0] and not sel:
                self._select(t)
        imgui.next_column()

        # 右列：赛事详情 + 榜单
        if self.selected:
            t = self.selected
            imgui.text(t.get("name", ""))
            imgui.text("赛道：%s    圈数：%s" %
                       (t.get("track_name", "?"), t.get("laps", "?")))
            desc = t.get("description", "")
            if desc:
                imgui.text_wrapped(desc)
            imgui.separator()
            imgui.text("排行榜")
            if not self.entries:
                imgui.text_colored("暂无成绩", 0.7, 0.7, 0.7, 1.0)
            for e in self.entries:
                laps = "+".join("%.2f" % float(x) for x in e.get("lap_times", []))
                line = "%2d. %s  %.2fs" % (
                    e.get("rank", 0), e.get("nickname") or e.get("username", "?"),
                    e.get("total_time", 0.0))
                if laps:
                    line += "  (%s)" % laps
                imgui.text(line)
            imgui.separator()
            self._render_submit()
        else:
            imgui.text("选择左侧赛事查看榜单")
        imgui.columns(1)
        imgui.separator()

        if imgui.button("刷新", u(120), u(36)):
            self._msg = ""
            self.net.fetch_tournaments(self._on_tournaments)
        imgui.same_line()
        if imgui.button("返回", u(120), u(36)):
            self.app.switch(_main_menu())
        imgui.end()

    def _render_submit(self):
        sub = getattr(self.app, "last_submission", None)
        if sub is None:
            imgui.text_colored("完成一场竞速后，可在此上报成绩",
                               0.7, 0.7, 0.7, 1.0)
            return
        imgui.text("待上报：%.2fs（%s）" %
                   (sub.total_time, sub.track_name or "未知赛道"))
        if not self.net.logged_in:
            imgui.text_colored("请先登录账户", 1.0, 0.7, 0.3, 1.0)
        if self._can_submit():
            if imgui.button("上报成绩到本赛事", u(220), u(40)):
                self._busy = True
                self._msg = "上报中…"
                self._msg_ok = True
                sub.tournament_id = self.selected.get("id", "")
                self.net.submit_result(sub, self._on_submit)

    def _tint(self):
        return (0.4, 0.9, 0.5, 1.0) if self._msg_ok else (1.0, 0.5, 0.5, 1.0)
