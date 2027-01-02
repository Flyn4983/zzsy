# FPV War — §52 雷达猎平台 (地面探测通报) 机检 (EXECUTION_LOG §52)
#
# 雷达站此前只盯空 (§2)。本批加地面探测链: SurfaceDetectRangeCm (默认 0=休眠存量
# 零变, env FPV_RADAR_SURFACE_M 部署面把手) — 活平台+半径+LOS (场地豁免随空中链
# 同款 bLosIgnoreTerrain) → 最近一台通报 600m 预警网内高炮 (接口 NotifyRadarSurface
# 新虚方法)。口径: 地面是"发现即通报"的电子目标, 不走锁定链/威胁注册 (反空威胁
# 语义 §50 不污染); 高炮四道门自裁 (猎物活/空中优先/§50 主开关仍关着不听/已有
# 猎物不抢), 接管距离不受自家 SurfaceSightCm 限制 (预警网=看得远, 弹道由物理面裁)。
# 冒烟实证: AAA 视距 120m 时 src=self 零捕, 雷达 500m 喂 → src=radar 130m 咬上开火。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RAD = REPO / "Source" / "FPVWar" / "AI" / "FpvRadarStation.cpp"
RAD_H = REPO / "Source" / "FPVWar" / "AI" / "FpvRadarStation.h"
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
AAA_H = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.h"
IFACE = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirAware.h"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestRadarSurfaceScan:
    def test_default_dormant(self):
        h = _read(RAD_H)
        # 默认 0=休眠: 存量世界雷达仍只盯空 (冒烟默认轮零 surface 日志实证)
        assert "float SurfaceDetectRangeCm = 0.f;" in h

    def test_scan_criteria(self):
        c = _read(RAD)
        f = c.split("AFpvCombatPlatform* AFpvRadarStation::FindCandidateSurface")[1].split("\n}")[0]
        assert "P->IsAliveFPV_Implementation()" in f
        assert "if (Dist > BestDist) continue;" in f
        # LOS 场地豁免随空中链同款开关; 平台有实体碰撞体, 命中目标自身算通视
        assert "if (bLosIgnoreTerrain)" in f
        assert "&& Hit.GetActor() != P) continue;" in f

    def test_notify_not_lock(self):
        # 通报链不碰威胁注册 (ReportThreatLock 只属于空中锁定)
        t = _read(RAD).split("void AFpvRadarStation::Tick")[1]
        surf = t[t.index("§52 地面探测链"):]
        assert "ReportThreat" not in surf
        assert "Execute_NotifyRadarSurface(*It, Surf);" in surf
        assert "> 60000.f" in surf   # 与空中共享同网同半径 (600m 预警网)

    def test_log_dedup(self):
        # 0.25s 节拍每拍通报 → 日志只在目标变化时打 (防刷屏, §50 节拍教训同款)
        assert "if (Surf != SurfaceNotified)" in _read(RAD)


class TestGunAcceptance:
    def _impl(self):
        return _read(AAA).split("void AFpvAntiAirGun::NotifyRadarSurface_Implementation")[1].split("\n}")[0]

    def test_four_gates(self):
        f = self._impl()
        assert "if (!Plat || !Plat->IsAliveFPV_Implementation()) return;" in f
        # 空中优先 + 已有猎物不抢 + §50 对地主开关仍是一票否决 (雷达只增视野不改开关)
        assert "if (Target || SurfaceTarget || SurfaceSightCm <= 0.f) return;" in f
        assert "SurfBurstLeft = BurstRounds;" in f
        assert "src=radar" in f

    def test_distance_not_gated_by_own_sight(self):
        # 接管不复查 SurfaceSightCm 距离上限 (预警网=看得远)。§58 修订: 唯一的距离门
        # = 弹道射程包络 SurfaceBallisticReachCm (弹够不够), SurfaceSightCm 只留
        # <=0 主开关一票否决——原"物理面自然丢"转正为明裁 (test_ballistic_gate 详钉)
        f = self._impl()
        assert "BestDist" not in f                          # 无自扫同款视距候选环
        assert "SurfaceSightCm >" not in f                  # 视距只作主开关不作距离门
        assert "FeedDist > SurfaceBallisticReachCm()" in f  # §58 唯一距离门=包络


class TestConfigPlane:
    def test_env_hook(self):
        g = _read(GM)
        assert 'TEXT("FPV_RADAR_SURFACE_M")' in g
        assert "R->SurfaceDetectRangeCm = UseM * 100.f;" in g   # §53: env>manifest 合并值

    def test_interface_method(self):
        i = _read(IFACE)
        assert "void NotifyRadarSurface(AFpvCombatPlatform* Plat);" in i
        assert "class AFpvCombatPlatform;" in i
        assert "virtual void NotifyRadarSurface_Implementation(AFpvCombatPlatform* Plat) override;" in _read(AAA_H)
