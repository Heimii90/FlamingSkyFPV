"""联网数据模型：纯 dataclass，无第三方依赖。

字段刻意保守——第一期只覆盖「异步榜单 + 赛事」，后续加实时同场竞速时
在 Submission 上扩展即可，不动已有字段。
"""
from dataclasses import dataclass, field
import time


@dataclass
class User:
    """账户用户。"""
    id: str = ""
    username: str = ""
    nickname: str = ""
    avatar_url: str = ""
    created_at: float = 0.0


@dataclass
class Tournament:
    """赛事。status: upcoming / ongoing / finished。"""
    id: str = ""
    name: str = ""
    track_id: str = ""          # 关联本地 track/ 标识；榜单成绩按此匹配
    track_name: str = ""
    laps: int = 3
    status: str = "upcoming"
    start_at: float = 0.0
    end_at: float = 0.0
    description: str = ""


@dataclass
class LeaderboardEntry:
    """榜单条目。"""
    rank: int = 0
    user_id: str = ""
    username: str = ""
    nickname: str = ""
    total_time: float = 0.0
    lap_times: list = field(default_factory=list)
    submitted_at: float = 0.0


@dataclass
class Submission:
    """一次完赛成绩上报载荷。

    由 FlightScreen 在 finish 事件构造，经 NetClient.submit_result 上传。
    anti-cheat 相关（r 字段）先留空占位，第二期接服务端校验时再启用。
    """
    tournament_id: str = ""
    track_id: str = ""
    track_name: str = ""
    total_time: float = 0.0
    lap_times: list = field(default_factory=list)
    drone_preset: str = ""
    client_version: str = "dev"
    submitted_at: float = field(default_factory=time.time)
    # 第二期反作弊预留：本地回放摘要 / 输入轨迹哈希，服务端可拒收
    replay_hash: str = ""

    def to_dict(self) -> dict:
        return {
            "tournament_id": self.tournament_id,
            "track_id": self.track_id,
            "track_name": self.track_name,
            "total_time": round(float(self.total_time), 6),
            "lap_times": [round(float(t), 6) for t in self.lap_times],
            "drone_preset": self.drone_preset,
            "client_version": self.client_version,
            "submitted_at": self.submitted_at,
            "replay_hash": self.replay_hash,
        }
