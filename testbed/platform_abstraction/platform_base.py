"""
FPV War — 平台运行时基类（Python 等价实现）

FpvPlatformBase 提供"最小可用"的平台运行时：
  - 运动：platform_tick 按限速向 set_target_motion 的目标做一阶逼近
  - 保真度：get/set_fidelity，供平台管理器按距离调度 L0~L3
  - 分体式损伤：持有可选 FPlatformAssembly，摧毁后平台停止运动
  - SOP：advance_sop 按固定时长顺序推进 ESopStep

设计原则："新装备仅改配置不改代码"——派生类（UGVPlatform /
QuadrupedPlatform）只需覆写 `_get_effective_max_speed()` 等少量钩子
即可获得自己的速度/转向/步态语义，主仿真循环无需改动。
"""

from __future__ import annotations

import math
from typing import Optional, Sequence, Tuple

from .FpvPlatformTypes import (
    EPlatformCapability,
    EPlatformFidelity,
    EPlatformState,
    ESopStep,
    EUnmannedPlatformType,
    FPlatformAssembly,
    FPlatformMotionState,
    FPlatformSopContext,
)

# 三维坐标/姿态类型别名
Vec3 = Tuple[float, float, float]

# SOP 顺序推进序列（None_ 之后的 12 个步骤）
SOP_SEQUENCE = (
    ESopStep.PreCheck,
    ESopStep.Unlock,
    ESopStep.Start,
    ESopStep.MissionPlan,
    ESopStep.TaxiTakeoff,
    ESopStep.Transit,
    ESopStep.Engage,
    ESopStep.Loiter,
    ESopStep.Return,
    ESopStep.LandingStop,
    ESopStep.Recover,
    ESopStep.PostCheck,
)


def _norm3(v: Vec3) -> float:
    """三维向量模长"""
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


class FpvPlatformBase:
    """多平台无人装备运行时基类（纯 Python，不依赖 UE）"""

    # 缺省最大速度（m/s），派生类应覆写为装备自身参数
    DEFAULT_MAX_SPEED_MPS: float = 15.0
    # SOP 每一步缺省持续时长（秒）
    SOP_STEP_DURATION_SEC: float = 1.0
    # 无目标时机动速度的每帧衰减系数（一阶逼近）
    IDLE_VELOCITY_DECAY: float = 0.5

    def __init__(
        self,
        platform_id: str,
        platform_type: EUnmannedPlatformType = EUnmannedPlatformType.Unknown,
        fidelity: EPlatformFidelity = EPlatformFidelity.L2,
        position: Vec3 = (0.0, 0.0, 0.0),
        assembly: Optional[FPlatformAssembly] = None,
        max_speed_mps: Optional[float] = None,
        sop_step_duration_sec: Optional[float] = None,
        capabilities: EPlatformCapability = EPlatformCapability.HasComms,
    ):
        # ---- 身份 ----
        self.platform_id: str = platform_id
        self.platform_type: EUnmannedPlatformType = platform_type
        self.capabilities: EPlatformCapability = capabilities
        self.state: EPlatformState = EPlatformState.Standby

        # ---- 保真度 ----
        self._fidelity: EPlatformFidelity = fidelity

        # ---- 运动状态与运动指令 ----
        pos = tuple(float(c) for c in position)
        self.motion_state: FPlatformMotionState = FPlatformMotionState(Location=pos)
        self.motion_state.AltitudeM = pos[2]
        self.max_speed_mps: float = (
            float(max_speed_mps) if max_speed_mps is not None else self.DEFAULT_MAX_SPEED_MPS
        )
        self._target_position: Optional[Vec3] = None
        self._target_yaw: Optional[float] = None
        self._target_speed: float = 0.0

        # ---- 分体式损伤装配体（可选） ----
        self.assembly: Optional[FPlatformAssembly] = assembly

        # ---- SOP 上下文 ----
        self.sop_context: FPlatformSopContext = FPlatformSopContext()
        self.sop_step_duration_sec: float = float(
            sop_step_duration_sec
            if sop_step_duration_sec is not None
            else self.SOP_STEP_DURATION_SEC
        )
        self._sop_step_elapsed: float = 0.0

    # ------------------------------------------------------------------
    # 保真度
    # ------------------------------------------------------------------

    def get_fidelity(self) -> EPlatformFidelity:
        return self._fidelity

    def set_fidelity(self, fidelity: EPlatformFidelity) -> None:
        self._fidelity = fidelity

    # ------------------------------------------------------------------
    # 运动
    # ------------------------------------------------------------------

    def _get_effective_max_speed(self) -> float:
        """当前生效的最大速度钩子（派生类可覆写实现限扭/步态等语义）"""
        return self.max_speed_mps

    def get_motion_state(self) -> FPlatformMotionState:
        return self.motion_state

    def get_position(self) -> Vec3:
        return self.motion_state.Location

    def get_speed(self) -> float:
        return self.motion_state.SpeedMps

    def set_target_motion(
        self,
        target: Vec3,
        yaw: Optional[float] = None,
        speed: Optional[float] = None,
    ) -> None:
        """设置运动目标点（可选目标航向与期望速度，实际速度受上限约束）"""
        self._target_position = tuple(float(c) for c in target)
        if yaw is not None:
            self._target_yaw = float(yaw)
        self._target_speed = (
            float(speed) if speed is not None else self._get_effective_max_speed()
        )

    def stop_motion(self) -> None:
        """清除运动目标并清零速度"""
        self._target_position = None
        self._target_speed = 0.0
        self.motion_state.Velocity = (0.0, 0.0, 0.0)
        self.motion_state.SpeedMps = 0.0

    def platform_tick(self, dt: float) -> None:
        """单帧推进：朝目标点按限速一阶逼近；平台摧毁后冻结"""
        if dt <= 0.0:
            return

        if self.is_destroyed():
            self.stop_motion()
            return

        loc = self.motion_state.Location
        if self._target_position is not None:
            dx = self._target_position[0] - loc[0]
            dy = self._target_position[1] - loc[1]
            dz = self._target_position[2] - loc[2]
            dist = math.sqrt(dx * dx + dy * dy + dz * dz)

            if dist > 1e-9:
                # 实际速度 = min(期望速度, 生效上限)；位移不超过剩余距离
                speed = min(self._target_speed, self._get_effective_max_speed())
                step = min(speed * dt, dist)
                inv = step / dist
                new_loc = (loc[0] + dx * inv, loc[1] + dy * inv, loc[2] + dz * inv)
                velocity = (dx / dist * speed, dy / dist * speed, dz / dist * speed)
            else:
                new_loc = tuple(self._target_position)
                velocity = (0.0, 0.0, 0.0)

            self.motion_state.Location = new_loc
            self.motion_state.AltitudeM = new_loc[2]
            self.motion_state.Velocity = velocity
            self.motion_state.SpeedMps = _norm3(velocity)

            if self._target_yaw is not None:
                self.motion_state.Rotation = (0.0, 0.0, self._target_yaw)
        else:
            # 无目标：速度一阶衰减至零
            vel = self.motion_state.Velocity
            decayed = tuple(v * self.IDLE_VELOCITY_DECAY for v in vel)
            self.motion_state.Velocity = decayed
            self.motion_state.SpeedMps = _norm3(decayed)

    # ------------------------------------------------------------------
    # 损伤（透传到分体式装配体）
    # ------------------------------------------------------------------

    def get_assembly(self) -> Optional[FPlatformAssembly]:
        return self.assembly

    def apply_damage(self, damage: float, component_id: Optional[str] = None) -> float:
        """对指定部件施加伤害（未指定部件时落在根部件上），返回吸收伤害"""
        if self.assembly is None:
            return 0.0
        cid = component_id if component_id else self.assembly.RootComponentId
        if not cid:
            return 0.0
        return self.assembly.ApplyDamage(cid, damage)

    def is_destroyed(self) -> bool:
        """平台是否被摧毁（无装配体视为永不摧毁）"""
        return self.assembly is not None and self.assembly.IsPlatformDestroyed()

    # ------------------------------------------------------------------
    # SOP 顺序推进
    # ------------------------------------------------------------------

    def get_sop_context(self) -> FPlatformSopContext:
        return self.sop_context

    def advance_sop(self, dt: float) -> ESopStep:
        """按固定时长顺序推进 SOP：

        - 首次调用从 None_ 进入 PreCheck（该次 dt 只用于进入步骤）；
        - 每累计 sop_step_duration_sec 推进到下一步骤；
        - PostCheck 完成后置 bSopFinished，不再推进。

        各平台的计时相互独立（状态存于各自的 FPlatformSopContext）。
        """
        ctx = self.sop_context
        if ctx.bSopFinished:
            return ctx.CurrentStep

        if dt < 0.0:
            dt = 0.0

        if ctx.CurrentStep == ESopStep.None_:
            # 进入首步，本次 dt 视为进入耗时，不累计
            ctx.CurrentStep = SOP_SEQUENCE[0]
            ctx.bPreconditionsMet = True
            self._sop_step_elapsed = 0.0
            return ctx.CurrentStep

        self._sop_step_elapsed += dt
        while self._sop_step_elapsed >= self.sop_step_duration_sec:
            self._sop_step_elapsed -= self.sop_step_duration_sec
            idx = SOP_SEQUENCE.index(ctx.CurrentStep)
            if idx + 1 < len(SOP_SEQUENCE):
                ctx.CurrentStep = SOP_SEQUENCE[idx + 1]
                ctx.bStepCompleted = True
            else:
                # 全部步骤走完
                ctx.bStepCompleted = True
                ctx.bSopFinished = True
                self._sop_step_elapsed = 0.0
                break

        return ctx.CurrentStep

    # ------------------------------------------------------------------

    def __repr__(self) -> str:
        return (
            f"<{type(self).__name__} {self.platform_id} "
            f"type={self.platform_type.name} fidelity={self._fidelity.name}>"
        )
