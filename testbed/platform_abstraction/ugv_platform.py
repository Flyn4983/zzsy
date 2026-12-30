"""
FPV War — 轮式/履带无人车平台（UGV）

速度/转向语义简化模型：
  - 地面约束：高度恒定（缺省贴合地面 0m）
  - 限速：最大速度由配置给出（轮式 8 m/s、履带 5 m/s）
  - 转向：偏航角以有限角速度（max_yaw_rate_dps）平滑逼近运动方向

仅覆写基类钩子即可接入，演示"新装备只改配置不改代码"。
"""

from __future__ import annotations

import math
from typing import Optional

from .FpvPlatformTypes import EUnmannedPlatformType
from .platform_base import FpvPlatformBase, Vec3


class UGVPlatform(FpvPlatformBase):
    """无人车平台：限速度 + 限转向速率的地面运动模型"""

    # 缺参参数（可由构造参数覆盖）
    DEFAULT_MAX_SPEED_MPS: float = 8.0
    DEFAULT_MAX_YAW_RATE_DPS: float = 120.0

    def __init__(
        self,
        platform_id: str,
        platform_type: EUnmannedPlatformType = EUnmannedPlatformType.WheeledUGV,
        **kwargs,
    ):
        # 履带式默认限速更低
        if "max_speed_mps" not in kwargs and platform_type == EUnmannedPlatformType.TrackedUGV:
            kwargs["max_speed_mps"] = 5.0
        super().__init__(platform_id, platform_type=platform_type, **kwargs)

        self.max_yaw_rate_dps: float = self.DEFAULT_MAX_YAW_RATE_DPS
        self.ground_altitude_m: float = self.motion_state.Location[2]
        self.steer_mode: str = "Ackermann"  # Ackermann / Differential（仅记录）

    def set_ground_altitude(self, altitude_m: float) -> None:
        """设置行驶地面高度"""
        self.ground_altitude_m = float(altitude_m)

    def platform_tick(self, dt: float) -> None:
        # 先执行基类平面逼近
        super().platform_tick(dt)

        # 地面约束：高度锁定
        x, y, _ = self.motion_state.Location
        self.motion_state.Location = (x, y, self.ground_altitude_m)
        self.motion_state.AltitudeM = self.ground_altitude_m

        # 转向：偏航以有限速率逼近速度方向
        vx, vy, _ = self.motion_state.Velocity
        speed = math.hypot(vx, vy)
        _, _, yaw = self.motion_state.Rotation
        if speed > 1e-9:
            desired_yaw = math.degrees(math.atan2(vy, vx))
            # 归一化到 (-180, 180]
            diff = (desired_yaw - yaw + 180.0) % 360.0 - 180.0
            max_step = self.max_yaw_rate_dps * dt
            yaw += max(-max_step, min(max_step, diff))
            yaw = (yaw + 180.0) % 360.0 - 180.0
            self.motion_state.Rotation = (0.0, 0.0, yaw)
