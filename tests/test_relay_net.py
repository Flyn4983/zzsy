# FPV War — §59 通信中继组网 (告警网多跳接力) 机检 (EXECUTION_LOG §59)
#
# §42 告警网是单跳广播——受害台报不出自己的 300m 环带, 远处友邻成信息孤岛。
# 本批加**中继**: 报文随源台 manifest `relay_hops` (默认 0=单跳存量零变) 带跳数
# 预算 (TTL), 中继点转发逐跳递减。口径钉:
# ①广播体抽成 BroadcastAlert 一处实现 (发报/中继共用过滤: 自己/残骸/静默/超距);
# ②中继不受本台 AlertTxCooldown 约束——那是"自身事件"节流, 转发是电台路由职责;
#   但受扰/断件节点不可中继 (§48 收发的从严延伸到路由, 干扰区绕行=组网题中之义);
# ③去重按 "源|事由" 键 6s 窗 (组网环路防护)——不同事由=新事件, "被毁"死讯
#   不被"被击"窗口压掉 (§42 死讯强发语义保持); 源台丢弃自己的回边新闻;
# ④日志带 (经X中继) 标记与 剩跳 取证面。
# 冒烟: 三台 az90 一轴链 (150/330/510, 首末 360m>300m 直路不通) → 受害死讯
# 经 tank 中继到 dog (351m); 对照 relay_hops 不设=零中继。
from pathlib import Path
import json

REPO = Path(__file__).resolve().parents[1]
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
ON = REPO / "plans" / "scenarios" / "platforms_relay_test.json"
OFF = REPO / "plans" / "scenarios" / "platforms_relay_off_test.json"
DEF = REPO / "plans" / "scenarios" / "platforms_infield_default.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestBroadcastRefactor:
    def test_single_hop_body_shared(self):
        c = _read(PLAT)
        bc = c.split("int32 AFpvCombatPlatform::BroadcastAlert")[1].split("\n}")[0]
        # 过滤四件套在广播体 (发/中继同一实现, 口径不分叉)
        assert "N == this" in bc and "IsAliveFPV_Implementation" in bc
        assert "N->CommsOperational()" in bc and "D > AlertRadiusCm" in bc
        assert "N->ReceiveAlert(Origin, PlatformId, Reason, OriginLoc, HopsLeft);" in bc

    def test_origin_carries_ttl(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::PropagateAlert")[1].split("\n}")[0]
        # 源台发报带自身 relay_hops 预算 (默认 0 → 下游收报 HopsLeft=0 不再转)
        assert "BroadcastAlert(PlatformId, Reason, GetActorLocation(), RelayHops);" in body


class TestRelay:
    def _relay(self):
        return _read(PLAT).split("void AFpvCombatPlatform::PropagateRelay")[1].split("\n}")[0]

    def test_relay_comms_gated_not_throttle_gated(self):
        r = self._relay()
        assert "if (!CommsOperational()) { LogCommsSilenceOnce(); return; }" in r   # 受扰/断件不可中继
        assert "AlertTxCooldown" not in r   # 中继不吃"自身事件"节流 (路由职责)

    def test_ttl_decrement_and_halt(self):
        rx = _read(PLAT).split("void AFpvCombatPlatform::ReceiveAlert")[1].split("\n}")[0]
        assert "if (HopsLeft > 0 && !bDestroyedPlatform) PropagateRelay(Origin, Reason, OriginLoc, HopsLeft - 1);" in rx
        # 中继在交战分支之前——电台转发不受机动姿态约束
        assert rx.index("PropagateRelay(Origin") < rx.index("bEngagingNow")

    def test_dedup_key_and_self_drop(self):
        rx = _read(PLAT).split("void AFpvCombatPlatform::ReceiveAlert")[1].split("\n}")[0]
        assert 'const FString Key = Origin + TEXT("|") + Reason;' in rx
        assert "if (Key == RelayRxKey && RelayRxTtl > 0.f) return;" in rx
        assert "RelayRxKey = Key; RelayRxTtl = 6.f;" in rx
        assert "if (Origin == PlatformId) return;" in rx   # 源台丢回边
        # 去重在规避改写之前 (环路防护优先于响应)
        assert rx.index("RelayRxTtl > 0.f) return") < rx.index("EvadeTimer = 6.f")

    def test_tick_ttl_decay_and_members(self):
        c = _read(PLAT)
        assert "if (RelayRxTtl > 0.f) RelayRxTtl = FMath::Max(0.f, RelayRxTtl - DeltaSeconds);" in c
        h = _read(PLAT_H)
        assert "int32 RelayHops = 0;" in h
        assert "float RelayRxTtl = 0.f;" in h
        assert "void ConfigureRelayHops(int32 N) { RelayHops = N; }" in h


class TestConfigPlane:
    def test_manifest_key_default_off(self):
        g = _read(GM)
        assert 'TryGetNumberField(TEXT("relay_hops")' in g
        assert "int32 RelayHops = 0;" in g                          # 缺省 0=单跳存量
        assert "P->ConfigureRelayHops(RelayHops);" in g

    def test_scenario_chain_geometry(self):
        # 链: 相邻 180m<300 直路通, 首末 360m>300 只有中继可达 (对照编成只差键)
        on = json.loads(_read(ON))
        off = json.loads(_read(OFF))
        rs = [e["spawn_radius_m"] for e in on["platforms"]]
        assert rs == [150, 330, 510]
        assert on["platforms"][0]["relay_hops"] == 1
        assert all("relay_hops" not in e for e in off["platforms"])
        assert all(e.get("alert_radius_m", 300) == 300 for e in on["platforms"])
        d = json.loads(_read(DEF))
        assert all("relay_hops" not in e for e in d["platforms"])   # 默认编成不设=存量
