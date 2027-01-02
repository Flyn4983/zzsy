# FPV War — §39 在局平台接入我方交战 AI 目标选择机检 (EXECUTION_LOG §39)
#
# §36 残留"在局平台暂不参与我方交战 AI 目标选择"兑现: 选靶/锁定/HUD 三路的候选面
# 从 AFpvTargetActor 单类泛型化为 IFpvDamageable 候选 (目标 ∪ 在局平台)。
# 钉: ①统一访问器 FpvEngage 存在且桥接口径正确 (MinimalAPI 必须 Execute_, §36 教训②);
# ②选靶器双扫描 (SelectBest/PickEngageTarget 皆含 AFpvCombatPlatform 迭代);
# ③锁定权威成员/委托类型泛型化不回流; ④演示接战对平台实伤、对固定靶纯特效 (旧语义保留);
# ⑤HUD 框/标签/血条走泛型字段 (具体类指针调用清零); ⑥冒烟钩子 env 闸。
# 运行证据走 UE 冒烟 [ENG-TEST]/[ENG] 日志 grep (另录): 候选面含平台 + 锥内选择命中平台
# + 真相机自然 LOCK ✓ apc-8x8。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ACC = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngageTarget.h"
ENG_H = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngagementSubsystem.h"
ENG = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngagementSubsystem.cpp"
AUD_H = REPO / "Source" / "FPVWar" / "Engagement" / "FpvCombatAudioSubsystem.h"
AUD = REPO / "Source" / "FPVWar" / "Engagement" / "FpvCombatAudioSubsystem.cpp"
HUD_H = REPO / "Source" / "FPVWar" / "Hud" / "FpvWarHud.h"
HUD = REPO / "Source" / "FPVWar" / "Hud" / "FpvWarHud.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestEngageAccessor:
    """§39 统一目标访问器: 具体类分发集中一处, 新增可伤害类=加分支。"""

    def test_accessor_exists_with_bridge(self):
        a = _read(ACC)
        # MinimalAPI 接口一律 Execute_ 桥 (§36 教训②), 禁直调 _Implementation
        assert "IFpvDamageable::Execute_IsAliveFPV" in a
        assert "IFpvDamageable::Execute_GetHealthFraction" in a
        assert "_Implementation" not in a

    def test_threat_class_order(self):
        """威胁类序钉: 雷达(0) < 在局平台(1) < 其它固定靶(2)——雷达优先旧语义不变。"""
        a = _read(ACC)
        assert 'T->TargetKind == TEXT("radar") ? 0 : 2' in a
        assert "return 1;   // 在局作战平台等移动作战单元" in a

    def test_lockpoint_dispatch(self):
        """TargetActor 用其 hull 偏置精确点; 平台类兜底 根+0.6m。"""
        a = _read(ACC)
        assert "return T->GetLockPoint();" in a
        assert "A->GetActorLocation() + FVector(0.f, 0.f, 60.f)" in a

    def test_label_dispatch(self):
        a = _read(ACC)
        assert "return T->TargetKind.ToString();" in a
        assert "return P->GetPlatformId();" in a


class TestEngagementAuthority:
    """锁定权威 (子系统): 类型泛型化 + 双类候选扫描 + 演示实伤分支。"""

    def test_header_genericized(self):
        h = _read(ENG_H)
        assert "FOnFpvPlayerLock,  UObject*, Target" in h   # 委托参数泛型
        assert h.count("UObject* GetPlayerTrack()") == 1
        assert "TWeakObjectPtr<UObject> PlayerTrack" in h
        assert "TWeakObjectPtr<AActor> DemoTarget" in h     # 候选按构造皆 Actor
        assert "AActor* SelectBest" in h
        assert "AFpvTargetActor*" not in h                  # 不回流钉

    def test_selectbest_scans_both_classes(self):
        s = _read(ENG)
        body = s.split("AActor* UFpvEngagementSubsystem::SelectBest")[1].split("\n}")[0]
        assert "TActorIterator<AFpvTargetActor>" in body
        assert "TActorIterator<AFpvCombatPlatform>" in body

    def test_demo_picker_scans_both_and_logs(self):
        s = _read(ENG)
        body = s.split("static AActor* PickEngageTarget")[1].split("\n}")[0]
        assert "TActorIterator<AFpvCombatPlatform>" in body
        assert "[ENG] ▶ 出击目标" in body                    # 每次出击的选择证据面
        # 类序打分: 类小者先, 类内距近者先
        assert "if (C < BestCls || (C == BestCls && D < BestD))" in body

    def test_demo_damage_branch(self):
        """在局平台=实弹毁伤结算; 固定靶=纯特效留场循环 (旧语义保留)。"""
        s = _read(ENG)
        assert "FX->MaxDamage = bPlatform ? 120.f : 0.f" in s

    def test_smoke_hook_present(self):
        s = _read(ENG)
        assert "void UFpvEngagementSubsystem::TestEngageScan" in s
        assert "[ENG-TEST] 候选面" in s
        assert "在局平台已入我方交战锁定管线" in s


class TestConsumers:
    """下游消费者 (音频槽/HUD/GameMode 钩子) 与泛型委托同步。"""

    def test_audio_slot_resigned(self):
        h = _read(AUD_H)
        assert "HandlePlayerLockAcquired(UObject* LockedTarget)" in h
        c = _read(AUD)
        assert "HandlePlayerLockAcquired(UObject* /*LockedTarget*/)" in c

    def test_hud_fvis_generic(self):
        s = _read(HUD)
        assert "struct FVis { UObject* T; FVector LP; FString Label; float Health0;" in s
        # 两遍收集/边缘箭头都是双类扫描
        assert s.count("TActorIterator<AFpvCombatPlatform>") == 2
        # 具体类指针调用清零 (标签/血/锁定点全走 FVis 预取字段)
        assert "V.T->" not in s
        assert "IsAliveFPV_Implementation" not in s

    def test_hud_leader_state_generic(self):
        assert "TWeakObjectPtr<UObject> LeaderPrevTgt" in _read(HUD_H)

    def test_gamemode_env_gate(self):
        g = _read(GM)
        assert 'GetEnvironmentVariable(TEXT("FPV_TEST_ENGAGE"))' in g
        assert "Eng->TestEngageScan()" in g
