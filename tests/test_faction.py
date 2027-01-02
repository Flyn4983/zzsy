# FPV War — §60 阵营(敌我)系统 机检 (EXECUTION_LOG §60)
#
# "作战对抗平台"此前只有玩家 vs 靶场: 捕获/喂靶/告警全是无条件敌对。本批立
# 阵营锚: 0=玩家侧(无人机) 1=在局平台缺省(在野敌对——对玩家/阵地皆敌=存量语义
# 零变) 2=阵地守备(雷达站/高炮)。manifest `faction` 覆写平台值, 与守备同值=
# "友军化" (不被探/被猎/被喂/不进锁定锥)。口径切分钉:
# ①阵营只管**捕获/喂靶/告警网/锁定候选**的敌我判定; 流弹/破片误伤 (§55 同门
#   豁免) 与干扰环/声学是物理面轴, 不阵营化 (§60 最重要裁量——混淆两轴会误改
#   §54"雷达站不享豁免"语义);
# ②识别不出者按敌对 (从严);
# ③告警网方向: 只走同阵营 (滤敌对报文——敌军电台听不到你的死讯);
#   捕获面方向: 只咬敌对 (滤友军);
# ④战果归属脊柱: 整体摧毁瞬间登记 Request.Instigator (凶手日志), 计分管线不动。
from pathlib import Path
import json

REPO = Path(__file__).resolve().parents[1]
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
HELP = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngageTarget.h"
RADAR = REPO / "Source" / "FPVWar" / "AI" / "FpvRadarStation.cpp"
GUN = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
SUB = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngagementSubsystem.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
ON = REPO / "plans" / "scenarios" / "platforms_faction_test.json"
OFF = REPO / "plans" / "scenarios" / "platforms_faction_off_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestFactionAnchor:
    def test_mapping(self):
        h = _read(HELP)
        # §71: quad 阵营改读机体字段 (缺省 0=我方, 存量零变; 红机=生成方覆写)
        assert "Cast<AFpvQuadPawn>(A)) return Q->GetFaction();" in h
        assert "Cast<AFpvCombatPlatform>(A)) return P->GetFaction();" in h
        assert "if (A->IsA<AFpvAntiAirGun>()) return 2;" in h
        # 雷达靶=守备同阵营, 固定靶=在野敌对散户 (§52 雷达自家靶不探自家逻辑外置)
        assert 'return T->TargetKind == TEXT("radar") ? 2 : 1;' in h

    def test_unknown_is_hostile(self):
        h = _read(HELP)
        # 从严: 识别不出 (−1) 一律敌对——阵营化不许制造"谁都打不着"的真空
        assert "return F1 < 0 || F2 < 0 || F1 != F2;" in h
        assert "return F2 < 0 || Faction != F2;" in h   # 无 self actor 版 (玩家=0 定义域)


class TestAcquisitionGates:
    def test_platform_hunts_only_hostile(self):
        c = _read(PLAT)
        # 空靶/雷达/高炮三条捕获线各有阵营闸 (缺省 1 vs 0/2 = 恒敌 → 存量零变)
        assert "HostileTo(this, Q)) continue;" in c
        assert c.count("HostileTo(this, R)) continue;") == 1
        assert c.count("HostileTo(this, G)) continue;") == 1

    def test_alert_net_same_faction_only(self):
        # 方向钉: 告警是"滤掉敌对" (HostileTo→continue), 与捕获面 (非敌对→continue) 相反
        c = _read(PLAT)
        bc = c.split("int32 AFpvCombatPlatform::BroadcastAlert")[1].split("\n}")[0]
        assert "if (FpvEngage::HostileTo(this, N)) continue;" in bc

    def test_radar_both_chains_gated(self):
        r = _read(RADAR)
        assert r.count("if (!FpvEngage::HostileTo(this, Q)) continue;") == 1   # 空中链
        assert r.count("if (!FpvEngage::HostileTo(this, P)) continue;") == 1   # 地面喂靶链
        assert '#include "../Engagement/FpvEngageTarget.h"' in r

    def test_gun_both_chains_gated(self):
        g = _read(GUN)
        assert g.count("if (!FpvEngage::HostileTo(this, Q)) continue;") == 1   # 对空
        assert g.count("if (!FpvEngage::HostileTo(this, P)) continue;") == 1   # 对地
        assert '#include "../Engagement/FpvEngageTarget.h"' in g

    def test_player_side_skips_allied(self):
        # 自动索敌 (SelectBest=玩家锁定锥, 阵营 0 定义域) + 选靶器 (§72 阵营参数化,
        # 玩家路缺省 FromFaction=0 存量零变, 红机路传机体阵营) 两候选面同闸
        s = _read(SUB)
        assert s.count("HostileToFaction(0, A)) return;") == 1
        assert "HostileToFaction(FromFaction, A)) return;" in s

    def test_physics_axis_not_factioned(self):
        # §55 同门豁免是"发射者是谁"的物理判据, 不得被阵营闸替换或叠加
        g = _read(GUN)
        assert "同门豁免" in g
        assert g.count("FpvEngage::HostileTo") == 2   # 只在两个捕获循环, 破片/曳光判伤面零染指


class TestKillAttribution:
    def test_last_killer_spine(self):
        c = _read(PLAT)
        # 死讯广播之前登记 (DestroyPlatform 内日志要读它)
        body = c.split("FFpvDamageResult AFpvCombatPlatform::ApplyFpvDamage_Implementation")[1]
        assert body.index("LastKiller = Request.Instigator") < body.index("DestroyPlatform();")
        assert "凶手=%s" in body
        assert 'LastKiller.IsValid() ? *GetNameSafe(LastKiller.Get()) : TEXT("未知")' in body
        h = _read(PLAT_H)
        assert "TWeakObjectPtr<AActor> LastKiller;" in h
        assert "int32 Faction = 1;" in h   # 缺省 1=在野敌对存量
        assert "void SetFaction(int32 F) { Faction = F; }" in h


class TestConfigPlane:
    def test_manifest_key_default_stale(self):
        g = _read(GM)
        assert 'TryGetNumberField(TEXT("faction")' in g
        assert "int32 Faction = 1;" in g          # 缺省不调 SetFaction=存量零变
        assert "P->SetFaction(Faction);" in g
        assert "if (Faction != 1)" in g

    def test_scenario_pair(self):
        # 几何全同 (270/340 都在雷达(0,300) 近侧 30/40m), 唯一差=faction 键
        on, off = json.loads(_read(ON)), json.loads(_read(OFF))
        assert [e["spawn_radius_m"] for e in on["platforms"]] == [270, 340]
        assert [e["spawn_radius_m"] for e in off["platforms"]] == [270, 340]
        assert on["platforms"][0]["platform_id"] == "dog-quad"
        assert on["platforms"][0]["faction"] == 2   # 近侧=守备友军 (雷达应跳过喂远侧)
        assert all("faction" not in e for e in off["platforms"])   # 对照=喂最近
