"""
FPV War — 多平台无人装备抽象层：类型定义（Python 版本）

所有装备（无人机/无人车/无人狗等）均通过本层接口接入，不重复制造轮子。
支持任意数量、任意类型的装备动态加入。

保真度分级：
  L0 - 点质子/开关量（背景装备）
  L1 - 刚体/距离感知（非主控平台）
  L2 - 完整动力学/雷达光电（主控次要平台）
  L3 - 全保真+风干扰/全频段链路（主控平台）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from enum import Enum, auto


# ============================================================================
# 枚举定义
# ---------------------------------------------------------------------------

class EUnmannedPlatformType(Enum):
    """无人装备类型"""
    Unknown = 0
    MultiRotor = 1       # 多旋翼无人机
    FixedWing = 2        # 固定翼无人机
    WheeledUGV = 3       # 轮式无人车
    TrackedUGV = 4       # 履带式无人车
    Quadruped = 5        # 四足无人狗
    SurfaceVessel = 6    # 无人水面船（预留）
    Submersible = 7      # 无人潜航器（预留）
    Helicopter = 8       # 旋翼(直升机)无人机（与 UE EUnmannedPlatformType 对齐）


class EPlatformFidelity(Enum):
    """分级保真度"""
    L0 = 0   # 点质子/开关量（背景装备）
    L1 = 1   # 刚体/距离感知（非主控平台）
    L2 = 2   # 完整动力学/雷达光电（主控次要平台）
    L3 = 3   # 全保真+风干扰/全频段链路（主控平台）


class EPlatformState(Enum):
    """平台状态机"""
    None_ = 0       # 未初始化
    Standby = 1     # 待机/预检
    Unlocked = 2    # 已解锁
    Started = 3     # 已启动/点火
    Missioning = 4  # 任务中
    Engaging = 5    # 交战/投放中
    Returning = 6   # 返航/返程中
    Recovered = 7   # 已回收/停止
    Fault = 8       # 故障
    Maintenance = 9 # 维护中


class ESopStep(Enum):
    """SOP 使用过程步骤"""
    None_ = 0           # 无
    PreCheck = 1        # 预检（桨叶/履带/关节/电池/链路）
    Unlock = 2          # 解锁（武器安全开关/电池锁）
    Start = 3           # 启动/点火/电机怠速
    MissionPlan = 4     # 任务规划/航点下发
    TaxiTakeoff = 5     # 滑行/起飞/站立
    Transit = 6         # 前往任务区
    Engage = 7          # 交战/侦察/载荷投放
    Loiter = 8          # 盘旋/待命
    Return = 9          # 返航/返程
    LandingStop = 10    # 降落/停止
    Recover = 11        # 回收/装入
    PostCheck = 12      # 事后检查/维护


class EPlatformCapability(Enum):
    """平台能力标志位"""
    None_ = 0
    CanFly = 1 << 0
    CanDrive = 1 << 1
    CanWalk = 1 << 2
    CanSwim = 1 << 3
    HasWeapon = 1 << 4
    HasSensor = 1 << 5
    HasComms = 1 << 6
    CanReturnHome = 1 << 7


# ============================================================================
# 数据结构：平台核心状态
# ---------------------------------------------------------------------------

@dataclass
class FPlatformMotionState:
    """运动状态：位置/姿态/速度/角速度/高度/速率"""
    Location: tuple = (0.0, 0.0, 0.0)
    Rotation: tuple = (0.0, 0.0, 0.0)
    Velocity: tuple = (0.0, 0.0, 0.0)
    AngularVelocity: tuple = (0.0, 0.0, 0.0)
    SpeedMps: float = 0.0
    AltitudeM: float = 0.0


@dataclass
class FPlatformSensorSuite:
    """感知套件：雷达/光电/链路质量（0..1）"""
    RadarQuality: float = 0.0
    EoIrQuality: float = 0.0
    CommsQuality: float = 0.0
    LastSenseTimeSec: float = 0.0


@dataclass
class FPlatformCombatLoadout:
    """战斗载荷：弹药数/最大弹药/装填时间/安全开关/上次开火时间"""
    AmmoCount: int = 0
    MaxAmmo: int = 0
    WeaponReloadSec: float = 0.0
    bWeaponSafetyOn: bool = True
    LastFireTimeSec: float = -9999.0


@dataclass
class FPlatformPowerState:
    """电源状态：电池/燃油/续航/温度"""
    BatteryPct: float = 100.0
    FuelPct: float = 100.0
    EstimatedEnduranceSec: float = 0.0
    TemperatureC: float = 25.0


@dataclass
class FPlatformSopContext:
    """SOP 上下文：当前步骤/前置条件/是否完成/是否结束"""
    CurrentStep: ESopStep = ESopStep.None_
    StepStartTimeSec: float = 0.0
    bPreconditionsMet: bool = False
    bStepCompleted: bool = False
    bSopFinished: bool = False


@dataclass
class FPlatformConfig:
    """平台配置结构体：所有装备参数均可通过此结构体参数化，
    支持从段一前处理器输出的想定包(JSON/YAML)中注入，无需修改代码即可更换装备。"""
    PlatformId: str = ""
    PlatformType: EUnmannedPlatformType = EUnmannedPlatformType.Unknown
    Fidelity: EPlatformFidelity = EPlatformFidelity.L2
    Capabilities: EPlatformCapability = EPlatformCapability.None_

    # 初始运动状态
    InitialLocation: tuple = (0.0, 0.0, 0.0)
    InitialRotation: tuple = (0.0, 0.0, 0.0)
    InitialVelocity: tuple = (0.0, 0.0, 0.0)

    # 感知与通信
    RadarQuality: float = 0.0
    EoIrQuality: float = 0.0
    CommsQuality: float = 1.0

    # 战斗载荷
    MaxAmmo: int = 0
    WeaponReloadSec: float = 3.0
    bWeaponSafetyOn: bool = True

    # 电源
    BatteryCapacityWh: float = 1000.0
    PowerDrawIdleWatts: float = 50.0
    PowerDrawMoveWatts: float = 150.0
    InitialBatteryPct: float = 100.0
    InitialFuelPct: float = 100.0

    # 底盘参数（轮式/履带使用）
    SteerMode: str = "Ackermann"
    MaxSpeedMps: float = 5.0
    WheelBaseM: float = 1.2
    TrackWidthM: float = 1.0

    # 步态参数（四足使用）
    GaitMode: str = "Stand"
    BodyHeightM: float = 0.35
    StabilityMargin: float = 1.0


# ---------------------------------------------------------------------------
# 分体式平台：平台配置结构体
# 每个装备由多个部件按约束组装而成，每个部件独立承载损伤、独立运动自由度、
# 可挂载子部件。
# ---------------------------------------------------------------------------

@dataclass
class FPlatformComponent:
    """单个平台部件：独立承载损伤、独立运动自由度、可挂载子部件"""
    ComponentId: str
    ComponentType: str  # MainBody, Rotor, Wheel, Track, Leg, Sensor, etc.
    ComponentName: str = ""      # 中文显示名（可选）
    AssetPath: str = ""          # UE 资产路径（相对于 Content/）
    ParentComponentId: str = ""  # 父部件 ID（空则为根部件）
    RelativeLocation: tuple = (0.0, 0.0, 0.0)
    RelativeRotation: tuple = (0.0, 0.0, 0.0)
    RelativeScale: tuple = (1.0, 1.0, 1.0)
    IsMovable: bool = False      # 是否可独立运动（桨叶、履带、关节等）
    MaxDamage: float = 50.0      # 最大承受伤害
    CurrentDamage: float = 0.0   # 当前累计伤害
    bIsCritical: bool = False    # 是否关键部件（摧毁后整体失效）
    bIsDestroyed: bool = False   # 是否已摧毁（由 ApplyDamage 置位）
    bIsOperational: bool = True  # 是否可工作（摧毁后置 False）

    def GetDamageRatio(self) -> float:
        """损伤比例（0..1），MaxDamage<=0 视为完全损毁"""
        if self.MaxDamage <= 0.0:
            return 1.0
        return max(0.0, min(1.0, self.CurrentDamage / self.MaxDamage))

    def IsDamaged(self) -> bool:
        """是否已受损（超过 1% 损伤阈值）"""
        return self.GetDamageRatio() > 0.01

    def IsDestroyed(self) -> bool:
        """是否已摧毁（损伤满或显式置位）"""
        return self.bIsDestroyed or self.GetDamageRatio() >= 1.0


@dataclass
class FDamageTreeNode:
    """毒伤树节点：描述部件之间的损伤传递关系"""
    NodeId: str
    ComponentId: str
    ParentNodeId: str = ""
    ChildNodeIds: List[str] = field(default_factory=list)
    DamageTransferRatio: float = 0.3
    bIsCritical: bool = False
    CurrentDamage: float = 0.0
    MaxDamage: float = 100.0

    def GetDamageRatio(self) -> float:
        if self.MaxDamage <= 0.0:
            return 1.0
        return max(0.0, min(1.0, self.CurrentDamage / self.MaxDamage))

    def IsDestroyed(self) -> bool:
        return self.GetDamageRatio() >= 1.0


@dataclass
class FPlatformAssembly:
    """平台装配体：管理所有部件及其损伤传递关系"""
    PlatformId: str = ""
    RootComponentId: str = ""
    Components: Dict[str, FPlatformComponent] = field(default_factory=dict)
    DamageTreeNodes: Dict[str, FDamageTreeNode] = field(default_factory=dict)

    def AddComponent(self, component: FPlatformComponent):
        self.Components[component.ComponentId] = component

    def AddDamageTreeNode(self, node: FDamageTreeNode):
        self.DamageTreeNodes[node.NodeId] = node

    def GetComponent(self, component_id: str) -> Optional[FPlatformComponent]:
        return self.Components.get(component_id)

    def GetMutableComponent(self, component_id: str) -> Optional[FPlatformComponent]:
        return self.Components.get(component_id)

    def GetDamageTreeNode(self, node_id: str) -> Optional[FDamageTreeNode]:
        return self.DamageTreeNodes.get(node_id)

    def GetMutableDamageTreeNode(self, node_id: str) -> Optional[FDamageTreeNode]:
        return self.DamageTreeNodes.get(node_id)

    def ApplyDamage(self, component_id: str, damage_amount: float) -> float:
        """对指定部件施加伤害（会沿损伤树向上传递）"""
        if damage_amount <= 0.0:
            return 0.0

        component = self.GetMutableComponent(component_id)
        if component is None:
            return 0.0

        # 1. 先对当前部件施加伤害
        old_damage = component.CurrentDamage
        component.CurrentDamage = min(component.CurrentDamage + damage_amount, component.MaxDamage)
        absorbed_damage = component.CurrentDamage - old_damage

        # 2. 更新损坏状态
        if component.CurrentDamage >= component.MaxDamage:
            component.bIsDestroyed = True
            component.bIsOperational = False

        # 3. 向上传递损伤（沿损伤树向上）
        node = self.GetMutableDamageTreeNode(component_id)
        if node and node.DamageTransferRatio > 0.0 and node.ParentNodeId:
            transferred_damage = damage_amount * node.DamageTransferRatio
            transferred_absorbed = self.ApplyDamage(node.ParentNodeId, transferred_damage)
            absorbed_damage += transferred_absorbed

        return absorbed_damage

    def GetOverallDamageRatio(self) -> float:
        if not self.Components:
            return 0.0

        total_max_damage = 0.0
        total_current_damage = 0.0

        for comp in self.Components.values():
            total_max_damage += comp.MaxDamage
            total_current_damage += comp.CurrentDamage

        if total_max_damage <= 0.0:
            return 0.0
        return max(0.0, min(1.0, total_current_damage / total_max_damage))

    def IsPlatformDestroyed(self) -> bool:
        if not self.RootComponentId:
            return False

        # 条件1：根部件已损坏
        root_comp = self.Components.get(self.RootComponentId)
        if root_comp and root_comp.IsDestroyed():
            return True

        # 条件2：任何关键部件已损坏
        for comp in self.Components.values():
            if comp.bIsCritical and comp.IsDestroyed():
                return True

        # 条件3：损伤树中任何关键节点已损坏
        for node in self.DamageTreeNodes.values():
            if node.bIsCritical and node.IsDestroyed():
                return True

        return False

    def GetDamagedComponentIds(self) -> List[str]:
        return [cid for cid, comp in self.Components.items() if comp.IsDamaged()]

    def GetDestroyedComponentIds(self) -> List[str]:
        return [cid for cid, comp in self.Components.items() if comp.IsDestroyed()]


# 类型别名
FPlatformComponentList = List[FPlatformComponent]