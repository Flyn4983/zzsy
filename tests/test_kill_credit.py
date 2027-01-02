# FPV War — §41 在局平台击毁入战果账 机检 (EXECUTION_LOG §41)
#
# §36~§40 玩家可锁定/可击毁在局平台, 但击毁零计分零折现零播报 (挂账仅固定靶/雷达)。
# 本批把平台击毁并入固定靶同款 HandleTargetDestroyed 管线。钉: ①平台摧毁广播委托
# (两参 AActor*+赏金, 生成器侧绑定); ②赏金走 manifest score_value (配置面);
# ③结算播报名同源化 (FpvEngage::Label, 弃"非靶类静默空名"); ④清场判定隔离 —
# 平台是额外战果, 计死不清场 (CountAliveTargets 不认平台); ⑤ZAP phase2 确定性补射
# (承伤件随站位漂, 击毁证据不再概率化)。运行证据走 [FPV] 击毁/[ECON] credits 日志 (另录)。
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
MANIFEST = REPO / "plans" / "scenarios" / "platforms_infield_default.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestDestroyBroadcast:
    def test_delegate_shape(self):
        h = _read(PLAT_H)
        assert ("DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams("
                "FOnFpvPlatformDestroyed, AActor*, Platform, int32, ScoreValue)") in h
        assert "FOnFpvPlatformDestroyed OnPlatformDestroyed" in h
        assert "void SetKillScore(int32 V)" in h
        assert "int32 KillScore = 150;" in h

    def test_destroy_platform_broadcasts(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::DestroyPlatform()")[1].split("\n}")[0]
        assert "OnPlatformDestroyed.Broadcast(this, KillScore)" in body
        # 幂等钉: 广播在 bDestroyedPlatform 早退之后 (二次摧毁不重复入账)
        assert body.index("bDestroyedPlatform") < body.index("Broadcast")


class TestManifestBounty:
    def test_all_entries_have_score(self):
        m = json.loads(_read(MANIFEST))
        vals = {e["platform_id"]: e["score_value"] for e in m["platforms"]}
        assert all(v > 0 for v in vals.values())
        assert vals["tank_pivot"] > vals["apc-8x8"] > vals["dog-quad"], "赏金应随价值分层"


class TestLedgerWiring:
    def test_loader_binds_and_sets(self):
        g = _read(GM)
        assert 'TryGetNumberField(TEXT("score_value")' in g
        assert "P->SetKillScore(ScoreValue)" in g
        assert ("P->OnPlatformDestroyed.AddUniqueDynamic(this, "
                "&AFpvWarGameMode::HandleTargetDestroyed)") in g

    def test_settlement_label_generic(self):
        body = _read(GM).split("void AFpvWarGameMode::HandleTargetDestroyed")[1].split("\n}")[0]
        assert "FpvEngage::Label(Target)" in body
        # 旧口径 (非靶类 NAME_None 静默空名) 不回流
        assert "NAME_None, ScoreValue" not in body
        assert "击毁" in body   # 结算行打名, 冒烟可 grep

    def test_mission_clear_excludes_platforms(self):
        """清场判定只数固定靶数组 — 平台是额外战果, 计死不清场。"""
        body = _read(GM).split("int32 AFpvWarGameMode::CountAliveTargets() const")[1].split("\n}")[0]
        assert "AFpvTargetActor* T : Targets" in body
        assert "CombatPlatform" not in body


class TestZapDeterminism:
    def test_phase2_repeat_until_destroyed(self):
        body = _read(GM).split("void AFpvWarGameMode::TestPlatformZap()")[1].split("\n}")[0]
        assert "while (ZapPhase == 2 && !R.bDestroyed" in body
        assert "Shots <= 4" in body
        assert "shots=%d" in body
        # 补射前查存活 (残骸不吃第二次入账)
        assert "Execute_IsAliveFPV(P)" in body
