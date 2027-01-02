# FPV War — §45 声学传播 (枪声→闻声搜索; 声学不经通信件) 机检 (EXECUTION_LOG §45)
#
# §42 告警是"电台网" (§43 断网即聋), §45 补物理波: 开火=暴露——枪声按几何半径
# 外传, 未交战友邻朝枪声点转向疾行 (搜索), 连射刷新窗口。**核心口径: 声学传播
# 无通信 gate** (通信静默平台照样听得)。钉: ①开火后广播挂点; ②Propagate 节流 3s
# + 无 CommsAlive 调用 (钉"无"——回流即破口径) + 自己/残骸/超距滤; ③Hear: 交战
# 不受牵 + 窗口刷新锚点 + 仅进入边沿打日志且压过规避; ④Tick 双衰减 + 搜索期
# EffSpeed 1.5× + 限速 90°/s steer (接管巡逻偏航); ⑤hear_radius_m 配置面。
# 运行证据走 UE 冒烟 闻枪声/枪声外传/[PLAT-TRACE] want>360 日志 grep (另录)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
DEF_M = REPO / "plans" / "scenarios" / "platforms_infield_default.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestEmitter:
    def test_fire_broadcasts(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::EngagementTick")[1].split("\n}\n")[0]
        assert body.index("[PLAT-FIRE]") < body.index("PropagateGunfire();")   # 实弹才吼

    def test_geometry_only_no_comms_gate(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::PropagateGunfire()")[1].split("\n}")[0]
        assert "GunfireTxCooldown = 3.f" in body
        # 声学=物理波: 全程不得摸通信 (与 §43 电台告警的本质区别, 回流即破口径)
        assert "CommsAlive" not in body
        assert "N == this" in body and "IsAliveFPV_Implementation" in body
        assert "D > HearRadiusCm" in body


class TestReceiver:
    def test_engaging_immune_and_refresh(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::HearGunfire")[1].split("\n}")[0]
        assert "if (bEngagingNow) return;" in body
        assert "SearchTimer = 5.f" in body
        assert "SearchAnchor = bCoarse" in body   # §47 分级后: 精=SoundLoc 粗=0.7× 低估
        # 仅进入边沿打日志 (连射刷新静默); 进入时压过规避
        assert "if (!bWasSearching)" in body
        assert body.index("if (!bWasSearching)") < body.index("EvadeTimer = 0.f")
        assert "闻枪声" in body

    def test_tick_integration(self):
        c = _read(PLAT)
        assert "GunfireTxCooldown = FMath::Max(0.f, GunfireTxCooldown - DeltaSeconds);" in c
        assert "搜索结束" in c
        # 搜索并入疾行倍率 + steer 接管 (限速 90°/s, 巡逻圆弧让位)
        assert "(EvadeTimer > 0.f || SearchTimer > 0.f) ? 1.5f : 1.f" in c
        assert "if (SearchTimer > 0.f)" in c
        assert "FindDeltaAngleDegrees" in c
        assert "-90.f * DeltaSeconds, 90.f * DeltaSeconds" in c


class TestConfigPlane:
    def test_manifest_radius(self):
        g = _read(GM)
        assert 'TryGetNumberField(TEXT("hear_radius_m")' in g
        assert "float HearRadiusM = 500.f" in g
        assert "P->ConfigureHearing(HearRadiusM" in g   # §47 后带精听第二参
        assert "void ConfigureHearing(float HearRadiusM" in _read(PLAT_H)
        assert "HearRadiusCm = 50000.f" in _read(PLAT_H)   # 默认 500m > 告警 300m
        # 默认编成不设 → 500m 默认不破现状
        assert "hear_radius_m" not in _read(DEF_M)
