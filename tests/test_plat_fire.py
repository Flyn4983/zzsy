# FPV War — §40 在局平台地面火力 (双向对抗·敌环) 机检 (EXECUTION_LOG §40)
#
# §39 残留①兑现: 在局平台反过来猎我方无人机。火力口径全部复用既有真实管线——
# 曳光弹=高炮 AFpvTracerProjectile (枪文件零改动), 威胁注册=我方告警同一子系统
# (THREAT 横幅/音频同源), 火控=一阶提前量+½gt² 抬高 (曳光弹自带重力)。
# 钉: ①武装与否纯配置 (manifest engages 段, 狗无段=不武装, 新装备零 C++ 改动);
# ②交战环接线 (Tick 调用/获靶存活口径/边沿威胁注册/摧毁兜底解除);
# ③曳光弹复用走 Init 四参 (弹药段缺省=枪默认行为不动); ④冒烟钉钩复用 suicide 钉法;
# ⑤THREAT 横幅展示名与 HUD 标签同源 (FpvEngage::Label)。
# 运行证据走 UE 冒烟 [PLAT-FIRE]/[PLAT] 咬上/THREAT 日志 grep (另录)。
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
GM_H = REPO / "Source" / "FPVWar" / "FpvWarGameMode.h"
ENG = REPO / "Source" / "FPVWar" / "Engagement" / "FpvEngagementSubsystem.cpp"
MANIFEST = REPO / "plans" / "scenarios" / "platforms_infield_default.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestConfigDrivenArming:
    """武装与否纯配置: engages 段解析 → ConfigureEngagement; 无段=不武装。"""

    def test_manifest_engages_entries(self):
        m = json.loads(_read(MANIFEST))
        by_id = {e["platform_id"]: e for e in m["platforms"]}
        assert "engages" in by_id["apc-8x8"], "apc 速射炮应带火力段"
        assert "engages" in by_id["tank_pivot"], "tank 直射炮应带火力段"
        assert "engages" not in by_id["dog-quad"], "侦察狗必须无火力段 (不武装)"
        apc = by_id["apc-8x8"]["engages"]
        assert apc["range_m"] > 0 and apc["interval_s"] > 0 and apc["shot_damage"] > 0

    def test_gamemode_parses_engages(self):
        g = _read(GM)
        assert 'TryGetObjectField(TEXT("engages")' in g
        for k in ("range_m", "interval_s", "shot_damage"):
            assert f'TryGetNumberField(TEXT("{k}")' in g
        # FinishSpawning 之后调用: BeginPlay 已定 PlatformId, 火力日志带名
        assert "FinishSpawningActor(P, Xf);\n\t\t\tif (bEngEntry) P->ConfigureEngagement" in g

    def test_platform_configure_api(self):
        h = _read(PLAT_H)
        assert "void ConfigureEngagement(bool bEnable, float RangeM = 150.f" in h
        assert "bool IsEngagementEnabled() const" in h
        c = _read(PLAT)
        assert "EngagementRangeCm = RangeM * 100.f" in c   # 清单米 → 世界 cm


class TestEngagementLoop:
    """交战环: Tick 驱动 / 获靶口径 / 威胁边沿 / 曳光弹复用。"""

    def test_tick_drives_loop(self):
        c = _read(PLAT)
        assert "EngagementTick(DeltaSeconds);   // §40" in c
        assert "if (!bEngages || bDestroyedPlatform) return;" in c   # 残骸静默

    def test_target_liveness_matches_aaa(self):
        """获靶存活口径与高炮 ScanAndAcquire 一致: IsQuadDestroyed + 接口桥存活。"""
        c = _read(PLAT)
        assert "Q->IsQuadDestroyed() || !FpvEngage::Alive(Q)" in c

    def test_threat_edges_wired(self):
        c = _read(PLAT)
        assert "Eng->ReportThreatLock(this)" in c
        assert "Eng->ReportThreatClear(this)" in c
        # 摧毁兜底: 残骸期咬上态立即解除, 不等 5s 回收惰性剪枝
        body = c.split("void AFpvCombatPlatform::DestroyPlatform()")[1].split("\n}")[0]
        assert "bEngagingNow = false" in body and "ReportThreatClear" in body

    def test_tracer_reuse_via_init(self):
        """曳光弹复用高炮类: Init 五参 (§46 起带弹种行指针, 存命/判径走行)。"""
        c = _read(PLAT)
        assert "Tr->Init(Muzzle, Dir * ProjSpeedCmS, Best ? static_cast<AActor*>(Best) : BestGround, ShotDamage, &EngAmmoRow);" in c   # §54 阵地靶直填
        assert "#include \"../AI/FpvAntiAirGun.h\"" in c

    def test_fire_control_lead_and_gravity(self):
        """一阶提前量 (Sim.vel 米→cm y 镜像同高炮取证) + ½gt² 抬高 (曳光弹带重力)。"""
        c = _read(PLAT)
        assert "-static_cast<float>(Best->Sim.vel.y) * 100.f" in c
        assert "490.5f * T * T" in c


class TestSmokeHook:
    def test_plat_fire_hook(self):
        g = _read(GM)
        assert 'GetEnvironmentVariable(TEXT("FPV_TEST_PLAT_FIRE"))' in g
        # suicide 同款钉法: Teleport+SetTestPin+物理核同步+解锁悬停
        body = g.split("if (bPlatFireHook && !bPlatFireDone)")[1].split("\n\t}\n")[0]
        for api in ("TeleportTo(Pin", "SetTestPin(true, Pin)", "Sim.pos = fpv::V3", "In.armed = true"):
            assert api in body
        # 收尾条件必须含新钩子, 否则 TestTimer 永不关
        assert "(!bPlatFireHook || bPlatFireDone)" in g
        assert "bPlatFireHook = false, bPlatFireDone = false" in _read(GM_H)


class TestBannerLabel:
    def test_threat_banner_uses_accessor(self):
        """横幅展示名与 HUD 标签同源: 平台显 platform_id, 雷达显 kind (弃 Actor 自动名)。"""
        assert "*FpvEngage::Label(Holder)" in _read(ENG)
