# FPV War — §67 战役账本持久化 (§63-① 挂账闭环) 机检
#
# §63 逐阵营战果账本原是内存账, 进程退即清零。本批接进 §5 USaveGame 槽位 (FPVSave):
# UFpvEconSave 加 4 个平行数组 (杀/损 × 键/值, 沿 StockKeys/Counts 惯例), 子系统
# Initialize 读档进缓存, GameMode BeginPlay 门控开时 LoadFactionLedger 取走 → [WAR账]
# 累计行与 §65 记分板从往轮比分起步。门控 env FPV_LEDGER_PERSIST=1/true (缺省关,
# 存量冒烟账从 0 起零变)。GameMode 每笔记账即 PersistFactionLedger 刷缓存+落盘——
# 靠它保证 rc=124 超时杀 (不落任务结算盘) 的冒烟账真进了槽位。
# 本批教训钉 (首轮冒烟中招): 账本数组序列化必须在 SaveGameToSlot **之前**——放之后
# 盘上永远空账 (读到 ledger_k=0档 才发现)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ECON_H = REPO / "Source" / "FPVWar" / "Mission" / "FpvEconomySubsystem.h"
ECON = REPO / "Source" / "FPVWar" / "Mission" / "FpvEconomySubsystem.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestSaveGameSchema:
    """UFpvEconSave 战役账本字段: 键值平行数组, 全 int32 (引擎存档类型)"""

    def test_four_parallel_arrays(self):
        h = _read(ECON_H)
        for f in ("FacKillKeys", "FacKillVals", "FacLossKeys", "FacLossVals"):
            assert f"UPROPERTY() TArray<int32> {f};" in h


class TestSubsystem:
    def _save_body(self):
        return _read(ECON).split("void UFpvEconomySubsystem::Save")[1].split("\n}")[0]

    def test_init_loads_ledger_into_cache(self):
        ini = _read(ECON).split("void UFpvEconomySubsystem::Initialize")[1].split("\n}")[0]
        assert "LedgerKills.Add(S->FacKillKeys[i], S->FacKillVals[i]);" in ini
        assert "LedgerLosses.Add(S->FacLossKeys[i], S->FacLossVals[i]);" in ini

    def test_serialize_before_savetogame(self):
        """本批教训钉: 账本数组填充循环必须在 SaveGameToSlot 调用之前, 否则盘上永远空账"""
        s = self._save_body()
        fill_idx = s.index("S->FacKillKeys.Add(P.Key);")
        save_idx = s.index("UGameplayStatics::SaveGameToSlot")
        assert fill_idx < save_idx

    def test_cache_not_wiped_by_mission_save(self):
        """Save() 从缓存原样写盘 (任务结算存盘不得把战役账洗成空)"""
        s = self._save_body()
        assert "for (const TPair<int32, int32>& P : LedgerKills)" in s
        assert "for (const TPair<int32, int32>& P : LedgerLosses)" in s

    def test_persist_updates_cache_then_saves(self):
        p = _read(ECON).split("void UFpvEconomySubsystem::PersistFactionLedger")[1].split("\n}")[0]
        assert "LedgerKills = Kills;" in p
        assert "LedgerLosses = Losses;" in p
        assert "Save(MissionIndex);" in p   # 复用 Save 一次 IO

    def test_load_copies_out(self):
        ld = _read(ECON).split("void UFpvEconomySubsystem::LoadFactionLedger")[1].split("\n}")[0]
        assert "OutKills = LedgerKills;" in ld
        assert "OutLosses = LedgerLosses;" in ld


class TestGameModeGate:
    def test_gate_reads_env_sentinel(self):
        gm = _read(GM)
        assert "FPlatformMisc::GetEnvironmentVariable(TEXT(\"FPV_LEDGER_PERSIST\"))" in gm
        # "1" 或 "true" (忽略大小写) → 开; 其它 (含空) → 关
        assert "V == TEXT(\"1\") || V.Equals(TEXT(\"true\"), ESearchCase::IgnoreCase)" in gm

    def test_beginplay_loads_when_on(self):
        seg = _read(GM).split("§67 战役账本 (§63-①): 门控开时从槽位存档恢复")[1].split("ScanQuads")[0]
        assert "if (FpvLedgerPersistOn())" in seg
        assert "EconLedger->LoadFactionLedger(FactionKills, FactionLosses);" in seg


class TestGameModePersist:
    def test_persist_on_each_kill_when_on(self):
        """每笔记账即落盘 (rc=124 超时杀进程不落任务盘, 靠这里保证账真进槽位)"""
        gm = _read(GM)
        assert "if (FpvLedgerPersistOn())" in gm
        assert "EconLedger->PersistFactionLedger(MissionIndex, FactionKills, FactionLosses);" in gm

    def test_persist_after_ledger_increment(self):
        """落盘调用必须在 ++KRef/LRef 记账之后 (先写账再落盘)"""
        seg = _read(GM).split("§63 逐阵营战果账本")[1].split("if (bProxyKill)")[0]
        assert seg.index("++LRef;") < seg.index("PersistFactionLedger")


class TestNoDoubleGate:
    """门控只在 GameMode 一处——子系统不设门 (读到旧账不消费即无害)"""

    def test_subsystem_gate_free(self):
        c = _read(ECON)
        assert "FPV_LEDGER_PERSIST" not in c


class TestLedgerReset:
    """§70 清零面: FPV_LEDGER_RESET 非空 → 空账起步+即刻落盘洗槽 (随 FPV_TEST_* 非空惯例)"""

    def _on_block(self):
        # persist 门控块体: 从门到 ScanQuads (BeginPlay 尾)
        return _read(GM).split("if (FpvLedgerPersistOn())")[1].split("ScanQuads")[0]

    def test_reset_checked_inside_persist_gate(self):
        """reset 只在持久化门内生效——门关本就不消费, 单开 reset 无盘可洗"""
        assert "FPV_LEDGER_RESET" in self._on_block()

    def _reset_branch(self):
        return self._on_block().split('FPV_LEDGER_RESET")).IsEmpty()')[1].split("else")[0]

    def test_reset_wipes_slot_not_just_memory(self):
        """空账必须即刻 PersistFactionLedger 落盘——只清内存, 下笔记账连带旧档会复活"""
        assert "PersistFactionLedger(MissionIndex, FactionKills, FactionLosses);" in self._reset_branch()

    def test_reset_does_not_load(self):
        assert "LoadFactionLedger" not in self._reset_branch()

    def test_reset_log_line(self):
        assert "战役账本清零重置" in self._reset_branch()

    def test_load_path_still_in_else(self):
        else_seg = self._on_block().split("else")[1]
        assert "EconLedger->LoadFactionLedger(FactionKills, FactionLosses);" in else_seg
        assert "ON 恢复 杀档=%d 损档=%d" in else_seg


class TestSaveVersion:
    """§76 槽位账版本号 (§67-②): 写盘恒打戳, 未来档账本拒载——格式漂移禁止静默吞"""

    def _cpp(self):
        return _read(ECON)

    def test_constant_and_field(self):
        h = _read(ECON_H)
        assert "inline constexpr int32 FpvEconSaveVersion = 1;" in h
        assert "UPROPERTY() int32 SaveVersion = 0;" in h   # 0=v0 带版本前, 布局同 v1

    def test_stamp_before_serialize(self):
        """与数组序列化同纪律: 戳必须在真调用前 (§67 空账教训同款; 锚收紧到调用行,
        文件头注释里的 "SaveGameToSlot" 字样会截胡 index)"""
        c = self._cpp()
        assert c.index("S->SaveVersion = FpvEconSaveVersion;") < c.index(
            "UGameplayStatics::SaveGameToSlot(S,")

    def test_gate_rejects_future_ledger(self):
        c = self._cpp()
        assert "EffVersion <= FpvEconSaveVersion" in c
        assert "账本拒载 (语义未知禁止静默)" in c

    def test_injection_hook(self):
        """冒烟注钩: 未来档拒载路唯一真跑入口 (读档侧覆版本)"""
        assert "FPV_TEST_SAVE_VERSION" in self._cpp()

    def test_log_carries_version(self):
        c = self._cpp()
        assert "版本=%d" in c and "loaded save mission=%d credits=%d 版本=%d" in c
