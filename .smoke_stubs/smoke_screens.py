"""冒烟：在真实 GUI 环境（pygame+imgui+OpenGL）里渲染账户页 / 赛事页。

原理：patch App.switch，把 run() 启动时的 MainMenuScreen 替换为指定页面，
然后跑 N 帧。这样两个新 Screen 的 render_ui 会被真实 imgui 调用，能暴露
逻辑层桩测试发现不了的真实渲染问题（如 imgui API 用错、flags 非法等）。

用法：
    PYTHONPATH=.smoke_stubs python .smoke_stubs/smoke_screens.py account
    PYTHONPATH=.smoke_stubs python .smoke_stubs/smoke_screens.py tournament
"""
import os
import sys

from app import App


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "account"
    frames = int(os.environ.get("SMOKE_FRAMES", "5"))

    original_switch = App.switch
    patched = {"done": False}

    def switch_and_inject(self, screen):
        original_switch(self, screen)
        # run() 首次切主菜单时，替换成目标页面
        if not patched["done"] and type(screen).__name__ == "MainMenuScreen":
            patched["done"] = True
            if target == "account":
                from screens.account import AccountScreen
                original_switch(self, AccountScreen())
            elif target == "tournament":
                from screens.tournament import TournamentScreen
                original_switch(self, TournamentScreen())

    App.switch = switch_and_inject

    app = App()
    try:
        app.run(max_frames=frames)
    finally:
        app.save_all()
        app.msp_server.stop()
        app.net.shutdown()
    print("SMOKE SCREEN OK: %s (%d frames)" % (target, frames))


if __name__ == "__main__":
    main()
