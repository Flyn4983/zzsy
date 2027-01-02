# FPV War — §42 在局平台邻域告警传播 (局部战术网) 机检 (EXECUTION_LOG §42)
#
# 单机各自巡逻 → 受击/被毁向半径内友邻发报: 未交战者规避机动 (巡逻反转+1.5×疾行 6s),
# 交战者保持攻击姿态 (防"一发弹钓走全队")。钉: ①发报双入口 (受击节流首发/被毁强发);
# ②传播过滤 (自己/残骸/超距不报); ③接收分档 (保持交战分支不得写规避计时器);
# ④Tick 机动改写 (疾行倍率作用于平移+偏航且反向); ⑤半径走 manifest 配置面;
# ⑥告警测试编成 (同环带+半径罩全场, 狗不武装) 保证冒烟证据确定性。
# 运行证据走 UE 冒烟 [PLAT] 告警/规避 + [PLAT-TRACE] want=546 疾行日志 grep (另录)。
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
ALERT_M = REPO / "plans" / "scenarios" / "platforms_alert_test.json"
DEF_M = REPO / "plans" / "scenarios" / "platforms_infield_default.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestEmitter:
    def test_hit_and_death_entries(self):
        """受击→节流首发; 被毁→强发 (bForce=true)。"""
        c = _read(PLAT)
        apply_body = c.split("ApplyFpvDamage_Implementation")[1].split("\n}")[0]
        # §64 后形态: 承伤 else 块内 AppliedAmount>0 才告警 (毁伤树重算插在告警之前)
        assert 'if (R.AppliedAmount > 0.f)' in apply_body
        assert apply_body.index("RecomputeDamageTreeScales();") < apply_body.index('PropagateAlert(TEXT("被击"));')
        assert 'PropagateAlert(TEXT("被击"));' in apply_body
        dead_body = c.split("void AFpvCombatPlatform::DestroyPlatform()")[1].split("\n}")[0]
        assert 'PropagateAlert(TEXT("被毁"), true);' in dead_body

    def test_throttle_and_filters(self):
        c = _read(PLAT)
        body = c.split("void AFpvCombatPlatform::PropagateAlert")[1].split("\n}")[0]
        assert "if (!bForce && AlertTxCooldown > 0.f) return;" in body
        assert "AlertTxCooldown = 2.5f;" in body
        # 自己/残骸/超距不报 (§59: 广播体抽成 BroadcastAlert, 发/中继共用同一过滤)
        body += c.split("int32 AFpvCombatPlatform::BroadcastAlert")[1].split("\n}")[0]
        assert "N == this" in body and "IsAliveFPV_Implementation" in body
        assert "D > AlertRadiusCm" in body


class TestReceiver:
    def test_engaging_no_evade(self):
        """交战中只记日志不改机动——该分支绝不得写 EvadeTimer。"""
        body = _read(PLAT).split("void AFpvCombatPlatform::ReceiveAlert")[1].split("\n}")[0]
        guard = body.split("EvadeTimer")[0]
        assert "bEngagingNow" in guard and "保持交战" in guard
        assert body.count("EvadeTimer = 6.f") == 1   # 仅非交战分支一处

    def test_tick_rewrite(self):
        """Tick: 节流/规避窗口衰减 + 平移与偏航同用 1.5× 倍率且偏航反向。"""
        c = _read(PLAT)
        assert "AlertTxCooldown = FMath::Max(0.f, AlertTxCooldown - DeltaSeconds);" in c
        assert "EvadeTimer > 0.f ? 1.5f : 1.f" in c
        assert "EvadeTimer > 0.f ? -1.f : 1.f" in c
        assert "YawSign * FMath::RadiansToDegrees(EffSpeed / PatrolRadiusM)" in c
        assert "规避结束" in c


class TestConfigPlane:
    def test_loader_radius(self):
        g = _read(GM)
        assert 'TryGetNumberField(TEXT("alert_radius_m")' in g
        assert "float AlertRadiusM = 300.f;" in g   # 默认 300m 罩单环带
        assert "P->ConfigureAlertNetwork(AlertRadiusM)" in g
        assert "void ConfigureAlertNetwork(float RadiusM)" in _read(PLAT_H)

    def test_alert_manifest_determinism(self):
        """测试编成: 同环带 + 半径罩最远间距 + 狗不武装 (保证走规避非保持交战)。"""
        m = json.loads(_read(ALERT_M))
        by_id = {e["platform_id"]: e for e in m["platforms"]}
        apc, dogs = by_id["apc-8x8"], by_id["dog-quad"]
        assert apc["engages"] and "engages" not in dogs
        assert apc["alert_radius_m"] >= 2 * max(apc["ring_max_m"], dogs["ring_max_m"])
        assert dogs["alert_radius_m"] >= 2 * dogs["ring_max_m"]

    def test_default_manifest_untouched_radius(self):
        """默认编成不设半径 → 走 GameMode 300m 默认 (配置面可加而不破坏现状)。"""
        m = json.loads(_read(DEF_M))
        assert all("alert_radius_m" not in e for e in m["platforms"])
