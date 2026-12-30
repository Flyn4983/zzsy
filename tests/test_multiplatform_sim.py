"""
多平台无人装备同场景仿真测试（纯 Python，独立于 UE5 编辑器）

验证 testbed/platform_abstraction/ 的 Python 等价实现：
1. 多平台注册与唯一 ID
2. 无人机/无人车/无人狗同场景独立运动互不干扰（含限速/限转向/步态语义）
3. 远距离平台经 update_fidelity_scheduling 自动降级保真度
4. 分体式损伤传递（子部件→父部件→根部件，关键部件摧毁⇒平台摧毁）
5. 多平台 SOP 独立推进
6. 平台被摧毁后运动冻结
"""

from __future__ import annotations

import math

import pytest

from testbed.platform_abstraction import (
    EPlatformFidelity,
    ESopStep,
    EUnmannedPlatformType,
    FDamageTreeNode,
    FPlatformAssembly,
    FPlatformComponent,
    FpvPlatformBase,
    FpvPlatformManager,
    QuadrupedPlatform,
    UGVPlatform,
)

# 仿真步长与帧数（总时长 1.0s，便于按 m/s 直接核对位移）
DT = 0.02
N_TICKS = 50


def _make_drone(platform_id, position=(0.0, 0.0, 50.0), fidelity=EPlatformFidelity.L3,
                assembly=None):
    """多旋翼无人机（基类即简化的全向飞行模型）"""
    return FpvPlatformBase(
        platform_id=platform_id,
        platform_type=EUnmannedPlatformType.MultiRotor,
        fidelity=fidelity,
        position=position,
        assembly=assembly,
    )


def _make_ugv(platform_id, position=(100.0, 0.0, 0.0)):
    return UGVPlatform(
        platform_id=platform_id,
        platform_type=EUnmannedPlatformType.WheeledUGV,
        fidelity=EPlatformFidelity.L2,
        position=position,
    )


def _make_quadruped(platform_id, position=(0.0, 100.0, 0.45)):
    return QuadrupedPlatform(
        platform_id=platform_id,
        gait_mode="Trot",
        fidelity=EPlatformFidelity.L2,
        position=position,
    )


def _build_tiered_assembly() -> FPlatformAssembly:
    """三级损伤树：桨叶 Rotor_01 → 机翼 Wing_01 → 机身 MainBody_01（根）

    ApplyDamage 按 component_id 查损伤树节点，故 NodeId 与 ComponentId 同名。
    """
    asm = FPlatformAssembly(PlatformId="DRONE_DMG", RootComponentId="MainBody_01")
    asm.AddComponent(FPlatformComponent(
        ComponentId="MainBody_01", ComponentType="MainBody",
        MaxDamage=200.0, bIsCritical=True,
    ))
    asm.AddComponent(FPlatformComponent(
        ComponentId="Wing_01", ComponentType="Wing",
        MaxDamage=60.0, ParentComponentId="MainBody_01",
    ))
    asm.AddComponent(FPlatformComponent(
        ComponentId="Rotor_01", ComponentType="Rotor",
        MaxDamage=30.0, ParentComponentId="Wing_01", IsMovable=True,
    ))
    asm.AddDamageTreeNode(FDamageTreeNode(
        NodeId="Wing_01", ComponentId="Wing_01",
        ParentNodeId="MainBody_01", DamageTransferRatio=0.5, MaxDamage=60.0,
    ))
    asm.AddDamageTreeNode(FDamageTreeNode(
        NodeId="Rotor_01", ComponentId="Rotor_01",
        ParentNodeId="Wing_01", DamageTransferRatio=0.5, MaxDamage=30.0,
    ))
    return asm


class TestPlatformRegistration:
    """多平台注册与唯一 ID"""

    def test_register_multiple_platforms(self):
        """三种不同类型平台可同时注册并查询"""
        manager = FpvPlatformManager()
        drone = _make_drone("DRONE_001")
        ugv = _make_ugv("UGV_001")
        quad = _make_quadruped("QUAD_001")

        for p in (drone, ugv, quad):
            manager.register_platform(p)

        assert manager.get_platform_count() == 3
        assert manager.get_platform("DRONE_001") is drone
        assert manager.get_platform("UGV_001") is ugv
        assert manager.get_platform("QUAD_001") is quad
        assert sorted(manager.get_platform_ids()) == ["DRONE_001", "QUAD_001", "UGV_001"]

    def test_platform_ids_unique(self):
        """重复 ID 注册必须抛 ValueError('already registered')"""
        manager = FpvPlatformManager()
        manager.register_platform(FpvPlatformBase(platform_id="PLATFORM_A"))
        manager.register_platform(FpvPlatformBase(platform_id="PLATFORM_B"))

        with pytest.raises(ValueError, match="already registered"):
            manager.register_platform(FpvPlatformBase(platform_id="PLATFORM_A"))

        # 失败的注册不应破坏既有状态
        assert manager.get_platform_count() == 2

    def test_get_unknown_platform_returns_none(self):
        manager = FpvPlatformManager()
        assert manager.get_platform("NOT_EXIST") is None


class TestMultiPlatformMotion:
    """多平台同场景独立运动"""

    def test_three_platforms_move_independently(self):
        """无人机/无人车/无人狗同场景 tick：各自按自身速度上限位移"""
        manager = FpvPlatformManager()
        drone = _make_drone("DRONE_001")
        ugv = _make_ugv("UGV_001")
        quad = _make_quadruped("QUAD_001")
        for p in (drone, ugv, quad):
            manager.register_platform(p)

        start = {
            pid: p.get_position() for pid, p in
            (("D", drone), ("U", ugv), ("Q", quad))
        }

        # 期望速度都远超各自上限：无人机 15、无人车 8、无人狗 Trot 3.5
        drone.set_target_motion((200.0, 200.0, 50.0), speed=10.0)
        ugv.set_target_motion((400.0, 0.0, 0.0), speed=20.0)
        quad.set_target_motion((0.0, 400.0, 0.45), speed=20.0)

        for _ in range(N_TICKS):
            manager.tick_all(DT)

        # 总时长 1.0s → 位移 = 生效速度（限速真实生效，且三者互不相同）
        assert math.dist(drone.get_position(), start["D"]) == pytest.approx(10.0, abs=1e-6)
        assert math.dist(ugv.get_position(), start["U"]) == pytest.approx(8.0, abs=1e-6)
        assert math.dist(quad.get_position(), start["Q"]) == pytest.approx(3.5, abs=1e-6)

        # 各自朝自己的目标方向移动，高度约束各自成立
        assert drone.get_position()[0] > 0 and drone.get_position()[1] > 0
        assert drone.get_position()[2] == pytest.approx(50.0)
        assert ugv.get_position()[0] > 100.0
        assert ugv.get_position()[2] == pytest.approx(0.0)
        assert quad.get_position()[1] > 100.0
        assert quad.get_position()[2] == pytest.approx(0.45)

    def test_ticking_one_platform_does_not_disturb_others(self):
        """单独推进某平台，其余平台位置逐位不变（互不干扰）"""
        manager = FpvPlatformManager()
        drone = _make_drone("DRONE_X")
        ugv = _make_ugv("UGV_X")
        manager.register_platform(drone)
        manager.register_platform(ugv)

        drone.set_target_motion((300.0, 300.0, 50.0))
        ugv.set_target_motion((400.0, 0.0, 0.0))
        manager.tick_all(DT)

        drone_snapshot = drone.get_position()
        for _ in range(20):
            ugv.platform_tick(DT)

        assert drone.get_position() == drone_snapshot
        assert ugv.get_position() != drone_snapshot  # ugv 确实在动
        assert ugv.get_position()[0] > 100.0

    def test_ugv_yaw_rate_limited(self):
        """无人车偏航按限速平滑转向运动方向"""
        ugv = _make_ugv("UGV_YAW", position=(100.0, 0.0, 0.0))
        ugv.set_target_motion((400.0, 200.0, 0.0))
        desired_yaw = math.degrees(math.atan2(200.0, 300.0))

        # 首帧：偏航从 0 起步，受 120°/s 限制不可能瞬间到位
        ugv.platform_tick(DT)
        _, _, yaw_first = ugv.get_motion_state().Rotation
        assert 0.0 < yaw_first < 120.0 * DT + 1e-9

        # 长时间后收敛到运动方向
        for _ in range(200):
            ugv.platform_tick(DT)
        _, _, yaw_final = ugv.get_motion_state().Rotation
        assert yaw_final == pytest.approx(desired_yaw, abs=1.0)

    def test_quadruped_stand_gait_freezes_motion(self):
        """Stand 步态速度上限为 0，无法移动"""
        quad = _make_quadruped("QUAD_STAND")
        quad.set_gait("Stand")
        quad.set_target_motion((0.0, 500.0, 0.45), speed=20.0)
        start = quad.get_position()
        for _ in range(N_TICKS):
            quad.platform_tick(DT)
        assert quad.get_position() == start

    def test_quadruped_unknown_gait_rejected(self):
        quad = _make_quadruped("QUAD_GAIT")
        with pytest.raises(ValueError, match="unknown gait"):
            quad.set_gait("Fly")


class TestFidelityScheduling:
    """按观察点距离的分级保真调度"""

    def _make_manager(self):
        manager = FpvPlatformManager()
        near = _make_drone("NEAR", position=(300.0, 0.0, 0.0))
        mid = _make_drone("MID", position=(1500.0, 0.0, 0.0))
        far = _make_drone("FAR", position=(5000.0, 0.0, 0.0))
        low = _make_drone("LOW", position=(2000.0, 0.0, 0.0),
                          fidelity=EPlatformFidelity.L1)
        for p in (near, mid, far, low):
            manager.register_platform(p)
        return manager, near, mid, far, low

    def test_distance_based_downgrade(self):
        manager, near, mid, far, low = self._make_manager()
        manager.set_observer((0.0, 0.0, 0.0))
        manager.update_fidelity_scheduling()

        assert near.get_fidelity() == EPlatformFidelity.L3   # <1000m 保持原级
        assert mid.get_fidelity() == EPlatformFidelity.L2    # 1000~3000m 上限 L2
        assert far.get_fidelity() == EPlatformFidelity.L1    # >3000m 上限 L1
        assert low.get_fidelity() == EPlatformFidelity.L1    # 低于上限则不动

    def test_scheduler_only_downgrades(self):
        """调度只降不升：观察点移近后，已降级平台不自动恢复"""
        manager, near, mid, far, low = self._make_manager()
        manager.set_observer((0.0, 0.0, 0.0))
        manager.update_fidelity_scheduling()
        assert far.get_fidelity() == EPlatformFidelity.L1

        # 观察点移到 2500m：FAR 距 2500m（上限 L2）但已是 L1 → 不回升；
        # NEAR 距 2200m → 按新距离降到 L2
        manager.set_observer((2500.0, 0.0, 0.0))
        manager.update_fidelity_scheduling()
        assert far.get_fidelity() == EPlatformFidelity.L1   # 只降不升
        assert near.get_fidelity() == EPlatformFidelity.L2  # 原近处平台变远后降级


class TestDamagePropagation:
    """分体式损伤传递：子部件 → 父部件 → 根部件"""

    def test_damage_transfers_child_to_parent_to_root(self):
        """桨叶满伤 30：机翼吸收 15、机身吸收 7.5，平台未摧毁"""
        asm = _build_tiered_assembly()
        absorbed = asm.ApplyDamage("Rotor_01", 30.0)

        rotor = asm.GetComponent("Rotor_01")
        wing = asm.GetComponent("Wing_01")
        body = asm.GetComponent("MainBody_01")

        assert rotor.CurrentDamage == 30.0 and rotor.IsDestroyed()
        assert wing.CurrentDamage == pytest.approx(15.0)   # 30 * 0.5
        assert body.CurrentDamage == pytest.approx(7.5)    # 15 * 0.5
        assert not wing.IsDestroyed() and not body.IsDestroyed()
        assert not asm.IsPlatformDestroyed()
        # 吸收伤害 = 各部件实际吸收之和
        assert absorbed == pytest.approx(30.0 + 15.0 + 7.5)
        assert asm.GetDestroyedComponentIds() == ["Rotor_01"]

    def test_root_destroyed_by_accumulated_damage(self):
        """向上传递累积后再补刀，根部件摧毁 ⇒ 平台摧毁"""
        asm = _build_tiered_assembly()
        asm.ApplyDamage("Rotor_01", 30.0)
        assert asm.GetComponent("MainBody_01").CurrentDamage == pytest.approx(7.5)

        asm.ApplyDamage("MainBody_01", 192.5)  # 7.5 + 192.5 = 200 = MaxDamage
        assert asm.GetComponent("MainBody_01").IsDestroyed()
        assert asm.IsPlatformDestroyed()

    def test_critical_component_destroyed_destroys_platform(self):
        """非根关键部件（电池）摧毁 ⇒ 平台摧毁"""
        asm = FPlatformAssembly(PlatformId="UGV_DMG", RootComponentId="Chassis_01")
        asm.AddComponent(FPlatformComponent(
            ComponentId="Chassis_01", ComponentType="MainBody", MaxDamage=150.0,
        ))
        asm.AddComponent(FPlatformComponent(
            ComponentId="Battery_01", ComponentType="Battery",
            MaxDamage=30.0, ParentComponentId="Chassis_01", bIsCritical=True,
        ))

        assert not asm.IsPlatformDestroyed()
        asm.ApplyDamage("Battery_01", 30.0)
        assert asm.GetComponent("Battery_01").IsDestroyed()
        assert asm.IsPlatformDestroyed()

    def test_damage_unknown_component_noop(self):
        asm = _build_tiered_assembly()
        assert asm.ApplyDamage("NOT_EXIST", 100.0) == 0.0
        assert asm.GetOverallDamageRatio() == 0.0

    def test_destroyed_platform_motion_frozen(self):
        """平台摧毁后 platform_tick 冻结：不再朝目标移动"""
        asm = FPlatformAssembly(PlatformId="DRONE_FRZ", RootComponentId="Body_01")
        asm.AddComponent(FPlatformComponent(
            ComponentId="Body_01", ComponentType="MainBody",
            MaxDamage=100.0, bIsCritical=True,
        ))
        asm.AddComponent(FPlatformComponent(
            ComponentId="Battery_01", ComponentType="Battery",
            MaxDamage=10.0, ParentComponentId="Body_01", bIsCritical=True,
        ))

        drone = _make_drone("DRONE_FRZ", assembly=asm)
        drone.set_target_motion((300.0, 0.0, 50.0), speed=10.0)

        for _ in range(10):
            drone.platform_tick(DT)  # 0.2s → 位移 2m
        assert drone.get_position()[0] == pytest.approx(2.0, abs=1e-6)
        assert not drone.is_destroyed()

        absorbed = drone.apply_damage(10.0, "Battery_01")
        assert absorbed == pytest.approx(10.0)
        assert drone.is_destroyed()

        frozen = drone.get_position()
        for _ in range(10):
            drone.platform_tick(DT)
        assert drone.get_position() == frozen
        assert drone.get_speed() == 0.0


class TestSopIndependence:
    """多平台 SOP 独立推进"""

    def test_sop_steps_advance_sequentially_per_platform(self):
        """每累计 1.0s 推进一步；两平台步数不同 ⇒ 状态不同"""
        drone = _make_drone("DRONE_SOP")
        ugv = _make_ugv("UGV_SOP")

        assert drone.get_sop_context().CurrentStep == ESopStep.None_
        assert drone.advance_sop(1.0) == ESopStep.PreCheck  # 首次进入 PreCheck
        assert drone.advance_sop(1.0) == ESopStep.Unlock
        assert drone.advance_sop(1.0) == ESopStep.Start

        assert ugv.advance_sop(1.0) == ESopStep.PreCheck    # 只推进了一次

        assert drone.get_sop_context().CurrentStep == ESopStep.Start
        assert ugv.get_sop_context().CurrentStep == ESopStep.PreCheck

    def test_sop_partial_dt_accumulates(self):
        """自定义步长 2.0s：dt 需累计满才推进"""
        quad = QuadrupedPlatform(
            platform_id="QUAD_SOP", gait_mode="Walk",
            position=(0.0, 0.0, 0.45), sop_step_duration_sec=2.0,
        )
        assert quad.advance_sop(1.0) == ESopStep.PreCheck
        assert quad.advance_sop(1.0) == ESopStep.PreCheck   # 累计 1.0 < 2.0
        assert quad.advance_sop(1.0) == ESopStep.Unlock     # 累计 2.0 → 推进

    def test_full_sop_completes_and_stops(self):
        """走完全部 12 步后置 bSopFinished，不越界不报错"""
        drone = _make_drone("DRONE_FULL")
        step = drone.advance_sop(1.0)  # PreCheck
        for _ in range(11):            # 剩余 11 步到 PostCheck
            step = drone.advance_sop(1.0)
        assert step == ESopStep.PostCheck
        assert not drone.get_sop_context().bSopFinished

        step = drone.advance_sop(1.0)  # 最后一步完成
        ctx = drone.get_sop_context()
        assert step == ESopStep.PostCheck and ctx.bSopFinished
        assert drone.advance_sop(1.0) == ESopStep.PostCheck  # 结束后保持

    def test_manager_advance_all_sop_keeps_platforms_independent(self):
        """管理器统一推进后，单独多推一步只影响该平台"""
        manager = FpvPlatformManager()
        drone = _make_drone("DRONE_M")
        ugv = _make_ugv("UGV_M")
        manager.register_platform(drone)
        manager.register_platform(ugv)

        for _ in range(2):
            manager.advance_all_sop(1.0)
        assert drone.get_sop_context().CurrentStep == ESopStep.Unlock
        assert ugv.get_sop_context().CurrentStep == ESopStep.Unlock

        drone.advance_sop(1.0)  # 只推无人机
        assert drone.get_sop_context().CurrentStep == ESopStep.Start
        assert ugv.get_sop_context().CurrentStep == ESopStep.Unlock
