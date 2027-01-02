# FPV War — §64 毁伤树功能降级 (件毁→按角色扣功能) 机检 (EXECUTION_LOG §64)
#
# §37 分体毁伤只把件毁画在外观上 (抛件+伤色), 功能面纹丝不动: 掉光腿照跑, 打烂
# 炮管照射, 撅掉桅杆照打。本批把"部件→功能"接上: 角色由 component_type 就地推导
# (FpvDamageRoleOf, 不新增数据字段 → 新装备仍只改配置), 三维降级:
# ①机动 = 存活机动件/总数, <50% 归零 (平移与朝向双冻结);
# ②火控 = 存活比 → 射击间隔 ÷比例, 全毁=停机 (咬上/威胁注册保留);
# ③感知 = 存活比 → 交战视距 ×比例, 全毁=致盲。
# 生成器侧同步: 炮塔/炮身/耳轴骨骼原落 Unknown → 现推 Weapon (数据在生成器长,
# registry 不手改)。总开关 manifest "damage_tree" (缺省关=存量零变)。
from pathlib import Path
import json

REPO = Path(__file__).resolve().parents[1]
GEN = REPO / "tools" / "build_platform_asset_registry.py"
TYPES_H = REPO / "Source" / "FPVWar" / "Platform" / "FpvPlatformTypes.h"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
REG = REPO / "plans" / "scenarios" / "platform_asset_registry.json"
ON = REPO / "plans" / "scenarios" / "platforms_dtree_test.json"
OFF = REPO / "plans" / "scenarios" / "platforms_dtree_off_test.json"
FRZ = REPO / "plans" / "scenarios" / "platforms_dtree_freeze_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestRoleDerivation:
    """角色从 component_type 推导: 不加数据字段, 词表缺口在生成器补"""

    def test_enum_and_mapper(self):
        h = _read(TYPES_H)
        body = h.split("inline EPlatformDamageRole FpvDamageRoleOf")[1]
        body = body.split("\n}")[0]
        for e in ("Mobility", "FireControl", "Sensor"):
            assert f"return EPlatformDamageRole::{e};" in body
        # 行走→机动 / 武器→火控 / 感知件→感知
        assert "case EPlatformComponentType::Leg:" in body
        assert "case EPlatformComponentType::Weapon:     return EPlatformDamageRole::FireControl;" in body
        assert "case EPlatformComponentType::Radar:      return EPlatformDamageRole::Sensor;" in body
        assert "return EPlatformDamageRole::None;" in body   # 兜底: 认不出=不惩罚

    def test_generator_infers_gun_parts_as_weapon(self):
        """registry 词表本就有 Weapon, 但命名推断漏了炮塔/炮身 → 火控维度无件可降"""
        g = _read(GEN)
        for kw in ('"turret"', '"gun"', '"barrel"', '"muzzle"'):
            assert kw in g, f"生成器命名推断缺 {kw}"
        reg = json.loads(_read(REG))
        guns = [(p["platform_id"], x["component_id"])
                for p in reg["platforms"] for x in p["parts"]
                if x["component_type"] == "Weapon"]
        assert len(guns) >= 6, f"registry 应见 ≥6 个 Weapon 件, 实得 {guns}"
        pairs = set(guns)
        assert ("tank_pivot", "TurretRing") in pairs and ("tank_pivot", "BarrelPivot") in pairs
        assert ("apc-8x8", "Turret") in pairs and ("apc-8x8", "Gun") in pairs


class TestScales:
    """降级公式与边沿重算: 承伤后 (件毁边沿) 重算, 残骸不降"""

    def test_formula(self):
        c = _read(PLAT)
        body = c.split("void AFpvCombatPlatform::RecomputeDamageTreeScales")[1].split("\n}")[0]
        assert "FpvDamageRoleOf(P.ComponentType)" in body
        assert "!C->bIsDestroyed" in body                      # 存活口径=毁伤树事实
        assert "(M < 0.5f) ? 0.f : M" in body                  # 机动 <50% 归零 (拍定值)
        # 无该类件 → 1: 无此维度不受此维度惩罚 (狗无炮 ≠ 狗被扣光)
        assert "MobT ? static_cast<float>(MobA) / MobT : 1.f" in body

    def test_edge_after_damage_not_on_wreck(self):
        c = _read(PLAT)
        # 整体摧毁分支里不重算 (残骸不降), else 分支承伤边沿重算
        dead = c.split("if (IsPlatformDestroyed())")[1].split("else")[0]
        edge = c.split("else\n\t{")[1].split("PropagateAlert")[0]
        assert "RecomputeDamageTreeScales" not in dead
        assert "if (bDamageTree) RecomputeDamageTreeScales();" in edge

    def test_paralysis_zeros_telemetry(self):
        c = _read(PLAT)
        body = c.split("void AFpvCombatPlatform::RecomputeDamageTreeScales")[1]
        assert "MotionState.SpeedMps = 0.f;" in body           # 敌火控提前量不按残骸末速估
        assert "MotionState.Velocity = FVector::ZeroVector;" in body


class TestGates:
    """三维作用点: 只在开火闸门拦火控 (保留观测), 机动拦平移+偏航两处, 感知拦候选距离"""

    def test_fire_gate(self):
        c = _read(PLAT)
        assert "if (FireScale <= 0.f) return;" in c            # 火控件全毁=停机
        assert "FireCooldown = FireIntervalS / FMath::Max(FireScale, 0.01f);" in c
        # 停机在咬上/威胁注册之后: 降级不撤观测 (注释口径)
        gate = c.split("if (FireScale <= 0.f) return;")[0]
        assert "BestGround" in gate

    def test_mobility_gates_both_segments(self):
        c = _read(PLAT)
        assert c.count("PatrolSpeedMps > 0.f && MobilityScale > 0.f") == 2   # 平移+偏航
        assert "PatrolSpeedMps * MobilityScale" in c                          # 同比减速

    def test_sensor_shrinks_both_candidate_lanes(self):
        c = _read(PLAT)
        # 空靶链与地面链 (阵地/对装共用 BGD) 两条候选面同口径缩
        assert c.count("EngagementRangeCm * SensorScale") == 2


class TestConfigSurface:
    """缺省关=存量零变; manifest 键开; 件数登记进配置面日志"""

    def test_defaults_off(self):
        h = _read(PLAT_H)
        assert "bool  bDamageTree = false;" in h
        assert "float MobilityScale = 1.f;" in h
        assert "void ConfigureDamageTree(bool bEnable);" in h

    def test_manifest_key(self):
        gm = _read(GM)
        assert 'TryGetBoolField(TEXT("damage_tree")' in gm
        assert "P->ConfigureDamageTree(true);" in gm

    def test_registry_log_line(self):
        c = _read(PLAT)
        assert "毁伤树=开 机动件=%d 火控件=%d 感知件=%d" in c
        assert "毁伤降级 机动=%d%% 火力=%d%% 感知=%d%%" in c


class TestScenarios:
    """ON/OFF 想定对: 唯一差 = damage_tree 键; 冻结补证想单独在"""

    def test_on_off_pairs_except_key(self):
        on = json.loads(_read(ON))
        off = json.loads(_read(OFF))
        assert len(on["platforms"]) == len(off["platforms"]) >= 2
        for a, b in zip(on["platforms"], off["platforms"]):
            a2, b2 = dict(a), dict(b)
            assert a2.pop("damage_tree", None) is True, f"{a['platform_id']} ON 侧缺 damage_tree"
            assert "damage_tree" not in b2, f"{b['platform_id']} OFF 侧混入 damage_tree"
            assert a2 == b2, f"{a['platform_id']} 除 damage_tree 外不许有别差"

    def test_covers_all_three_dims(self):
        """三档角色至少各有一台被点名: 狗=机动+感知, apc/tank=机动+火控"""
        reg = {p["platform_id"]: p for p in json.loads(_read(REG))["platforms"]}

        def roles(pid):
            out = set()
            for x in reg[pid]["parts"]:
                t = x["component_type"]
                if t in ("Wheel", "Track", "Leg"):
                    out.add("mob")
                elif t == "Weapon":
                    out.add("fire")
                elif t in ("Sensor", "Camera", "Radar"):
                    out.add("sen")
            return out

        on = json.loads(_read(ON))
        seen = set()
        for p in on["platforms"]:
            assert p.get("damage_tree") is True
            seen |= roles(p["platform_id"])
        assert seen == {"mob", "fire", "sen"}, f"冒烟对未覆盖全三维: {seen}"

    def test_freeze_scenario(self):
        """机动冻结专证: 狗纯靶 + 慢射低伤 → 已瘫未死窗口留给 TRACE"""
        frz = json.loads(_read(FRZ))
        dogs = [p for p in frz["platforms"] if p["platform_id"] == "dog-quad"]
        assert dogs and dogs[0].get("damage_tree") is True
        assert "engages" not in dogs[0], "冻结证里狗必须纯靶 (不开火才看得清纯机动)"
        tanks = [p for p in frz["platforms"] if p["platform_id"] == "tank_pivot"]
        assert tanks[0]["engages"]["shot_damage"] <= 4, "高伤会让狗一瞬齐死, 留不下冻结窗口"
