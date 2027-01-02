# FPV War — §51 HE 溅射 (破片球) + 载体口径三连修 机检 (EXECUTION_LOG §51)
#
# 弹药表加 SplashRadiusCm/SplashDamage (0=不炸, AP/存量行与资产表零改动); 曳光弹
# 解析命中/物理撞物两处起爆, 破片对四旋+在局平台按中心距线性衰减 (直射靶与发射者
# 豁免, 无 IFF)。冒烟把"配了不响"的深坑一路刨到底, 连根修三处载体口径:
# ①部件 scale 把 cm 数直接当 scale → 部件吹大 100× (轮 6m/车体 65m, 物理扫掠在
#   几十米外拦爆弹), 修 ScaleCm×0.01 (命中面此前全走解析球故隐性); ②抛散残骸
#   PhysicsOnly 仍块 Visibility 通道扫掠 → Ignore 全通道+WorldStatic 承托; ③曳光弹
# 扫掠不豁免航迹场地 (§44 LOS 豁免的漏网), 弹被无形场地面拦爆。钉:
# 字段默认值/HE 拍定值/起爆点×2/豁免名单/衰减式/Explosive 类型/流弹判伤对象=被打者
# (原按弹上 Target 记账的口径洞)/scale 修正/残骸放行/编成钉位字段 (近失冒烟确定性)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
AAA_H = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.h"
AMMO = REPO / "Source" / "FPVWar" / "Combat" / "FpvAmmoTypes.cpp"
AMMO_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvAmmoTypes.h"
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestSplashRow:
    def test_row_fields_default_off(self):
        h = _read(AMMO_H)
        # 0=无溅射: AP/平台/存量行与资产表旧行 (FindRow 反序列化缺省) 全部不挂破片
        assert "float SplashRadiusCm = 0.f" in h
        assert "float SplashDamage = 0.f" in h

    def test_he_row_values(self):
        c = _read(AMMO)
        # HE 行升格真破片弹: 8m/峰值 40 线性衰减 (拍定值登记 — 平台即试验场)
        assert "He.SplashRadiusCm = 800.f;" in c
        assert "He.SplashDamage = 40.f;" in c


class TestSplashDetonation:
    def _det(self):
        return _read(AAA).split("void AFpvTracerProjectile::DetonateSplash")[1].split("\n}")[0]

    def test_guards_and_exemptions(self):
        d = self._det()
        assert "if (SplashRadiusCm <= 0.f || SplashDamage <= 0.f) return;" in d
        # 直射靶 (伤已结算不重复吃) + 发射者豁免; 名单=四旋+在局平台 (阵地基建不吃破片口径登记)
        assert "if (!A || A == Target || A == GetOwner()) return;" in d
        assert "for (TActorIterator<AFpvQuadPawn> It(W); It; ++It)" in d
        assert "for (TActorIterator<AFpvCombatPlatform> It(W); It; ++It)" in d

    def test_linear_falloff_and_type(self):
        d = self._det()
        assert "SplashDamage * (1.f - D / SplashRadiusCm)" in d
        assert "Req.Type = EFpvDamageType::Explosive;" in d   # 破片=爆炸类 (与爆点管线同口径)

    def test_detonate_at_both_hit_paths(self):
        tick = _read(AAA).split("void AFpvTracerProjectile::Tick")[1].split("\n}\n")[0]
        assert "DetonateSplash(Closest);" in tick       # 解析直射起爆
        assert "DetonateSplash(Hit.ImpactPoint);" in tick   # 撞物起爆 (近失主杀伤)
        init = _read(AAA).split("void AFpvTracerProjectile::Init")[1].split("\n}")[0]
        assert "SplashRadiusCm = Ammo->SplashRadiusCm;" in init   # 弹种随弹

    def test_stray_damage_targets_hit_actor_not_ammo_target(self):
        # §51 口径洞修复: 原流弹分支按弹上 Target 结算 — 扫中别人还给自家靶记账
        tick = _read(AAA).split("void AFpvTracerProjectile::Tick")[1].split("\n}\n")[0]
        sweep = tick[tick.index("SweepSingleByChannel"):]
        assert "Execute_ApplyFpvDamage(P, Req);" in sweep
        assert "GetActorLocation() - Target" not in sweep[: sweep.index("Execute_ApplyFpvDamage(P, Req)")]


class TestCarrierFixes:
    def test_part_scale_cm_to_unit(self):
        # 灰盒部件 ScaleCm 是 cm 数而基础网格=100cm — 原直设 scale 吹大 100× (冒烟 fat-comp 实锤)
        c = _read(PLAT)
        assert "M->SetRelativeScale3D(ScaleCm * 0.01f);" in c

    def test_flung_part_no_trace_block(self):
        c = _read(PLAT)
        # PhysicsOnly 拦不住按 ObjectType 响应的通道扫掠 → 显式放行; 地面仍承托 (防穿地)
        assert "M->SetCollisionResponseToAllChannels(ECR_Ignore);" in c
        assert "M->SetCollisionResponseToChannel(ECC_WorldStatic, ECR_Block);" in c

    def test_flight_field_no_bullet_block(self):
        # 航迹场地=视觉标记面: §44 LOS 豁免的漏网, 弹道扫掠同款 (冒烟 blocking-hit from FpvFlightField)
        c = _read(AAA)
        assert "for (TActorIterator<AFpvFlightField> FIt(W); FIt; ++FIt) Params.AddIgnoredActor(*FIt);" in c


class TestPinnedSpawn:
    def test_pin_fields(self):
        g = _read(GM)
        # 近失冒烟靠随机环带碰不出 (三台被 FindOpenSpot 挪散 30m+ 实测) → 钉位字段+跳寻路
        assert 'TEXT("spawn_azimuth_deg")' in g
        assert 'TEXT("spawn_radius_m")' in g
        assert "if (bPinAz) Ang = PinAzDeg + 2.f * i;" in g
        assert "if (bPinR)  R = PinRadiusM * 100.f;" in g
        assert "[PLAT] pinned" in g
