# FPV War — §69 同阵营"友军化"全闸口冒烟补证 (§60-③ 残留闭环) 机检
#
# §60 阵营闸落码后只在机检里"方向钉"过，冒烟面只跑过 faction=3 的敌对向 (§61 互殴)。
# 本批一场景四方编成 (platforms_faction_filter_test.json) 把 6 道闸 + 告警闸的
# 友军向一次跑穿: 蓝化车(0)不咬无人机 / 红双车(3)互不咬 / 诱饵(1)告警异阵营不传 /
# 守备化车(2)雷达与高炮双哑 (同窗探得到 230m 外的异阵营车=灵敏度对照)。
# 机检两层: ①闸口代码形钉 (方向反了=友军变靶, 是阵营系统最贵的错); ②想定形钉
# (四方阵营齐、哨戒面开、蓝化车 engages 开——缺一个证据面就退化为平凡真)。
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ENG = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngageTarget.h"
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
RADAR = REPO / "Source" / "FPVWar" / "AI" / "FpvRadarStation.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
SCN = REPO / "plans" / "scenarios" / "platforms_faction_filter_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestFactionSemantics:
    """FactionOf 映射 + HostileTo 从严兜底 (识别不出按敌对——宁误击友不静默放敌)"""

    def test_factionof_map(self):
        e = _read(ENG)
        # §71: quad 阵营改读机体字段 (缺省 0=我方, 存量零变; 红机=生成方覆写)
        assert "Cast<AFpvQuadPawn>(A)) return Q->GetFaction();" in e
        assert "if (A->IsA<AFpvAntiAirGun>()) return 2;" in e
        assert 'T->TargetKind == TEXT("radar") ? 2 : 1' in e   # 固定靶=敌对散户; 雷达站=守备

    def test_hostile_strict_on_unknown(self):
        assert "return F1 < 0 || F2 < 0 || F1 != F2;" in _read(ENG)


class TestPlatformGates:
    """平台四候选面: 同阵营 continue (不猎)。方向钉 = !HostileTo → continue"""

    def test_drone_facet(self):
        assert "if (!FpvEngage::HostileTo(this, Q)) continue;" in _read(PLAT)

    def test_radar_facet(self):
        assert "if (!FpvEngage::HostileTo(this, R)) continue;" in _read(PLAT)

    def test_gun_facet(self):
        assert "if (!FpvEngage::HostileTo(this, G)) continue;" in _read(PLAT)

    def test_platform_facet(self):
        assert "if (!FpvEngage::HostileTo(this, N)) continue;   // §60 只咬敌对阵营" in _read(PLAT)

    def test_alert_gates_inverted(self):
        """告警向反闸: 敌对 continue (敌军听不到你的死讯)——与猎闸方向相反, 抄错即泄密"""
        assert "if (FpvEngage::HostileTo(this, N)) continue;" in _read(PLAT)


class TestGarrisonGates:
    """守备双闸 (对空中恒敌存量零变; 对平台=友军化闸)"""

    def test_aaa_air_and_surface(self):
        c = _read(AAA)
        assert c.count("if (!FpvEngage::HostileTo(this, Q)) continue;") == 1   # 空中
        assert "if (!FpvEngage::HostileTo(this, P)) continue;" in c            # 猎地

    def test_radar_air_and_surface(self):
        c = _read(RADAR)
        assert "if (!FpvEngage::HostileTo(this, Q)) continue;" in c
        assert "if (!FpvEngage::HostileTo(this, P)) continue;" in c


class TestManifestOverride:
    def test_faction_key_and_log(self):
        gm = _read(GM)
        assert 'TryGetNumberField(TEXT("faction"), D)' in gm
        assert "P->SetFaction(Faction);" in gm
        assert "阵营覆写 faction=%d" in gm


class TestScenarioShape:
    """想定形钉: 四方阵营齐 + 哨戒面开 + 蓝化车火力开 (证据面防退化)"""

    def _j(self):
        return json.loads(SCN.read_text(encoding="utf-8"))

    def test_four_factions_covered(self):
        facs = [p["faction"] for p in self._j()["platforms"]]
        assert sorted(set(facs)) == [0, 1, 2, 3]
        # 红双车 count=2 (互不咬闸口需同阵营两台同场)
        assert next(p for p in self._j()["platforms"] if p["platform_id"] == "tank_pivot")["count"] == 2

    def test_shooter_with_drone_facet_has_engages(self):
        """蓝化车 (faction 0) engages 必须开——关了闸口证据退化为平凡真 (不开火当然不打无人机)"""
        apc = next(p for p in self._j()["platforms"] if p["faction"] == 0)
        assert apc["engages"]["engage_platforms"] is True

    def test_surface_patrol_on(self):
        """④阳性对照依赖地面哨戒 (缺省 0=只打空, 首跑扑空教训)"""
        pos = self._j()["position"]
        assert pos["radar_surface_m"] > 0 and pos["aaa_surface_m"] > 0

    def test_static_geometry(self):
        """全员 speed=0 定点——几何弦长注释 (告警圈 300m/射程 250m 判定) 才可复算"""
        for p in self._j()["platforms"]:
            assert p["speed_mps"] == 0.0
