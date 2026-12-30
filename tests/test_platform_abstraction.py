"""平台抽象层与分体式装备测试（纯 Python，独立于 UE5 编译）"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional
import sys


# ============================================================================
# 简化版数据结构（与 C++ 等价）
# ============================================================================

@dataclass
class FPlatformComponent:
    """平台部件：独立承载损伤、独立运动自由度、可挂载子部件"""
    PlatformId: str = ""
    PlatformId: str = ""
    ComponentId: str = ""
    ComponentName: str = ""
    ComponentType: str = "Unknown"
    ParentComponentId: str = ""
    RelativeLocation: tuple = (0.0, 0.0, 0.0)
    RelativeRotation: tuple = (0.0, 0.0, 0.0)
    RelativeScale: tuple = (1.0, 1.0, 1.0)
    MaxDamage: float = 100.0
    CurrentDamage: float = 0.0
    DamageTransferRatio: float = 0.3
    bIsCritical: bool = False
    bIsDestroyed: bool = False
    bIsOperational: bool = True

    def GetDamageRatio(self) -> float:
        if self.MaxDamage <= 0.0:
            return 1.0
        return max(0.0, min(1.0, self.CurrentDamage / self.MaxDamage))

    def IsDamaged(self) -> bool:
        return self.GetDamageRatio() > 0.01

    def IsFullyDestroyed(self) -> bool:
        return self.GetDamageRatio() >= 1.0

    def IsDestroyed(self) -> bool:
        return self.IsFullyDestroyed()


@dataclass
class FDamageTreeNode:
    """毒伤树节点：描述部件之间的损伤传递关系"""
    NodeId: str
    ComponentId: str
    ParentNodeId: str = ""
    ChildNodeIds: list = None
    DamageTransferRatio: float = 0.3
    bIsCritical: bool = False
    CurrentDamage: float = 0.0
    MaxDamage: float = 100.0

    def __post_init__(self):
        if self.ChildNodeIds is None:
            self.ChildNodeIds = []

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
    Components: dict = None
    DamageTreeNodes: dict = None

    def __post_init__(self):
        if self.Components is None:
            self.Components = {}
        if self.DamageTreeNodes is None:
            self.DamageTreeNodes = {}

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

        old_damage = component.CurrentDamage
        component.CurrentDamage = min(component.CurrentDamage + damage_amount, component.MaxDamage)
        absorbed_damage = component.CurrentDamage - old_damage

        if component.CurrentDamage >= component.MaxDamage:
            component.bIsDestroyed = True
            component.bIsOperational = False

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

        root_comp = self.Components.get(self.RootComponentId)
        if root_comp and root_comp.IsDestroyed():
            return True

        for comp in self.Components.values():
            if comp.bIsCritical and comp.IsDestroyed():
                return True

        for node in self.DamageTreeNodes.values():
            if node.bIsCritical and node.IsDestroyed():
                return True

        return False

    def GetDamagedComponentIds(self) -> List[str]:
        return [cid for cid, comp in self.Components.items() if comp.IsDamaged()]

    def GetDestroyedComponentIds(self) -> List[str]:
        return [cid for cid, comp in self.Components.items() if comp.IsDestroyed()]


# ---------------------------------------------------------------------------
# 测试用例
# ---------------------------------------------------------------------------

class TestPlatformComponent:
    """单个平台部件测试"""

    def test_component_creation(self):
        comp = FPlatformComponent(
            ComponentId="Motor_01",
            ComponentName="左前电机",
            ComponentType="Motor",
            MaxDamage=50.0,
            CurrentDamage=0.0,
        )
        assert comp.ComponentId == "Motor_01"
        assert comp.GetDamageRatio() == 0.0
        assert not comp.IsDamaged()
        assert not comp.IsFullyDestroyed()

    def test_component_damage(self):
        comp = FPlatformComponent(
            ComponentId="Motor_01",
            ComponentName="左前电机",
            ComponentType="Motor",
            MaxDamage=50.0,
            CurrentDamage=0.0,
        )
        comp.CurrentDamage = 25.0
        assert comp.GetDamageRatio() == 0.5
        assert comp.IsDamaged()
        assert not comp.IsFullyDestroyed()

        comp.CurrentDamage = 50.0
        assert comp.GetDamageRatio() == 1.0
        assert comp.IsFullyDestroyed()

    def test_component_over_damage_clamped(self):
        comp = FPlatformComponent(
            ComponentId="Motor_01",
            ComponentName="左前电机",
            ComponentType="Motor",
            MaxDamage=50.0,
            CurrentDamage=0.0,
        )
        comp.CurrentDamage = 100.0
        assert comp.GetDamageRatio() == 1.0


class TestPlatformAssembly:
    """平台装配体测试"""

    def test_empty_assembly(self):
        asm = FPlatformAssembly(PlatformId="TEST", RootComponentId="")
        assert asm.GetOverallDamageRatio() == 0.0
        assert not asm.IsPlatformDestroyed()
        assert len(asm.GetDamagedComponentIds()) == 0
        assert len(asm.GetDestroyedComponentIds()) == 0

    def test_single_component_damage(self):
        asm = FPlatformAssembly(
            PlatformId="DRONE_001",
            RootComponentId="Body_01",
        )
        asm.AddComponent(FPlatformComponent(
            ComponentId="Body_01",
            ComponentName="机身",
            ComponentType="MainBody",
            MaxDamage=100.0,
            CurrentDamage=0.0,
            bIsCritical=True,
        ))

        absorbed = asm.ApplyDamage("Body_01", 50.0)
        assert absorbed == 50.0

        comp = asm.GetComponent("Body_01")
        assert comp.CurrentDamage == 50.0
        assert comp.GetDamageRatio() == 0.5
        assert not asm.IsPlatformDestroyed()

        absorbed = asm.ApplyDamage("Body_01", 50.0)
        assert absorbed == 50.0
        assert comp.IsDestroyed()
        assert asm.IsPlatformDestroyed()

    def test_damage_transfer_to_parent(self):
        """测试损伤向父部件传递"""
        asm = FPlatformAssembly(
            PlatformId="DRONE_001",
            RootComponentId="Body_01",
        )

        asm.AddComponent(FPlatformComponent(
            ComponentId="Body_01",
            ComponentName="机身",
            ComponentType="MainBody",
            MaxDamage=100.0,
            CurrentDamage=0.0,
            bIsCritical=True,
        ))
        asm.AddComponent(FPlatformComponent(
            ComponentId="Rotor_01",
            ComponentName="左前桨叶",
            ComponentType="Rotor",
            MaxDamage=50.0,
            CurrentDamage=0.0,
            bIsCritical=False,
        ))

        asm.AddDamageTreeNode(FDamageTreeNode(
            NodeId="Rotor_01",
            ComponentId="Rotor_01",
            ParentNodeId="Body_01",
            DamageTransferRatio=0.5,
            bIsCritical=False,
            MaxDamage=50.0,
        ))

        absorbed = asm.ApplyDamage("Rotor_01", 50.0)

        rotor = asm.GetComponent("Rotor_01")
        assert rotor.IsDestroyed()

        body = asm.GetComponent("Body_01")
        assert abs(body.CurrentDamage - 25.0) < 0.001
        assert abs(body.GetDamageRatio() - 0.25) < 0.001

        assert not asm.IsPlatformDestroyed()

    def test_critical_component_destroyed_destroys_platform(self):
        """关键部件损坏导致整体摧毁"""
        asm = FPlatformAssembly(
            PlatformId="DRONE_001",
            RootComponentId="Body_01",
        )

        asm.AddComponent(FPlatformComponent(
            ComponentId="Body_01",
            ComponentName="机身",
            ComponentType="MainBody",
            MaxDamage=100.0,
            CurrentDamage=0.0,
            bIsCritical=False,
        ))
        asm.AddComponent(FPlatformComponent(
            ComponentId="Battery_01",
            ComponentName="电池",
            ComponentType="Battery",
            MaxDamage=30.0,
            CurrentDamage=0.0,
            bIsCritical=True,
        ))

        absorbed = asm.ApplyDamage("Battery_01", 30.0)
        assert absorbed == 30.0

        battery = asm.GetComponent("Battery_01")
        assert battery.IsDestroyed()

        assert asm.IsPlatformDestroyed()

    def test_multi_platform_independence(self):
        """多个平台实例应相互独立"""
        asm1 = FPlatformAssembly(PlatformId="DRONE_01")
        asm2 = FPlatformAssembly(PlatformId="DRONE_02")

        asm1.AddComponent(FPlatformComponent(
            ComponentId="Motor_01", ComponentName="电机1",
            ComponentType="Motor", MaxDamage=50.0, CurrentDamage=0.0,
        ))
        asm2.AddComponent(FPlatformComponent(
            ComponentId="Motor_01", ComponentName="电机1",
            ComponentType="Motor", MaxDamage=50.0, CurrentDamage=0.0,
        ))

        asm1.ApplyDamage("Motor_01", 50.0)

        motor2 = asm2.GetComponent("Motor_01")
        assert motor2.CurrentDamage == 0.0
        assert not asm2.IsPlatformDestroyed()


class TestPlatformAbstractionIntegration:
    """端到端集成测试"""

    def test_build_complete_drone(self):
        """构建一架完整的多旋翼无人机"""
        asm = FPlatformAssembly(
            PlatformId="DRONE_MULTI_01",
            RootComponentId="MainBody_01",
        )

        asm.AddComponent(FPlatformComponent(
            ComponentId="MainBody_01",
            ComponentName="机身主体",
            ComponentType="MainBody",
            MaxDamage=200.0,
            CurrentDamage=0.0,
            bIsCritical=True,
        ))

        for i in range(1, 5):
            asm.AddComponent(FPlatformComponent(
                ComponentId=f"Rotor_{i}",
                ComponentName=f"桨叶{i}",
                ComponentType="Rotor",
                MaxDamage=30.0,
                CurrentDamage=0.0,
                bIsCritical=False,
            ))
            asm.AddDamageTreeNode(FDamageTreeNode(
                NodeId=f"Node_Rotor_{i}",
                ComponentId=f"Rotor_{i}",
                ParentNodeId="MainBody_01",
                DamageTransferRatio=0.25,
                bIsCritical=False,
                MaxDamage=30.0,
            ))

        asm.AddComponent(FPlatformComponent(
            ComponentId="Battery_01",
            ComponentName="电池包",
            ComponentType="Battery",
            MaxDamage=40.0,
            CurrentDamage=0.0,
            bIsCritical=True,
        ))
        asm.AddDamageTreeNode(FDamageTreeNode(
            NodeId="Node_Battery_01",
            ComponentId="Battery_01",
            ParentNodeId="MainBody_01",
            DamageTransferRatio=0.5,
            bIsCritical=True,
            MaxDamage=40.0,
        ))

        assert not asm.IsPlatformDestroyed()
        assert len(asm.Components) == 6

        asm.ApplyDamage("Battery_01", 40.0)
        assert asm.IsPlatformDestroyed()

    def test_multiple_platforms_independent(self):
        """多个平台实例应相互独立"""
        asm_a = FPlatformAssembly(PlatformId="DRONE_A")
        asm_b = FPlatformAssembly(PlatformId="DRONE_B")

        asm_a.AddComponent(FPlatformComponent(
            ComponentId="Motor_01", ComponentName="电机",
            ComponentType="Motor", MaxDamage=50.0, CurrentDamage=0.0,
        ))
        asm_b.AddComponent(FPlatformComponent(
            ComponentId="Motor_01", ComponentName="电机",
            ComponentType="Motor", MaxDamage=50.0, CurrentDamage=0.0,
        ))

        asm_a.ApplyDamage("Motor_01", 50.0)

        assert asm_a.GetComponent("Motor_01").IsDestroyed()
        assert not asm_b.GetComponent("Motor_01").IsDestroyed()


# ---------------------------------------------------------------------------
# 运行所有测试
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    test_classes = [
        TestPlatformComponent,
        TestPlatformAssembly,
        TestPlatformAbstractionIntegration,
    ]

    passed = 0
    failed = 0

    for cls in test_classes:
        instance = cls()
        for method_name in dir(instance):
            if method_name.startswith("test_"):
                method = getattr(instance, method_name)
                try:
                    method()
                    passed += 1
                    print(f"  PASS: {cls.__name__}.{method_name}")
                except Exception as e:
                    failed += 1
                    print(f"  FAIL: {cls.__name__}.{method_name}: {e}")

    print(f"\n{'='*60}")
    print(f"平台抽象层测试结果：{passed} 通过，{failed} 失败")
    if failed > 0:
        print("❌ 存在测试失败！")
        sys.exit(1)
    else:
        print("✅ 所有测试通过！")