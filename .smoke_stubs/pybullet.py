"""冒烟测试专用 pybullet 桩。

用途：Windows 上 pybullet 无预编译 wheel，需 MSVC 编译。但 --frames N 冒烟
只跑主菜单前 N 帧，不实例化 FlightWorld，不会真正调用物理引擎。此桩只满足
模块导入所需的常量；任何函数被真实调用都会抛错，从而暴露"冒烟路径进入飞行页"
这类预期外情况。

通过 PYTHONPATH 注入，不修改项目源码：
    PYTHONPATH=.smoke_stubs python main.py --frames 3
"""

# physics/world.py 模块级常量读取（class 外部仅这些）
DIRECT = 1
GEOM_BOX = 2
GEOM_MESH = 3
GEOM_PLANE = 4
JOINT_FIXED = 5
WORLD_FRAME = 1
sim_enabled = False  # physics/drone.py 读取


def __getattr__(name):
    raise RuntimeError(
        "pybullet 桩：函数 %s 被调用了——冒烟测试不应进入物理仿真路径。"
        "若你有意测试飞行页，需要在本机编译真正的 pybullet。" % name)
