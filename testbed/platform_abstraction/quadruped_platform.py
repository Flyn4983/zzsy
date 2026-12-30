"""
FPV War — 四足无人狗平台（Quadruped）

步态字符串参数化模型：
  - gait_mode 取 "Stand"/"Walk"/"Trot"/"Gallop"，对应不同速度上限
  - 地面约束：高度锁定机身高度 body_height_m（站立基准）
  - Stand 步态速度上限为 0，天然禁止移动

步态表为类级配置，新装备只需扩展映射即可，无需改动仿真循环。
"""

from __future__ import annotations

from .FpvPlatformTypes import EUnmannedPlatformType
from .platform_base import FpvPlatformBase


class QuadrupedPlatform(FpvPlatformBase):
    """四足无人狗平台：以步态字符串驱动速度上限"""

    # 步态 → 最大速度（m/s）
    GAIT_MAX_SPEED_MPS = {
        "Stand": 0.0,
        "Walk": 1.5,
        "Trot": 3.5,
        "Gallop": 6.0,
    }

    DEFAULT_GAIT: str = "Trot"
    DEFAULT_BODY_HEIGHT_M: float = 0.45

    def __init__(
        self,
        platform_id: str,
        gait_mode: str = DEFAULT_GAIT,
        body_height_m: float = DEFAULT_BODY_HEIGHT_M,
        **kwargs,
    ):
        kwargs.setdefault("platform_type", EUnmannedPlatformType.Quadruped)
        super().__init__(platform_id, **kwargs)

        self.body_height_m: float = float(body_height_m)
        self.gait_mode: str = ""
        self.set_gait(gait_mode)  # 校验步态合法性

    @classmethod
    def available_gaits(cls) -> tuple:
        """可用步态列表"""
        return tuple(cls.GAIT_MAX_SPEED_MPS.keys())

    def set_gait(self, gait_mode: str) -> None:
        """切换步态（非法步态抛 ValueError）"""
        if gait_mode not in self.GAIT_MAX_SPEED_MPS:
            raise ValueError(
                f"unknown gait '{gait_mode}', available: {sorted(self.available_gaits())}"
            )
        self.gait_mode = gait_mode

    def get_gait(self) -> str:
        return self.gait_mode

    def _get_effective_max_speed(self) -> float:
        """生效速度 = min(配置上限, 步态上限)"""
        return min(self.max_speed_mps, self.GAIT_MAX_SPEED_MPS[self.gait_mode])

    def platform_tick(self, dt: float) -> None:
        super().platform_tick(dt)

        # 地面约束：机身高度锁定
        x, y, _ = self.motion_state.Location
        self.motion_state.Location = (x, y, self.body_height_m)
        self.motion_state.AltitudeM = self.body_height_m
