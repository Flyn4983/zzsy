# FPV War — §44 地面火力 LOS 视线遮挡 + 视野锥 机检 (EXECUTION_LOG §44)
#
# §40 火力"距离内即打", 无视地形与朝向。本批补感知物理——获靶双过滤:
# 视野锥外 (engages.fov_deg, 默认 360 无向不破存量) 不进候选; 锥内被 WorldStatic
# (地形/建筑/遮断物) 挡 → "暂隐"边沿日志。被遮/出锥与丢靶同走"脱离"边沿 → THREAT
# 横幅解除同源。钉: ①LineOfSightClear 三口径 (WorldStatic 查询/不 ignore 自身/
# Overlap 兜底起点陷入——Chaos 对起点穿深不报命中实测); ②FOV cos 换算与 360 特判;
# ③出锥不算暂隐 (看不到≠被挡); ④遮挡日志边沿+咬上复位; ⑤fov_deg 配置面贯通;
# ⑥遮断罩冒烟钩子 (挂平台组件姿势——AStaticMeshActor spawn 碰撞 nullrhi 下不可靠实测)。
# 运行证据走 UE 冒烟 [PLAT] 视线被遮/咬上/脱离 + [LOS-TEST] + fire 停摆 grep (另录)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
GM_H = REPO / "Source" / "FPVWar" / "FpvWarGameMode.h"
DEF_M = REPO / "plans" / "scenarios" / "platforms_infield_default.json"
LOS_M = REPO / "plans" / "scenarios" / "platforms_los_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestLineOfSight:
    def test_los_query_channels(self):
        body = _read(PLAT).split("bool AFpvCombatPlatform::LineOfSightClear")[1].split("\n}")[0]
        assert "AddObjectTypesToQuery(ECC_WorldStatic)" in body
        # 不 ignore 自身: 平台壳在 GameTraceChannel1 天然豁免, ignore 会误滤挂载遮断罩
        assert "FCollisionQueryParams QP(SCENE_QUERY_STAT(PlatLos), false);" in body
        # Chaos 起点穿深不报命中 → Overlap 兜底 (实测教训钉)
        assert "OverlapAnyTestByObjectType" in body
        assert "LineTraceSingleByObjectType" in body

    def test_acquisition_filters(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::EngagementTick")[1].split("\n}\n")[0]
        # 锥外 continue 在遮挡计数之前 (看不到≠被挡)
        assert body.index("FovHalfAngleCos") < body.index("++LosBlocked")
        assert "++LosBlocked" in body
        assert "视线被遮" in body
        # 遮挡日志边沿: 仅"无可视目标且有被挡"且未记时打
        assert "if (!Best && LosBlocked > 0 && !bLosBlockLogged)" in body
        # 咬上复位日志重新武装
        assert "if (bEngagingNow) bLosBlockLogged = false;" in body


class TestFovConfig:
    def test_cos_semantics(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::ConfigureEngagement")[1].split("\n}")[0]
        assert "FovDeg >= 359.f) ? -1.f" in body   # 360° → cos(180°) 哨兵=无向
        assert "DegreesToRadians(FovDeg * 0.5f)" in body
        assert "视野=%.0f°" in body

    def test_header_defaults_no_break(self):
        h = _read(PLAT_H)
        assert "float FovDeg = 360.f, FName AmmoId" in h  # 默认无向+空弹种 → 存量配置行为不变
        assert "FovHalfAngleCos = -1.f" in h

    def test_manifest_plane(self):
        g = _read(GM)
        assert 'TryGetNumberField(TEXT("fov_deg")' in g
        assert "EngFovDeg = 360.f" in g
        assert "ConfigureEngagement(true, EngRangeM, EngIntS, EngDmg, EngFovDeg" in g   # §46 后又加 AmmoId 尾参, 前缀钉
        # 默认编成不设 fov → 360 无向不破 §40 行为
        assert "fov_deg" not in _read(DEF_M)
        import json
        m = json.loads(_read(LOS_M))
        assert m["platforms"][0]["engages"]["fov_deg"] == 120


class TestLosBlockHook:
    def test_shroud_shape(self):
        g = _read(GM)
        body = g.split("void AFpvWarGameMode::TestLosBlockSetup()")[1].split("\n}")[0]
        # 挂平台组件姿势 (AStaticMeshActor spawn 碰撞 nullrhi 下不可靠, 实测教训)
        assert "NewObject<UStaticMeshComponent>(P)" in body
        assert "ECC_WorldStatic" in body and 'BlockAll' in body
        assert "SetRelativeScale3D(FVector(3.f))" in body   # Cube 100cm → 3m 罩枪口
        assert "RegisterComponent()" in body

    def test_hook_independent_timer(self):
        g = _read(GM)
        assert "FPV_TEST_LOS_BLOCK" in g
        # 独立把手: TestTimer 被 PLAT_FIRE/ZAP 钩子互斥占用, LOS 须可共跑
        assert "LosTestTimer" in _read(GM_H)
        assert "SetTimer(LosTestTimer, this, &AFpvWarGameMode::TestLosBlockSetup, 8.f" in g
