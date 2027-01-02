# FPV War — §61 平台间对射 (engages.engage_platforms 对装) 机检 (EXECUTION_LOG §61)
#
# §60 阵营闸立了"友军不被猎", 但平台对平台**根本没有捕获线**——蓝对红编不成互殴。
# 本批把 §54 还击阵地火力面 (曳光/火控/弹仓/盲射全复用) 扩到敌对平台:
# engages.engage_platforms=true + faction 不同 = 纯配置编成互猎, 缺省关=存量零变。
# 口径钉:
# ①候选面统一"最近者胜": BGD 提到块外, 阵地/对装两段共享上界 (不分层各咬各的);
# ②无空靶才看地面 (对人对阵地火力优先, §54 同款); 自免/残骸免/§60 阵营闸同源;
# ③威胁注册不写 (THREAT 是我方无人机受威胁的空中语义, §50/§54 同款不扩散);
# ④开火日志三分: 高炮(阵地)/雷达站(阵地)/敌平台(Label=PlatformId §57 同源)。
from pathlib import Path
import json

REPO = Path(__file__).resolve().parents[1]
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
ON = REPO / "plans" / "scenarios" / "platforms_vs_test.json"
OFF = REPO / "plans" / "scenarios" / "platforms_vs_off_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestAcquireLoop:
    def _vs(self):
        return _read(PLAT).split("if (!Best && bEngagePlatforms)")[1].split("\n\t}")[0]

    def test_gated_and_hostile_only(self):
        v = self._vs()
        assert "N == this" in v                          # 自免
        assert "IsAliveFPV_Implementation" in v          # 残骸免
        assert "if (!FpvEngage::HostileTo(this, N)) continue;" in v   # §60 闸同源
        assert "LineOfSightClear(Muzzle, N->GetActorLocation())" in v
        assert "ReportThreatLock" not in v and "ReportThreatClear" not in v   # 地面语义不写 THREAT

    def test_shared_nearest_bound(self):
        c = _read(PLAT)
        # BGD 提块外 (对装段读的是阵地段筛余的上界 → 全局最近), 且对装段用 D > BGD 剪
        assert "float BGD = EngagementRangeCm * SensorScale;" in c.split("if (!Best && bEngagePosition)")[0]
        assert "if (D > BGD) continue;" in self._vs()

    def test_fire_log_three_way(self):
        c = _read(PLAT)
        assert 'TEXT("高炮(阵地)")' in c and 'TEXT("雷达站(阵地)")' in c
        assert 'TEXT("敌平台(%s)")' in c and "FpvEngage::Label(BestGround)" in c


class TestConfigPlane:
    def test_signature_and_member(self):
        h = _read(PLAT_H)
        assert "bool bInEngagePlatforms = false" in h
        assert "bool bEngagePlatforms = false;" in h
        c = _read(PLAT)
        assert "bEngagePlatforms = bInEngagePlatforms;" in c
        assert "阵地=%d 对装=%d" in c   # 配置面登记日志可取证

    def test_manifest_key(self):
        g = _read(GM)
        assert 'TryGetBoolField(TEXT("engage_platforms"), EngVsPlat)' in g
        assert "bool EngVsPlat = false;" in g            # 缺省关=存量零变
        assert "EngAmmoId, EngPos, EngVsPlat);" in g     # 透传


class TestScenarioPair:
    def test_only_difference_is_the_key(self):
        on, off = json.loads(_read(ON)), json.loads(_read(OFF))
        assert [e["spawn_radius_m"] for e in on["platforms"]] == [200, 280]   # 相距 80m < 射程 150
        assert on["platforms"][0]["faction"] == 3   # 蓝军自定义阵营 (vs apc 缺省 1 = 敌对)
        assert all(on["platforms"][i]["engages"]["engage_platforms"] for i in (0, 1))
        for a, b in zip(on["platforms"], off["platforms"]):
            ea, eb = json.loads(json.dumps(a)), json.loads(json.dumps(b))   # 深拷贝: 剪键不伤原树
            ea["engages"].pop("engage_platforms", None)
            eb["engages"].pop("engage_platforms", None)
            assert ea == eb   # 几何/阵营/火力全同, 唯一差=engage_platforms 键
