# FPV War — §62 战果分账 (代杀不记账) 机检 (EXECUTION_LOG §62)
#
# §61 让装备互殴后, §41 "谁打都记玩家账" 从简化变成**缺陷**: 蓝红互喷死一台,
# 玩家白捡 200 分 + 2000 金。本批在战果咽喉 (HandleTargetDestroyed 是唯一入账
# 口: 固定靶/雷达/平台/高炮四条毁报管线全汇于此) 裁账:
# ①归属链 AttributionOf: Instigator 系弹 → 沿 Owner 上溯到射手 (SP.Owner 口径
#   §50/§54/§61 同源); **溯不到 = 照旧记账** (ZAP 测试钩子/固定靶旧路径不误伤);
# ②开枪者阵营 ≠ 0 (不在玩家侧) → 代杀: 不计分不折现不播杀, 只留 [WAR] 取证行;
#   阵营 0 的编成资产 (玩家指挥所部) 拆阵地 = 照常入账 (一拒一收);
# ③脊柱同款: 高炮血量清零瞬间也登记 LastKiller (平台 §60 同款, 死讯广播前)。
from pathlib import Path
import json

REPO = Path(__file__).resolve().parents[1]
HELP = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngageTarget.h"
GUN = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
GUN_H = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.h"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
KILL = REPO / "plans" / "scenarios" / "platforms_vs_kill_test.json"
OWN = REPO / "plans" / "scenarios" / "platforms_own_gun_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestAttributionChain:
    def test_owner_walk(self):
        h = _read(HELP)
        body = h.split("inline const AActor* AttributionOf")[1].split("\n\t}")[0]
        # 三类射手就地命中; 弹沿 Owner 上溯; 溯不到 null (调用方照旧记账)
        assert "X->IsA<AFpvQuadPawn>() || Cast<AFpvCombatPlatform>(X) || X->IsA<AFpvAntiAirGun>()" in body
        assert "X = X->GetOwner();" in body
        assert "return nullptr;" in body


class TestGunSpine:
    def test_last_killer_before_death_broadcast(self):
        g = _read(GUN)
        assert g.index("LastKiller = Request.Instigator") < g.index("KillGun()")
        h = _read(GUN_H)
        assert "TWeakObjectPtr<AActor> LastKiller;" in h
        assert "const AActor* GetLastKiller() const { return LastKiller.Get(); }" in h


class TestLedgerGate:
    def test_gate_before_scoring(self):
        g = _read(GM)
        fn = g.split("void AFpvWarGameMode::HandleTargetDestroyed")[1].split("\n}\n")[0]
        # 裁账必须先于 Score 入账 (咽喉单点, 四管线共用)
        assert fn.index("代杀") < fn.index("Score += ScoreValue")
        assert "Killer && FpvEngage::HostileToFaction(0, Killer)" in fn
        # 两类有归属链的猎物; 固定靶/雷达站无 LastKiller → 走兜底照旧 (§62 登记)
        assert "Cast<AFpvCombatPlatform>(Target)) Killer = FpvEngage::AttributionOf(P->GetLastKiller())" in fn
        assert "Cast<AFpvAntiAirGun>(Target))   Killer = FpvEngage::AttributionOf(G->GetLastKiller())" in fn

    def test_forensic_log(self):
        g = _read(GM)
        fn = g.split("void AFpvWarGameMode::HandleTargetDestroyed")[1].split("\n}\n")[0]
        assert "玩家账不计" in fn and "阵营%d(%s)→阵营%d" in fn


class TestLedgerBoard:
    """§63 逐阵营战果账本: 与玩家账本独立, 代杀也记阵营账"""

    def test_board_members(self):
        h = _read(GM.parent / "FpvWarGameMode.h")
        assert "TMap<int32, int32> FactionKills;" in h
        assert "TMap<int32, int32> FactionLosses;" in h

    def test_ledger_both_branches(self):
        fn = _read(GM).split("void AFpvWarGameMode::HandleTargetDestroyed")[1].split("\n}\n")[0]
        # 账本先于代杀 return (代杀也记账) 且先于 Score (两本账独立)
        assert fn.index("[WAR账]") < fn.index("玩家账不计")
        assert fn.index("[WAR账]") < fn.index("Score += ScoreValue")
        assert "FactionKills.FindOrAdd(KF)" in fn and "FactionLosses.FindOrAdd(VF)" in fn
        assert "Killer ? FpvEngage::FactionOf(Killer) : 0" in fn   # 归属不可解析记阵营0
        assert "bProxyKill ? 1 : 0" in fn   # 账行自带代杀旗 (AAR 分面)


class TestScenarioPair:
    def test_kill_pair(self):
        k = json.loads(_read(KILL))
        assert k["platforms"][0]["faction"] == 3
        assert all(e["engages"]["engage_platforms"] for e in k["platforms"])
        assert all("faction" not in e or e["faction"] != 0 for e in k["platforms"])   # 全非玩家侧 → 必代杀

    def test_own_pair(self):
        o = json.loads(_read(OWN))
        p = o["platforms"][0]
        assert p["faction"] == 0 and p["engages"]["engage_position"]   # 玩家侧资产拆阵地 → 必入账
        assert p["engages"]["shot_damage"] >= 60   # AP 60/1s: 雷达 250hp/高炮 200hp 30s 内双杀确定性
