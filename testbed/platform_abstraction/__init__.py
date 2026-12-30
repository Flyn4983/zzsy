"""
FPV War — 多平台无人装备抽象层（纯 Python 等价实现）

用于本机验证多平台接入逻辑（注册/独立运动/分级保真/分体损伤/SOP），
不依赖 UE5。对应 UE C++ 侧 Source/FPVWar/Platform/。
"""

from .FpvPlatformTypes import (
    # 枚举
    EPlatformCapability,
    EPlatformFidelity,
    EPlatformState,
    ESopStep,
    EUnmannedPlatformType,
    # 数据结构
    FDamageTreeNode,
    FPlatformAssembly,
    FPlatformCombatLoadout,
    FPlatformComponent,
    FPlatformComponentList,
    FPlatformConfig,
    FPlatformMotionState,
    FPlatformPowerState,
    FPlatformSensorSuite,
    FPlatformSopContext,
)
from .platform_base import SOP_SEQUENCE, FpvPlatformBase
from .platform_manager import FpvPlatformManager
from .quadruped_platform import QuadrupedPlatform
from .ugv_platform import UGVPlatform

__all__ = [
    # 枚举
    "EPlatformCapability",
    "EPlatformFidelity",
    "EPlatformState",
    "ESopStep",
    "EUnmannedPlatformType",
    # 数据结构
    "FDamageTreeNode",
    "FPlatformAssembly",
    "FPlatformCombatLoadout",
    "FPlatformComponent",
    "FPlatformComponentList",
    "FPlatformConfig",
    "FPlatformMotionState",
    "FPlatformPowerState",
    "FPlatformSensorSuite",
    "FPlatformSopContext",
    # 运行时
    "FpvPlatformBase",
    "SOP_SEQUENCE",
    "FpvPlatformManager",
    "UGVPlatform",
    "QuadrupedPlatform",
]
