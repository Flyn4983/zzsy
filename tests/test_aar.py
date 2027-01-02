# FPV War — §68 AAR 战后报告 (§63-②/§65-②/§66-① 三挂账并闭) 机检
#
# §63 阵营账/§65 记分板/§67 战役账本都只"活着的时候"能看, 任务终局那一帧反而没汇总
# (战果散在长日志里 grep)。本批在 CheckMissionState 两终局支路 (达成/未竟) 各成稿
# AAR: 分数=单局差 (Score 是生涯账), 阵营行=§67 战役账本差值 (剔掉往轮累计, 门控关
# 时快照本就空=等价全量), 经济=现值快照。全行走 [AAR] 前缀日志 (nullrhi 取证面) +
# LastAarLines (HUD 结算面板消费, BeginMission 清行 = 面板自然收起)。
# 冒烟靠 FPV_TEST_KILL_ALL 清场真触发达成路 (连跑两进程钉 R2 差值剔往轮: 阵营0 杀
# +5 而非 4+5=9)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
GM_H = REPO / "Source" / "FPVWar" / "FpvWarGameMode.h"
HUD = REPO / "Source" / "FPVWar" / "Hud" / "FpvWarHud.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestSchema:
    """对外字段: HUD 读 LastAarLines/AarAtTime; 内部快照 4 枚 (private)"""

    def test_public_aar_fields(self):
        h = _read(GM_H)
        assert "UPROPERTY(BlueprintReadOnly, Category = \"FPV|War\") TArray<FString> LastAarLines;" in h
        assert "UPROPERTY(BlueprintReadOnly, Category = \"FPV|War\") float AarAtTime = -100.f;" in h

    def test_snapshot_members(self):
        h = _read(GM_H)
        assert "int32 ScoreAtMissionStart = 0;" in h
        assert "float MissionStartReal = 0.f;" in h
        assert "TMap<int32, int32> LedgerK0, LedgerL0;" in h
        assert "void EmitAar(bool bComplete);" in h


class TestBeginMissionSnapshot:
    """开局快照: 分数/时锚/战役账本 → AAR 取差; 同时清上一局面板行"""

    def _snap(self):
        return _read(GM).split("§68 AAR 快照")[1].split("const FFpvMissionDef Def")[0]

    def test_all_four_snapshotted(self):
        s = self._snap()
        assert "ScoreAtMissionStart = Score;" in s
        assert "MissionStartReal = W->GetRealTimeSeconds();" in s
        assert "LedgerK0 = FactionKills;" in s
        assert "LedgerL0 = FactionLosses;" in s

    def test_clears_prior_panel(self):
        assert "LastAarLines.Reset();" in self._snap()


class TestEmitCallers:
    def test_complete_branch(self):
        # 达成支路: bMissionComplete=true 后先成稿再 Save
        seg = _read(GM).split("bMissionComplete = true;")[1].split("GetWorldTimerManager")[0]
        assert "EmitAar(true);" in seg

    def test_failed_branch(self):
        seg = _read(GM).split("bMissionFailed = true;")[1].split("FAILED")[0]
        assert "EmitAar(false);" in seg


class TestEmitAarBody:
    def _body(self):
        return _read(GM).split("void AFpvWarGameMode::EmitAar")[1].split("\n}")[0]

    def test_score_is_single_mission_delta(self):
        assert "Score - ScoreAtMissionStart" in self._body()

    def test_faction_delta_subtracts_campaign_snapshot(self):
        """战役账本差值: 剔掉往轮累计 (门控关时快照空=等价全量, 门控开才是"单局")"""
        b = self._body()
        assert "FactionKills.FindRef(F) - LedgerK0.FindRef(F)" in b
        assert "FactionLosses.FindRef(F) - LedgerL0.FindRef(F)" in b

    def test_union_sorted_zero_skip(self):
        b = self._body()
        assert "for (const TPair<int32, int32>& K : FactionKills) Facs.Add(K.Key);" in b
        assert "for (const TPair<int32, int32>& K : FactionLosses) Facs.Add(K.Key);" in b
        assert "Sorted.Sort();" in b
        assert "if (DK == 0 && DL == 0) continue;" in b   # 本局零变阵营不占行

    def test_economy_snapshot_line(self):
        b = self._body()
        assert "钱袋 %d credits · 库存 ×%d" in b
        assert "Econ->GetCredits()" in b and "Econ->GetStock(StockKeyFpv)" in b

    def test_anchors_then_log_prefix(self):
        b = self._body()
        assert "AarAtTime = W ? static_cast<float>(W->GetRealTimeSeconds()) : 0.f;" in b
        assert 'UE_LOG(LogTemp, Display, TEXT("[AAR] %s"), *Line);' in b


class TestHudPanel:
    """结算面板: 终局态 + 有稿才画, 行游标续位, 封顶 MaxAarRows, 一次性取证按成稿锚"""

    def _blk(self):
        return _read(HUD).split("§68 结算面板")[1].split("void AFpvWarHud::DrawSignalBar")[0]

    def test_gated_on_terminal_state_with_draft(self):
        b = self._blk()
        assert "(GM->bMissionComplete || GM->bMissionFailed) && GM->LastAarLines.Num() > 0" in b

    def test_row_cap_and_cursor(self):
        b = self._blk()
        assert "constexpr int32 MaxAarRows = 5;" in b
        assert "FMath::Min(GM->LastAarLines.Num(), MaxAarRows)" in b
        assert "RowY += 17.f * Sc;" in b

    def test_forensic_log_keyed_on_draft_time(self):
        b = self._blk()
        assert "static float sAarLoggedAt = -1.f;" in b
        assert "if (GM->AarAtTime != sAarLoggedAt)" in b
        assert "[HUD账] 结算面板上线" in b


class TestKillFeed:
    """§75 逐目标明细 (§68-②): 两入账点各一行, 开局快照差值剔往轮, 上限 10 行防爆"""

    def test_members(self):
        h = _read(GM_H)
        assert "TArray<FString> KillFeed;" in h
        assert "int32 KillFeedAtStart = 0;" in h

    def test_snapshot_with_ledger(self):
        """剔往轮必须与账本快照同函数同刻——错位即重复计数"""
        s = _read(GM).split("LedgerK0 = FactionKills;")[1].split("\n\n")[0]
        assert "KillFeedAtStart = KillFeed.Num();" in s

    def test_both_ledger_sites_feed(self):
        """靶/机体两入账面都出明细 (只钉一处=机体类又成盲区)"""
        tgt = _read(GM).split("void AFpvWarGameMode::HandleTargetDestroyed")[1].split("\n}\n")[0]
        quad = _read(GM).split("void AFpvWarGameMode::HandleQuadDestroyed")[1].split("\n}\n")[0]
        assert "KillFeed.Add(" in tgt and "〔代杀〕" in tgt
        assert "KillFeed.Add(" in quad and "〔自灭〕" in quad

    def test_emit_aar_cap_and_diff(self):
        b = _read(GM).split("void AFpvWarGameMode::EmitAar")[1].split("\n}\n")[0]
        assert "KillFeed.Num() - KillFeedAtStart" in b
        assert "FMath::Min(NF, 10)" in b
        assert "另 %d 条" in b   # 超限收拢行 (取证锚)
