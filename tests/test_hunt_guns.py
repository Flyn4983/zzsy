# FPV War — §57 猎杀任务目标语义 (高炮进战果账+候选面) 机检 (EXECUTION_LOG §57)
#
# §55 给了高炮毁伤树, 但"打炮"对战果账不可见、选靶候选面也没有它 (§55-①)。
# 本批: ①击毁走 §41 同款管线 (OnGunDestroyed→HandleTargetDestroyed, KillScore
# 拍定 100; 清场判定不含高炮——平台同款边界); ②FpvEngage::Label 高炮分支
# (击毁播报/THREAT 横幅/ENG 日志同源, 原兜底 actor 名断链); ③ThreatClass 高炮
# =层 0 (与雷达同 threat 层), 但 auto-demo 候选面由 env FPV_HUNT_GUNS 把闸,
# 默认关=出厂"咬最近雷达"存量零变 (高炮会还手, 开闸是试验场选择)。
# FcTestGun 火控靶场架**不绑**入账 (测试架污染战果账)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AAA = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.cpp"
AAA_H = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.h"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
ENG_H = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngageTarget.h"
ENG = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngagementSubsystem.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestKillLedger:
    def test_delegate_and_score(self):
        h = _read(AAA_H)
        assert "FOnFpvGunDestroyed" in h
        # 签名与 HandleTargetDestroyed(AActor*, int32) 兼容 (§41 同款管线)
        assert "DestroyedGun, int32, ScoreValue" in h
        assert "int32 KillScore = 100;" in h            # 拍定值登记

    def test_killgun_broadcasts(self):
        body = _read(AAA).split("void AFpvAntiAirGun::KillGun()")[1].split("\n}")[0]
        assert "OnGunDestroyed.Broadcast(this, KillScore);" in body

    def test_batteries_bound_testrig_not(self):
        g = _read(GM)
        # 炮群入账绑定恰一处 (FcTestGun 靶场架不绑)
        assert g.count("Gun->OnGunDestroyed.AddUniqueDynamic") == 1
        assert "FcTestGun->OnGunDestroyed" not in g


class TestEngageSurface:
    def test_label_and_threatclass(self):
        h = _read(ENG_H)
        assert 'if (A->IsA<AFpvAntiAirGun>()) return TEXT("高炮");' in h
        assert "A->IsA<AFpvAntiAirGun>()) return 0;" in h   # threat 层 0 = 雷达同层

    def test_demo_pool_env_gated(self):
        src = _read(ENG)
        # 默认关=存量零变 (冒烟 E/F 对: 基线咬 radar 300m / 开闸咬高炮 295m)
        assert 'GetEnvironmentVariable(TEXT("FPV_HUNT_GUNS"))' in src
        assert "if (bHuntGuns) for (TActorIterator<AFpvAntiAirGun>" in src
        # 出厂演示雷达优先语义钉: 高炮不进默认池
        pool = src.split("PickEngageTarget")[1].split("if (Best)")[0]
        assert pool.index("FPV_HUNT_GUNS") > pool.index("TActorIterator<AFpvCombatPlatform>")
