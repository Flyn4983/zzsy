# FPV War — §71 红无人机入场 机检
#
# QuadPawn 阵营不再是硬编码 0: 插件加 Faction 数据面 (缺省 0=存量零变),
# FpvEngage::FactionOf 单点翻转 → 感知/交战全谱 (AAA/雷达/平台猎空/告警/玩家选靶)
# 经 HostileTo 自动分流, 消费端零改动。真闸门收敛在 GameMode 生命周期面:
# ScanQuads 阵营闸 (不绑事件 = 坠毁自爆/库存扣减/自动出击整链对红机不可见) +
# GetLiveQuad 只认我方 (红机不撑任务存活判定) + HUD 四处兜底同闸 (红机不劫持仪表)。
# 生成面 manifest "red_drones": SetFaction 早于 FinishSpawning (BeginPlay 起感知链
# 即见正确阵营); 悬停钉位 SUICIDE 配方, 顺序 ReleaseToStart→SetTestPin 不可反
# (ResetToStart 清 bTestPin, quadpawn.cpp:472; 且等待态 Tick 早退挡 TestPin, :1559)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
QPH = REPO / "Plugins" / "FPVFlight" / "Source" / "FPVFlight" / "FpvQuadPawn.h"
ENG = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngageTarget.h"
HUD = REPO / "Source" / "FPVWar" / "Hud" / "FpvWarHud.cpp"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestQuadFactionField:
    """插件数据面: 缺省 0=玩家侧, 存量机体零变"""

    def test_default_faction_zero(self):
        assert "int32 Faction = 0;" in _read(QPH)

    def test_accessor_pair(self):
        h = _read(QPH)
        assert "int32 GetFaction() const { return Faction; }" in h
        assert "void SetFaction(int32 F) { Faction = F; }" in h


class TestFactionOfFlip:
    """感知面单点翻转: 硬编码 0 → 读机体字段 (消费端全走 HostileTo, 零改动)"""

    def test_reads_field(self):
        assert "Cast<AFpvQuadPawn>(A)) return Q->GetFaction();" in _read(ENG)

    def test_hardcoded_zero_gone(self):
        assert "IsA<AFpvQuadPawn>()) return 0" not in _read(ENG)


class TestLifecycleGates:
    """GameMode 生命周期闸: 一处绑定闸隔绝全链 (自爆/库存/自动出击)"""

    def _scan(self):
        return _read(GM).split("void AFpvWarGameMode::ScanQuads()")[1].split(
            "void AFpvWarGameMode::")[0]

    def test_scan_gate_before_binding(self):
        """阵营闸必须先于 OnCrashed/OnQuadDestroyed 绑定——绑了就把红机之死吃进我方账"""
        s = self._scan()
        gate = s.index("GetFaction() != 0) continue;")
        bind = s.index("OnCrashed.AddUniqueDynamic")
        assert gate < bind
        assert "OnQuadDestroyed.AddUniqueDynamic" in s   # 两绑都在闸后

    def test_live_quad_own_side_only(self):
        """GetLiveQuad 是 CheckMissionState/自动出击/SUICIDE 钩子共用源——红机不得入"""
        body = _read(GM).split("AFpvQuadPawn* AFpvWarGameMode::GetLiveQuad()")[1].split(
            "void AFpvWarGameMode::HandleQuadCrashed")[0]
        assert "(*It)->GetFaction() == 0 && !(*It)->IsQuadDestroyed()" in body


class TestRedSpawnBlock:
    """manifest red_drones 生成面: 时序钉 (阵营早于出生, 放行早于钉位)"""

    def _seg(self):
        return _read(GM).split('TEXT("red_drones")')[1].split("FPV_TEST_ENGAGE")[0]

    def test_faction_set_before_finishspawning(self):
        s = self._seg()
        assert s.index("Q->SetFaction(RedFaction);") < s.index("FinishSpawningActor(Q, Xf)")

    def test_release_before_pin(self):
        """ReleaseToStart→ResetToStart 清 bTestPin → 顺序反了钉位静默失效"""
        s = self._seg()
        assert s.index("Q->ReleaseToStart(Pin, Ang);") < s.index("Q->SetTestPin(true, Pin);")

    def test_suicide_recipe_fields(self):
        """SUICIDE 同款: Sim.pos 钉挂点/vel 零/armed — 否则物理自由落体+悬停不像"""
        s = self._seg()
        assert "Q->Sim.pos = fpv::V3(Pin.X * 0.01, -Pin.Y * 0.01, Pin.Z * 0.01);" in s
        assert "Q->Sim.vel = fpv::V3(0.0, 0.0, 0.0);" in s
        assert "Q->In.armed = true;" in s

    def test_hover_alt_key(self):
        s = self._seg()
        assert 'TEXT("hover_alt_m")' in s
        assert "HoverAltM > 0.f" in s   # 0=不钉 (等待态雕像对照位)

    def test_default_red_faction_3(self):
        """缺省阵营 3=冒烟红军 (§60 口径)"""
        assert "int32 Count = 1, RedFaction = 3;" in self._seg()


class TestHudFallbackGate:
    """HUD 四处'取任意活机'兜底全上阵营闸: 红机不得劫持信号条/武器相机/飞行表"""

    def test_no_unfiltered_fallback_left(self):
        assert _read(HUD).count("IsQuadDestroyed()) { Q") == 0

    def test_four_fallbacks_gated(self):
        assert _read(HUD).count("GetFaction() == 0) { Q") == 4
