# FPV War — §56 电子对抗耦合雷达致盲 (干扰语义接敌方预警网) 机检 (EXECUTION_LOG §56)
#
# §48 干扰环只压平台告警网, §52 又留了"环不覆盖雷达地面探测"的口径缝 (§48-③/§52-⑤
# 同款登记)。本批统一: 干扰环罩到哪, 哪段**预警数据链**就哑——
# ①雷达站环内全静默 (空中锁+地面通报两链): 致盲边沿撤锁撤报 (站体被毁同款撤法,
#   不撤会挂喂死目标), 解除后从干净状态重锁;
# ②高炮环内拒收雷达喂 (NotifyRadarTarget/Surface 双入口), 光电自猎不经此路——
#   特性裁: EW 打数据链不打光电。
# 配置面零新增键: 复用 §48 jammer_radius_m (编成面"改配置不改代码"口径保持)。
# 冒烟实证时序: 致盲期零喂零射 → 巡逻出环解除当帧 detect → surf-fire。
from pathlib import Path
import json

REPO = Path(__file__).resolve().parents[1]
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
RADAR = REPO / "Source" / "FPVWar" / "AI" / "FpvRadarStation.cpp"
RADAR_H = REPO / "Source" / "FPVWar" / "AI" / "FpvRadarStation.h"
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
SCEN = REPO / "plans" / "scenarios" / "platforms_ew_test.json"
SCEN_OFF = REPO / "plans" / "scenarios" / "platforms_ew_off_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestJamHelper:
    def test_static_location_jammed(self):
        # 静态环判: 雷达站/高炮无平台身份, 借环判坐标; 残骸环随毁失效 (§48 同款滤)
        body = _read(PLAT).split("bool AFpvCombatPlatform::LocationJammed")[1].split("\n}")[0]
        assert "J->JammerRadiusCm <= 0.f || J->bDestroyedPlatform" in body
        assert "FVector::Dist2D(J->GetActorLocation(), Loc)" in body
        assert "static bool LocationJammed(UWorld* W, const FVector& Loc);" in _read(PLAT_H)

    def test_member_isjammed_untouched(self):
        # §48 成员版四滤零改动 (test_jammer 原钉不破)
        body = _read(PLAT).split("bool AFpvCombatPlatform::IsJammed() const")[1].split("\n}")[0]
        assert "J == this" in body


class TestRadarBlinding:
    def _gate(self):
        return _read(RADAR).split("void AFpvRadarStation::Tick")[1].split("\n}\n")[0]

    def test_blind_gates_before_scan(self):
        t = self._gate()
        # 环判在感知节拍之前 → 致盲期空中/地面两链整体不跑
        assert t.index("LocationJammed") < t.index("感知节拍")
        assert "if (bJamBlinded) return;" in t
        assert "bool bJamBlinded = false;" in _read(RADAR_H)

    def test_blind_edge_releases_locks(self):
        t = self._gate()
        # 致盲边沿: 空锁撤 (LOST 日志+威胁撤销+撤共享), 地报撤 (SurfaceNotified 清零)
        assert "LOST quad=%s (干扰致盲)" in t
        assert "ShareToGuns();   // 撤走预警网共享 (死站同款)" in t
        assert "surface lost (干扰致盲)" in t
        assert "SurfaceNotified = nullptr;" in t
        assert "LockProgress = 0.f; LostTimer = 0.f;" in t   # 解除后干净重锁

    def test_edge_logs_both_ways(self):
        t = self._gate()
        assert "干扰致盲——探测链全停" in t
        assert "干扰解除——探测恢复" in t


class TestGunFeedRejection:
    def test_helper_and_both_entries(self):
        g = _read(AAA)
        helper = g.split("bool AFpvAntiAirGun::JamBlocksRadarFeed()")[1].split("\n}")[0]
        assert "LocationJammed(GetWorld(), GetActorLocation())" in helper
        # 空中喂/地面通报双入口都拒 (光电自猎不经 Notify, 天然免疫)
        assert g.count("if (JamBlocksRadarFeed()) return;") == 2
        assert "干扰致盲——预警接收停 (光电自猎不受影响)" in g


class TestScenarios:
    def test_scenario_pair(self):
        on = json.loads(SCEN.read_text(encoding="utf-8"))
        off = json.loads(SCEN_OFF.read_text(encoding="utf-8"))
        # 零新配置键: 就是 §48 的 jammer_radius_m
        assert on["platforms"][0]["jammer_radius_m"] == 60
        assert "jammer_radius_m" not in off["platforms"][0]
