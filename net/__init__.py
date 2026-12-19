"""联网层：账户 / 赛事 / 成绩上报。

设计约束（与现有 VfcServer 一致）：
- 网络 I/O 全在后台线程，主线程每帧 drain() 取结果，绝不阻塞渲染帧；
- 对外一律异步：高层方法收 callback，结果回主线程后调用；
- 后端可替换：默认 MockProvider 离线跑通全流程，config/net.json 填
  base_url 即切 RestProvider（对接 BaaS / 自建服务器）；
- 只用标准库，不引入 requests，避免 PyInstaller 打包缺依赖。
"""
from .client import NetClient, AccountState

__all__ = ["NetClient", "AccountState"]
