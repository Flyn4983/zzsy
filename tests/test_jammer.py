# FPV War — §48 电磁干扰光环 (压告警网; 硬件/声学/火控免疫) 机检 (EXECUTION_LOG §48)
#
# §43 静默只有"通信件毁"一源 (硬件层); 本批加环境层: 他台 jammer_radius_m 光环
# 内电台被压——CommsAlive (硬件口径) 原样不动, 新 CommsOperational = 硬件 && 未受扰,
# 三处 gate 全升级。静默日志按层分文案 (硬件毁=收发双断 / 受扰=电台完好)。
# 钉: ①IsJammed 四滤 (自/无环/残骸源/半径外 Dist2D); ②双层口径 (Operational 合成
# 且 CommsAlive 体零改动——硬件层原钉不破); ③gate 三处 Operational 化; ④文案分支
# 以 CommsAlive 判层; ⑤配置面 (默认 0=存量不破, loader >0 才挂+登记日志)。
# 运行证据走 UE 冒烟 [PLAT] 电子干扰/受电磁干扰/友邻知会=0 日志 grep (另录)。
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLAT = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.cpp"
PLAT_H = REPO / "Source" / "FPVWar" / "Combat" / "FpvCombatPlatform.h"
GM = REPO / "Source" / "FPVWar" / "FpvWarGameMode.cpp"
DEF_M = REPO / "plans" / "scenarios" / "platforms_infield_default.json"
JAM_M = REPO / "plans" / "scenarios" / "platforms_jam_test.json"


def _read(p):
    return p.read_text(encoding="utf-8")


class TestJamLayer:
    def test_is_jammed_filters(self):
        body = _read(PLAT).split("bool AFpvCombatPlatform::IsJammed() const")[1].split("\n}")[0]
        assert "J == this" in body and "JammerRadiusCm <= 0.f" in body
        assert "J->bDestroyedPlatform" in body          # 残骸源环随毁失效
        assert "FVector::Dist2D" in body

    def test_two_layer_composition(self):
        h = _read(PLAT_H)
        assert "bool CommsOperational() const { return CommsAlive() && !IsJammed(); }" in h
        assert "float JammerRadiusCm = 0.f" in h        # 默认无环 → 存量行为零变
        # 硬件层原口径零改动 (§43 钉面同步只动 gate, 不动 CommsAlive 体)
        body = _read(PLAT).split("bool AFpvCombatPlatform::CommsAlive() const")[1].split("\n}")[0]
        assert "Jam" not in body


class TestGatesUpgraded:
    def test_all_three_gates(self):
        c = _read(PLAT)
        # §59: 滤静默友邻 (`!N->CommsOperational()`) 随广播体抽进 BroadcastAlert, 发/中继共用
        tx = c.split("void AFpvCombatPlatform::PropagateAlert")[1].split("\n}\n")[0]
        tx += c.split("int32 AFpvCombatPlatform::BroadcastAlert")[1].split("\n}\n")[0]
        rx = c.split("void AFpvCombatPlatform::ReceiveAlert")[1].split("\n}")[0]
        assert tx.count("CommsOperational()") == 2      # 发端自检 + 滤静默友邻 (广播体)
        assert "if (!CommsOperational()) { LogCommsSilenceOnce(); return; }" in rx

    def test_silence_text_layers(self):
        body = _read(PLAT).split("void AFpvCombatPlatform::LogCommsSilenceOnce()")[1].split("\n}")[0]
        assert "if (CommsAlive())" in body              # 以硬件层判文案分层
        assert "受电磁干扰" in body and "电台完好" in body
        assert "收发双断" in body                       # §43 原文案保留


class TestConfigPlane:
    def test_loader_plane(self):
        g = _read(GM)
        assert 'TryGetNumberField(TEXT("jammer_radius_m")' in g
        assert "float JammerRadiusM = 0.f" in g
        assert "P->ConfigureJammer(JammerRadiusM)" in g
        assert "void ConfigureJammer(float RadiusM)" in _read(PLAT_H)
        # 默认编成不设 → 无环; 冒烟编成 apc 400m (罩同环带弦长 ≤310m 保确定性)
        assert "jammer_radius_m" not in _read(DEF_M)
        import json
        m = json.loads(_read(JAM_M))
        assert m["platforms"][0]["jammer_radius_m"] == 400
        assert all("jammer_radius_m" not in p for p in m["platforms"][1:])
