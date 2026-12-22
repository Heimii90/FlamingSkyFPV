# -*- coding: utf-8 -*-
"""主界面：竞速无人机（设计文档第 6 节 · 苔原卡其主题）。

按定稿 HTML 预览（FlamingSkyFPV_UI_竞速主界面.html）用 ImGui draw_list 还原：
- 暖米底 + 同心圆 + 光晕的极简场景；
- 左侧 RACE THE SKY / 竞速无人机 / 开始飞行（主操作区唯一按钮）；
- 右上角预留登录入口（占位，无功能）与「功能菜单」入口；
- 功能菜单以卡片下拉收纳原版全部功能：赛道编辑、设置、无人机参数、
  遥控通道设置、退出——主界面保持简洁，功能不丢失；
- 底部 v1.2.0；
- 一架程序化绘制的竞速无人机，9 秒循环动画：
  由远及近飞入 → 圆心悬停 → 淡出 → 重新飞入。

所有颜色取自统一色板 theme；不依赖外部图片资源。"""

import math
import time

import imgui
import pygame

import theme
from .base import Screen

_CYCLE = 9.0          # 一轮动画时长（秒）
_TAU = math.tau


def _smoothstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _bezier(p0, p1, p2, p3, t):
    """三次贝塞尔插值，返回 (x, y)。"""
    mt = 1.0 - t
    a = mt * mt * mt
    b = 3.0 * mt * mt * t
    c = 3.0 * mt * t * t
    d = t * t * t
    return (a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
            a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1])


def _text_size(text, sc):
    """当前字体的真实文本宽高（display 像素），用于精确水平/垂直居中。"""
    try:
        w, h = imgui.calc_text_size(text)
        if w > 0 and h > 0:
            return float(w), float(h)
    except Exception:
        pass
    px = min(48.0, 24.0 * sc)
    return sum(px if ord(ch) > 127 else px * 0.55 for ch in text), px


def _text_w(text, sc):
    return _text_size(text, sc)[0]


def _centered_y(center_y, text_h):
    """按字体真实高度计算 add_text 的 y：ImGui 字形相对行顶有约 5%
    的 ascender 留白，扣除后视觉中心与容器中心重合。"""
    return center_y - text_h / 2 - text_h * 0.05


class MainMenuScreen(Screen):
    def enter(self, app):
        self.app = app
        self._t0 = None
        self._menu_open = False

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            if self._menu_open:
                self._menu_open = False   # 菜单打开时 ESC 先收起菜单
            else:
                pygame.event.post(pygame.event.Event(pygame.QUIT))

    # ------------------------------------------------------------------
    # 场景绘制辅助
    # ------------------------------------------------------------------
    @staticmethod
    def _flat(points):
        out = []
        for x, y in points:
            out.extend((x, y))
        return out

    def _draw_backdrop(self, dl, w, h, cx, cy, radius):
        """暖米底 + 纵向明暗带 + 场景光晕 + 同心圆。"""
        dl.add_rect_filled(0.0, 0.0, w, h, theme.u32("bg"))
        # 纵向明暗：越往下越深，模拟预览的线性渐变
        bands = 14
        for i in range(bands):
            y0 = h * i / bands
            y1 = h * (i + 1) / bands + 1.0
            dl.add_rect_filled(0.0, y0, w, y1,
                               theme.u32("bg_deep", 0.05 * (i / bands)))
        # 场景区光晕（预览的 radial-gradient）
        dl.add_circle_filled(cx, cy, radius * 1.30, theme.u32("accent", 0.055), 48)
        dl.add_circle_filled(cx, cy, radius * 0.90, theme.u32("accent_light", 0.055), 48)
        dl.add_circle_filled(w * 0.10, h * 0.92, radius * 0.85,
                             theme.u32("accent_green", 0.045), 48)
        # 极简同心圆（实线 / 苔绿虚线感交替）
        for i, (inset, name, a) in enumerate((
                (0.00, "accent", 0.10), (0.12, "accent_green", 0.14),
                (0.26, "accent", 0.14), (0.40, "accent_green", 0.16))):
            dl.add_circle(cx, cy, radius * (1.0 - inset),
                          theme.u32(name, a), 72, 1.0)

    def _draw_drone(self, dl, ox, oy, scl, ang, alpha, prop):
        """程序化绘制竞速无人机；局部坐标沿用预览 SVG 的 900x780 坐标系。

        ox/oy 为机体中心在屏幕上的落点，scl 为总缩放，ang 为机体倾斜
        （弧度），alpha 为动画透明度，prop 为螺旋桨旋转相位（弧度）。
        """
        ca, sa = math.cos(ang), math.sin(ang)

        def T(lx, ly):
            dx = (lx - 450.0) * scl
            dy = (ly - 390.0) * scl
            return (ox + dx * ca - dy * sa, oy + dx * sa + dy * ca)

        def poly(points, name, a=None, thickness=1.0):
            """凸多边形填充：pyimgui 无 add_convex_poly_filled，用 path 绘制。"""
            dl.path_clear()
            for x, y in points:
                sx, sy = T(x, y)
                dl.path_line_to(sx, sy)
            dl.path_fill_convex(theme.u32(name, alpha if a is None else a))

        def outline(points, name, a=None, thickness=1.0):
            pts = [T(x, y) for x, y in points]
            if pts:
                pts.append(pts[0])   # 首尾相接闭合
            dl.add_polyline(pts, theme.u32(name, alpha if a is None else a),
                            flags=imgui.DRAW_CLOSED, thickness=max(0.6, thickness * scl))

        def line(x1, y1, x2, y2, name, a=None, thickness=1.0):
            p1, p2 = T(x1, y1), T(x2, y2)
            dl.add_line(p1[0], p1[1], p2[0], p2[1],
                        theme.u32(name, alpha if a is None else a),
                        max(0.6, thickness * scl))

        def ellipse(cx, cy, rx, ry, name, a=None, thickness=1.0, filled=False, n=24):
            pts = [T(cx + rx * math.cos(_TAU * i / n),
                     cy + ry * math.sin(_TAU * i / n)) for i in range(n)]
            col = theme.u32(name, alpha if a is None else a)
            if filled:
                dl.path_clear()
                for sx, sy in pts:
                    dl.path_line_to(sx, sy)
                dl.path_fill_convex(col)
            else:
                dl.add_polyline(pts, col, flags=imgui.DRAW_CLOSED,
                                thickness=max(0.6, thickness * scl))

        def dot(cx, cy, r, name, a=None):
            x, y = T(cx, cy)
            dl.add_circle_filled(x, y, max(0.8, r * scl),
                                 theme.u32(name, alpha if a is None else a), 12)

        def arm(points, edge):
            """锥形机臂：凸四边形 + 描边。"""
            poly(points, "dr_arm")
            outline(points, edge, 1.8)

        def motor(mx, my):
            """电机总成：模糊桨盘 + 三叶旋转桨 + 立体电机 + LED。"""
            # 螺旋桨模糊盘（压扁椭圆）
            ellipse(mx, my, 98, 40, "dr_spine", 0.14, filled=True)
            ellipse(mx, my, 90, 36, "dr_spine", 0.22)
            # 三叶桨（等距压扁视角，随 prop 旋转）
            for k in range(3):
                a = prop + k * _TAU / 3.0
                c, s = math.cos(a), math.sin(a)
                blade = []
                for r, off in ((6, -5), (88, -3), (92, 0), (88, 3), (6, 5)):
                    lx = mx + r * c - off * s
                    ly = my + (r * s + off * c) * 0.42
                    blade.append((lx, ly))
                poly(blade, "dr_prop", 0.9)
            # 电机主体（梯形柱 + 散热槽 + 顶盖）
            poly([(mx - 26, my - 10), (mx + 26, my - 10),
                  (mx + 26, my + 16), (mx - 26, my + 16)], "dr_arm")
            outline([(mx - 26, my - 10), (mx + 26, my - 10),
                     (mx + 26, my + 16), (mx - 26, my + 16)], "dr_gold_dk", 1.4)
            for off in (-20, -12, 0, 12, 20):
                line(mx + off, my - 4, mx + off, my + 14,
                     "dr_carbon_dk", 0.6, 1.6)
            ellipse(mx, my, 26, 14, "dr_carbon", filled=True)
            ellipse(mx, my, 26, 14, "dr_gold", 2.6)
            ellipse(mx, my, 16, 9, "dr_carbon_dk", filled=True)
            ellipse(mx, my, 16, 9, "dr_spine", 2.0)
            ellipse(mx, my, 9, 5, "dr_gold_mid", filled=True)
            dot(mx, my - 1, 5, "dr_neon")

        # ===== 远侧机臂（上）=====
        arm([(434, 358), (466, 358), (458, 250), (442, 250)], "dr_gold_dk")
        line(443, 352, 443, 258, "dr_arm", 0.5)
        motor(450, 248)
        # ===== 左机臂 =====
        arm([(398, 378), (398, 402), (258, 396), (258, 384)], "dr_gold_dk")
        line(404, 384, 270, 390, "dr_arm", 0.45)
        motor(256, 388)
        # ===== 右机臂 =====
        arm([(502, 378), (502, 402), (642, 396), (642, 384)], "dr_gold_dk")
        line(496, 384, 630, 390, "dr_arm", 0.45)
        motor(644, 388)

        # ===== 机身侧面厚度（等距两面）=====
        poly([(520, 386), (450, 468), (450, 496), (520, 414)], "dr_carbon_dk")
        outline([(520, 386), (450, 468), (450, 496), (520, 414)], "dr_gold_dk", 1.4)
        poly([(450, 468), (380, 386), (380, 414), (450, 496)], "dr_carbon_dk")
        outline([(450, 468), (380, 386), (380, 414), (450, 496)], "dr_gold_dk", 1.4)
        for x in (392, 400, 408):
            line(x, 410 - (x - 392), x + 46, 456 - (x - 392), "dr_gold", 0.4)

        # ===== 机身顶面：楔形 + 左右分色 =====
        top = [(440, 316), (462, 316), (520, 386), (450, 468), (380, 386)]
        poly(top, "dr_carbon")
        outline(top, "dr_gold", 2.4)
        poly([(440, 316), (450, 322), (450, 462), (380, 386)], "dr_body_l", 0.92)
        poly([(462, 316), (450, 322), (450, 462), (520, 386)], "dr_body_r", 0.92)
        for x1, y1, x2, y2 in ((462, 334, 500, 374), (468, 348, 506, 388),
                               (474, 362, 512, 398)):
            line(x1, y1, x2, y2, "dr_arm", 0.28)
        line(451, 322, 451, 462, "dr_spine", 0.85, 2.4)

        # ===== 座舱盖 =====
        canopy = [(450, 348), (478, 386), (450, 424), (422, 386)]
        poly(canopy, "dr_canopy")
        outline(canopy, "dr_gold", 1.6)
        line(436, 378, 450, 356, "dr_canopy_hi", 0.55, 2.0)
        line(450, 356, 466, 380, "dr_canopy_hi", 0.55, 2.0)
        line(450, 350, 450, 420, "dr_spine", 0.35)
        for x1, x2 in ((432, 468), (430, 470), (428, 472)):
            line(x1, 330, x2, 330, "dr_gold", 0.5, 1.3)

        # ===== 电池包 =====
        poly([(404, 396), (436, 434), (436, 452), (404, 414)], "dr_carbon_dk")
        outline([(404, 396), (436, 434), (436, 452), (404, 414)], "dr_gold", 1.6)
        poly([(404, 396), (418, 388), (450, 426), (436, 434)], "dr_carbon")
        outline([(404, 396), (418, 388), (450, 426), (436, 434)], "dr_gold", 1.2)
        line(410, 402, 410, 420, "dr_spine", 0.85, 1.6)
        line(416, 408, 416, 426, "dr_spine", 0.85, 1.6)

        # ===== 天线 =====
        ant = [(480 + (578 - 480) * i / 12.0,
                400 + (330 - 400) * (i / 12.0) ** 1.6) for i in range(13)]
        ant_pts = [T(x, y) for x, y in ant]
        dl.add_polyline(ant_pts, theme.u32("dr_carbon_dk", alpha),
                        flags=imgui.DRAW_NONE, thickness=max(1.0, 5 * scl))
        dl.add_polyline(ant_pts, theme.u32("dr_arm", alpha),
                        flags=imgui.DRAW_NONE, thickness=max(0.6, 1.6 * scl))
        line(578, 330, 588, 306, "dr_arm", 3.0)
        dot(588, 306, 4, "dr_neon")

        # ===== 近侧机臂（下）=====
        arm([(434, 422), (466, 422), (458, 542), (442, 542)], "dr_gold_dk")
        line(443, 428, 443, 536, "dr_arm", 0.5)
        motor(450, 556)

        # ===== FPV 摄像头 =====
        poly([(430, 450), (470, 450), (464, 484), (436, 484)], "dr_carbon")
        outline([(430, 450), (470, 450), (464, 484), (436, 484)], "dr_gold", 2.0)
        line(436, 452, 436, 440, "dr_gold_dk", 2.0)
        line(464, 452, 464, 440, "dr_gold_dk", 2.0)
        poly([(438, 480), (462, 480), (466, 506), (434, 506)], "dr_carbon_dk")
        outline([(438, 480), (462, 480), (466, 506), (434, 506)], "dr_gold", 1.8)
        ellipse(450, 506, 16, 11, "dr_carbon_dk", filled=True)
        ellipse(450, 506, 16, 11, "dr_gold", 2.2)
        ellipse(450, 506, 10, 7, "dr_lens_ring", filled=True)
        ellipse(450, 506, 10, 7, "dr_spine", 1.8)
        dot(450, 506, 4, "dr_neon_bright")
        dot(446, 503, 1.6, "dr_canopy_hi")

        # ===== LED 氛围灯 =====
        dot(388, 390, 4, "dr_neon")
        dot(512, 390, 4, "dr_neon")
        dot(450, 252, 3.5, "dr_led_gold")
        dot(450, 568, 3.5, "dr_led_gold")

        # ===== 编号 07 =====
        nx, ny = T(450, 444)
        dl.add_text(nx - 9 * scl, ny - 9 * scl,
                    theme.u32("dr_num", alpha), "07")

    def _draw_fly_button(self, dl, x, y, bw, bh, hovered):
        """炫酷的「开始飞行」按钮：投影 + 卡其金渐变感 + 播放三角 + 箭头。"""
        r = 14.0
        off = -3.0 if hovered else 0.0
        # 投影
        dl.add_rect_filled(x + 4, y + 8, x + bw + 4, y + bh + 8,
                           theme.u32("text", 0.16), 18)
        # 外描边
        dl.add_rect_filled(x - 3, y - 3, x + bw + 3, y + bh + 3,
                           theme.u32("accent_light", 0.55), 18)
        # 主体（多层色块模拟渐变）
        dl.add_rect_filled(x, y + off, x + bw, y + bh + off,
                           theme.u32("accent", 1.0), r)
        dl.add_rect_filled(x, y + off, x + bw, y + (bh * 0.52) + off,
                           theme.u32("accent_light", 0.45), r)
        dl.add_rect_filled(x, y + (bh * 0.6) + off, x + bw, y + bh + off,
                           theme.u32("dr_gold_dk", 0.35), r)
        # 顶部高光
        dl.add_line(x + 16, y + 3 + off, x + bw - 16, y + 3 + off,
                    theme.u32("bg_lighter", 0.35), 1.5)
        # 播放三角
        px, py = x + 30, y + bh / 2 + off
        dl.add_triangle_filled(px, py - 9, px + 15, py, px, py + 9,
                               theme.u32("bg_lighter", 0.95))
        # 文字（按真实字高上下居中）
        label = "开始飞行"
        _, th = _text_size(label, 1.0)
        dl.add_text(x + 60, _centered_y(y + bh / 2, th) + off,
                    theme.u32("bg_lighter", 1.0), label)
        # 右箭头用几何线条绘制（字体缺少 → 字形会显示成 ?）
        ax, ay = x + bw - 36, y + bh / 2 + off
        acol = theme.u32("bg_lighter", 0.9)
        dl.add_line(ax - 8, ay, ax + 8, ay, acol, 2.0)
        dl.add_line(ax + 2, ay - 6, ax + 8, ay, acol, 2.0)
        dl.add_line(ax + 2, ay + 6, ax + 8, ay, acol, 2.0)

    def _draw_login(self, dl, x, y, bw, bh, hovered, sc=1.0):
        """右上角预留登录入口（占位）；文字精确居中，图标置于文字左侧。"""
        col = theme.u32("accent", 1.0) if hovered else theme.u32("text_soft", 1.0)
        fill = theme.u32("bg_lighter", 1.0) if hovered else theme.u32("bg_light", 0.72)
        dl.add_rect_filled(x, y, x + bw, y + bh, fill, bh / 2)
        dl.add_rect(x, y, x + bw, y + bh, col, bh / 2, 0, 1.0)
        label = "登录"
        tw, th = _text_size(label, sc)
        tx = x + bw / 2 - tw / 2
        ty = _centered_y(y + bh / 2, th)
        # 人形图标（头圆 + 肩部半圆），贴文字左侧
        ix, iy = tx - 16 * sc, y + bh / 2
        dl.add_circle(ix, iy - 4 * sc, 3.2 * sc, col, 12, 1.4)
        shoulder = [(ix + 5.0 * sc * math.cos(_TAU * i / 16.0),
                     iy + 5 * sc + 5.0 * sc * math.sin(_TAU * i / 16.0))
                    for i in range(9)]   # 下半圆
        dl.add_polyline(shoulder, col, flags=imgui.DRAW_NONE, thickness=1.4)
        dl.add_text(tx, ty, col, label)

    def _draw_menu_toggle(self, dl, x, y, bw, bh, hovered, opened, sc=1.0):
        """右上角「功能菜单」入口（收纳原版全部功能，主界面仍只突出开始飞行）。"""
        fill = theme.u32("bg_lighter", 1.0) if (hovered or opened) \
            else theme.u32("bg_light", 0.72)
        border = theme.u32("accent", 1.0) if opened \
            else theme.u32("accent_light", 0.9) if hovered \
            else theme.u32("line", 0.95)
        dl.add_rect_filled(x, y, x + bw, y + bh, fill, bh / 2)
        dl.add_rect(x, y, x + bw, y + bh, border, bh / 2, 0, 1.2)
        label = "功能菜单"
        tw, th = _text_size(label, sc)
        tx = x + bw / 2 - tw / 2
        ty = _centered_y(y + bh / 2, th)
        # 三横线图标（避免依赖字体中的特殊符号），贴文字左侧
        ix, iy = tx - 20 * sc, y + bh / 2
        for off in (-5.0, 0.0, 5.0):
            dl.add_line(ix, iy + off * sc, ix + 12 * sc, iy + off * sc,
                        border, 1.6)
        dl.add_text(tx, ty, theme.u32("text"), label)

    def _draw_menu_popup(self, dl, x, y, pw, row_h, sc):
        """卡片式功能下拉：赛道编辑 / 设置 / 无人机参数 / 遥控通道设置 / 退出。"""
        items = (
            ("赛道编辑",     "editor"),
            ("设置",         "settings"),
            ("无人机参数",   "drone"),
            ("遥控通道设置", "rc"),
            ("退出",         "quit"),
        )
        pad = 10 * sc
        ph = pad * 2 + len(items) * (row_h + 4 * sc)
        # 投影 + 卡片主体 + 描边
        dl.add_rect_filled(x + 4, y + 6, x + pw + 4, y + ph + 6,
                           theme.u32("text", 0.14), 14 * sc)
        dl.add_rect_filled(x, y, x + pw, y + ph, theme.u32("bg_lighter"), 14 * sc)
        dl.add_rect(x, y, x + pw, y + ph, theme.u32("line"), 14 * sc, 0, 1.2)
        # 顶部金绿双色细线，呼应主界面分隔线
        dl.add_rect_filled(x + 16 * sc, y + 2 * sc,
                           x + 16 * sc + 28 * sc, y + 5 * sc, theme.u32("accent"))
        dl.add_rect_filled(x + 16 * sc + 28 * sc, y + 2 * sc,
                           x + 16 * sc + 56 * sc, y + 5 * sc,
                           theme.u32("accent_green"))

        for i, (label, action) in enumerate(items):
            ry = y + pad + i * (row_h + 4 * sc)
            imgui.set_cursor_pos((x + pad, ry))
            clicked = imgui.invisible_button(f"##menu_{action}", pw - pad * 2, row_h)
            hovered = imgui.is_item_hovered()
            if hovered:
                dl.add_rect_filled(x + pad, ry, x + pw - pad, ry + row_h,
                                   theme.u32("bg_deep"), 8 * sc)
                dl.add_rect_filled(x + pad, ry + 6 * sc,
                                   x + pad + 3 * sc, ry + row_h - 6 * sc,
                                   theme.u32("accent_green"), 1.5 * sc)
            txt_col = theme.u32("danger" if action == "quit" else
                                "accent" if hovered else "text")
            # 文字在行/选中框内水平、垂直居中（高亮行左侧保留绿色细条）
            tw, th = _text_size(label, sc)
            tx = x + pw / 2 - tw / 2
            ty = _centered_y(ry + row_h / 2, th)
            dl.add_text(tx, ty, txt_col, label)
            if clicked:
                self._menu_open = False
                if action == "editor":
                    from .editor_project_select import EditorSelectScreen
                    self.app.switch(EditorSelectScreen())
                elif action == "settings":
                    from .settings import SettingsScreen
                    self.app.switch(SettingsScreen())
                elif action == "drone":
                    from .drone_params import DroneParamsScreen
                    self.app.switch(DroneParamsScreen())
                elif action == "rc":
                    from .rc_setup import RCSetupScreen
                    self.app.switch(RCSetupScreen())
                elif action == "quit":
                    pygame.event.post(pygame.event.Event(pygame.QUIT))
        return ph

    # ------------------------------------------------------------------
    # 主绘制
    # ------------------------------------------------------------------
    def render_ui(self):
        io = imgui.get_io()
        w, h = io.display_size
        now = time.perf_counter()
        if self._t0 is None:
            self._t0 = now
        phase = ((now - self._t0) % _CYCLE) / _CYCLE

        imgui.set_next_window_position(0, 0)
        imgui.set_next_window_size(w, h)
        flags = (imgui.WINDOW_NO_TITLE_BAR | imgui.WINDOW_NO_RESIZE |
                 imgui.WINDOW_NO_MOVE | imgui.WINDOW_NO_BRING_TO_FRONT_ON_FOCUS |
                 imgui.WINDOW_NO_BACKGROUND)
        imgui.begin("##main", flags=flags)
        dl = imgui.get_window_draw_list()

        sc = max(0.6, min(w / 1280.0, h / 720.0))
        cx, cy = w * 0.66, h * 0.50
        radius = min(w, h) * 0.42

        # 背景
        self._draw_backdrop(dl, w, h, cx, cy, radius)

        # 无人机动画：飞入 → 悬停 → 淡出
        if phase < 0.55:
            ft = _smoothstep(phase / 0.55)
            ox, oy = _bezier((cx + 480 * sc, cy - 260 * sc),
                             (cx + 260 * sc, cy - 220 * sc),
                             (cx - 160 * sc, cy + 20 * sc),
                             (cx, cy), ft)
            scl = (0.16 + 0.74 * ft) * sc * 1.4
            ang = math.radians(-6.0 + 6.0 * ft)
        else:
            ox, oy = cx, cy + math.sin(now * _TAU / 3.2) * 9 * sc
            scl = 0.9 * sc * 1.4
            ang = 0.0
        if phase < 0.12:
            alpha = phase / 0.12
        elif phase < 0.88:
            alpha = 1.0
        else:
            alpha = (1.0 - phase) / 0.12
        prop = now * _TAU * 2.5
        self._draw_drone(dl, ox, oy, scl, ang, alpha, prop)

        # 左侧内容
        lx = w * 0.08
        ly = h * 0.33
        imgui.set_window_font_scale(2.4)
        imgui.set_cursor_pos((lx, ly))
        imgui.text_colored("RACE ", *theme.rgba("text"))
        imgui.same_line(spacing=0.0)
        imgui.text_colored("THE", *theme.rgba("accent"))
        imgui.same_line(spacing=0.0)
        imgui.text_colored(" SKY", *theme.rgba("text"))
        imgui.set_window_font_scale(1.0)

        imgui.set_cursor_pos((lx + 2, ly + 78 * sc))
        imgui.text_colored("竞速无人机", *theme.rgba("accent_green"))

        # 分隔线
        dy = ly + 124 * sc
        dl.add_rect_filled(lx, dy, lx + 38 * sc, dy + 3 * sc, theme.u32("accent"))
        dl.add_rect_filled(lx + 38 * sc, dy, lx + 76 * sc, dy + 3 * sc,
                           theme.u32("accent_green"))

        # 开始飞行（唯一按钮）
        bx, by = lx, dy + 44 * sc
        bw, bh = 260 * sc, 64 * sc
        imgui.set_cursor_pos((bx, by))
        clicked = imgui.invisible_button("##fly", bw, bh)
        hovered = imgui.is_item_hovered()
        self._draw_fly_button(dl, bx, by, bw, bh, hovered)
        if clicked:
            from .flight import FlightScreen   # 延迟导入避免循环依赖
            self.app.switch(FlightScreen())

        # 右上角登录（预留入口）
        lw, lh = 110 * sc, 38 * sc
        lgx, lgy = w - lw - 46 * sc, 26 * sc
        imgui.set_cursor_pos((lgx, lgy))
        login_clicked = imgui.invisible_button("##login", lw, lh)
        login_hovered = imgui.is_item_hovered()
        self._draw_login(dl, lgx, lgy, lw, lh, login_hovered, sc)
        # 预留：login_clicked 将来接入账号系统

        # 右上角功能菜单：主界面保持简洁，原版功能入口全部收纳于此
        mw, mh = 160 * sc, 38 * sc
        mgx, mgy = w - mw - 46 * sc, lgy + lh + 10 * sc
        imgui.set_cursor_pos((mgx, mgy))
        menu_clicked = imgui.invisible_button("##menu_toggle", mw, mh)
        menu_hovered = imgui.is_item_hovered()
        if menu_clicked:
            self._menu_open = not self._menu_open
        self._draw_menu_toggle(dl, mgx, mgy, mw, mh, menu_hovered,
                               self._menu_open, sc)
        if self._menu_open:
            # 关闭判定用坐标而非全屏 invisible_button：ImGui 同帧内先命中的
            # HoveredId 会阻止后续 item 获得 hover，全屏关闭层会吃掉菜单项点击
            pw = 232 * sc
            row_h = 44 * sc
            px = w - pw - 46 * sc
            py = mgy + mh + 10 * sc
            ph = 20 * sc + 5 * (row_h + 4 * sc)
            mp = io.mouse_pos
            mx, my = mp[0], mp[1]
            in_card = px <= mx <= px + pw and py <= my <= py + ph
            in_toggle = mgx <= mx <= mgx + mw and mgy <= my <= mgy + mh
            if imgui.is_mouse_clicked(0) and not in_card and not in_toggle:
                self._menu_open = False
            if self._menu_open:
                self._draw_menu_popup(dl, px, py, pw, row_h, sc)

        # 底部版本号
        dl.add_text(46 * sc, h - 34 * sc, theme.u32("text_dim"), "v1.2.0")

        imgui.end()
