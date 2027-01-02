# FPV War — §54 平台还击阵地 (三向对抗最后一向) 机检 (EXECUTION_LOG §54)
#
# §50 开"阵地→平台", 但平台挨打不还手 (三向缺 "平台→阵地")。本批 engages 条目
# 加 engage_position (缺省 false=存量零变): 无空靶时平台火控猎最近雷达站
# (射程/视野锥/LOS 与获空靶同款口径; 无人机优先=对称于高炮空中优先)。
# 目标面裁量: 雷达站=阵地网节点 (可摧毁+已在 Targets 计分链); 装甲/坦克靶不进
# 物理判伤面 (出厂靶被平台顺手清空会污染清场判定); 高炮不可摧毁灰盒登记后续。
# 威胁注册不写 (THREAT=空中语义, §50 同款)。曳光弹判伤两处同步: 解析路雷达
# 死者回收在途弹; 扫掠物理面 Hit.GetActor() 扩 AFpvRadarStation (无 IFF 沿 §50)。
from pathlib import Path
import json

REPO = Path(__file__).resolve().parents[1]
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
SCEN = REPO / "plans" / "scenarios" / "platforms_retaliate_test.json"
SCEN_OFF = REPO / "plans" / "scenarios" / "platforms_retaliate_off_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestRetaliationConfig:
    def test_default_off(self):
        h = _read(PLAT_H)
        assert "bool bEngagePosition = false;" in h
        # 尾置默认参: 存量调用点文本零改动
        assert "bool bInEngagePosition = false" in h and "bool bInEngagePlatforms = false" in h   # §61 尾参扩列, 缺省全关不变

    def test_manifest_field(self):
        g = _read(GM)
        assert 'TryGetBoolField(TEXT("engage_position"), EngPos)' in g
        assert "ConfigureEngagement(true, EngRangeM, EngIntS, EngDmg, EngFovDeg, EngAmmoId, EngPos, EngVsPlat);" in g   # §61 对装透传


class TestRetaliationEngagement:
    def _tick(self):
        return _read(PLAT).split("void AFpvCombatPlatform::EngagementTick")[1].split("\n}\n")[0]

    def test_ground_hunt_gated_by_no_air(self):
        t = self._tick()
        # 无人机优先 (Best 才不猎地) + 配置门 + 与获空靶同款三条件
        assert "if (!Best && bEngagePosition)" in t
        assert "AFpvRadarStation* R = *It;" in t
        assert "R->IsAliveFPV_Implementation()" in t
        assert "if (!LineOfSightClear(Muzzle, R->GetActorLocation())) continue;" in t

    def test_fire_gate_includes_ground(self):
        t = self._tick()
        assert "if (!Best && !BestGround && BlindLeft <= 0) return;" in t
        # 弹上 Target 直填雷达站 (解析路对 IFpvDamageable 通用)
        assert "Best ? static_cast<AActor*>(Best) : BestGround" in t
        assert "雷达站(阵地)" in t   # 开火日志独立分支 (不混盲射扣发)

    def test_no_threat_registration_for_ground(self):
        # 威胁注册边沿仍只由空靶 Best 驱动 (ground 分支在其后且不经 ReportThreat*)
        t = self._tick()
        edge = t[t.index("if (!!Best != bEngagingNow)"): t.index("§54 还击阵地")]
        assert "BestGround" not in edge
        assert t.index("§54 还击阵地") > t.index("ReportThreatLock")   # 地猎在注册边沿之后


class TestTracerDamageSurface:
    def test_radar_sweep_branch(self):
        tick = _read(AAA).split("void AFpvTracerProjectile::Tick")[1].split("\n}\n")[0]
        assert "else if (AFpvRadarStation* R = Cast<AFpvRadarStation>(Hit.GetActor()))" in tick
        assert "Execute_ApplyFpvDamage(R, Req);" in tick
        # 装甲/坦克类 AFpvTargetActor 不进扫掠判伤面 (清场判定保护, 口径钉)
        assert "AFpvTargetActor* T = Cast<AFpvTargetActor>(Hit.GetActor())" not in tick

    def test_radar_dead_inflight_recall(self):
        tick = _read(AAA).split("void AFpvTracerProjectile::Tick")[1].split("\n}\n")[0]
        assert "Cast<AFpvRadarStation>(Target)" in tick   # 死者回收在途弹 (四旋/平台对等)


class TestScenarios:
    def test_scenario_pair(self):
        on = json.loads(SCEN.read_text(encoding="utf-8"))
        off = json.loads(SCEN_OFF.read_text(encoding="utf-8"))
        assert on["platforms"][0]["engages"]["engage_position"] is True
        assert "engage_position" not in off["platforms"][0]["engages"]
