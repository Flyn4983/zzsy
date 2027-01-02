# FPV War — §50 三向对抗·高炮对地搜猎 (猎在局平台) 机检 (EXECUTION_LOG §50)
#
# §39/§40 三处登记的残留闭环: 平台猎无人机, 无人机猎平台, 但阵地武器只盯无人机。
# 本批高炮加对地搜猎链: 空中目标永远优先 (获空即让位), 空域空了转猎在局平台;
# SurfaceSightCm 默认 0=整链休眠存量零变。曳光弹(全场景共用)两处升级: 装甲判径
# 覆盖参 + 扫掠物理面判伤平台 (流弹/直射同路, 无我识别口径变更已登记)。钉:
# ①默认关与扫描钩 (!SurfaceTarget 防 0.3s 节拍重置点射束, 实测坑); ②空中优先
# 让位与互斥; ③地靶火控 (MotionState×100 + ½gt², 不动 Kalman) 与 LOS 看护 3s;
# ④曳光弹 Init 第 6 参 (旧调用点文本零改动) 与残骸豁免; ⑤扫掠判伤 (直射/流弹
# 双标签) 且威胁注册口径不受对地链污染 (State 仅空猎写)。运行证据走 UE 冒烟
# acquire plat/lose plat/击毁 与基线对照零 surface 日志 grep (另录)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
AAA_H = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.h"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestSurfaceChain:
    def test_default_off_and_scan_hook(self):
        h = _read(AAA_H)
        assert "float SurfaceSightCm = 0.f" in h          # 默认休眠 → 存量口径零变
        c = _read(AAA)
        # 空中扫描落空才转地扫; 已有猎物不重扫 (重扫 0.3s 反复重置 SurfBurstLeft, 实测坑)
        assert "if (!Best && !SurfaceTarget && SurfaceSightCm > 0.f) ScanAndAcquireSurface();" in c

    def test_air_priority(self):
        body = _read(AAA).split("void AFpvAntiAirGun::Tick")[1].split("\n}\n")[0]
        # 地靶链整条在 !Target 分支内; 空中一获 → 让位清猎物
        assert body.index("if (!Target)") < body.index("AdvanceSurfaceTracking(Dt);")
        assert "[AAA] surface-hunt yield" in body
        assert "SurfaceTarget = nullptr; SurfBurstLeft = 0; SurfLosTimer = 0.f;" in body
        # 威胁注册口径不污染: 只认空中 Target (对地交战不改 State → 不上报"锁住玩家")
        assert "(State != EFpvAaaState::Idle) && IsValid(Target)" in body

    def test_ground_fire_control(self):
        body = _read(AAA).split("FVector AFpvAntiAirGun::PredictedAimSurface")[1].split("\n}")[0]
        # 平台自持积分不走 MovementComponent → 自家 MotionState (m/s→cm/s ×100)
        assert "GetMotionState().Velocity * 100.f" in body
        assert "0.5f * GravityCm * OutFlightTime * OutFlightTime" in body   # 与空猎同款弹道抬高
        adv = _read(AAA).split("void AFpvAntiAirGun::AdvanceSurfaceTracking")[1].split("\n}\n")[0]
        assert "SurfLosTimer > 3.f" in adv          # LOS 看护 3s 弃猎 (与空猎 radar-fed 对等口径)


class TestTracerUpgrades:
    def test_init_override_and_wreck_exemption(self):
        h = _read(AAA_H)
        assert "float InTargetRadiusOverrideCm = 0.f)" in h   # 尾置默认参: 旧调用点文本零改动
        body = _read(AAA).split("void AFpvTracerProjectile::Init")[1].split("\n}")[0]
        assert "if (InTargetRadiusOverrideCm > 0.f) TargetRadiusCm = InTargetRadiusOverrideCm;" in body
        tick = _read(AAA).split("void AFpvTracerProjectile::Tick")[1].split("\n}\n")[0]
        # 残骸豁免: 在途弹不对已毁平台结算 (四旋口径的地靶对等)
        assert "else if (const AFpvCombatPlatform* P = Cast<AFpvCombatPlatform>(Target))" in tick
        assert "!P->IsAliveFPV_Implementation()" in tick

    def test_sweep_damage_no_iff(self):
        tick = _read(AAA).split("void AFpvTracerProjectile::Tick")[1].split("\n}\n")[0]
        # 扫掠物理面判伤: 无我识别 (敌我曳光弹都判 — §40 曳光弹"穿过平台"基线口径已变, 登记)
        assert "Cast<AFpvCombatPlatform>(Hit.GetActor())" in tick
        assert "IFpvDamageable::Execute_ApplyFpvDamage(P, Req);" in tick
        # §51 判伤对象=被打者本身 (原按弹上 Target 结算: 扫中别人还给自家靶记账的口径洞);
        # 物理面可达即 P≠Target (Target 的伤走解析路先 Destroy), 故流弹为唯一标签
        assert ' (流弹)")' in tick and "对地直击" not in tick
        # 场地豁免: 航迹标记面无挡弹物理语义 (§44 LOS 同款, 冒烟实锤弹被 FpvFlightField 拦爆)
        assert "for (TActorIterator<AFpvFlightField> FIt(W); FIt; ++FIt) Params.AddIgnoredActor(*FIt);" in tick
        # 地靶出膛: 装甲判径 150cm (无人机 25cm 解析球套不上 3m 车体)
        sf = _read(AAA).split("void AFpvAntiAirGun::SurfaceFireTick")[1].split("\n}\n")[0]
        assert "Tr->Init(MuzzleLoc, Dir * ProjSpeedCmS, SurfaceTarget, HitDamage, &Ammo, 150.f);" in sf
        assert "surf-fire" in sf


class TestConfigPlane:
    def test_env_knob(self):
        g = _read(GM)
        assert 'GetEnvironmentVariable(TEXT("FPV_AAA_SURFACE_M"))' in g
        assert "Gun->SurfaceSightCm = UseM * 100.f;" in g   # §53: env 值经 "env>manifest" 合并后落入
        # 阵地参数进数据面 (scenario/DataTable) 登记后续 → 本轮仅 env 面
