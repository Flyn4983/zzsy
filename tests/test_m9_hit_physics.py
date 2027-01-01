# FPV War — M9 命中物理反馈机检（EXECUTION_LOG §35）
#
# 钉"接线真实存在且形状正确"：受击反馈入口、脱附+开模拟+冲量三件套、
# 到点复位回挂、摧毁残骸 PhysicsOnly、参数化面全在；调用方 HitDirection
# 供向（爆点/高炮）反向钉。运行证据走 UE 冒烟 [M9] 日志 grep（另录）。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HDR = REPO / "Source" / "FPVWar" / "Combat" / "FpvTargetActor.h"
SRC = REPO / "Source" / "FPVWar" / "Combat" / "FpvTargetActor.cpp"
DET = REPO / "Source" / "FPVWar" / "Combat" / "FpvDetonationComponent.cpp"
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestM9Wiring:
    def test_params_parameterized(self):
        """M9 全参数化（平台"改配置不改代码"口径）：开关+4 数值 UPROPERTY。"""
        h = _read(HDR)
        for p in ("bM9PhysicsFeedback", "HitReactionSeconds",
                  "HitImpulseCmPerDamage", "HitImpulseMaxCmS",
                  "DebrisImpulseCmS"):
            assert p in h, f"M9 参数缺失: {p}"
        assert 'Category = "FPV|M9"' in h

    def test_damage_entry_triggers_reaction(self):
        """ApplyFpvDamage：未致死且开关开 → BeginHitReaction；致死 → Kill。"""
        body = _read(SRC).split("ApplyFpvDamage_Implementation")[1].split("\n}")[0]
        assert "BeginHitReaction(Request)" in body
        assert "bM9PhysicsFeedback" in body
        assert "Kill();" in body

    def test_reaction_detach_simulate_impulse(self):
        """受击三件套：脱附(挂不动父体上开模拟无效)+开模拟+速度型冲量。"""
        s = _read(SRC)
        fx = s.split("void AFpvTargetActor::BeginHitReaction")[1].split("\n}")[0]
        assert fx.count("DetachFromComponent(FDetachmentTransformRules::KeepWorldTransform)") == 2
        assert fx.count("SetSimulatePhysics(true)") == 2
        assert "AddImpulse" in fx and "bVelChange" in fx
        assert "AddAngularImpulseInDegrees" in fx
        # 幂等护栏：反应中再受击不重存复位基准
        assert "bInHitReaction" in fx
        # HitDirection 零向量兜底（FPV_TEST_DETONATE 路径即零向量）
        assert "IsNearlyZero" in fx

    def test_reaction_restores_and_kill_keeps_debris(self):
        """到点关模拟回挂复位；反应中阵亡不回挂（残骸归 Kill 管线）。"""
        s = _read(SRC)
        end = s.split("void AFpvTargetActor::EndHitReaction")[1].split("\n}")[0]
        assert end.count("SetSimulatePhysics(false)") == 2
        assert end.count("SetRelativeTransform") == 2
        assert "bDead" in end
        kill = s.split("void AFpvTargetActor::Kill()")[1].split("\n}")[0]
        assert "MakePhysicsDebris(BodyMesh" in kill
        assert "MakePhysicsDebris(TurretMesh" in kill
        # 关开关保旧行为：else 分支保留 SetActorEnableCollision(false)
        assert "SetActorEnableCollision(false)" in kill
        # 冒烟判据日志在案
        assert "[M9] 摧毁残骸物理" in kill

    def test_debris_query_off_physics_on(self):
        """残骸 PhysicsOnly：查询关(不被锁定/Overlap/挡 Visibility 线)物理开(落地翻滚)。"""
        debris = _read(SRC).split("void AFpvTargetActor::MakePhysicsDebris")[1].split("\n}")[0]
        assert "ECollisionEnabled::PhysicsOnly" in debris
        assert "SetSimulatePhysics(true)" in debris
        assert "DetachFromComponent" in debris


class TestM9Suppliers:
    def test_hit_direction_supplied_by_callers(self):
        """伤害请求供向（否则反馈只能随机兜底）：爆点径向+高炮弹速向。"""
        assert "Req.HitDirection = (A->GetActorLocation() - Loc).GetSafeNormal();" in _read(DET)
        assert "Req.HitDirection = Velocity.GetSafeNormal();" in _read(AAA)
