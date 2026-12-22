# -*- coding: utf-8 -*-
"""统一主题色板 —— 苔原卡其 Tundra Khaki（浅色版）。

设计目标
--------
1. 集中定义全程序配色，替换散落在 screens/ 与 app.py 里的硬编码 RGBA。
2. 用 #RRGGBB 定义颜色，同时导出 ImGui 需要的 0..1 浮点 RGBA 元组，
   便于与 HTML 界面预览（苔原卡其配色）保持同一套色值。
3. 提供三类接口：
   - rgba(name, alpha=None)  取色板 RGBA 元组（供 push_style_color 等）
   - u32(name, alpha=None)   取 imgui.get_color_u32_rgba(...) 值（供 draw_list）
   - apply()/apply_style()   把色板整体写入 ImGui 样式（colors[]）

说明
----
- ImGui 约定颜色分量为 0..1 浮点，本模块所有元组均为 (r, g, b, a)。
- 3D 飞行画面之上的半透明黑遮罩（app.py 里 COLOR_WINDOW_BACKGROUND 的
  0,0,0,0.5）属于视口叠加效果，不是主题色，保留原样不纳入色板。
- 本模块导入时不需要 imgui（延迟导入），方便独立校验色值。

用法示例
--------
    import theme
    # 画列表颜色：
    dl.add_rect(..., theme.u32("accent"))
    # 文字颜色（pyimgui 的 text_colored 接受 text + 分离的 r,g,b,a）：
    imgui.text_colored("就绪", *theme.rgba("accent_green"))
    # 启动时整体应用一次（创建 imgui 上下文之后）：
    theme.apply()
"""

from __future__ import annotations

import re

__all__ = [
    "hex_to_rgba", "PALETTE_HEX", "PALETTE", "VIEWPORT_RGBA", "DRONE_RGBA",
    "rgba", "u32", "apply", "apply_style", "apply_metrics",
]

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")


def hex_to_rgba(hex_color, alpha=1.0):
    """把 #RRGGBB / #RGB 转成 ImGui 用的 0..1 浮点 RGBA 四元组。

    alpha 为 0..1；非法 hex 抛 ValueError（尽早暴露色值笔误）。
    """
    m = _HEX_RE.match((hex_color or "").strip())
    if not m:
        raise ValueError("bad hex color: %r" % (hex_color,))
    h = m.group(1)
    if len(h) == 3:                       # #RGB -> #RRGGBB
        h = "".join(ch * 2 for ch in h)
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return (round(r, 4), round(g, 4), round(b, 4), float(alpha))


# ---------------------------------------------------------------------------
# 色板定义（苔原卡其 · 浅色版）—— 与 HTML 预览同一套色值
# ---------------------------------------------------------------------------
PALETTE_HEX = {
    # 背景层：暖米 -> 浅奶油
    "bg":            "#f7f0df",   # 主背景（暖米）
    "bg_light":      "#fdfaf0",   # 卡片 / 面板层
    "bg_lighter":    "#fffdf6",   # 最亮层（悬停 / 激活）
    "bg_deep":       "#efe5cf",   # 深米（分组 / 页脚）
    # 边框
    "line":          "#d9c9a6",   # 主边框
    "line_soft":     "#e7dcc2",   # 弱边框 / 网格线
    # 强调
    "accent":        "#8a6528",   # 浓卡其金（主强调）
    "accent_green":  "#5f8322",   # 鲜明苔绿（次强调 / 成功）
    "accent_light":  "#b8934f",   # 浅卡其（悬停 / 次要高亮）
    # 文字
    "text":          "#302b1c",   # 主文字（深墨）
    "text_soft":     "#615c40",   # 次文字
    "text_dim":      "#918765",   # 弱文字 / 禁用
    # 状态（浅底上需足够深，保证可读）
    "success":       "#5f8322",   # 成功 = 苔绿
    "warning":       "#b8934f",   # 警告 = 浅卡其
    "danger":        "#b4462f",   # 危险 = 砖红
    "info":          "#3f7c8c",   # 信息 = 钢青
}

# 预计算 RGBA（默认不透明）
PALETTE = {name: hex_to_rgba(hx) for name, hx in PALETTE_HEX.items()}


# ---------------------------------------------------------------------------
# 视口/功能色 —— 语义固定，保持原值，仅集中管理（不使用苔原卡其色值）
# ---------------------------------------------------------------------------
# 这些颜色属于 3D 视口叠加、调试编辑器、遥控器通道图与飞行 OSD 等，语义固定
# （如三轴 gizmo 必须红/绿/蓝、选中黄、警示红），不属于 UI 主题，改色会破坏
# 可读性。这里把原先散落在各 screens 里的硬编码值统一收拢，继续通过
# rgba()/u32() 取用，做到「颜色集中定义、无散落硬编码」。
VIEWPORT_RGBA = {
    # 轨道编辑器 / 检查点
    "vp_handle":      (0.35, 0.95, 0.50, 1.0),   # 创建手柄标记（绿）
    "vp_selected":    (1.00, 0.90, 0.20, 1.0),   # 选中检查点（黄）
    "vp_checkpoint":  (0.20, 0.90, 0.90, 0.9),   # 未选检查点 / 箭头（青）
    "vp_missing":     (0.80, 0.30, 0.30, 0.8),   # 缺失资产线框（红）
    "vp_obb_sel":     (1.00, 0.75, 0.10, 1.0),   # 选中 OBB 线框（橙黄）
    "vp_boxsel":      (0.30, 0.80, 1.00, 0.6),   # 框选矩形（蓝）
    # 三轴 gizmo（语义固定：x 红 / y 绿 / z 蓝）
    "vp_axis_x":      (1.00, 0.30, 0.30, 1.0),
    "vp_axis_y":      (0.40, 1.00, 0.40, 1.0),
    "vp_axis_z":      (0.35, 0.55, 1.00, 1.0),
    # 遥控器通道演示图
    "vp_rc_border":   (0.85, 0.85, 0.85, 0.55),
    "vp_rc_cross":    (1.00, 1.00, 1.00, 0.12),
    "vp_rc_idle":     (0.55, 0.55, 0.55, 1.0),
    "vp_rc_active":   (1.00, 0.62, 0.15, 1.0),
    "vp_rc_label":    (0.90, 0.90, 0.90, 0.8),
    # 飞行 OSD / 标记
    "vp_osd":         (1.00, 1.00, 1.00, 1.0),   # OSD 字形白色调制
    "vp_dq_bar":      (0.85, 0.10, 0.10, 0.55),  # 断连警告红条
    "vp_dq_text":     (1.00, 1.00, 1.00, 0.95),
    "vp_marker_ok":   (0.20, 1.00, 0.30, 0.95),  # 定位 OK 绿圈
    "vp_marker_bad":  (1.00, 0.25, 0.20, 0.95),  # 定位异常红叉
}

# ---------------------------------------------------------------------------
# 无人机材质色 —— 竞速主界面程序化绘制的机身/桨叶/镜头等材质色
# ---------------------------------------------------------------------------
# 这些是 SVG 插画落地为 ImGui draw_list 时的材质色（碳纤维、涂装、玻璃罩、镜头、
# LED 等），与 UI 主题色分开管理。色值取自定稿 HTML 预览的渐变/填充定义。
DRONE_RGBA = {
    "dr_carbon":    (0.16, 0.16, 0.12, 1.0),   # 碳纤维亮 #2b2c22
    "dr_carbon_dk": (0.08, 0.09, 0.06, 1.0),   # 碳纤维暗 #15160f
    "dr_arm":       (0.25, 0.26, 0.20, 1.0),   # 机臂 #404134
    "dr_gold":      (0.84, 0.70, 0.41, 1.0),   # 卡其金高光 #d6b169
    "dr_gold_mid":  (0.67, 0.51, 0.23, 1.0),   # 卡其金中 #ab813b
    "dr_gold_dk":   (0.44, 0.31, 0.11, 1.0),   # 卡其金暗 #6f4f1c
    "dr_body_l":    (0.80, 0.66, 0.37, 1.0),   # 机身左涂装 #cda85f
    "dr_body_r":    (0.23, 0.24, 0.18, 1.0),   # 机身右涂装 #3a3b2e
    "dr_spine":     (0.37, 0.52, 0.13, 1.0),   # 苔绿中脊 #5f8322
    "dr_canopy":    (0.17, 0.24, 0.09, 1.0),   # 座舱盖深绿 #2b3d16
    "dr_canopy_hi": (0.72, 0.85, 0.54, 1.0),   # 座舱盖高光 #b8d98a
    "dr_prop":      (0.18, 0.19, 0.14, 1.0),   # 桨叶 #2f3025
    "dr_neon":      (0.66, 0.81, 0.34, 1.0),   # LED 亮绿 #a8ce56
    "dr_neon_bright": (0.79, 0.91, 0.45, 1.0), # LED 高亮 #c9e872
    "dr_led_gold":  (0.84, 0.70, 0.41, 1.0),   # LED 金 #d6b169
    "dr_lens_ring": (0.17, 0.24, 0.09, 1.0),   # 镜头镀膜 #2b3d16
    "dr_num":       (0.91, 0.78, 0.53, 1.0),   # 编号 07 #e8c887
}

# 合并到 PALETTE，使 rgba()/u32() 对视口色同样可用。
# 视口色按定义即带 alpha，调用时若不传 alpha 则保留原值。
for _name, _rgba in VIEWPORT_RGBA.items():
    PALETTE[_name] = _rgba
for _name, _rgba in DRONE_RGBA.items():
    PALETTE[_name] = _rgba


def rgba(name, alpha=None):
    """取色板 RGBA 元组。name 必须是 PALETTE 里的键；alpha 可覆盖默认不透明度。"""
    try:
        base = PALETTE[name]
    except KeyError:
        raise KeyError("unknown theme color: %r (available: %s)"
                       % (name, ", ".join(sorted(PALETTE))))
    if alpha is None:
        return base
    return (base[0], base[1], base[2], float(alpha))


def u32(name, alpha=None):
    """取 imgui.get_color_u32_rgba(...) 的 u32 颜色，供 draw_list 使用。"""
    import imgui
    r, g, b, a = rgba(name, alpha)
    return imgui.get_color_u32_rgba(r, g, b, a)


# ---------------------------------------------------------------------------
# ImGui 整体样式映射：色板语义名 -> ImGui 颜色索引
# 用 getattr 取常量，兼容不同 pyimgui 版本（缺失的常量跳过）
# ---------------------------------------------------------------------------
_COLOR_BINDINGS = (
    ("COLOR_TEXT",                    "text",          None),
    ("COLOR_TEXT_DISABLED",           "text_dim",      None),
    ("COLOR_WINDOW_BACKGROUND",       "bg",            None),
    ("COLOR_CHILD_BACKGROUND",        "bg_light",      None),
    ("COLOR_POPUP_BACKGROUND",        "bg_light",      None),
    ("COLOR_BORDER",                  "line",          None),
    ("COLOR_FRAME_BACKGROUND",        "bg_light",      None),
    ("COLOR_FRAME_BACKGROUND_HOVERED","bg_lighter",    None),
    ("COLOR_FRAME_BACKGROUND_ACTIVE", "accent_light",  0.35),
    ("COLOR_TITLE_BACKGROUND",        "bg_light",      None),
    ("COLOR_TITLE_BACKGROUND_ACTIVE", "bg_lighter",    None),
    ("COLOR_MENU_BAR_BACKGROUND",     "bg_light",      None),
    ("COLOR_SCROLLBAR_BACKGROUND",    "bg",            None),
    ("COLOR_GRAB",                    "accent",        0.70),
    ("COLOR_GRAB_HOVERED",            "accent",        0.90),
    ("COLOR_GRAB_ACTIVE",             "accent_green",  0.90),
    ("COLOR_CHECK_MARK",              "accent_green",  None),
    ("COLOR_SLIDER_GRAB",             "accent",        0.70),
    # 按钮底色用浅奶油配深墨字（pyimgui 2.0 无 COLOR_BUTTON_TEXT，深金底深字
    # 对比度不足）；需要强强调的主按钮在各界面临时 push COLOR_TEXT 为亮色。
    ("COLOR_BUTTON",                  "bg_lighter",    None),
    ("COLOR_BUTTON_HOVERED",          "bg_deep",       None),
    ("COLOR_BUTTON_ACTIVE",           "accent_light",  0.45),
    ("COLOR_TEXT_SELECTED_BACKGROUND","accent",        0.30),
    ("COLOR_HEADER",                  "bg_deep",       None),
    ("COLOR_HEADER_ACTIVE",           "bg_light",      None),
    ("COLOR_HEADER_HOVERED",          "accent_light",  0.35),
    ("COLOR_TABLE_HEADER_BACKGROUND", "bg_deep",       None),
    ("COLOR_TABLE_ROW_BACKGROUND_ALT","bg_light",      0.60),
    ("COLOR_SCROLLBAR_GRAB",          "accent",        0.45),
    ("COLOR_SCROLLBAR_GRAB_HOVERED",  "accent",        0.70),
    ("COLOR_SCROLLBAR_GRAB_ACTIVE",   "accent",        0.90),
    ("COLOR_MODAL_WINDOW_DIM_BACKGROUND", "text",      0.42),
    ("COLOR_SEPARATOR",               "line",          None),
    ("COLOR_SEPARATOR_HOVERED",       "accent",        None),
    ("COLOR_PLOT_LINES",              "accent",        None),
    ("COLOR_PLOT_LINES_HOVERED",      "accent_green",  None),
    ("COLOR_TABLE_HEADER_BG",         "bg_light",      None),
    ("COLOR_TAB",                     "bg_light",      None),
    ("COLOR_TAB_ACTIVE",              "bg_lighter",    None),
    ("COLOR_TAB_HOVERED",             "accent_light",  0.50),
    ("COLOR_INPUTS_TEXT",             "text",          None),
)


# ---------------------------------------------------------------------------
# 全局控件度量 —— 圆角、边框与留白
# ---------------------------------------------------------------------------
# ImGui 默认全为直角、贴边、无描边，仅换色会让内部界面显得生硬。这里统一
# 定义一套柔和的卡片/控件度量，由 app._capture_base_style() 捕获后随 UI 缩放
# 等比放大，避免每帧 _apply_ui_style_scale() 把度量重置回 ImGui 默认值。
_METRICS = {
    "window_rounding":    12.0,
    "child_rounding":     10.0,
    "frame_rounding":      8.0,
    "popup_rounding":     14.0,
    "scrollbar_rounding":  8.0,
    "grab_rounding":       6.0,
    "tab_rounding":        8.0,
    "window_border_size":  1.0,
    "child_border_size":   1.0,
    "popup_border_size":   1.0,
    "frame_border_size":   1.0,
    "window_padding":     (18.0, 16.0),
    "frame_padding":      (10.0, 7.0),
    "item_spacing":       (10.0, 7.0),
    "item_inner_spacing":  (6.0, 5.0),
    "scrollbar_size":     11.0,
    "indent_spacing":     22.0,
}


def apply_metrics(style):
    """把圆角/边框/留白度量写入 ImGui style，返回实际写入项数。"""
    applied = 0
    for name, val in _METRICS.items():
        if hasattr(style, name):
            setattr(style, name, val)
            applied += 1
    return applied


def apply_style(style):
    """把色板与控件度量写入给定的 ImGui style（context 创建后调用一次）。

    pyimgui 的 style.colors[idx] 接受 (r,g,b,a) 元组；个别版本需要 ImVec4，
    失败时逐个回退，保证兼容性。
    """
    import imgui
    applied = 0
    for const_name, color_name, alpha in _COLOR_BINDINGS:
        idx = getattr(imgui, const_name, None)
        if idx is None:
            continue
        val = rgba(color_name, alpha)
        try:
            style.colors[idx] = val
        except (TypeError, ValueError):
            style.colors[idx] = imgui.ImVec4(*val)
        applied += 1
    apply_metrics(style)
    return applied


def apply():
    """把色板应用到当前 ImGui 上下文的样式。返回实际写入的颜色项数。"""
    import imgui
    return apply_style(imgui.get_style())


if __name__ == "__main__":
    print("Tundra Khaki (light) palette:")
    for name, hx in PALETTE_HEX.items():
        print("  %-14s %-8s %s" % (name, hx, PALETTE[name]))
