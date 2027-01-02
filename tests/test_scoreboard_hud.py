# FPV War — §65 对抗可视化 (战果记分板 HUD + 传感受扰指示) 机检 (EXECUTION_LOG §65)
#
# §63 阵营账与 §56 干扰致盲都只有日志面——"作战对抗平台"打完一场, 屏幕上看不见
# 比分, 也看不见自家防空是不是被干扰环糊住了。本批把两本既有账接进 HUD:
# ①记分板: FactionKills/FactionLosses 逐阵营一行 (升序/玩家侧琥珀/封顶 4 行折余),
#   **有账才画**——存量固定靶任务账空整块消失, 基线版面零影响;
# ②受扰指示: 雷达站 bJamBlinded + 高炮 bJamMuted 同口径聚合 (光电自猎不经此路),
#   受扰>0 才画红闪。两行各带一次性 [HUD账]/[HUD扰] 日志——nullrhi 下 DrawHUD
#   根本不跑 (实测), 真渲染 -RenderOffscreen 冒烟里日志即分支执行证据。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
HUD = REPO / "Source" / "FPVWar" / "Hud" / "FpvWarHud.cpp"
RAD_H = REPO / "Source" / "FPVWar" / "AI" / "FpvRadarStation.h"
GUN_H = REPO / "Source" / "FPVWar" / "AI" / "FpvAntiAirGun.h"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestGetters:
    """私有边沿态 → 只读面 (不动既有 private 成员暴露)"""

    def test_radar_station(self):
        assert "bool IsJamBlinded() const { return bJamBlinded; }" in _read(RAD_H)

    def test_anti_air_gun(self):
        assert "bool IsJamMuted() const { return bJamMuted; }" in _read(GUN_H)


class TestScoreboard:
    """§63 账本 HUD 化: 有账才画, 账源唯一 (GM 成员), 呈现规则钉"""

    def _panel(self):
        h = _read(HUD)
        return h.split("§65 战果记分板")[1].split("§65 传感受扰指示")[0]

    def test_drawn_only_when_ledger_nonempty(self):
        s = self._panel()
        assert "GM->FactionKills.Num() + GM->FactionLosses.Num() > 0" in s

    def test_both_ledgers_union_sorted(self):
        s = self._panel()
        # 双边并集 (只死不杀的阵营也要有栏) + 升序
        assert "for (const TPair<int32, int32>& K : GM->FactionKills) Facs.AddUnique(K.Key);" in s
        assert "for (const TPair<int32, int32>& K : GM->FactionLosses) Facs.AddUnique(K.Key);" in s
        assert "Facs.Sort();" in s

    def test_player_side_highlight_and_collapse(self):
        s = self._panel()
        assert "F == 0 ? Amber : White" in s          # 玩家侧琥珀
        assert "constexpr int32 MaxRows = 4" in s      # 封顶折余
        assert "另有 %d 阵营" in s

    def test_forensic_log(self):
        s = self._panel()
        assert "[HUD账] 战果记分板上线" in s
        # 一次性 (static 闸): 不逐帧刷屏
        assert "static bool bLedgerHudLogged" in s


class TestJamIndicator:
    """§56-④: 两类阵地传感同口径聚合, 有扰才画"""

    def _jam(self):
        return _read(HUD).split("§65 传感受扰指示")[1].split("\n}")[0]

    def test_aggregates_both_classes(self):
        j = self._jam()
        assert "TActorIterator<AFpvRadarStation>" in j and "IsJamBlinded()" in j
        assert "TActorIterator<AFpvAntiAirGun>" in j and "IsJamMuted()" in j

    def test_drawn_only_when_jammed(self):
        assert "if (JamN > 0)" in self._jam()

    def test_blink_and_log(self):
        j = self._jam()
        assert "FMath::Fmod(GetWorld()->GetRealTimeSeconds(), 0.5f) < 0.25f" in j  # 链路干扰同款节拍
        assert "[HUD扰] 受扰指示上线" in j


class TestLayoutCursor:
    """版面不叠字: 行游标自出击行后起步, 记分板逐行推进, 受扰行接尾"""

    def test_cursor_flow(self):
        h = _read(HUD)
        panel = h.split("float RowY = Y0 + 72.f * Sc;")[1]
        assert "RowY = bBlocked ? Y0 + 112.f * Sc : Y0 + 92.f * Sc;" in panel   # 出击行(含受阻副行)让位
        board = panel.split("§65 战果记分板")[1]
        assert board.index("RowY += 17.f * Sc;") < board.index("§65 传感受扰指示")  # 记分板推进先于受扰行
        jam = panel.split("§65 传感受扰指示")[1]
        assert "TxtLocal(Canvas, FString::Printf(TEXT(\"⚠ 防空传感受扰 %d/%d (干扰环内)\"), JamN, JamTot),\n\t\t\tX, RowY" in jam  # 游标续位


class TestHookedIntoDraw:
    def test_called_from_mission_panel(self):
        # 记分板/受扰都在 DrawMissionPanel 内 (面板函数被 DrawHUD 每帧调, 既有链路)
        h = _read(HUD)
        mp = h.split("void AFpvWarHud::DrawMissionPanel")[1].split("\n}")[0]
        assert "§65 战果记分板" in mp and "§65 传感受扰指示" in mp
        dh = h.split("void AFpvWarHud::DrawHUD()")[1].split("\n}")[0]
        assert "DrawMissionPanel(Sc);" in dh
