"""
FPV War — 平台管理器（Python 等价实现）

职责：
  - 多平台注册/查询（平台 ID 全局唯一）
  - 统一帧推进 tick_all
  - 基于观察点距离的分级保真度调度 update_fidelity_scheduling：
      * 距离 > 3000m        → 降至 L0 与 L1 之间（上限 L1）
      * 1000m ≤ 距离 ≤ 3000m → 上限 L2
      * 距离 < 1000m        → 保持当前保真度
    调度为"只降不升"：以当前保真度与距离上限取较低者。
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from .FpvPlatformTypes import EPlatformFidelity
from .platform_base import FpvPlatformBase, Vec3

# 距离阈值（米）
FAR_DISTANCE_M: float = 3000.0
MID_DISTANCE_M: float = 1000.0


def _distance3(a: Vec3, b: Vec3) -> float:
    """两点三维距离"""
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


class FpvPlatformManager:
    """多平台管理器：注册、查询、统一 tick 与保真度调度"""

    def __init__(self, observer_position: Vec3 = (0.0, 0.0, 0.0)):
        self._platforms: Dict[str, FpvPlatformBase] = {}
        self._observer_position: Vec3 = tuple(float(c) for c in observer_position)

    # ------------------------------------------------------------------
    # 注册与查询
    # ------------------------------------------------------------------

    def register_platform(self, platform: FpvPlatformBase) -> None:
        """注册平台（ID 重复时抛 ValueError 'already registered'）"""
        pid = platform.platform_id
        if pid in self._platforms:
            raise ValueError(f"Platform '{pid}' already registered")
        self._platforms[pid] = platform

    def unregister_platform(self, platform_id: str) -> bool:
        """注销平台，返回是否存在"""
        return self._platforms.pop(platform_id, None) is not None

    def get_platform(self, platform_id: str) -> Optional[FpvPlatformBase]:
        """按 ID 查询平台（不存在返回 None）"""
        return self._platforms.get(platform_id)

    def get_platform_count(self) -> int:
        return len(self._platforms)

    def get_all_platforms(self) -> List[FpvPlatformBase]:
        return list(self._platforms.values())

    def get_platform_ids(self) -> List[str]:
        return list(self._platforms.keys())

    # ------------------------------------------------------------------
    # 观察点与保真度调度
    # ------------------------------------------------------------------

    def set_observer(self, position: Vec3) -> None:
        """设置保真度调度观察点（通常为主控摄像机/操作员位置）"""
        self._observer_position = tuple(float(c) for c in position)

    def get_observer(self) -> Vec3:
        return self._observer_position

    def get_fidelity_cap_for_distance(self, distance_m: float) -> EPlatformFidelity:
        """给定距离返回保真度上限"""
        if distance_m > FAR_DISTANCE_M:
            return EPlatformFidelity.L1
        if distance_m >= MID_DISTANCE_M:
            return EPlatformFidelity.L2
        return EPlatformFidelity.L3  # 近处：上限即最高级，等效保持原级

    def update_fidelity_scheduling(self) -> Dict[str, EPlatformFidelity]:
        """按平台到观察点距离自动降级保真度（只降不升），返回调整后的平台保真度"""
        changed: Dict[str, EPlatformFidelity] = {}
        for platform in self._platforms.values():
            pos = platform.get_motion_state().Location
            dist = _distance3(pos, self._observer_position)
            cap = self.get_fidelity_cap_for_distance(dist)
            current = platform.get_fidelity()
            # 取等级数值较低者作为新保真度
            if current.value > cap.value:
                platform.set_fidelity(EPlatformFidelity(cap.value))
            changed[platform.platform_id] = platform.get_fidelity()
        return changed

    # ------------------------------------------------------------------
    # 统一帧推进
    # ------------------------------------------------------------------

    def tick_all(self, dt: float) -> None:
        """推进所有平台的运动帧（各平台完全独立）"""
        for platform in self._platforms.values():
            platform.platform_tick(dt)

    def advance_all_sop(self, dt: float) -> None:
        """推进所有平台的 SOP（各平台独立计时）"""
        for platform in self._platforms.values():
            platform.advance_sop(dt)
