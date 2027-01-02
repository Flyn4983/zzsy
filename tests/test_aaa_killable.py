# FPV War — §55 高炮可摧毁 (阵地资产进受击面, 最小阵营口径) 机检 (EXECUTION_LOG §55)
#
# §54 平台还击只能打雷达站——高炮是 AActor 灰盒不实现 IFpvDamageable, 阵地"被打坏"
# 做不到 (§54-①)。本批高炮挂最小毁伤树 (整车血, 雷达站同款, 部位树登记后续):
# 承伤面三条路 — ①无人机撞击/HE 破片 (DetonationComponent 的 IFpvDamageable 接口面
# 自动接通); ②平台直射 (解析路 Target=高炮) + 流弹扫掠物理面分支; ③HE 溅射名单
# 扩雷达站+高炮 (解 §54-③)。**最小阵营**: 发射方是高炮 → 流弹/破片不判别的炮
# (防炮群互撕自发拆台); 雷达站不享豁免 (§54 编成责任口径)。摧毁=交战全停+顶翻
# 姿态+威胁边沿撤销; 高炮不在 Targets 计分链 (打炮计分/选靶候选面登记后续)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
AAA_H = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.h"
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestGunHealth:
    def test_interface_declared(self):
        h = _read(AAA_H)
        assert "public IFpvDamageable" in h
        assert 'float MaxHealth = 200.f;' in h          # 拍定值登记 (≈AP 60 × 4 发)
        assert "void KillGun();" in h

    def test_health_init_and_kill_stops_everything(self):
        g = _read(AAA)
        begin = g.split("void AFpvAntiAirGun::BeginPlay()")[1].split("\n}")[0]
        assert "Health = MaxHealth;" in begin
        kill = g.split("void AFpvAntiAirGun::KillGun()")[1].split("\n}")[0]
        assert "bGunDestroyed = true;" in kill
        assert "Target = nullptr;" in kill and "SurfaceTarget = nullptr;" in kill
        assert "State = EFpvAaaState::Idle;" in kill
        # Tick 卫在威胁上报块之后 (撤销边沿必须先跑)
        tick = g.split("void AFpvAntiAirGun::Tick(float Dt)")[1].split("\n}")[0]
        assert tick.index("ReportThreatClear") < tick.index("if (bGunDestroyed) return;")

    def test_notify_guards(self):
        g = _read(AAA)
        assert "if (bGunDestroyed) return;   // §55 死炮不应喂" in g
        assert "if (bGunDestroyed) return;   // §55 死炮不接管" in g


class TestDamageSurfaceSync:
    def _tracer_tick(self):
        return _read(AAA).split("void AFpvTracerProjectile::Tick")[1].split("\n}\n")[0]

    def test_analytic_recall_and_naming(self):
        tick = self._tracer_tick()
        assert "Cast<AFpvAntiAirGun>(Target)" in tick          # 死者回收在途弹
        assert 'bGunHit ? TEXT("高炮")' in tick                 # 命中行命名统一 (§50 口径)

    def test_sweep_branch_with_squad_exemption(self):
        tick = self._tracer_tick()
        assert "else if (AFpvAntiAirGun* G = Cast<AFpvAntiAirGun>(Hit.GetActor()))" in tick
        assert "GetOwner()->IsA<AFpvAntiAirGun>()" in tick      # 同门豁免
        assert "HIT 高炮 (流弹)" in tick
        # 雷达站分支保持不豁免 (§54)
        assert "HIT 雷达站 (流弹)" in tick

    def test_splash_includes_position(self):
        splash = _read(AAA).split("void AFpvTracerProjectile::DetonateSplash")[1].split("\n}\n")[0]
        assert "TActorIterator<AFpvRadarStation>" in splash     # 解 §54-③
        assert "TActorIterator<AFpvAntiAirGun>" in splash
        assert "bShooterIsGun" in splash                        # 破片同门豁免


class TestPlatformHuntGun:
    def test_ground_targets_include_guns(self):
        # §55 BestGround 从"仅雷达站"扩到双类 (三向三角闭环: 炮猎平台 ↔ 平台猎炮/雷达)
        t = _read(PLAT).split("void AFpvCombatPlatform::EngagementTick")[1].split("\n}\n")[0]
        assert "AActor* BestGround = nullptr;" in t
        assert "TActorIterator<AFpvRadarStation>" in t          # §54 雷达循环保留
        assert "TActorIterator<AFpvAntiAirGun>" in t
        assert "BestGround->IsA<AFpvAntiAirGun>() ? TEXT(\"高炮(阵地)\")" in t
