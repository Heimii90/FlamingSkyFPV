"""账户页：登录 / 注册 / 登出。骨架期接 NetClient（默认 mock provider）。

所有网络回调由 NetClient.drain() 在主线程触发，故本页字段操作无锁。
"""
import imgui
import pygame

from ui_scale import u
from .base import Screen


def _main_menu():
    from .main_menu import MainMenuScreen
    return MainMenuScreen()


class AccountScreen(Screen):
    def enter(self, app):
        self.app = app
        self.net = app.net
        self.mode = "login"          # login | register
        self._user = ""              # input_text buffer
        self._pwd = ""
        self._nick = ""
        self._busy = False
        self._msg = ""
        self._msg_ok = False
        # 已登录则直接展示账户信息（不重复请求）
        if self.net.logged_in:
            self._msg = "当前已登录"
            self._msg_ok = True

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.switch(_main_menu())

    def _back(self):
        self.app.switch(_main_menu())

    def _done(self, ok, data, err, action=""):
        """网络回调（主线程）：清 busy、显示结果。

        action 必须显式传入，不能用 self.mode 反推——登出时 mode 仍是
        login/register，否则会把"已登出"误报成"注册成功"。
        """
        self._busy = False
        if ok:
            self._msg_ok = True
            if action == "login":
                self._msg = "登录成功：" + self.net.account.nickname
            elif action == "register":
                self._msg = "注册成功，已自动登录：" + self.net.account.nickname
            else:
                self._msg = "已登出"
            self._pwd = ""
        else:
            self._msg_ok = False
            self._msg = err or "操作失败"

    def render_ui(self):
        io = imgui.get_io()
        imgui.set_next_window_position(0, 0)
        imgui.set_next_window_size(io.display_size[0], io.display_size[1])
        imgui.begin("##account",
                    flags=imgui.WINDOW_NO_TITLE_BAR | imgui.WINDOW_NO_MOVE)
        imgui.text("账户")
        imgui.text_colored(self._msg, *self._tint())
        if self.net.is_mock:
            imgui.text_colored("演示模式：数据仅存本机内存，重启即失效", *self._demo_tint())
        imgui.separator()

        if self.net.logged_in:
            acc = self.net.account
            imgui.text("已登录：" + acc.nickname)
            imgui.text("用户名：" + acc.username)
            imgui.separator()
            if not self._busy and imgui.button("登出", u(160), u(40)):
                self._busy = True
                self.net.logout(lambda ok, data, err:
                                self._done(ok, data, err, "logout"))
        else:
            if imgui.button("登录" if self.mode == "login" else "注册",
                            u(160), u(36)):
                self.mode = "register" if self.mode == "login" else "login"
                self._msg = ""
            imgui.spacing()
            _, self._user = imgui.input_text("用户名", self._user, 64)
            _, self._pwd = imgui.input_text("密码", self._pwd, 64,
                                            flags=imgui.INPUT_TEXT_PASSWORD)
            if self.mode == "register":
                _, self._nick = imgui.input_text("昵称", self._nick, 64)
            disabled = self._busy or not (self._user.strip() and self._pwd)
            if disabled:
                imgui.push_style_var(imgui.STYLE_ALPHA, 0.5)
            label = "注册" if self.mode == "register" else "登录"
            if imgui.button(label, u(200), u(44)) and not disabled:
                self._busy = True
                self._msg = "请稍候…"
                self._msg_ok = True
                if self.mode == "register":
                    self.net.register(
                        self._user.strip(), self._pwd, self._nick.strip(),
                        lambda ok, data, err: self._done(ok, data, err, "register"))
                else:
                    self.net.login(
                        self._user.strip(), self._pwd,
                        lambda ok, data, err: self._done(ok, data, err, "login"))
            if disabled:
                imgui.pop_style_var()

        imgui.separator()
        if imgui.button("返回", u(160), u(40)):
            self._back()
        imgui.end()

    def _tint(self):
        return (0.4, 0.9, 0.5, 1.0) if self._msg_ok else (1.0, 0.5, 0.5, 1.0)

    @staticmethod
    def _demo_tint():
        return (0.85, 0.75, 0.35, 1.0)
